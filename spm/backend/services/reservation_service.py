from datetime import datetime, timedelta
from decimal import Decimal
import math

from database.connection import get_db_cursor, fetch_one, fetch_all, execute_query
from utils.auth_utils import generate_qr_token, generate_unique_code
from utils.fee_calculator import get_applicable_rate_rule, calculate_parking_fee
from services.audit_service import log_audit
from services.notification_service import send_notification

def is_vehicle_compatible(vehicle_type, slot_supported_type, slot_type):
    """
    Verify if a vehicle type is compatible with the slot.
    """
    if slot_supported_type == 'any':
        return True
    if slot_supported_type == vehicle_type:
        return True
    if vehicle_type == 'two_wheeler' and slot_type in ('compact', 'standard'):
        return True
    if vehicle_type == 'four_wheeler' and slot_type in ('standard', 'large', 'vip', 'handicapped'):
        return True
    if vehicle_type == 'ev' and slot_type in ('ev_charging', 'standard', 'vip'):
        return True
    if vehicle_type == 'heavy_vehicle' and slot_type == 'large':
        return True
    return False

def calculate_estimated_amount(facility_id, vehicle_type, slot_type, start_time, end_time, base_slot_rate=None):
    """
    Calculate estimated parking amount based on duration and rate rules.
    Delegates directly to centralized calculate_parking_fee for 100% billing consistency.
    """
    delta = end_time - start_time
    duration_minutes = max(0, int(delta.total_seconds() / 60))
    if duration_minutes <= 0:
        return Decimal('0.00'), 0

    res = calculate_parking_fee(
        entry_time=start_time,
        exit_time=end_time,
        vehicle_type=vehicle_type,
        slot_type=slot_type,
        facility_id=facility_id,
        base_slot_rate=base_slot_rate
    )
    return res.total_amount, res.duration_minutes

def create_reservation(customer_id, vehicle_id, slot_id, start_time, end_time):
    """
    Create a new reservation within a transactional block with row locking to prevent race conditions.
    """
    if isinstance(start_time, str):
        start_time = datetime.fromisoformat(start_time.replace('Z', ''))
    if isinstance(end_time, str):
        end_time = datetime.fromisoformat(end_time.replace('Z', ''))

    now = datetime.now()
    if start_time < now - timedelta(minutes=5):
        raise ValueError("Reservation start time cannot be in the past.")

    if end_time <= start_time:
        raise ValueError("End time must be after start time.")

    delta = end_time - start_time
    if delta.total_seconds() < 1800: # at least 30 minutes
        raise ValueError("Reservation duration must be at least 30 minutes.")

    if delta.days > 7:
        raise ValueError("Reservation duration cannot exceed 7 days.")

    # Execute inside a transaction with cursor lock
    with get_db_cursor(commit=True) as (cursor, conn):
        # 1. Fetch and validate vehicle ownership
        cursor.execute("SELECT * FROM vehicles WHERE id = %s AND customer_id = %s FOR UPDATE", (vehicle_id, customer_id))
        vehicle = cursor.fetchone()
        if not vehicle:
            raise ValueError("Vehicle not found or does not belong to the customer.")

        # 2. Prevent overlapping reservations for the SAME vehicle
        cursor.execute("""
            SELECT id, reservation_code, start_time, end_time FROM reservations
            WHERE vehicle_id = %s 
              AND status IN ('confirmed', 'active')
              AND NOT (end_time <= %s OR start_time >= %s)
            FOR UPDATE
        """, (vehicle_id, start_time, end_time))
        veh_conflict = cursor.fetchone()
        if veh_conflict:
            raise ValueError(f"Vehicle already has a reservation ({veh_conflict['reservation_code']}) overlapping with {start_time.strftime('%Y-%m-%d %H:%M')}.")

        # 3. Unified slot availability and concurrency validation
        from services.facility_service import validate_slot_availability
        slot = validate_slot_availability(
            slot_id, 
            action='reserve', 
            cursor=cursor, 
            customer_id=customer_id, 
            vehicle_id=vehicle_id, 
            start_time=start_time, 
            end_time=end_time
        )

        # 4. Check vehicle-slot compatibility
        if not is_vehicle_compatible(vehicle['vehicle_type'], slot['supported_vehicle_type'], slot['slot_type']):
            raise ValueError(f"Vehicle type '{vehicle['vehicle_type']}' is incompatible with slot type '{slot['slot_type']}'.")

        # 6. Calculate estimated charges
        estimated_amount, duration_mins = calculate_estimated_amount(
            slot['facility_id'], vehicle['vehicle_type'], slot['slot_type'],
            start_time, end_time, slot['base_hourly_rate']
        )

        # 7. Generate unique identifiers
        reservation_code = generate_unique_code('RES')
        qr_token = generate_qr_token()

        # 8. Insert reservation
        cursor.execute("""
            INSERT INTO reservations (
                reservation_code, customer_id, vehicle_id, slot_id,
                start_time, end_time, estimated_amount, qr_token, status
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'confirmed')
        """, (
            reservation_code, customer_id, vehicle_id, slot_id,
            start_time, end_time, estimated_amount, qr_token
        ))
        reservation_id = cursor.lastrowid

        # If reservation starts within the next 30 minutes, mark slot as 'reserved'
        if start_time <= now + timedelta(minutes=30) and slot['status'] == 'available':
            cursor.execute("UPDATE parking_slots SET status = 'reserved' WHERE id = %s", (slot_id,))

    # Log audit and notify customer
    log_audit(customer_id, 'CREATE_RESERVATION', 'reservations', reservation_id, {
        "reservation_code": reservation_code,
        "slot_id": slot_id,
        "vehicle_id": vehicle_id,
        "estimated_amount": float(estimated_amount),
        "start_time": start_time.isoformat(),
        "end_time": end_time.isoformat()
    })

    send_notification(
        customer_id,
        "Reservation Confirmed",
        f"Your reservation {reservation_code} for slot {slot['slot_number']} ({slot['facility_name']}) is confirmed. Est. charges: INR {estimated_amount:.2f}.",
        notification_type='booking',
        reference_id=reservation_code
    )

    return get_reservation_by_id(reservation_id)

