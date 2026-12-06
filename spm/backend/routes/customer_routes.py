from flask import Blueprint, request, g
from decimal import Decimal
from datetime import datetime
import json

from config import Config
from utils.response_utils import api_success, api_error
from utils.validator import is_valid_license_plate
from database.connection import fetch_all, fetch_one, execute_query, get_db_cursor
from middleware.auth_middleware import roles_required
from services.audit_service import log_audit
from services.notification_service import get_user_notifications, mark_notification_as_read, mark_all_notifications_read
from services.reservation_service import create_reservation, cancel_reservation, get_reservation_by_id, calculate_estimated_amount
from services.facility_service import get_all_facilities, get_facility_details, filter_slots
from services.payment_service import process_simulated_payment, get_payment_by_id
from services.waitlist_service import join_waitlist, respond_to_waitlist_offer, get_waitlist_entry
from services.pass_service import purchase_pass, get_pass_by_id

customer_bp = Blueprint('customer', __name__, url_prefix='/api/customer')

# -----------------------------------------------------------------------------
# Vehicles Management
# -----------------------------------------------------------------------------
@customer_bp.route('/vehicles', methods=['GET'])
@roles_required('customer')
def list_vehicles():
    user_id = g.current_user['id']
    vehicles = fetch_all("""
        SELECT * FROM vehicles 
        WHERE customer_id = %s 
        ORDER BY is_default DESC, created_at DESC
    """, (user_id,))
    return api_success(vehicles)

@customer_bp.route('/vehicles', methods=['POST'])
@roles_required('customer')
def add_vehicle():
    user_id = g.current_user['id']
    data = request.get_json() or {}

    plate = data.get('license_plate', '').strip().upper()
    vtype = data.get('vehicle_type', 'four_wheeler')
    make = data.get('make', '').strip()
    model = data.get('model', '').strip()
    color = data.get('color', '').strip()
    is_default = bool(data.get('is_default', False))

    if not is_valid_license_plate(plate):
        return api_error("Invalid vehicle license plate number.")

    if vtype not in ('two_wheeler', 'four_wheeler', 'heavy_vehicle', 'ev'):
        return api_error("Invalid vehicle type specified.")

    existing = fetch_one("SELECT id FROM vehicles WHERE license_plate = %s", (plate,))
    if existing:
        return api_error("A vehicle with this license plate is already registered in the system.", status_code=409)

    with get_db_cursor(commit=True) as (cursor, conn):
        if is_default:
            cursor.execute("UPDATE vehicles SET is_default = FALSE WHERE customer_id = %s", (user_id,))
        cursor.execute("""
            INSERT INTO vehicles (customer_id, license_plate, vehicle_type, make, model, color, is_default)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
        """, (user_id, plate, vtype, make or None, model or None, color or None, is_default))
        vehicle_id = cursor.lastrowid

    log_audit(user_id, 'ADD_VEHICLE', 'vehicles', vehicle_id, {"license_plate": plate})
    new_veh = fetch_one("SELECT * FROM vehicles WHERE id = %s", (vehicle_id,))
    return api_success(new_veh, message="Vehicle added successfully.", status_code=201)

@customer_bp.route('/vehicles/<int:vehicle_id>', methods=['PUT'])
@roles_required('customer')
def update_vehicle(vehicle_id):
    user_id = g.current_user['id']
    data = request.get_json() or {}

    veh = fetch_one("SELECT * FROM vehicles WHERE id = %s AND customer_id = %s", (vehicle_id, user_id))
    if not veh:
        return api_error("Vehicle not found.", status_code=404)

    make = data.get('make', veh['make'])
    model = data.get('model', veh['model'])
    color = data.get('color', veh['color'])
    is_default = data.get('is_default', veh['is_default'])

    with get_db_cursor(commit=True) as (cursor, conn):
        if is_default:
            cursor.execute("UPDATE vehicles SET is_default = FALSE WHERE customer_id = %s", (user_id,))
        cursor.execute("""
            UPDATE vehicles SET make = %s, model = %s, color = %s, is_default = %s WHERE id = %s
        """, (make, model, color, is_default, vehicle_id))

    return api_success(message="Vehicle details updated.")

