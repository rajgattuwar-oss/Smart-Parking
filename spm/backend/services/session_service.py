import json
from datetime import datetime, timedelta
from decimal import Decimal
from database.connection import get_db_cursor, fetch_one, fetch_all, execute_query
from utils.auth_utils import generate_unique_code
from utils.fee_calculator import calculate_parking_fee
from services.audit_service import log_audit
from services.notification_service import send_notification
from services.waitlist_service import trigger_waitlist_allocation
from services.pass_service import get_active_pass_for_vehicle
from services.reservation_service import is_vehicle_compatible

def record_vehicle_entry(staff_id, token_or_code=None, slot_id=None, vehicle_plate=None):
    """
    Record vehicle entry either via QR token / reservation code or manual entry.
    Enforces strict concurrency checks:
    - Slot cannot have another active session
    - Vehicle cannot have another active session
    - Slot cannot be under maintenance or inactive
    - Vehicle-slot compatibility must be verified
    - Manual entry validates upcoming reservations within 45 mins
    """
    now = datetime.now()
    with get_db_cursor(commit=True) as (cursor, conn):
        reservation = None
        if token_or_code:
            token_clean = str(token_or_code).strip()
            cursor.execute("""
                SELECT r.*, v.license_plate, v.vehicle_type, 
                       s.slot_number, s.slot_type, s.supported_vehicle_type, s.status AS slot_status,
                       s.is_active AS slot_is_active, s.base_hourly_rate,
                       fl.facility_id, f.name AS facility_name, f.is_active AS facility_is_active
                FROM reservations r
                JOIN vehicles v ON r.vehicle_id = v.id
                JOIN parking_slots s ON r.slot_id = s.id
                JOIN parking_zones z ON s.zone_id = z.id
                JOIN parking_floors fl ON z.floor_id = fl.id
                JOIN parking_facilities f ON fl.facility_id = f.id
                WHERE (r.qr_token = %s OR r.reservation_code = %s OR v.license_plate = %s)
                  AND r.status IN ('confirmed', 'active', 'completed', 'cancelled', 'expired')
                ORDER BY r.id DESC LIMIT 1
                FOR UPDATE
            """, (token_clean, token_clean, token_clean))
            reservation = cursor.fetchone()

        if reservation:
            if reservation['status'] == 'active':
                raise ValueError("This reservation has already been used for vehicle entry (active session exists).")
            if reservation['status'] in ('completed', 'cancelled', 'expired'):
                raise ValueError(f"Cannot use reservation with status '{reservation['status']}'.")
            
            slot_id = reservation['slot_id']
            vehicle_id = reservation['vehicle_id']
            customer_id = reservation['customer_id']
            reservation_id = reservation['id']
            facility_id = reservation['facility_id']
            slot_number = reservation['slot_number']
            slot_type = reservation['slot_type']
            supported_vtype = reservation['supported_vehicle_type']
            vehicle_type = reservation['vehicle_type']

            from services.facility_service import validate_slot_availability
            validate_slot_availability(slot_id, action='qr_entry', cursor=cursor)

            # Entry window validation: 60 mins early window up to reservation end time
            early_allowed = reservation['start_time'] - timedelta(minutes=60)
            if now < early_allowed:
                raise ValueError(f"Entry too early. Reservation start time is {reservation['start_time'].strftime('%Y-%m-%d %H:%M')}.")

            if now > reservation['end_time']:
                raise ValueError(f"Reservation expired. End time was {reservation['end_time'].strftime('%Y-%m-%d %H:%M')}.")

            # Check vehicle compatibility
            if not is_vehicle_compatible(vehicle_type, supported_vtype, slot_type):
                raise ValueError(f"Vehicle type '{vehicle_type}' is incompatible with slot type '{slot_type}'.")

        else:
            # Manual walk-in entry without prior reservation
            if not vehicle_plate or not slot_id:
                raise ValueError("Valid reservation QR/code or vehicle license plate and slot ID required.")

            plate_clean = vehicle_plate.strip().upper()
            cursor.execute("SELECT * FROM vehicles WHERE license_plate = %s FOR UPDATE", (plate_clean,))
            veh = cursor.fetchone()
            if not veh:
                raise ValueError(f"Vehicle plate '{plate_clean}' not found in system. Please register vehicle first.")

            from services.facility_service import validate_slot_availability
            s_row = validate_slot_availability(slot_id, action='manual_entry', cursor=cursor)

            # Check vehicle compatibility
            if not is_vehicle_compatible(veh['vehicle_type'], s_row['supported_vehicle_type'], s_row['slot_type']):
                raise ValueError(f"Vehicle type '{veh['vehicle_type']}' is incompatible with slot type '{s_row['slot_type']}'.")

            slot_id = s_row['id']
            vehicle_id = veh['id']
            customer_id = veh['customer_id']
            reservation_id = None
            facility_id = s_row['facility_id']
            slot_number = s_row['slot_number']

        # ---------------------------------------------------------------------
        # CONCURRENCY SHIELD 1: Prevent duplicate slot occupancy
        # ---------------------------------------------------------------------
        cursor.execute("""
            SELECT id, session_code FROM parking_sessions
            WHERE slot_id = %s AND status = 'active'
            FOR UPDATE
        """, (slot_id,))
        active_slot_sess = cursor.fetchone()
        if active_slot_sess:
            raise ValueError(f"Parking slot #{slot_number} is already occupied by active session '{active_slot_sess['session_code']}'.")

        # ---------------------------------------------------------------------
        # CONCURRENCY SHIELD 2: Prevent duplicate vehicle active session
        # ---------------------------------------------------------------------
        cursor.execute("""
            SELECT id, session_code FROM parking_sessions
            WHERE vehicle_id = %s AND status = 'active'
            FOR UPDATE
        """, (vehicle_id,))
        active_veh_sess = cursor.fetchone()
        if active_veh_sess:
            raise ValueError(f"Vehicle is already parked in active session '{active_veh_sess['session_code']}'.")

        # ---------------------------------------------------------------------
        # MAINTENANCE CHECK: Ensure slot has no unresolved maintenance
        # ---------------------------------------------------------------------
        cursor.execute("""
            SELECT id, issue_type, severity FROM maintenance_records
            WHERE slot_id = %s AND status IN ('reported', 'in_progress')
            FOR UPDATE
        """, (slot_id,))
        open_maint = cursor.fetchone()
        if open_maint:
            raise ValueError(f"Cannot permit entry. Slot #{slot_number} is currently under maintenance ({open_maint['issue_type']}, {open_maint['severity']} severity).")

        # Create parking session
        session_code = generate_unique_code('SES')
        cursor.execute("""
            INSERT INTO parking_sessions (
                session_code, reservation_id, slot_id, vehicle_id, customer_id,
                entry_staff_id, entry_time, status, payment_status
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'active', 'pending')
        """, (session_code, reservation_id, slot_id, vehicle_id, customer_id, staff_id, now))
        session_id = cursor.lastrowid

        # Update slot status to occupied
        cursor.execute("UPDATE parking_slots SET status = 'occupied' WHERE id = %s", (slot_id,))

        # Update reservation status to active if applicable
        if reservation_id:
            cursor.execute("UPDATE reservations SET status = 'active' WHERE id = %s", (reservation_id,))

    log_audit(staff_id, 'VEHICLE_ENTRY', 'parking_sessions', session_id, {
        "session_code": session_code,
        "reservation_id": reservation_id,
        "slot_id": slot_id,
        "vehicle_id": vehicle_id,
        "entry_time": now.isoformat()
    })

    send_notification(
        customer_id,
        "Vehicle Entry Recorded",
        f"Your vehicle entry was recorded at {now.strftime('%H:%M:%S')}. Session ID: {session_code}.",
        notification_type='booking',
        reference_id=session_code
    )

    return get_session_by_id(session_id)

