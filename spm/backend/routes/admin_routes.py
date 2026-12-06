import csv
import io
from flask import Blueprint, request, g, Response
from decimal import Decimal
from datetime import datetime

from utils.response_utils import api_success, api_error
from utils.auth_utils import hash_password
from database.connection import fetch_all, fetch_one, execute_query, get_db_cursor
from middleware.auth_middleware import roles_required
from services.audit_service import log_audit
from services.analytics_service import (
    get_admin_dashboard_stats, get_revenue_time_series,
    get_vehicle_type_distribution, get_facility_comparison
)
from services.facility_service import get_all_facilities, get_facility_details, update_slot_status
from services.payment_service import process_refund
from services.notification_service import send_notification

admin_bp = Blueprint('admin', __name__, url_prefix='/api/admin')

# -----------------------------------------------------------------------------
# Dashboard & Analytics
# -----------------------------------------------------------------------------
@admin_bp.route('/dashboard/stats', methods=['GET'])
@roles_required('admin')
def admin_stats():
    stats = get_admin_dashboard_stats()
    return api_success(stats)

@admin_bp.route('/dashboard/charts', methods=['GET'])
@roles_required('admin')
def admin_charts():
    revenue_series = get_revenue_time_series(days=14)
    vehicle_types = get_vehicle_type_distribution()
    facility_comp = get_facility_comparison()
    return api_success({
        "revenue_series": revenue_series,
        "vehicle_types": vehicle_types,
        "facility_comparison": facility_comp
    })

# -----------------------------------------------------------------------------
# User Management (Customers, Staff, Admins)
# -----------------------------------------------------------------------------
@admin_bp.route('/users', methods=['GET'])
@roles_required('admin')
def list_users():
    role = request.args.get('role')
    search = request.args.get('search', '').strip()

    conditions = []
    params = []

    if role in ('customer', 'staff', 'admin'):
        conditions.append("u.role = %s")
        params.append(role)

    if search:
        conditions.append("(u.full_name LIKE %s OR u.email LIKE %s OR u.phone LIKE %s)")
        wildcard = f"%{search}%"
        params.extend([wildcard, wildcard, wildcard])

    where_sql = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    query = f"""
        SELECT 
            u.id, u.role, u.email, u.full_name, u.phone, u.is_active, u.created_at,
            sp.employee_id, sp.designation, sp.shift,
            cp.address, cp.emergency_contact
        FROM users u
        LEFT JOIN staff_profiles sp ON u.id = sp.user_id
        LEFT JOIN customer_profiles cp ON u.id = cp.user_id
        {where_sql}
        ORDER BY u.created_at DESC
    """
    users = fetch_all(query, tuple(params))
    return api_success(users)

@admin_bp.route('/users/<int:user_id>/status', methods=['PUT'])
@roles_required('admin')
def toggle_user_status(user_id):
    admin_id = g.current_user['id']
    data = request.get_json() or {}
    is_active = bool(data.get('is_active', True))

    if user_id == admin_id:
        return api_error("Cannot deactivate your own administrator account.")

    execute_query("UPDATE users SET is_active = %s WHERE id = %s", (is_active, user_id))
    action_label = "ACTIVATE_USER" if is_active else "DEACTIVATE_USER"
    log_audit(admin_id, action_label, 'users', user_id, {"is_active": is_active})
    return api_success(message=f"User status set to {'active' if is_active else 'inactive'}.")

