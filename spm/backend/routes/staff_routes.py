from flask import Blueprint, request, g
from decimal import Decimal
from datetime import datetime

from utils.response_utils import api_success, api_error
from database.connection import fetch_all, fetch_one, execute_query
from middleware.auth_middleware import roles_required
from services.audit_service import log_audit
from services.facility_service import get_all_facilities, get_facility_details
from services.reservation_service import get_reservation_by_code_or_qr
from services.session_service import record_vehicle_entry, record_vehicle_exit, get_session_by_id, preview_vehicle_exit
from services.maintenance_service import report_maintenance_issue, update_maintenance_status, list_maintenance_records
from services.pass_service import get_active_pass_for_vehicle
from services.waitlist_service import trigger_waitlist_allocation
from services.payment_service import process_simulated_payment

staff_bp = Blueprint('staff', __name__, url_prefix='/api/staff')

@staff_bp.route('/overview', methods=['GET'])
@roles_required('staff', 'admin')
def staff_overview():
    """
    Facility-wide live summary for operations staff.
    """
    active_sessions = fetch_one("SELECT COUNT(*) AS cnt FROM parking_sessions WHERE status = 'active'")['cnt']
    today_exits = fetch_one("SELECT COUNT(*) AS cnt FROM parking_sessions WHERE status = 'completed' AND DATE(exit_time) = CURDATE()")['cnt']
    active_maint = fetch_one("SELECT COUNT(*) AS cnt FROM maintenance_records WHERE status IN ('reported', 'in_progress')")['cnt']
    waiting_count = fetch_one("SELECT COUNT(*) AS cnt FROM waitlists WHERE status = 'waiting'")['cnt']
    available_slots = fetch_one("SELECT COUNT(*) AS cnt FROM parking_slots WHERE status = 'available' AND is_active = TRUE")['cnt']
    total_slots = fetch_one("SELECT COUNT(*) AS cnt FROM parking_slots WHERE is_active = TRUE")['cnt']

    return api_success({
        "active_sessions": active_sessions,
        "today_exits": today_exits,
        "active_maintenance": active_maint,
        "waiting_customers": waiting_count,
        "available_slots": available_slots,
        "total_slots": total_slots
    })

@staff_bp.route('/verify-reservation', methods=['POST'])
@roles_required('staff', 'admin')
def verify_reservation():
    """
    Scan or lookup reservation by QR token, reservation_code, or vehicle plate.
    """
    data = request.get_json() or {}
    query_token = data.get('token_or_code', '').strip()

    if not query_token:
        return api_error("QR token, reservation code, or vehicle plate number is required.")

    res = get_reservation_by_code_or_qr(query_token)
    if not res:
        return api_error("No reservation found matching the provided criteria.", status_code=404)

    # Check vehicle pass status as well
    active_pass = get_active_pass_for_vehicle(res['vehicle_id'], res['facility_id'])
    res['has_active_pass'] = bool(active_pass)
    res['active_pass_info'] = active_pass

    return api_success(res, message="Reservation verified successfully.")

@staff_bp.route('/entry', methods=['POST'])
@roles_required('staff', 'admin')
def process_entry():
    """
    Record vehicle entry.
    """
    staff_id = g.current_user['id']
    data = request.get_json() or {}

    token_or_code = data.get('token_or_code')
    slot_id = data.get('slot_id')
    vehicle_plate = data.get('vehicle_plate')

    try:
        session = record_vehicle_entry(staff_id, token_or_code=token_or_code, slot_id=slot_id, vehicle_plate=vehicle_plate)
        return api_success(session, message="Vehicle entry recorded successfully!", status_code=201)
    except ValueError as ve:
        return api_error(str(ve), status_code=400)
    except Exception as e:
        return api_error(f"Entry recording failed: {e}", status_code=500)

@staff_bp.route('/preview-exit', methods=['POST'])
@roles_required('staff', 'admin')
def preview_exit():
    """
    Retrieve active parking session and calculate elapsed duration and per-minute fee breakdown
    without updating database state.
    """
    data = request.get_json() or {}
    identifier = data.get('session_identifier', '').strip()
    if not identifier:
        return api_error("Session code, vehicle plate, or QR token is required.")

    try:
        preview = preview_vehicle_exit(identifier)
        return api_success(preview, message="Bill preview calculated successfully.")
    except ValueError as ve:
        return api_error(str(ve), status_code=400)
    except Exception as e:
        return api_error(f"Bill calculation failed: {e}", status_code=500)

@staff_bp.route('/exit', methods=['POST'])
@roles_required('staff', 'admin')
def process_exit():
    """
    Record vehicle exit and calculate final fee.
    """
    staff_id = g.current_user['id']
    data = request.get_json() or {}

    identifier = data.get('session_identifier', '').strip()
    if not identifier:
        return api_error("Session code, vehicle plate, or QR token is required.")

    try:
        session = record_vehicle_exit(staff_id, identifier)
        return api_success(session, message="Vehicle exit recorded successfully. Final fee calculated.")
    except ValueError as ve:
        return api_error(str(ve), status_code=400)
    except Exception as e:
        return api_error(f"Exit recording failed: {e}", status_code=500)

@staff_bp.route('/record-payment', methods=['POST'])
@roles_required('staff', 'admin')
def record_staff_payment():
    """
    Record payment collected by staff at exit gate (Cash, UPI, etc.)
    """
    data = request.get_json() or {}
    session_id = data.get('session_id')
    payment_method = data.get('payment_method', 'cash')

    if not session_id:
        return api_error("session_id is required.")

    sess = fetch_one("SELECT * FROM parking_sessions WHERE id = %s", (session_id,))
    if not sess:
        return api_error("Session not found.", status_code=404)

    if sess['payment_status'] == 'paid':
        return api_error("This session is already fully paid.", status_code=400)

    amount = data.get('amount')
    if amount is None or float(amount) < 0:
        amount = sess['total_amount']

    try:
        payment = process_simulated_payment(
            customer_id=sess['customer_id'],
            amount=amount,
            session_id=session_id,
            payment_method=payment_method,
            simulation_outcome='successful',
            staff_id=staff_id
        )
        return api_success(payment, message="Payment successfully recorded.")
    except Exception as e:
        return api_error(str(e), status_code=400)