def preview_vehicle_exit(session_identifier):
    """
    Retrieve active parking session and calculate elapsed duration and per-minute fee breakdown
    without updating database state.
    """
    now = datetime.now()
    identifier = str(session_identifier).strip()

    query = """
        SELECT ps.*, 
               v.license_plate, v.vehicle_type, v.make, v.model,
               s.slot_number, s.slot_type, s.base_hourly_rate,
               z.zone_name, fl.floor_name,
               fl.facility_id, f.name AS facility_name, f.city AS facility_city,
               r.reservation_code,
               r.start_time AS reservation_start_time,
               r.end_time AS reservation_end_time,
               r.estimated_amount AS reservation_estimated_amount
        FROM parking_sessions ps
        JOIN vehicles v ON ps.vehicle_id = v.id
        JOIN parking_slots s ON ps.slot_id = s.id
        JOIN parking_zones z ON s.zone_id = z.id
        JOIN parking_floors fl ON z.floor_id = fl.id
        JOIN parking_facilities f ON fl.facility_id = f.id
        LEFT JOIN reservations r ON ps.reservation_id = r.id
        WHERE (ps.session_code = %s OR v.license_plate = %s OR r.qr_token = %s OR r.reservation_code = %s)
          AND ps.status = 'active'
        ORDER BY ps.id DESC LIMIT 1
    """
    session = fetch_one(query, (identifier, identifier, identifier, identifier))
    if not session:
        raise ValueError(f"No active parking session found matching '{identifier}'.")

    # Check for active pass
    active_pass = get_active_pass_for_vehicle(session['vehicle_id'], session['facility_id'])

    # Calculate per-minute fees using centralized fee calculator
    total_amount, parking_fee, penalty_fee, duration_mins, rate_snapshot = calculate_parking_fee(
        entry_time=session['entry_time'],
        exit_time=now,
        vehicle_type=session['vehicle_type'],
        slot_type=session['slot_type'],
        facility_id=session['facility_id'],
        base_slot_rate=session['base_hourly_rate'],
        reservation_end_time=session.get('reservation_end_time')
    )

    if active_pass:
        rate_snapshot['pass_applied'] = {
            "pass_code": active_pass['pass_code'],
            "pass_type": active_pass['pass_type']
        }
        parking_fee = Decimal('0.00')
        total_amount = penalty_fee

    entry_iso = session['entry_time'].isoformat() if isinstance(session['entry_time'], datetime) else str(session['entry_time'])
    exit_iso = now.isoformat()
    dur_h = duration_mins // 60
    dur_m = duration_mins % 60
    duration_formatted = f"{dur_h}h {dur_m}m" if dur_h > 0 else f"{dur_m}m"

    return {
        "session_id": session['id'],
        "session_code": session['session_code'],
        "license_plate": session['license_plate'],
        "vehicle_type": session['vehicle_type'],
        "make": session.get('make'),
        "model": session.get('model'),
        "facility_id": session['facility_id'],
        "facility_name": session['facility_name'],
        "facility_city": session['facility_city'],
        "floor_name": session.get('floor_name'),
        "zone_name": session.get('zone_name'),
        "slot_id": session['slot_id'],
        "slot_number": session['slot_number'],
        "slot_type": session['slot_type'],
        "entry_time": entry_iso,
        "exit_time": exit_iso,
        "duration_minutes": duration_mins,
        "duration_formatted": duration_formatted,
        "billable_minutes": rate_snapshot['billable_minutes'],
        "hourly_rate": float(rate_snapshot['hourly_rate']),
        "per_minute_rate": float(rate_snapshot['per_minute_rate']),
        "base_fee": float(parking_fee),
        "base_parking_fee": float(parking_fee),
        "penalty_fee": float(penalty_fee),
        "tax_amount": float(rate_snapshot['tax_amount']),
        "total_amount": float(total_amount),
        "has_active_pass": bool(active_pass),
        "active_pass_info": active_pass,
        "is_grace_period": bool(rate_snapshot.get('is_grace_period')),
        "rate_rule_name": rate_snapshot.get('rule_name') or 'Standard Tariff',
        "rate_snapshot": rate_snapshot,
        "status": "active"
    }