@admin_bp.route('/staff', methods=['POST'])
@roles_required('admin')
def create_staff_user():
    admin_id = g.current_user['id']
    data = request.get_json() or {}

    email = data.get('email', '').strip().lower()
    password = data.get('password', '')
    full_name = data.get('full_name', '').strip()
    phone = data.get('phone', '').strip()
    employee_id = data.get('employee_id', '').strip().upper()
    designation = data.get('designation', 'Parking Attendant').strip()
    shift = data.get('shift', 'flexible')

    if not email or not password or not full_name or not employee_id:
        return api_error("Email, password, full name, and employee ID are required.")

    existing_email = fetch_one("SELECT id FROM users WHERE email = %s", (email,))
    if existing_email:
        return api_error("An account with this email already exists.", status_code=409)

    existing_emp = fetch_one("SELECT id FROM staff_profiles WHERE employee_id = %s", (employee_id,))
    if existing_emp:
        return api_error("A staff member with this employee ID already exists.", status_code=409)

    pwd_hash = hash_password(password)

    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("""
            INSERT INTO users (role, email, password_hash, full_name, phone, is_active)
            VALUES ('staff', %s, %s, %s, %s, TRUE)
        """, (email, pwd_hash, full_name, phone or None))
        new_user_id = cursor.lastrowid

        cursor.execute("""
            INSERT INTO staff_profiles (user_id, employee_id, designation, shift)
            VALUES (%s, %s, %s, %s)
        """, (new_user_id, employee_id, designation, shift))

    log_audit(admin_id, 'CREATE_STAFF', 'users', new_user_id, {"employee_id": employee_id, "email": email})
    return api_success(message="Staff account created successfully.", status_code=201)

@admin_bp.route('/customers/<int:customer_id>/details', methods=['GET'])
@roles_required('admin')
def customer_details(customer_id):
    customer = fetch_one("SELECT id, role, email, full_name, phone, is_active, created_at FROM users WHERE id = %s", (customer_id,))
    if not customer or customer['role'] != 'customer':
        return api_error("Customer not found.", status_code=404)

    vehicles = fetch_all("SELECT * FROM vehicles WHERE customer_id = %s", (customer_id,))
    reservations = fetch_all("""
        SELECT r.*, s.slot_number, f.name AS facility_name 
        FROM reservations r
        JOIN parking_slots s ON r.slot_id = s.id
        JOIN parking_zones z ON s.zone_id = z.id
        JOIN parking_floors fl ON z.floor_id = fl.id
        JOIN parking_facilities f ON fl.facility_id = f.id
        WHERE r.customer_id = %s ORDER BY r.created_at DESC LIMIT 20
    """, (customer_id,))

    return api_success({
        "customer": customer,
        "vehicles": vehicles,
        "reservations": reservations
    })

# -----------------------------------------------------------------------------
# Facility, Floor, Zone & Slot Management
# -----------------------------------------------------------------------------
@admin_bp.route('/facilities', methods=['POST'])
@roles_required('admin')
def add_facility():
    admin_id = g.current_user['id']
    data = request.get_json() or {}

    name = data.get('name', '').strip()
    code = data.get('code', '').strip().upper()
    address = data.get('address', '').strip()
    city = data.get('city', '').strip()
    state = data.get('state', '').strip()
    postal_code = data.get('postal_code', '').strip()
    total_floors = int(data.get('total_floors', 1))
    hours = data.get('operating_hours', '24/7')

    if not name or not code or not address or not city:
        return api_error("Facility name, unique code, address, and city are required.")

    existing = fetch_one("SELECT id FROM parking_facilities WHERE code = %s", (code,))
    if existing:
        return api_error("A facility with this code already exists.", status_code=409)

    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("""
            INSERT INTO parking_facilities (name, code, address, city, state, postal_code, total_floors, operating_hours, is_active)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, TRUE)
        """, (name, code, address, city, state or None, postal_code or None, total_floors, hours))
        fac_id = cursor.lastrowid

        # Automatically create base floors
        for fn in range(1, total_floors + 1):
            floor_name = "Ground Floor" if fn == 1 else f"Floor {fn}"
            cursor.execute("""
                INSERT INTO parking_floors (facility_id, floor_number, floor_name)
                VALUES (%s, %s, %s)
            """, (fac_id, fn, floor_name))

    log_audit(admin_id, 'CREATE_FACILITY', 'parking_facilities', fac_id, {"code": code, "name": name})
    return api_success(message="Facility created successfully.", status_code=201)

