from datetime import datetime, timedelta
from database.connection import get_db_cursor, fetch_all, fetch_one, execute_query
from services.audit_service import log_audit
from services.notification_service import send_notification
from config import Config

def join_waitlist(customer_id, facility_id, vehicle_type, preferred_slot_type='any'):
    """
    Join waitlist for a facility and vehicle type. Prevent duplicate active entries.
    Computes queue position taking into account waiting and currently offered slots.
    """
    with get_db_cursor(commit=True) as (cursor, conn):
        # 1. Check existing active waitlist entry
        cursor.execute("""
            SELECT id, queue_position, status FROM waitlists
            WHERE customer_id = %s AND facility_id = %s AND status IN ('waiting', 'offered')
            FOR UPDATE
        """, (customer_id, facility_id))
        existing = cursor.fetchone()
        if existing:
            raise ValueError(f"You are already on the waitlist for this facility (Position #{existing['queue_position']}, Status: {existing['status']}).")

        # 2. Calculate next queue position
        cursor.execute("""
            SELECT COALESCE(MAX(queue_position), 0) + 1 AS next_pos
            FROM waitlists
            WHERE facility_id = %s AND status IN ('waiting', 'offered')
        """, (facility_id,))
        next_pos = cursor.fetchone()['next_pos']

        cursor.execute("""
            INSERT INTO waitlists (
                facility_id, customer_id, vehicle_type, preferred_slot_type, queue_position, status
            ) VALUES (%s, %s, %s, %s, %s, 'waiting')
        """, (facility_id, customer_id, vehicle_type, preferred_slot_type, next_pos))
        waitlist_id = cursor.lastrowid

    log_audit(customer_id, 'JOIN_WAITLIST', 'waitlists', waitlist_id, {
        "facility_id": facility_id,
        "queue_position": next_pos,
        "vehicle_type": vehicle_type
    })

    send_notification(
        customer_id,
        "Joined Waitlist",
        f"You have joined the waitlist for facility #{facility_id}. Your current queue position is #{next_pos}.",
        notification_type='waitlist',
        reference_id=str(waitlist_id)
    )

    return get_waitlist_entry(waitlist_id)

def get_waitlist_entry(waitlist_id):
    query = """
        SELECT 
            w.*,
            u.full_name AS customer_name, u.email AS customer_email, u.phone AS customer_phone,
            f.name AS facility_name, f.city AS facility_city,
            s.slot_number AS offered_slot_number
        FROM waitlists w
        JOIN users u ON w.customer_id = u.id
        JOIN parking_facilities f ON w.facility_id = f.id
        LEFT JOIN parking_slots s ON w.offered_slot_id = s.id
        WHERE w.id = %s
    """
    return fetch_one(query, (waitlist_id,))

def trigger_waitlist_allocation(slot_id):
    """
    Called when a slot becomes available. Inspects waitlists for this facility
    and offers the slot to the top eligible customer in queue.
    """
    with get_db_cursor(commit=True) as (cursor, conn):
        # Fetch slot details
        cursor.execute("""
            SELECT s.*, fl.facility_id, f.name AS facility_name
            FROM parking_slots s
            JOIN parking_zones z ON s.zone_id = z.id
            JOIN parking_floors fl ON z.floor_id = fl.id
            JOIN parking_facilities f ON fl.facility_id = f.id
            WHERE s.id = %s AND s.status = 'available' AND s.is_active = TRUE
            FOR UPDATE
        """, (slot_id,))
        slot = cursor.fetchone()
        if not slot:
            return None

        # Verify no open maintenance exists
        cursor.execute("""
            SELECT COUNT(*) AS maint_cnt FROM maintenance_records 
            WHERE slot_id = %s AND status IN ('reported', 'in_progress')
        """, (slot_id,))
        if cursor.fetchone()['maint_cnt'] > 0:
            return None

        facility_id = slot['facility_id']

        # Find top waiting candidate matching vehicle type & slot preferences
        # Strict compatibility: two_wheeler -> two_wheeler, four_wheeler -> four_wheeler, or slot supports 'any'
        slot_vehicle = slot['supported_vehicle_type']
        slot_type = slot['slot_type']
        cursor.execute("""
            SELECT w.*
            FROM waitlists w
            WHERE w.facility_id = %s 
              AND w.status = 'waiting'
              AND (%s = 'any' OR w.vehicle_type = %s)
              AND (w.preferred_slot_type = 'any' OR w.preferred_slot_type = %s)
            ORDER BY w.queue_position ASC
            LIMIT 1
            FOR UPDATE
        """, (facility_id, slot_vehicle, slot_vehicle, slot_type))
        candidate = cursor.fetchone()
        if not candidate:
            return None

        # Offer slot to candidate with timeout window
        timeout_mins = Config.OFFER_TIMEOUT_MINUTES or 15
        offer_expires = datetime.now() + timedelta(minutes=timeout_mins)

        cursor.execute("""
            UPDATE waitlists 
            SET status = 'offered', offered_slot_id = %s, offer_expires_at = %s
            WHERE id = %s
        """, (slot['id'], offer_expires, candidate['id']))

        # Mark slot as reserved for the offer window
        cursor.execute("UPDATE parking_slots SET status = 'reserved' WHERE id = %s", (slot['id'],))

    # Send notification to candidate
    send_notification(
        candidate['customer_id'],
        "Parking Slot Available!",
        f"A parking slot ({slot['slot_number']} at {slot['facility_name']}) is now available for you! Please accept this offer within {timeout_mins} minutes (expires at {offer_expires.strftime('%H:%M')}).",
        notification_type='waitlist',
        reference_id=str(candidate['id'])
    )

    log_audit(candidate['customer_id'], 'OFFER_WAITLIST_SLOT', 'waitlists', candidate['id'], {
        "slot_id": slot['id'],
        "expires_at": offer_expires.isoformat()
    })

    return candidate['id']