@staff_bp.route('/sessions', methods=['GET'])
@roles_required('staff', 'admin')
def list_sessions():
    """
    List active or completed parking sessions.
    """
    status_filter = request.args.get('status', 'active')
    search = request.args.get('search', '').strip()

    conditions = []
    params = []

    if status_filter in ('active', 'completed'):
        conditions.append("ps.status = %s")
        params.append(status_filter)

    if search:
        conditions.append("(ps.session_code LIKE %s OR v.license_plate LIKE %s OR u.full_name LIKE %s)")
        wildcard = f"%{search}%"
        params.extend([wildcard, wildcard, wildcard])

    where_sql = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    query = f"""
        SELECT 
            ps.*,
            v.license_plate, v.vehicle_type,
            u.full_name AS customer_name, u.phone AS customer_phone,
            s.slot_number, s.slot_type,
            f.name AS facility_name, f.city AS facility_city,
            r.reservation_code
        FROM parking_sessions ps
        JOIN vehicles v ON ps.vehicle_id = v.id
        JOIN users u ON ps.customer_id = u.id
        JOIN parking_slots s ON ps.slot_id = s.id
        JOIN parking_zones z ON s.zone_id = z.id
        JOIN parking_floors fl ON z.floor_id = fl.id
        JOIN parking_facilities f ON fl.facility_id = f.id
        LEFT JOIN reservations r ON ps.reservation_id = r.id
        {where_sql}
        ORDER BY ps.entry_time DESC
        LIMIT 100
    """
    sessions = fetch_all(query, tuple(params))
    return api_success(sessions)

# -----------------------------------------------------------------------------
# Maintenance Operations for Staff
# -----------------------------------------------------------------------------
@staff_bp.route('/maintenance', methods=['POST'])
@roles_required('staff', 'admin')
def report_damage():
    staff_id = g.current_user['id']
    data = request.get_json() or {}

    slot_id = data.get('slot_id')
    issue_type = data.get('issue_type', 'other')
    description = data.get('description', '').strip()
    severity = data.get('severity', 'medium')

    if not slot_id or not description:
        return api_error("slot_id and description are required.")

    try:
        record = report_maintenance_issue(slot_id, staff_id, issue_type, description, severity)
        return api_success(record, message="Maintenance issue logged and slot marked unavailable.", status_code=201)
    except ValueError as ve:
        return api_error(str(ve), status_code=400)

@staff_bp.route('/maintenance/<int:record_id>/status', methods=['PUT'])
@roles_required('staff', 'admin')
def update_maintenance(record_id):
    staff_id = g.current_user['id']
    data = request.get_json() or {}

    new_status = data.get('status')
    notes = data.get('resolution_notes')

    if new_status not in ('reported', 'in_progress', 'resolved', 'closed'):
        return api_error("Invalid maintenance status specified.")

    try:
        record = update_maintenance_status(record_id, staff_id, new_status, notes)
        return api_success(record, message="Maintenance record updated.")
    except ValueError as ve:
        return api_error(str(ve), status_code=400)

@staff_bp.route('/maintenance', methods=['GET'])
@roles_required('staff', 'admin')
def get_maintenance_list():
    status = request.args.get('status')
    facility_id = request.args.get('facility_id')
    records = list_maintenance_records(status=status, facility_id=facility_id)
    return api_success(records)

# -----------------------------------------------------------------------------
# Waitlist & Pass Verification
# -----------------------------------------------------------------------------
@staff_bp.route('/waitlist', methods=['GET'])
@roles_required('staff', 'admin')
def list_active_waitlists():
    query = """
        SELECT 
            w.*,
            u.full_name AS customer_name, u.phone AS customer_phone,
            f.name AS facility_name
        FROM waitlists w
        JOIN users u ON w.customer_id = u.id
        JOIN parking_facilities f ON w.facility_id = f.id
        WHERE w.status IN ('waiting', 'offered')
        ORDER BY w.facility_id, w.queue_position ASC
    """
    rows = fetch_all(query)
    return api_success(rows)

@staff_bp.route('/verify-pass', methods=['GET'])
@roles_required('staff', 'admin')
def check_vehicle_pass():
    plate = request.args.get('license_plate', '').strip().upper()
    if not plate:
        return api_error("license_plate is required.")

    veh = fetch_one("SELECT * FROM vehicles WHERE license_plate = %s", (plate,))
    if not veh:
        return api_error(f"Vehicle '{plate}' not registered in system.", status_code=404)

    active_pass = get_active_pass_for_vehicle(veh['id'])
    if not active_pass:
        return api_success({"has_pass": False, "message": "No active pass found for this vehicle."})

    return api_success({
        "has_pass": True,
        "pass": active_pass,
        "message": f"Active {active_pass['pass_type']} pass valid until {active_pass['valid_until']}."
    })

@staff_bp.route('/my-activity', methods=['GET'])
@roles_required('staff', 'admin')
def staff_activity():
    staff_id = g.current_user['id']
    logs = fetch_all("""
        SELECT * FROM audit_logs 
        WHERE user_id = %s 
        ORDER BY created_at DESC 
        LIMIT 50
    """, (staff_id,))
    return api_success(logs)