@admin_bp.route('/facilities/<int:fac_id>', methods=['PUT'])
@roles_required('admin')
def update_facility(fac_id):
    admin_id = g.current_user['id']
    data = request.get_json() or {}

    name = data.get('name')
    address = data.get('address')
    city = data.get('city')
    operating_hours = data.get('operating_hours')
    is_active = data.get('is_active')

    fields = []
    params = []
    if name is not None:
        fields.append("name = %s")
        params.append(name)
    if address is not None:
        fields.append("address = %s")
        params.append(address)
    if city is not None:
        fields.append("city = %s")
        params.append(city)
    if operating_hours is not None:
        fields.append("operating_hours = %s")
        params.append(operating_hours)
    if is_active is not None:
        fields.append("is_active = %s")
        params.append(bool(is_active))

    if not fields:
        return api_error("No fields to update.")

    params.append(fac_id)
    execute_query(f"UPDATE parking_facilities SET {', '.join(fields)} WHERE id = %s", tuple(params))
    log_audit(admin_id, 'UPDATE_FACILITY', 'parking_facilities', fac_id)
    return api_success(message="Facility updated successfully.")

@admin_bp.route('/floors', methods=['POST'])
@roles_required('admin')
def add_floor():
    data = request.get_json() or {}
    facility_id = data.get('facility_id')
    floor_number = data.get('floor_number')
    floor_name = data.get('floor_name', '').strip()

    if not facility_id or floor_number is None or not floor_name:
        return api_error("facility_id, floor_number, and floor_name are required.")

    existing = fetch_one("SELECT id FROM parking_floors WHERE facility_id = %s AND floor_number = %s", (facility_id, floor_number))
    if existing:
        return api_error("A floor with this number already exists in this facility.", status_code=409)

    execute_query("""
        INSERT INTO parking_floors (facility_id, floor_number, floor_name, is_active)
        VALUES (%s, %s, %s, TRUE)
    """, (facility_id, floor_number, floor_name))
    return api_success(message="Floor created successfully.", status_code=201)

@admin_bp.route('/floors/<int:floor_id>', methods=['PUT'])
@roles_required('admin')
def update_floor(floor_id):
    data = request.get_json() or {}
    floor_name = data.get('floor_name')
    is_active = data.get('is_active')

    fields = []
    params = []
    if floor_name is not None:
        fields.append("floor_name = %s")
        params.append(floor_name.strip())
    if is_active is not None:
        fields.append("is_active = %s")
        params.append(bool(is_active))

    if not fields:
        return api_error("No fields to update.")

    params.append(floor_id)
    execute_query(f"UPDATE parking_floors SET {', '.join(fields)} WHERE id = %s", tuple(params))
    return api_success(message="Floor updated successfully.")

@admin_bp.route('/zones', methods=['POST'])
@roles_required('admin')
def add_zone():
    data = request.get_json() or {}
    floor_id = data.get('floor_id')
    zone_name = data.get('zone_name', '').strip()
    zone_type = data.get('zone_type', 'standard')

    if not floor_id or not zone_name:
        return api_error("floor_id and zone_name are required.")

    execute_query("""
        INSERT INTO parking_zones (floor_id, zone_name, zone_type)
        VALUES (%s, %s, %s)
    """, (floor_id, zone_name, zone_type))
    return api_success(message="Parking zone created successfully.", status_code=201)

@admin_bp.route('/zones/<int:zone_id>', methods=['PUT'])
@roles_required('admin')
def update_zone(zone_id):
    data = request.get_json() or {}
    zone_name = data.get('zone_name')
    zone_type = data.get('zone_type')
    is_active = data.get('is_active')

    fields = []
    params = []
    if zone_name is not None:
        fields.append("zone_name = %s")
        params.append(zone_name.strip())
    if zone_type is not None:
        fields.append("zone_type = %s")
        params.append(zone_type)
    if is_active is not None:
        fields.append("is_active = %s")
        params.append(bool(is_active))

    if not fields:
        return api_error("No fields to update.")

    params.append(zone_id)
    execute_query(f"UPDATE parking_zones SET {', '.join(fields)} WHERE id = %s", tuple(params))
    return api_success(message="Zone updated successfully.")