def respond_to_waitlist_offer(waitlist_id, customer_id, accept=True, vehicle_id=None):
    """
    Customer accepts or declines a waitlist offer.
    - If expired: commits status='expired', safely releases slot (checking maintenance/blocks), raises ValueError.
    - If declined: commits status='cancelled', safely releases slot, triggers re-allocation.
    - If accepted: atomic single transaction creates confirmed reservation, marks waitlist accepted,
      locks slot as reserved. If anything fails, rolls back completely.
    """
    from services.facility_service import update_slot_status
    from services.reservation_service import is_vehicle_compatible, calculate_estimated_amount, generate_qr_token

    now = datetime.now()
    slot_to_reoffer = None

    # Step 1: If offer is expired or declined, handle in a dedicated transaction
    is_expired = False
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("""
            SELECT w.*, s.slot_number, s.slot_type, s.supported_vehicle_type, s.base_hourly_rate,
                   fl.facility_id, f.name AS facility_name
            FROM waitlists w
            JOIN parking_slots s ON w.offered_slot_id = s.id
            JOIN parking_zones z ON s.zone_id = z.id
            JOIN parking_floors fl ON z.floor_id = fl.id
            JOIN parking_facilities f ON fl.facility_id = f.id
            WHERE w.id = %s AND w.customer_id = %s
            FOR UPDATE
        """, (waitlist_id, customer_id))
        w = cursor.fetchone()
        if not w:
            raise ValueError("Waitlist record not found or unauthorized.")

        if w['status'] != 'offered':
            raise ValueError(f"Cannot respond to waitlist in status '{w['status']}'.")

        slot_id = w['offered_slot_id']

        if w['offer_expires_at'] and w['offer_expires_at'] < now:
            is_expired = True
            cursor.execute("UPDATE waitlists SET status = 'expired' WHERE id = %s", (waitlist_id,))
            reopened = update_slot_status(slot_id, 'available', cursor=cursor)
            if reopened == 'available':
                slot_to_reoffer = slot_id
        elif not accept:
            cursor.execute("UPDATE waitlists SET status = 'cancelled' WHERE id = %s", (waitlist_id,))
            reopened = update_slot_status(slot_id, 'available', cursor=cursor)
            if reopened == 'available':
                slot_to_reoffer = slot_id

    if is_expired:
        if slot_to_reoffer:
            trigger_waitlist_allocation(slot_to_reoffer)
        raise ValueError("This waitlist offer has expired. The slot has been released.")

    if not accept:
        if slot_to_reoffer:
            trigger_waitlist_allocation(slot_to_reoffer)
        return {"accepted": False, "message": "Offer declined. Slot released to next in queue."}

    # Step 2: Atomic Acceptance & Reservation Creation in a single transaction
    start_time = now
    end_time = now + timedelta(hours=2)
    created_reservation = None

    with get_db_cursor(commit=True) as (cursor, conn):
        # Re-lock waitlist and slot
        cursor.execute("""
            SELECT w.*, s.slot_number, s.slot_type, s.supported_vehicle_type, s.base_hourly_rate,
                   fl.facility_id, f.name AS facility_name
            FROM waitlists w
            JOIN parking_slots s ON w.offered_slot_id = s.id
            JOIN parking_zones z ON s.zone_id = z.id
            JOIN parking_floors fl ON z.floor_id = fl.id
            JOIN parking_facilities f ON fl.facility_id = f.id
            WHERE w.id = %s AND w.customer_id = %s AND w.status = 'offered'
            FOR UPDATE
        """, (waitlist_id, customer_id))
        w = cursor.fetchone()
        if not w:
            raise ValueError("Waitlist offer is no longer available.")

        slot_id = w['offered_slot_id']
        facility_id = w['facility_id']

        # Determine vehicle
        if vehicle_id:
            cursor.execute("SELECT * FROM vehicles WHERE id = %s AND customer_id = %s FOR UPDATE", (vehicle_id, customer_id))
            vehicle = cursor.fetchone()
        else:
            cursor.execute("SELECT * FROM vehicles WHERE customer_id = %s ORDER BY is_default DESC, id ASC LIMIT 1 FOR UPDATE", (customer_id,))
            vehicle = cursor.fetchone()

        if not vehicle:
            raise ValueError("No registered vehicle found. Please register a vehicle before accepting a waitlist offer.")

        # Check vehicle compatibility with offered slot
        if not is_vehicle_compatible(vehicle['vehicle_type'], w['supported_vehicle_type'], w['slot_type']):
            raise ValueError(f"Vehicle '{vehicle['license_plate']}' ({vehicle['vehicle_type']}) is incompatible with offered slot #{w['slot_number']} ({w['slot_type']}).")

        # Prevent overlapping reservations for the vehicle
        cursor.execute("""
            SELECT id, reservation_code FROM reservations
            WHERE vehicle_id = %s AND status IN ('confirmed', 'active')
              AND NOT (end_time <= %s OR start_time >= %s)
            FOR UPDATE
        """, (vehicle['id'], start_time, end_time))
        veh_conflict = cursor.fetchone()
        if veh_conflict:
            raise ValueError(f"Vehicle '{vehicle['license_plate']}' already has an overlapping reservation ({veh_conflict['reservation_code']}).")

        # Calculate estimated charges
        estimated_amount, duration_mins = calculate_estimated_amount(
            facility_id, vehicle['vehicle_type'], w['slot_type'],
            start_time, end_time, w['base_hourly_rate']
        )

        reservation_code = generate_unique_code('RES')
        qr_token = generate_qr_token()

        cursor.execute("""
            INSERT INTO reservations (
                reservation_code, qr_token, customer_id, vehicle_id, slot_id,
                start_time, end_time, duration_minutes, estimated_amount, status
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, 'confirmed')
        """, (
            reservation_code, qr_token, customer_id, vehicle['id'], slot_id,
            start_time, end_time, duration_mins, estimated_amount
        ))
        res_id = cursor.lastrowid

        # Mark waitlist as accepted
        cursor.execute("UPDATE waitlists SET status = 'accepted' WHERE id = %s", (waitlist_id,))

        # Lock slot as reserved
        cursor.execute("UPDATE parking_slots SET status = 'reserved' WHERE id = %s", (slot_id,))

        cursor.execute("SELECT * FROM reservations WHERE id = %s", (res_id,))
        created_reservation = cursor.fetchone()

    log_audit(customer_id, 'ACCEPT_WAITLIST_OFFER', 'waitlists', waitlist_id, {
        "reservation_id": res_id,
        "reservation_code": reservation_code,
        "slot_id": slot_id,
        "vehicle_id": vehicle['id']
    })

    send_notification(
        customer_id,
        "Waitlist Booking Confirmed",
        f"Your waitlist offer was accepted and confirmed for slot #{w['slot_number']}! Reservation Code: {reservation_code}.",
        notification_type='waitlist',
        reference_id=reservation_code
    )

    from services.reservation_service import get_reservation_by_id
    full_reservation = get_reservation_by_id(res_id)
    return {"accepted": True, "reservation": full_reservation or created_reservation}