@customer_bp.route('/vehicles/<int:vehicle_id>', methods=['DELETE'])
@roles_required('customer')
def delete_vehicle(vehicle_id):
    user_id = g.current_user['id']
    # Check if vehicle has active parking sessions or active reservations
    active_sess = fetch_one("SELECT id FROM parking_sessions WHERE vehicle_id = %s AND status = 'active'", (vehicle_id,))
    if active_sess:
        return api_error("Cannot delete vehicle currently parked in an active parking session.", status_code=400)

    active_res = fetch_one("SELECT id FROM reservations WHERE vehicle_id = %s AND status = 'confirmed'", (vehicle_id,))
    if active_res:
        return api_error("Cannot delete vehicle with an upcoming confirmed reservation.", status_code=400)

    execute_query("DELETE FROM vehicles WHERE id = %s AND customer_id = %s", (vehicle_id, user_id))
    log_audit(user_id, 'DELETE_VEHICLE', 'vehicles', vehicle_id)
    return api_success(message="Vehicle deleted successfully.")

# -----------------------------------------------------------------------------
# Reservations
# -----------------------------------------------------------------------------
@customer_bp.route('/reservations/estimate', methods=['POST'])
@roles_required('customer')
def estimate_reservation_fee():
    data = request.get_json() or {}
    facility_id = data.get('facility_id')
    vehicle_type = data.get('vehicle_type', 'four_wheeler')
    slot_type = data.get('slot_type', 'standard')
    start_time_str = data.get('start_time')
    end_time_str = data.get('end_time')

    if not start_time_str or not end_time_str:
        return api_error("Both start_time and end_time are required.")

    try:
        start_time = datetime.fromisoformat(start_time_str.replace('Z', ''))
        end_time = datetime.fromisoformat(end_time_str.replace('Z', ''))
        amount, duration_mins = calculate_estimated_amount(facility_id, vehicle_type, slot_type, start_time, end_time)
        return api_success({
            "estimated_amount": float(amount),
            "duration_minutes": duration_mins,
            "duration_hours": round(duration_mins / 60, 1)
        })
    except Exception as e:
        return api_error(str(e))

@customer_bp.route('/reservations', methods=['POST'])
@roles_required('customer')
def book_slot():
    user_id = g.current_user['id']
    data = request.get_json() or {}

    vehicle_id = data.get('vehicle_id')
    slot_id = data.get('slot_id')
    start_time = data.get('start_time')
    end_time = data.get('end_time')

    if not vehicle_id or not slot_id or not start_time or not end_time:
        return api_error("Missing required booking fields (vehicle_id, slot_id, start_time, end_time).")

    try:
        reservation = create_reservation(user_id, vehicle_id, slot_id, start_time, end_time)
        return api_success(reservation, message="Reservation confirmed successfully!", status_code=201)
    except ValueError as ve:
        return api_error(str(ve), status_code=400)
    except Exception as e:
        return api_error(f"Failed to create reservation: {e}", status_code=500)

@customer_bp.route('/reservations', methods=['GET'])
@roles_required('customer')
def list_my_reservations():
    user_id = g.current_user['id']
    query = """
        SELECT 
            r.*,
            v.license_plate, v.vehicle_type, v.make, v.model,
            s.slot_number, s.slot_type,
            z.zone_name, fl.floor_name,
            f.name AS facility_name, f.city AS facility_city, f.address AS facility_address,
            ps.id AS session_id, ps.status AS session_status
        FROM reservations r
        JOIN vehicles v ON r.vehicle_id = v.id
        JOIN parking_slots s ON r.slot_id = s.id
        JOIN parking_zones z ON s.zone_id = z.id
        JOIN parking_floors fl ON z.floor_id = fl.id
        JOIN parking_facilities f ON fl.facility_id = f.id
        LEFT JOIN parking_sessions ps ON ps.reservation_id = r.id
        WHERE r.customer_id = %s
        ORDER BY r.created_at DESC
    """
    reservations = fetch_all(query, (user_id,))
    return api_success(reservations)

@customer_bp.route('/reservations/<int:reservation_id>/cancel', methods=['POST'])
@roles_required('customer')
def cancel_my_reservation(reservation_id):
    user_id = g.current_user['id']
    data = request.get_json() or {}
    reason = data.get('reason', 'Customer requested cancellation')

    try:
        cancel_reservation(reservation_id, user_id, reason=reason, is_admin=False)
        return api_success(message="Reservation cancelled successfully.")
    except ValueError as ve:
        return api_error(str(ve), status_code=400)