@admin_bp.route('/slots', methods=['POST'])
@roles_required('admin')
def add_slot():
    admin_id = g.current_user['id']
    data = request.get_json() or {}

    zone_id = data.get('zone_id')
    slot_number = data.get('slot_number', '').strip().upper()
    slot_type = data.get('slot_type', 'standard')
    supported_vehicle_type = data.get('supported_vehicle_type', 'four_wheeler')
    rate = data.get('base_hourly_rate', 40.00)

    if not zone_id or not slot_number:
        return api_error("zone_id and slot_number are required.")

    existing = fetch_one("SELECT id FROM parking_slots WHERE zone_id = %s AND slot_number = %s", (zone_id, slot_number))
    if existing:
        return api_error("A slot with this number already exists in this zone.", status_code=409)

    execute_query("""
        INSERT INTO parking_slots (zone_id, slot_number, slot_type, supported_vehicle_type, status, base_hourly_rate)
        VALUES (%s, %s, %s, %s, 'available', %s)
    """, (zone_id, slot_number, slot_type, supported_vehicle_type, rate))

    log_audit(admin_id, 'CREATE_SLOT', 'parking_slots', None, {"slot_number": slot_number})
    return api_success(message="Parking slot created successfully.", status_code=201)

@admin_bp.route('/slots/<int:slot_id>', methods=['PUT'])
@roles_required('admin')
def update_slot(slot_id):
    admin_id = g.current_user['id']
    data = request.get_json() or {}

    slot_number = data.get('slot_number')
    slot_type = data.get('slot_type')
    supported_vtype = data.get('supported_vehicle_type')
    rate = data.get('base_hourly_rate')
    is_active = data.get('is_active')

    fields = []
    params = []
    if slot_number is not None:
        fields.append("slot_number = %s")
        params.append(slot_number.strip().upper())
    if slot_type is not None:
        fields.append("slot_type = %s")
        params.append(slot_type)
    if supported_vtype is not None:
        fields.append("supported_vehicle_type = %s")
        params.append(supported_vtype)
    if rate is not None:
        fields.append("base_hourly_rate = %s")
        params.append(Decimal(str(rate)))
    if is_active is not None:
        fields.append("is_active = %s")
        params.append(bool(is_active))

    if not fields:
        return api_error("No fields to update.")

    params.append(slot_id)
    execute_query(f"UPDATE parking_slots SET {', '.join(fields)} WHERE id = %s", tuple(params))
    log_audit(admin_id, 'UPDATE_SLOT', 'parking_slots', slot_id)
    return api_success(message="Slot updated successfully.")

@admin_bp.route('/slots/<int:slot_id>', methods=['DELETE'])
@roles_required('admin')
def deactivate_or_delete_slot(slot_id):
    admin_id = g.current_user['id']
    # Check if active sessions exist
    active_sess = fetch_one("SELECT id FROM parking_sessions WHERE slot_id = %s AND status = 'active'", (slot_id,))
    if active_sess:
        return api_error("Cannot deactivate/delete a slot that has an active vehicle parked.", status_code=400)

    # Check if confirmed upcoming reservation exists
    active_res = fetch_one("SELECT id FROM reservations WHERE slot_id = %s AND status = 'confirmed'", (slot_id,))
    if active_res:
        return api_error("Cannot deactivate/delete a slot that has upcoming confirmed reservations.", status_code=400)

    execute_query("UPDATE parking_slots SET is_active = FALSE, status = 'blocked' WHERE id = %s", (slot_id,))
    log_audit(admin_id, 'DEACTIVATE_SLOT', 'parking_slots', slot_id)
    return api_success(message="Slot successfully deactivated and blocked.")