def get_reservation_by_id(reservation_id):
    query = """
        SELECT 
            r.*,
            u.full_name AS customer_name, u.email AS customer_email, u.phone AS customer_phone,
            v.license_plate, v.vehicle_type, v.make, v.model,
            s.slot_number, s.slot_type, s.base_hourly_rate,
            z.zone_name, fl.floor_name, fl.floor_number,
            f.id AS facility_id, f.name AS facility_name, f.address AS facility_address, f.city AS facility_city
        FROM reservations r
        JOIN users u ON r.customer_id = u.id
        JOIN vehicles v ON r.vehicle_id = v.id
        JOIN parking_slots s ON r.slot_id = s.id
        JOIN parking_zones z ON s.zone_id = z.id
        JOIN parking_floors fl ON z.floor_id = fl.id
        JOIN parking_facilities f ON fl.facility_id = f.id
        WHERE r.id = %s
    """
    return fetch_one(query, (reservation_id,))

def get_reservation_by_code_or_qr(token_or_code):
    """
    Retrieve reservation by either qr_token, reservation_code, or vehicle license plate.
    """
    token_or_code = token_or_code.strip()
    query = """
        SELECT 
            r.*,
            u.full_name AS customer_name, u.email AS customer_email, u.phone AS customer_phone,
            v.license_plate, v.vehicle_type, v.make, v.model,
            s.slot_number, s.slot_type, s.base_hourly_rate,
            z.zone_name, fl.floor_name, fl.floor_number,
            f.id AS facility_id, f.name AS facility_name, f.address AS facility_address, f.city AS facility_city
        FROM reservations r
        JOIN users u ON r.customer_id = u.id
        JOIN vehicles v ON r.vehicle_id = v.id
        JOIN parking_slots s ON r.slot_id = s.id
        JOIN parking_zones z ON s.zone_id = z.id
        JOIN parking_floors fl ON z.floor_id = fl.id
        JOIN parking_facilities f ON fl.facility_id = f.id
        WHERE r.qr_token = %s OR r.reservation_code = %s OR v.license_plate = %s
        ORDER BY r.id DESC
        LIMIT 1
    """
    return fetch_one(query, (token_or_code, token_or_code, token_or_code))

def cancel_reservation(reservation_id, user_id, reason="Customer cancelled", is_admin=False):
    """
    Cancel an existing reservation with rules checking.
    Reverts slot to available only if not under maintenance, and triggers waitlist.
    """
    reopened = False
    slot_id = None

    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT * FROM reservations WHERE id = %s FOR UPDATE", (reservation_id,))
        res = cursor.fetchone()
        if not res:
            raise ValueError("Reservation not found.")

        if not is_admin and res['customer_id'] != user_id:
            raise ValueError("Unauthorized to cancel this reservation.")

        if res['status'] != 'confirmed':
            raise ValueError(f"Cannot cancel reservation with status '{res['status']}'. Only confirmed bookings can be cancelled.")

        now = datetime.now()
        # Mark cancelled
        cursor.execute("""
            UPDATE reservations 
            SET status = 'cancelled', cancellation_reason = %s, cancelled_at = %s 
            WHERE id = %s
        """, (reason, now, reservation_id))

        slot_id = res['slot_id']
        cursor.execute("SELECT status FROM parking_slots WHERE id = %s FOR UPDATE", (slot_id,))
        slot = cursor.fetchone()

        # Check if slot has open maintenance
        cursor.execute("""
            SELECT COUNT(*) AS open_cnt FROM maintenance_records 
            WHERE slot_id = %s AND status IN ('reported', 'in_progress')
        """, (slot_id,))
        has_maint = cursor.fetchone()['open_cnt'] > 0

        if slot and slot['status'] == 'reserved' and not has_maint:
            cursor.execute("UPDATE parking_slots SET status = 'available' WHERE id = %s", (slot_id,))
            reopened = True

    if reopened and slot_id:
        from services.waitlist_service import trigger_waitlist_allocation
        trigger_waitlist_allocation(slot_id)

    log_audit(user_id, 'CANCEL_RESERVATION', 'reservations', reservation_id, {"reason": reason})
    send_notification(
        res['customer_id'],
        "Reservation Cancelled",
        f"Your reservation {res['reservation_code']} has been cancelled. Reason: {reason}",
        notification_type='cancellation',
        reference_id=res['reservation_code']
    )
    return True