# -----------------------------------------------------------------------------
# Sessions & Real-Time Billing
# -----------------------------------------------------------------------------
@customer_bp.route('/sessions', methods=['GET'])
@roles_required('customer')
def list_my_sessions():
    user_id = g.current_user['id']
    query = """
        SELECT 
            ps.*,
            v.license_plate, v.vehicle_type,
            s.slot_number, s.slot_type,
            f.name AS facility_name, f.city AS facility_city,
            r.reservation_code,
            fb.id AS feedback_id, fb.rating AS feedback_rating
        FROM parking_sessions ps
        JOIN vehicles v ON ps.vehicle_id = v.id
        JOIN parking_slots s ON ps.slot_id = s.id
        JOIN parking_zones z ON s.zone_id = z.id
        JOIN parking_floors fl ON z.floor_id = fl.id
        JOIN parking_facilities f ON fl.facility_id = f.id
        LEFT JOIN reservations r ON ps.reservation_id = r.id
        LEFT JOIN feedback fb ON fb.session_id = ps.id
        WHERE ps.customer_id = %s
        ORDER BY ps.entry_time DESC
    """
    sessions = fetch_all(query, (user_id,))
    return api_success(sessions)

@customer_bp.route('/sessions/<int:session_id>/bill', methods=['GET'])
@roles_required('customer')
def get_session_bill(session_id):
    """
    Retrieve authoritative bill details and fee breakdown for a customer session.
    """
    user_id = g.current_user['id']
    query = """
        SELECT ps.*, 
               v.license_plate, v.vehicle_type,
               s.slot_number, s.slot_type,
               f.name AS facility_name, f.city AS facility_city
        FROM parking_sessions ps
        JOIN vehicles v ON ps.vehicle_id = v.id
        JOIN parking_slots s ON ps.slot_id = s.id
        JOIN parking_zones z ON s.zone_id = z.id
        JOIN parking_floors fl ON z.floor_id = fl.id
        JOIN parking_facilities f ON fl.facility_id = f.id
        WHERE ps.id = %s AND ps.customer_id = %s
    """
    sess = fetch_one(query, (session_id, user_id))
    if not sess:
        return api_error("Parking session not found.", status_code=404)
        
    snap = {}
    if sess.get('billed_rate_snapshot'):
        try:
            snap = json.loads(sess['billed_rate_snapshot']) if isinstance(sess['billed_rate_snapshot'], str) else sess['billed_rate_snapshot']
        except Exception:
            pass

    return api_success({
        "session_id": sess['id'],
        "session_code": sess['session_code'],
        "license_plate": sess['license_plate'],
        "vehicle_type": sess['vehicle_type'],
        "facility_name": sess['facility_name'],
        "slot_number": sess['slot_number'],
        "entry_time": sess['entry_time'].isoformat() if isinstance(sess['entry_time'], datetime) else str(sess['entry_time']),
        "exit_time": sess['exit_time'].isoformat() if isinstance(sess.get('exit_time'), datetime) else str(sess.get('exit_time')),
        "duration_minutes": sess['duration_minutes'],
        "parking_fee": float(sess['parking_fee'] or 0),
        "penalty_fee": float(sess['penalty_fee'] or 0),
        "tax_amount": float(snap.get('tax_amount') or 0),
        "total_amount": float(sess['total_amount'] or 0),
        "payment_status": sess['payment_status'],
        "status": sess['status'],
        "rate_rule_name": snap.get('rule_name') or 'Standard Tariff',
        "hourly_rate": float(snap.get('hourly_rate') or 40.0),
        "per_minute_rate": float(snap.get('per_minute_rate') or round(40.0/60, 4))
    })