@admin_bp.route('/slots/<int:slot_id>/status', methods=['PUT'])
@roles_required('admin')
def change_slot_status(slot_id):
    admin_id = g.current_user['id']
    data = request.get_json() or {}
    new_status = data.get('status')

    if new_status not in ('available', 'reserved', 'occupied', 'maintenance', 'blocked'):
        return api_error("Invalid slot status.")

    update_slot_status(slot_id, new_status)
    log_audit(admin_id, 'UPDATE_SLOT_STATUS', 'parking_slots', slot_id, {"status": new_status})
    return api_success(message=f"Slot status changed to {new_status}.")

# -----------------------------------------------------------------------------
# Pricing & Rate Rules Management
# -----------------------------------------------------------------------------
@admin_bp.route('/rates', methods=['GET'])
@roles_required('admin')
def list_rate_rules():
    query = """
        SELECT rr.*, f.name AS facility_name
        FROM rate_rules rr
        LEFT JOIN parking_facilities f ON rr.facility_id = f.id
        ORDER BY rr.facility_id, rr.vehicle_type, rr.slot_type
    """
    rules = fetch_all(query)
    return api_success(rules)

@admin_bp.route('/rates', methods=['POST'])
@roles_required('admin')
def create_rate_rule():
    admin_id = g.current_user['id']
    data = request.get_json() or {}

    facility_id = data.get('facility_id') or None
    vehicle_type = data.get('vehicle_type')
    slot_type = data.get('slot_type')
    hourly_rate = data.get('hourly_rate')
    grace_period_mins = int(data.get('grace_period_mins', 15))
    daily_max_rate = data.get('daily_max_rate') or None

    if not vehicle_type or not slot_type or hourly_rate is None:
        return api_error("vehicle_type, slot_type, and hourly_rate are required.")

    execute_query("""
        INSERT INTO rate_rules (
            facility_id, vehicle_type, slot_type, hourly_rate, grace_period_mins, daily_max_rate, is_active
        ) VALUES (%s, %s, %s, %s, %s, %s, TRUE)
    """, (facility_id, vehicle_type, slot_type, hourly_rate, grace_period_mins, daily_max_rate))

    log_audit(admin_id, 'CREATE_RATE_RULE', 'rate_rules', None, {
        "vehicle_type": vehicle_type,
        "slot_type": slot_type,
        "hourly_rate": float(hourly_rate)
    })
    return api_success(message="Rate rule created successfully.", status_code=201)

@admin_bp.route('/rates/<int:rule_id>', methods=['PUT'])
@roles_required('admin')
def update_rate_rule(rule_id):
    admin_id = g.current_user['id']
    data = request.get_json() or {}

    hourly_rate = data.get('hourly_rate')
    grace = data.get('grace_period_mins')
    daily_max = data.get('daily_max_rate')
    is_active = data.get('is_active')

    fields = []
    params = []
    if hourly_rate is not None:
        fields.append("hourly_rate = %s")
        params.append(hourly_rate)
    if grace is not None:
        fields.append("grace_period_mins = %s")
        params.append(int(grace))
    if daily_max is not None:
        fields.append("daily_max_rate = %s")
        params.append(daily_max)
    if is_active is not None:
        fields.append("is_active = %s")
        params.append(bool(is_active))

    if not fields:
        return api_error("No fields to update.")

    params.append(rule_id)
    execute_query(f"UPDATE rate_rules SET {', '.join(fields)} WHERE id = %s", tuple(params))
    log_audit(admin_id, 'UPDATE_RATE_RULE', 'rate_rules', rule_id)
    return api_success(message="Rate rule updated successfully.")