def record_vehicle_exit(staff_id, session_identifier):
    """
    Record vehicle exit, compute duration, fees, rate snapshot, penalties, and release slot.
    Safely handles maintenance state when releasing the slot.
    """
    now = datetime.now()
    identifier = session_identifier.strip()

    with get_db_cursor(commit=True) as (cursor, conn):
        # Find active session by session_code, reservation qr_token, or vehicle plate
        cursor.execute("""
            SELECT ps.*, 
                   v.license_plate, v.vehicle_type,
                   s.slot_number, s.slot_type, s.base_hourly_rate,
                   fl.facility_id, f.name AS facility_name,
                   r.start_time AS reservation_start_time,
                   r.end_time AS reservation_end_time,
                   r.estimated_amount AS reservation_estimated_amount
            FROM parking_sessions ps
            JOIN vehicles v ON ps.vehicle_id = v.id
            JOIN parking_slots s ON ps.slot_id = s.id
            JOIN parking_zones z ON s.zone_id = z.id
            JOIN parking_floors fl ON z.floor_id = fl.id
            JOIN parking_facilities f ON fl.facility_id = f.id
            LEFT JOIN reservations r ON ps.reservation_id = r.id
            WHERE (ps.session_code = %s OR v.license_plate = %s OR r.qr_token = %s OR r.reservation_code = %s)
              AND ps.status = 'active'
            ORDER BY ps.id DESC LIMIT 1
            FOR UPDATE
        """, (identifier, identifier, identifier, identifier))
        session = cursor.fetchone()
        if not session:
            raise ValueError(f"No active parking session found matching '{identifier}'.")

        session_id = session['id']
        slot_id = session['slot_id']
        vehicle_id = session['vehicle_id']
        customer_id = session['customer_id']
        facility_id = session['facility_id']
        entry_time = session['entry_time']
        res_end_time = session.get('reservation_end_time')

        # Check if customer has an active parking pass for this vehicle
        active_pass = get_active_pass_for_vehicle(vehicle_id, facility_id)

        # Calculate per-minute fees using centralized fee calculator
        total_amount, parking_fee, penalty_fee, duration_mins, rate_snapshot = calculate_parking_fee(
            entry_time=entry_time,
            exit_time=now,
            vehicle_type=session['vehicle_type'],
            slot_type=session['slot_type'],
            facility_id=facility_id,
            base_slot_rate=session['base_hourly_rate'],
            reservation_end_time=res_end_time
        )

        if active_pass:
            rate_snapshot['pass_applied'] = {
                "pass_code": active_pass['pass_code'],
                "pass_type": active_pass['pass_type']
            }
            # Pass waives standard parking fee, penalty fee still applies if any
            parking_fee = Decimal('0.00')
            total_amount = penalty_fee

        # If penalty fee > 0, insert penalty record
        if penalty_fee > Decimal('0.00'):
            penalty_reason = rate_snapshot.get('penalty_reason') or "Late exit / Overstay violation"
            cursor.execute("""
                INSERT INTO penalties (
                    session_id, reservation_id, customer_id, penalty_type,
                    amount, reason, status, issued_by
                ) VALUES (%s, %s, %s, 'overstay', %s, %s, 'pending', %s)
            """, (session_id, session['reservation_id'], customer_id, penalty_fee, penalty_reason, staff_id))

        # Do not allow an unpaid final bill to be marked paid automatically.
        # A genuine zero amount should only be accepted when the billing rules actually produce zero.
        is_genuine_zero = (total_amount == Decimal('0.00')) and (bool(active_pass) or bool(rate_snapshot.get('is_grace_period')))
        payment_status = 'paid' if is_genuine_zero else 'pending'

        # Update session
        cursor.execute("""
            UPDATE parking_sessions
            SET exit_staff_id = %s,
                exit_time = %s,
                duration_minutes = %s,
                billed_rate_snapshot = %s,
                parking_fee = %s,
                penalty_fee = %s,
                total_amount = %s,
                status = 'completed',
                payment_status = %s
            WHERE id = %s
        """, (
            staff_id, now, duration_mins, json.dumps(rate_snapshot),
            parking_fee, penalty_fee, total_amount, payment_status, session_id
        ))

        # Update reservation status to completed if applicable
        if session['reservation_id']:
            cursor.execute("UPDATE reservations SET status = 'completed' WHERE id = %s", (session['reservation_id'],))

        # SAFE REOPENING: Check if slot has open maintenance, active session, or block
        from services.facility_service import update_slot_status
        final_slot_status = update_slot_status(slot_id, 'available', cursor=cursor)
        reopened_to_available = (final_slot_status == 'available')

    # Trigger waitlist allocation ONLY if slot is genuinely available
    if reopened_to_available:
        trigger_waitlist_allocation(slot_id)

    log_audit(staff_id, 'VEHICLE_EXIT', 'parking_sessions', session_id, {
        "session_code": session['session_code'],
        "exit_time": now.isoformat(),
        "duration_minutes": duration_mins,
        "total_amount": float(total_amount),
        "parking_fee": float(parking_fee),
        "penalty_fee": float(penalty_fee),
        "payment_status": payment_status
    })

    send_notification(
        customer_id,
        "Vehicle Exit Recorded",
        f"Your parking session {session['session_code']} has ended. Total duration: {duration_mins} mins. Amount due: INR {total_amount:.2f}.",
        notification_type='booking',
        reference_id=session['session_code']
    )

    return get_session_by_id(session_id)