@customer_bp.route('/sessions/active', methods=['GET'])
@roles_required('customer')
def get_my_active_session():
    """
    Retrieve customer's currently active parking session with server-calculated real-time fee.
    Amount updates dynamically using server timestamp and MySQL entry records.
    """
    user_id = g.current_user['id']
    query = """
        SELECT 
            ps.*,
            v.license_plate, v.vehicle_type, v.make, v.model,
            s.slot_number, s.slot_type, s.base_hourly_rate,
            z.zone_name, fl.floor_name,
            f.id AS facility_id, f.name AS facility_name, f.city AS facility_city,
            r.reservation_code, r.end_time AS reservation_end_time
        FROM parking_sessions ps
        JOIN vehicles v ON ps.vehicle_id = v.id
        JOIN parking_slots s ON ps.slot_id = s.id
        JOIN parking_zones z ON s.zone_id = z.id
        JOIN parking_floors fl ON z.floor_id = fl.id
        JOIN parking_facilities f ON fl.facility_id = f.id
        LEFT JOIN reservations r ON ps.reservation_id = r.id
        WHERE ps.customer_id = %s AND ps.status = 'active'
        ORDER BY ps.id DESC LIMIT 1
    """
    sess = fetch_one(query, (user_id,))
    if not sess:
        return api_success(None, message="No active parking session.")

    from utils.fee_calculator import calculate_realtime_session_estimate
    estimate = calculate_realtime_session_estimate(
        entry_time=sess['entry_time'],
        vehicle_type=sess['vehicle_type'],
        slot_type=sess['slot_type'],
        facility_id=sess['facility_id'],
        base_slot_rate=sess['base_hourly_rate'],
        reservation_end_time=sess.get('reservation_end_time')
    )
    sess['realtime_estimate'] = estimate
    if isinstance(sess.get('entry_time'), datetime):
        sess['entry_time_iso'] = sess['entry_time'].isoformat()
    else:
        sess['entry_time_iso'] = str(sess.get('entry_time'))
    return api_success(sess)

# -----------------------------------------------------------------------------
# Payments & Receipts
# -----------------------------------------------------------------------------
@customer_bp.route('/payments', methods=['GET'])
@roles_required('customer')
def list_my_payments():
    from services.payment_service import get_customer_payments
    user_id = g.current_user['id']
    payments = get_customer_payments(user_id)
    return api_success(payments)

@customer_bp.route('/payments/<int:payment_id>/receipt', methods=['GET'])
@roles_required('customer')
def get_my_payment_receipt(payment_id):
    from services.payment_service import get_payment_receipt_data
    user_id = g.current_user['id']
    try:
        receipt = get_payment_receipt_data(payment_id, customer_id=user_id)
        return api_success(receipt)
    except ValueError as ve:
        return api_error(str(ve), status_code=404)

@customer_bp.route('/payments/pay', methods=['POST'])
@roles_required('customer')
def pay_session_or_reservation():
    user_id = g.current_user['id']
    data = request.get_json() or {}

    session_id = data.get('session_id')
    reservation_id = data.get('reservation_id')
    pass_id = data.get('pass_id')
    payment_method = data.get('payment_method', 'upi')
    simulation_outcome = data.get('simulation_outcome', 'successful')
    payment_mode = data.get('payment_mode', 'simulated')

    if not session_id and not reservation_id and not pass_id:
        return api_error("Must specify a session_id, pass_id, or reservation_id for payment.", status_code=400)

    # Mode 2: Online Gateway Integration (Razorpay)
    if payment_mode in ('gateway', 'razorpay'):
        from services.payment_service import RazorpayGatewayProvider
        provider = RazorpayGatewayProvider()
        order_id = data.get('razorpay_order_id')
        payment_id = data.get('razorpay_payment_id')
        signature = data.get('razorpay_signature')

        if not order_id or not payment_id or not signature:
            # Create order flow
            target_amount = Decimal('0.00')
            if session_id:
                s = fetch_one("SELECT total_amount FROM parking_sessions WHERE id = %s AND customer_id = %s", (session_id, user_id))
                if not s: return api_error("Session not found.", status_code=404)
                target_amount = s['total_amount']
            elif pass_id:
                p = fetch_one("SELECT price FROM parking_passes WHERE id = %s AND customer_id = %s", (pass_id, user_id))
                if not p: return api_error("Pass not found.", status_code=404)
                target_amount = p['price']
            elif reservation_id:
                r = fetch_one("SELECT estimated_amount FROM reservations WHERE id = %s AND customer_id = %s", (reservation_id, user_id))
                if not r: return api_error("Reservation not found.", status_code=404)
                target_amount = r['estimated_amount']

            order = provider.create_order(target_amount, receipt=f"REC-{session_id or pass_id or reservation_id}")
            return api_success(order, message="Gateway order created successfully.")

        try:
            pay_record = provider.process_gateway_payment(
                customer_id=user_id,
                razorpay_order_id=order_id,
                razorpay_payment_id=payment_id,
                razorpay_signature=signature,
                session_id=session_id,
                pass_id=pass_id,
                reservation_id=reservation_id,
                payment_method=payment_method
            )
            return api_success(pay_record, message="Gateway payment verified and processed successfully.")
        except ValueError as ve:
            return api_error(str(ve), status_code=400)
        except Exception as e:
            return api_error(f"Gateway payment processing failed: {e}", status_code=500)

    # Mode 1: Simulated Payment
    if not Config.SIMULATED_PAYMENT_ENABLED:
        return api_error("Simulated payments are currently disabled on this platform.")

    try:
        from services.payment_service import process_simulated_payment
        payment = process_simulated_payment(
            customer_id=user_id,
            session_id=session_id,
            reservation_id=reservation_id,
            pass_id=pass_id,
            payment_method=payment_method,
            simulation_outcome=simulation_outcome
        )
        return api_success(payment, message="Payment processed successfully via simulated mode.")
    except ValueError as ve:
        return api_error(str(ve), status_code=400)
    except Exception as e:
        return api_error(f"Payment processing failed: {e}", status_code=500)