# -----------------------------------------------------------------------------
# Reservations & Sessions Oversight
# -----------------------------------------------------------------------------
@admin_bp.route('/reservations', methods=['GET'])
@roles_required('admin')
def all_reservations():
    status = request.args.get('status')
    search = request.args.get('search', '').strip()

    conditions = []
    params = []

    if status and status != 'all':
        conditions.append("r.status = %s")
        params.append(status)

    if search:
        conditions.append("(r.reservation_code LIKE %s OR u.full_name LIKE %s OR v.license_plate LIKE %s)")
        wildcard = f"%{search}%"
        params.extend([wildcard, wildcard, wildcard])

    where_sql = ("WHERE " + " AND ".join(conditions)) if conditions else ""

    query = f"""
        SELECT 
            r.*,
            u.full_name AS customer_name, u.email AS customer_email, u.phone AS customer_phone,
            v.license_plate, v.vehicle_type,
            s.slot_number, s.slot_type,
            f.name AS facility_name, f.city AS facility_city
        FROM reservations r
        JOIN users u ON r.customer_id = u.id
        JOIN vehicles v ON r.vehicle_id = v.id
        JOIN parking_slots s ON r.slot_id = s.id
        JOIN parking_zones z ON s.zone_id = z.id
        JOIN parking_floors fl ON z.floor_id = fl.id
        JOIN parking_facilities f ON fl.facility_id = f.id
        {where_sql}
        ORDER BY r.created_at DESC
        LIMIT 200
    """
    reservations = fetch_all(query, tuple(params))
    return api_success(reservations)

@admin_bp.route('/payments', methods=['GET'])
@roles_required('admin')
def all_payments():
    status = request.args.get('status')
    query = """
        SELECT 
            p.*,
            u.full_name AS customer_name, u.email AS customer_email,
            ps.session_code,
            r.reservation_code,
            ref.id AS refund_id, ref.refund_reference
        FROM payments p
        JOIN users u ON p.customer_id = u.id
        LEFT JOIN parking_sessions ps ON p.session_id = ps.id
        LEFT JOIN reservations r ON p.reservation_id = r.id
        LEFT JOIN refunds ref ON ref.payment_id = p.id
        ORDER BY p.created_at DESC
        LIMIT 200
    """
    payments = fetch_all(query)
    return api_success(payments)

@admin_bp.route('/payments/<int:payment_id>/refund', methods=['POST'])
@roles_required('admin')
def refund_payment(payment_id):
    admin_id = g.current_user['id']
    data = request.get_json() or {}

    amount = data.get('amount')
    reason = data.get('reason', 'Administrative refund')

    if not amount or not reason:
        return api_error("amount and reason are required.")

    try:
        res = process_refund(admin_id, payment_id, amount, reason)
        return api_success(res, message="Refund processed successfully.")
    except ValueError as ve:
        return api_error(str(ve), status_code=400)

# -----------------------------------------------------------------------------
# Feedback Moderation
# -----------------------------------------------------------------------------
@admin_bp.route('/feedback', methods=['GET'])
@roles_required('admin')
def list_feedback():
    query = """
        SELECT 
            fb.*,
            u.full_name AS customer_name, u.email AS customer_email,
            ps.session_code,
            f.name AS facility_name
        FROM feedback fb
        JOIN users u ON fb.customer_id = u.id
        JOIN parking_sessions ps ON fb.session_id = ps.id
        JOIN parking_slots s ON ps.slot_id = s.id
        JOIN parking_zones z ON s.zone_id = z.id
        JOIN parking_floors fl ON z.floor_id = fl.id
        JOIN parking_facilities f ON fl.facility_id = f.id
        ORDER BY fb.created_at DESC
    """
    return api_success(fetch_all(query))

@admin_bp.route('/feedback/<int:feedback_id>/moderation', methods=['PUT'])
@roles_required('admin')
def moderate_feedback(feedback_id):
    admin_id = g.current_user['id']
    data = request.get_json() or {}
    is_approved = bool(data.get('is_approved', True))

    execute_query("UPDATE feedback SET is_approved = %s WHERE id = %s", (is_approved, feedback_id))
    log_audit(admin_id, 'MODERATE_FEEDBACK', 'feedback', feedback_id, {"is_approved": is_approved})
    return api_success(message=f"Feedback {'approved' if is_approved else 'hidden'}.")