def get_session_by_id(session_id):
    query = """
        SELECT 
            ps.*,
            v.license_plate, v.vehicle_type, v.make, v.model,
            u.full_name AS customer_name, u.email AS customer_email, u.phone AS customer_phone,
            s.slot_number, s.slot_type,
            z.zone_name, fl.floor_name,
            f.id AS facility_id, f.name AS facility_name, f.city AS facility_city,
            staff_in.full_name AS entry_staff_name,
            staff_out.full_name AS exit_staff_name,
            r.reservation_code
        FROM parking_sessions ps
        JOIN vehicles v ON ps.vehicle_id = v.id
        JOIN users u ON ps.customer_id = u.id
        JOIN parking_slots s ON ps.slot_id = s.id
        JOIN parking_zones z ON s.zone_id = z.id
        JOIN parking_floors fl ON z.floor_id = fl.id
        JOIN parking_facilities f ON fl.facility_id = f.id
        LEFT JOIN users staff_in ON ps.entry_staff_id = staff_in.id
        LEFT JOIN users staff_out ON ps.exit_staff_id = staff_out.id
        LEFT JOIN reservations r ON ps.reservation_id = r.id
        WHERE ps.id = %s
    """
    sess = fetch_one(query, (session_id,))
    if sess and isinstance(sess.get('billed_rate_snapshot'), str):
        try:
            sess['billed_rate_snapshot'] = json.loads(sess['billed_rate_snapshot'])
        except Exception:
            pass
    return sess