# -----------------------------------------------------------------------------
# Parking Passes
# -----------------------------------------------------------------------------
@customer_bp.route('/passes', methods=['GET'])
@roles_required('customer')
def list_my_passes():
    user_id = g.current_user['id']
    query = """
        SELECT 
            p.*,
            v.license_plate, v.vehicle_type, v.make, v.model,
            f.name AS facility_name
        FROM parking_passes p
        JOIN vehicles v ON p.vehicle_id = v.id
        LEFT JOIN parking_facilities f ON p.facility_id = f.id
        WHERE p.customer_id = %s
        ORDER BY p.valid_until DESC
    """
    passes = fetch_all(query, (user_id,))
    return api_success(passes)

@customer_bp.route('/passes', methods=['POST'])
@roles_required('customer')
def buy_pass():
    user_id = g.current_user['id']
    data = request.get_json() or {}

    vehicle_id = data.get('vehicle_id')
    pass_type = data.get('pass_type', 'daily')
    facility_id = data.get('facility_id')
    custom_days = data.get('custom_days')

    if not vehicle_id:
        return api_error("Vehicle selection is required.")

    try:
        new_pass = purchase_pass(user_id, vehicle_id, pass_type, facility_id, custom_days)
        return api_success(new_pass, message="Parking pass purchased successfully!", status_code=201)
    except ValueError as ve:
        return api_error(str(ve), status_code=400)

# -----------------------------------------------------------------------------
# Waitlist
# -----------------------------------------------------------------------------
@customer_bp.route('/waitlist', methods=['GET'])
@roles_required('customer')
def get_my_waitlist():
    user_id = g.current_user['id']
    query = """
        SELECT 
            w.*,
            f.name AS facility_name, f.city AS facility_city,
            s.slot_number AS offered_slot_number
        FROM waitlists w
        JOIN parking_facilities f ON w.facility_id = f.id
        LEFT JOIN parking_slots s ON w.offered_slot_id = s.id
        WHERE w.customer_id = %s AND w.status IN ('waiting', 'offered')
        ORDER BY w.created_at DESC
    """
    entries = fetch_all(query, (user_id,))
    return api_success(entries)

@customer_bp.route('/waitlist', methods=['POST'])
@roles_required('customer')
def join_lot_waitlist():
    user_id = g.current_user['id']
    data = request.get_json() or {}

    facility_id = data.get('facility_id')
    vehicle_type = data.get('vehicle_type', 'four_wheeler')
    preferred_slot_type = data.get('preferred_slot_type', 'any')

    if not facility_id:
        return api_error("facility_id is required.")

    try:
        entry = join_waitlist(user_id, facility_id, vehicle_type, preferred_slot_type)
        return api_success(entry, message=f"Joined waitlist! Queue position #{entry['queue_position']}.", status_code=201)
    except ValueError as ve:
        return api_error(str(ve), status_code=400)

@customer_bp.route('/waitlist/<int:waitlist_id>/respond', methods=['POST'])
@roles_required('customer')
def respond_waitlist(waitlist_id):
    user_id = g.current_user['id']
    data = request.get_json() or {}
    accept = bool(data.get('accept', True))
    vehicle_id = data.get('vehicle_id')

    try:
        res = respond_to_waitlist_offer(waitlist_id, user_id, accept=accept, vehicle_id=vehicle_id)
        return api_success(res, message="Waitlist response recorded.")
    except ValueError as ve:
        return api_error(str(ve), status_code=400)