# -----------------------------------------------------------------------------
# Penalties
# -----------------------------------------------------------------------------
@admin_bp.route('/penalties', methods=['GET'])
@roles_required('admin')
def list_penalties():
    query = """
        SELECT 
            pen.*,
            u.full_name AS customer_name, u.phone AS customer_phone,
            ps.session_code
        FROM penalties pen
        JOIN users u ON pen.customer_id = u.id
        LEFT JOIN parking_sessions ps ON pen.session_id = ps.id
        ORDER BY pen.created_at DESC
    """
    return api_success(fetch_all(query))

@admin_bp.route('/penalties/<int:penalty_id>/waive', methods=['PUT'])
@roles_required('admin')
def waive_penalty(penalty_id):
    admin_id = g.current_user['id']
    execute_query("UPDATE penalties SET status = 'waived' WHERE id = %s", (penalty_id,))
    log_audit(admin_id, 'WAIVE_PENALTY', 'penalties', penalty_id)
    return api_success(message="Penalty waived successfully.")

# -----------------------------------------------------------------------------
# Complaints
# -----------------------------------------------------------------------------
@admin_bp.route('/complaints', methods=['GET'])
@roles_required('admin')
def list_all_complaints():
    query = """
        SELECT 
            c.*,
            u.full_name AS customer_name, u.email AS customer_email, u.phone AS customer_phone
        FROM complaints c
        JOIN users u ON c.customer_id = u.id
        ORDER BY c.created_at DESC
    """
    return api_success(fetch_all(query))

@admin_bp.route('/complaints/<int:complaint_id>/respond', methods=['PUT'])
@roles_required('admin')
def respond_complaint(complaint_id):
    admin_id = g.current_user['id']
    data = request.get_json() or {}

    response_text = data.get('admin_response', '').strip()
    status = data.get('status', 'resolved')

    if not response_text:
        return api_error("Response text is required.")

    execute_query("""
        UPDATE complaints 
        SET admin_response = %s, status = %s, responded_by = %s, updated_at = NOW()
        WHERE id = %s
    """, (response_text, status, admin_id, complaint_id))

    c = fetch_one("SELECT customer_id, subject FROM complaints WHERE id = %s", (complaint_id,))
    if c:
        send_notification(
            c['customer_id'],
            f"Response to Complaint: {c['subject'][:30]}",
            f"Admin responded: {response_text}",
            notification_type='system',
            reference_id=str(complaint_id)
        )

    log_audit(admin_id, 'RESPOND_COMPLAINT', 'complaints', complaint_id)
    return api_success(message="Complaint response sent.")

# -----------------------------------------------------------------------------
# Audit Logs
# -----------------------------------------------------------------------------
@admin_bp.route('/audit-logs', methods=['GET'])
@roles_required('admin')
def view_audit_logs():
    action = request.args.get('action')
    entity = request.args.get('entity')
    user_id = request.args.get('user_id')

    conditions = []
    params = []
    if action:
        conditions.append("al.action = %s")
        params.append(action)
    if entity:
        conditions.append("al.entity_type = %s")
        params.append(entity)
    if user_id:
        conditions.append("al.user_id = %s")
        params.append(user_id)

    where_sql = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    query = f"""
        SELECT al.*, u.full_name AS user_name, u.role AS user_role, u.email AS user_email
        FROM audit_logs al
        LEFT JOIN users u ON al.user_id = u.id
        {where_sql}
        ORDER BY al.created_at DESC
        LIMIT 150
    """
    logs = fetch_all(query, tuple(params))
    return api_success(logs)

# -----------------------------------------------------------------------------
# System Settings
# -----------------------------------------------------------------------------
@admin_bp.route('/settings', methods=['GET'])
@roles_required('admin')
def get_system_settings():
    settings = fetch_all("SELECT * FROM system_settings ORDER BY setting_key ASC")
    return api_success(settings)

