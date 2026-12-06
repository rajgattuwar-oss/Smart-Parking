from flask import Blueprint, request, g
from utils.response_utils import api_success, api_error
from utils.auth_utils import hash_password, verify_password, generate_token
from utils.validator import is_valid_email, is_valid_phone
from database.connection import get_db_cursor, fetch_one, execute_query
from middleware.auth_middleware import token_required
from services.audit_service import log_audit

auth_bp = Blueprint('auth', __name__, url_prefix='/api/auth')

@auth_bp.route('/register', methods=['POST'])
def register():
    data = request.get_json() or {}
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')
    full_name = data.get('full_name', '').strip()
    phone = data.get('phone', '').strip()
    address = data.get('address', '').strip()

    errors = []
    if not is_valid_email(email):
        errors.append("A valid email address is required.")
    if not password or len(password) < 6:
        errors.append("Password must be at least 6 characters long.")
    if not full_name:
        errors.append("Full name is required.")
    if phone and not is_valid_phone(phone):
        errors.append("Invalid phone number format.")

    if errors:
        return api_error("Validation failed.", status_code=400, errors=errors)

    existing = fetch_one("SELECT id FROM users WHERE email = %s", (email,))
    if existing:
        return api_error("An account with this email address already exists.", status_code=409)

    pwd_hash = hash_password(password)

    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("""
            INSERT INTO users (role, email, password_hash, full_name, phone, is_active)
            VALUES ('customer', %s, %s, %s, %s, TRUE)
        """, (email, pwd_hash, full_name, phone or None))
        user_id = cursor.lastrowid

        cursor.execute("""
            INSERT INTO customer_profiles (user_id, address)
            VALUES (%s, %s)
        """, (user_id, address or None))

    token = generate_token(user_id, 'customer', email)
    log_audit(user_id, 'USER_REGISTER', 'users', user_id, {"email": email, "role": "customer"})

    return api_success({
        "token": token,
        "user": {
            "id": user_id,
            "role": "customer",
            "email": email,
            "full_name": full_name,
            "phone": phone
        }
    }, message="Registration successful! Welcome to SmartPark.", status_code=201)

@auth_bp.route('/login', methods=['POST'])
def login():
    data = request.get_json() or {}
    email = data.get('email', '').strip().lower()
    password = data.get('password', '')

    if not email or not password:
        return api_error("Email and password are required.", status_code=400)

    user = fetch_one("SELECT * FROM users WHERE email = %s", (email,))
    if not user:
        return api_error("Invalid email or password.", status_code=401)

    if not verify_password(password, user['password_hash']):
        return api_error("Invalid email or password.", status_code=401)

    if not user.get('is_active'):
        return api_error("Your account has been deactivated. Please contact administrator.", status_code=403)

    token = generate_token(user['id'], user['role'], user['email'])
    log_audit(user['id'], 'USER_LOGIN', 'users', user['id'], {"role": user['role']})

    return api_success({
        "token": token,
        "user": {
            "id": user['id'],
            "role": user['role'],
            "email": user['email'],
            "full_name": user['full_name'],
            "phone": user['phone']
        }
    }, message=f"Welcome back, {user['full_name']}!")

@auth_bp.route('/profile', methods=['GET'])
@token_required
def get_profile():
    user = g.current_user
    user_id = user['id']

    extended = {}
    if user['role'] == 'customer':
        extended = fetch_one("SELECT * FROM customer_profiles WHERE user_id = %s", (user_id,)) or {}
    elif user['role'] == 'staff':
        extended = fetch_one("SELECT * FROM staff_profiles WHERE user_id = %s", (user_id,)) or {}

    profile = {
        "id": user['id'],
        "role": user['role'],
        "email": user['email'],
        "full_name": user['full_name'],
        "phone": user['phone'],
        "is_active": user['is_active'],
        "details": extended
    }
    return api_success(profile)

@auth_bp.route('/profile', methods=['PUT'])
@token_required
def update_profile():
    user = g.current_user
    user_id = user['id']
    data = request.get_json() or {}

    full_name = data.get('full_name', '').strip()
    phone = data.get('phone', '').strip()
    address = data.get('address', '').strip()

    if full_name:
        execute_query("UPDATE users SET full_name = %s WHERE id = %s", (full_name, user_id))
    if phone:
        if not is_valid_phone(phone):
            return api_error("Invalid phone number format.")
        execute_query("UPDATE users SET phone = %s WHERE id = %s", (phone, user_id))

    if user['role'] == 'customer' and address:
        execute_query("""
            INSERT INTO customer_profiles (user_id, address) VALUES (%s, %s)
            ON DUPLICATE KEY UPDATE address = VALUES(address)
        """, (user_id, address))

    log_audit(user_id, 'UPDATE_PROFILE', 'users', user_id, {"updated_fields": list(data.keys())})
    return api_success(message="Profile updated successfully.")

@auth_bp.route('/change-password', methods=['POST'])
@token_required
def change_password():
    user = g.current_user
    user_id = user['id']
    data = request.get_json() or {}

    old_password = data.get('old_password', '')
    new_password = data.get('new_password', '')

    if not old_password or not new_password:
        return api_error("Both current password and new password are required.")

    if len(new_password) < 6:
        return api_error("New password must be at least 6 characters.")

    full_user = fetch_one("SELECT password_hash FROM users WHERE id = %s", (user_id,))
    if not verify_password(old_password, full_user['password_hash']):
        return api_error("Incorrect current password.", status_code=400)

    new_hash = hash_password(new_password)
    execute_query("UPDATE users SET password_hash = %s WHERE id = %s", (new_hash, user_id))
    log_audit(user_id, 'CHANGE_PASSWORD', 'users', user_id)

    return api_success(message="Password changed successfully.")

@auth_bp.route('/logout', methods=['POST'])
@token_required
def logout():
    user = g.current_user
    log_audit(user['id'], 'USER_LOGOUT', 'users', user['id'])
    return api_success(message="Logged out successfully.")