# -----------------------------------------------------------------------------
# Notifications
# -----------------------------------------------------------------------------
@customer_bp.route('/notifications', methods=['GET'])
@roles_required('customer')
def list_notifications():
    user_id = g.current_user['id']
    unread_only = request.args.get('unread_only', 'false').lower() == 'true'
    notifs = get_user_notifications(user_id, unread_only=unread_only)
    return api_success(notifs)

@customer_bp.route('/notifications/<int:notif_id>/read', methods=['PUT'])
@roles_required('customer')
def mark_read(notif_id):
    user_id = g.current_user['id']
    mark_notification_as_read(notif_id, user_id)
    return api_success(message="Notification marked as read.")

@customer_bp.route('/notifications/read-all', methods=['PUT'])
@roles_required('customer')
def mark_all_read():
    user_id = g.current_user['id']
    mark_all_notifications_read(user_id)
    return api_success(message="All notifications marked as read.")

# -----------------------------------------------------------------------------
# Feedback & Ratings
# -----------------------------------------------------------------------------
@customer_bp.route('/feedback', methods=['POST'])
@roles_required('customer')
def submit_feedback():
    user_id = g.current_user['id']
    data = request.get_json() or {}

    session_id = data.get('session_id')
    rating = data.get('rating')
    comments = data.get('comments', '').strip()

    if not session_id or not rating:
        return api_error("session_id and rating (1 to 5) are required.")

    try:
        rating_int = int(rating)
        if rating_int < 1 or rating_int > 5:
            return api_error("Rating must be between 1 and 5.")
    except ValueError:
        return api_error("Rating must be a numeric integer between 1 and 5.")

    # Validate session ownership and completion
    session = fetch_one("""
        SELECT * FROM parking_sessions 
        WHERE id = %s AND customer_id = %s
    """, (session_id, user_id))
    if not session:
        return api_error("Session not found or does not belong to user.", status_code=404)

    if session['status'] != 'completed':
        return api_error("Feedback can only be submitted after a completed parking session.", status_code=400)

    # Check for duplicate review (strictly 1 review per session)
    existing = fetch_one("SELECT id FROM feedback WHERE session_id = %s", (session_id,))
    if existing:
        return api_error("Feedback has already been submitted for this parking session.", status_code=409)

    execute_query("""
        INSERT INTO feedback (session_id, customer_id, rating, comments, is_approved)
        VALUES (%s, %s, %s, %s, TRUE)
    """, (session_id, user_id, rating_int, comments or None))

    log_audit(user_id, 'SUBMIT_FEEDBACK', 'feedback', session_id, {"rating": rating_int})
    return api_success(message="Thank you! Your feedback has been recorded.", status_code=201)

@customer_bp.route('/feedback', methods=['GET'])
@roles_required('customer')
def list_my_feedback():
    user_id = g.current_user['id']
    rows = fetch_all("""
        SELECT fb.*, ps.session_code, f.name AS facility_name
        FROM feedback fb
        JOIN parking_sessions ps ON fb.session_id = ps.id
        JOIN parking_slots s ON ps.slot_id = s.id
        JOIN parking_zones z ON s.zone_id = z.id
        JOIN parking_floors fl ON z.floor_id = fl.id
        JOIN parking_facilities f ON fl.facility_id = f.id
        WHERE fb.customer_id = %s
        ORDER BY fb.created_at DESC
    """, (user_id,))
    return api_success(rows)

# -----------------------------------------------------------------------------
# Complaints & Customer Support
# -----------------------------------------------------------------------------
@customer_bp.route('/complaints', methods=['POST'])
@roles_required('customer')
def submit_complaint():
    user_id = g.current_user['id']
    data = request.get_json() or {}

    subject = data.get('subject', '').strip()
    msg = data.get('message', '').strip()

    if not subject or not msg:
        return api_error("Both subject and message are required.")

    execute_query("""
        INSERT INTO complaints (customer_id, subject, message, status)
        VALUES (%s, %s, %s, 'open')
    """, (user_id, subject, msg))

    log_audit(user_id, 'SUBMIT_COMPLAINT', 'complaints')
    return api_success(message="Your support complaint has been submitted. Our team will review it shortly.", status_code=201)

@customer_bp.route('/complaints', methods=['GET'])
@roles_required('customer')
def list_my_complaints():
    user_id = g.current_user['id']
    rows = fetch_all("""
        SELECT * FROM complaints 
        WHERE customer_id = %s 
        ORDER BY created_at DESC
    """, (user_id,))
    return api_success(rows)