@admin_bp.route('/settings/<key>', methods=['PUT'])
@roles_required('admin')
def update_system_setting(key):
    admin_id = g.current_user['id']
    data = request.get_json() or {}
    val = data.get('setting_value')

    if val is None:
        return api_error("setting_value is required.")

    execute_query("""
        UPDATE system_settings 
        SET setting_value = %s, updated_by = %s, updated_at = NOW() 
        WHERE setting_key = %s
    """, (str(val), admin_id, key))

    log_audit(admin_id, 'UPDATE_SYSTEM_SETTING', 'system_settings', None, {"key": key, "value": val})
    return api_success(message="Setting updated successfully.")

# -----------------------------------------------------------------------------
# Export Reports (CSV)
# -----------------------------------------------------------------------------
@admin_bp.route('/export/<report_type>', methods=['GET'])
@roles_required('admin')
def export_csv_report(report_type):
    output = io.StringIO()
    writer = csv.writer(output)

    if report_type == 'revenue':
        writer.writerow(['Payment Ref', 'Customer', 'Email', 'Amount (INR)', 'Method', 'Status', 'Paid At', 'Session Code'])
        rows = fetch_all("""
            SELECT p.payment_reference, u.full_name, u.email, p.amount, p.payment_method, p.status, p.paid_at, ps.session_code
            FROM payments p
            JOIN users u ON p.customer_id = u.id
            LEFT JOIN parking_sessions ps ON p.session_id = ps.id
            ORDER BY p.created_at DESC
        """)
        for r in rows:
            writer.writerow([r['payment_reference'], r['full_name'], r['email'], r['amount'], r['payment_method'], r['status'], r['paid_at'], r['session_code'] or 'N/A'])

    elif report_type == 'occupancy':
        writer.writerow(['Facility', 'City', 'Total Slots', 'Available', 'Occupied', 'Reserved', 'Maintenance'])
        rows = fetch_all("""
            SELECT f.name, f.city,
                   COUNT(s.id) AS total_slots,
                   SUM(CASE WHEN s.status = 'available' THEN 1 ELSE 0 END) AS available,
                   SUM(CASE WHEN s.status = 'occupied' THEN 1 ELSE 0 END) AS occupied,
                   SUM(CASE WHEN s.status = 'reserved' THEN 1 ELSE 0 END) AS reserved,
                   SUM(CASE WHEN s.status = 'maintenance' THEN 1 ELSE 0 END) AS maintenance
            FROM parking_facilities f
            LEFT JOIN parking_floors fl ON fl.facility_id = f.id
            LEFT JOIN parking_zones z ON z.floor_id = fl.id
            LEFT JOIN parking_slots s ON s.zone_id = z.id
            GROUP BY f.id
        """)
        for r in rows:
            writer.writerow([r['name'], r['city'], r['total_slots'], r['available'], r['occupied'], r['reserved'], r['maintenance']])

    elif report_type == 'reservations':
        writer.writerow(['Reservation Code', 'Customer', 'Vehicle', 'Facility', 'Slot', 'Start Time', 'End Time', 'Status', 'Estimated Amount'])
        rows = fetch_all("""
            SELECT r.reservation_code, u.full_name, v.license_plate, f.name AS facility_name, s.slot_number,
                   r.start_time, r.end_time, r.status, r.estimated_amount
            FROM reservations r
            JOIN users u ON r.customer_id = u.id
            JOIN vehicles v ON r.vehicle_id = v.id
            JOIN parking_slots s ON r.slot_id = s.id
            JOIN parking_zones z ON s.zone_id = z.id
            JOIN parking_floors fl ON z.floor_id = fl.id
            JOIN parking_facilities f ON fl.facility_id = f.id
            ORDER BY r.created_at DESC
        """)
        for r in rows:
            writer.writerow([r['reservation_code'], r['full_name'], r['license_plate'], r['facility_name'], r['slot_number'], r['start_time'], r['end_time'], r['status'], r['estimated_amount']])

    else:
        return api_error(f"Unknown report type '{report_type}'. Supported: revenue, occupancy, reservations.")

    csv_data = output.getvalue()
    return Response(
        csv_data,
        mimetype="text/csv",
        headers={"Content-disposition": f"attachment; filename=smartpark_{report_type}_report.csv"}
    )
