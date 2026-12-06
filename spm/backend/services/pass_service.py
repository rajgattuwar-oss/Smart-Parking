from datetime import datetime, timedelta
from decimal import Decimal
from database.connection import get_db_cursor, fetch_all, fetch_one, execute_query
from utils.auth_utils import generate_unique_code
from services.audit_service import log_audit
from services.notification_service import send_notification
from config import Config

DEFAULT_PASS_PRICING = {
    'daily': Decimal('150.00'),
    'weekly': Decimal('800.00'),
    'monthly': Decimal('2500.00'),
    'custom': Decimal('120.00')  # per day rate for custom duration
}

def get_pass_pricing():
    """
    Fetch current pass pricing dynamically from system_settings, falling back to defaults.
    """
    settings = fetch_all("SELECT setting_key, setting_value FROM system_settings WHERE setting_key LIKE %s", ('pass_price_%',))
    pricing = dict(DEFAULT_VEHICLE_PASS_PRICING if 'DEFAULT_VEHICLE_PASS_PRICING' in globals() else DEFAULT_PASS_PRICING)
    for s in settings:
        key = s['setting_key'].replace('pass_price_', '')
        if key in pricing:
            try:
                pricing[key] = Decimal(s['setting_value'])
            except Exception:
                pass
    return pricing

def purchase_pass(customer_id, vehicle_id, pass_type, facility_id=None, custom_days=None, auto_pay_simulated=False):
    """
    Initiate purchase of a long-term parking pass.
    By default, creates pass in 'pending' status. Pass is activated only upon verified payment confirmation.
    If auto_pay_simulated is explicitly requested (e.g. testing or quick checkout), 
    delegates to process_simulated_payment atomically.
    """
    pricing = get_pass_pricing()
    now = datetime.now()

    if pass_type == 'daily':
        valid_until = now + timedelta(days=1)
        price = pricing['daily']
    elif pass_type == 'weekly':
        valid_until = now + timedelta(days=7)
        price = pricing['weekly']
    elif pass_type == 'monthly':
        valid_until = now + timedelta(days=30)
        price = pricing['monthly']
    elif pass_type == 'custom':
        days = int(custom_days or 1)
        if days < 1 or days > 365:
            raise ValueError("Custom pass duration must be between 1 and 365 days.")
        valid_until = now + timedelta(days=days)
        price = pricing['custom'] * Decimal(str(days))
    else:
        raise ValueError(f"Invalid pass type '{pass_type}'.")

    pass_code = generate_unique_code(f"PASS-{pass_type[0].upper()}")

    with get_db_cursor(commit=True) as (cursor, conn):
        # 1. Validate vehicle ownership
        cursor.execute("SELECT * FROM vehicles WHERE id = %s AND customer_id = %s FOR UPDATE", (vehicle_id, customer_id))
        vehicle = cursor.fetchone()
        if not vehicle:
            raise ValueError("Vehicle not found or does not belong to customer.")

        # 2. Check for existing active pass for this vehicle
        cursor.execute("""
            SELECT id, pass_code, valid_until FROM parking_passes
            WHERE vehicle_id = %s 
              AND status = 'active'
              AND valid_until > %s
              AND (facility_id IS NULL OR %s IS NULL OR facility_id = %s)
            FOR UPDATE
        """, (vehicle_id, now, facility_id, facility_id))
        existing_pass = cursor.fetchone()
        if existing_pass:
            raise ValueError(f"Vehicle '{vehicle['license_plate']}' already has an active pass ({existing_pass['pass_code']}) valid until {existing_pass['valid_until'].strftime('%d-%b-%Y')}.")

        # 3. Create pass in 'pending' status
        initial_status = 'pending'
        initial_payment_status = 'pending'
        cursor.execute("""
            INSERT INTO parking_passes (
                pass_code, customer_id, vehicle_id, facility_id, pass_type, price,
                valid_from, valid_until, status, payment_status
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (
            pass_code, customer_id, vehicle_id, facility_id, pass_type, price,
            now, valid_until, initial_status, initial_payment_status
        ))
        pass_id = cursor.lastrowid

    log_audit(customer_id, 'ORDER_PASS', 'parking_passes', pass_id, {
        "pass_code": pass_code,
        "pass_type": pass_type,
        "price": float(price),
        "valid_until": valid_until.isoformat(),
        "status": "pending"
    })

    send_notification(
        customer_id,
        "Parking Pass Ordered",
        f"Your parking pass #{pass_code} ({pass_type}) is created. Please complete payment of INR {price:.2f} to activate it.",
        notification_type='pass',
        reference_id=pass_code
    )

    # 4. If auto-pay simulation explicitly requested, process payment now
    if auto_pay_simulated and Config.SIMULATED_PAYMENT_ENABLED:
        from services.payment_service import process_simulated_payment
        process_simulated_payment(customer_id, pass_id=pass_id, simulation_outcome='successful')

    return get_pass_by_id(pass_id)

def get_pass_by_id(pass_id):
    query = """
        SELECT 
            p.*,
            v.license_plate, v.vehicle_type, v.make, v.model,
            u.full_name AS customer_name, u.email AS customer_email,
            f.name AS facility_name
        FROM parking_passes p
        JOIN vehicles v ON p.vehicle_id = v.id
        JOIN users u ON p.customer_id = u.id
        LEFT JOIN parking_facilities f ON p.facility_id = f.id
        WHERE p.id = %s
    """
    return fetch_one(query, (pass_id,))

def get_customer_passes(customer_id):
    now = datetime.now()
    # Auto-expire passes that passed valid_until
    execute_query("""
        UPDATE parking_passes 
        SET status = 'expired' 
        WHERE status = 'active' AND valid_until < %s
    """, (now,))

    query = """
        SELECT 
            p.*,
            v.license_plate, v.vehicle_type, v.make, v.model,
            f.name AS facility_name
        FROM parking_passes p
        JOIN vehicles v ON p.vehicle_id = v.id
        LEFT JOIN parking_facilities f ON p.facility_id = f.id
        WHERE p.customer_id = %s
        ORDER BY p.id DESC
    """
    return fetch_all(query, (customer_id,))

def get_active_pass_for_vehicle(vehicle_id, facility_id=None):
    now = datetime.now()
    query = """
        SELECT * FROM parking_passes
        WHERE vehicle_id = %s
          AND status = 'active'
          AND valid_until > %s
          AND (facility_id IS NULL OR %s IS NULL OR facility_id = %s)
        ORDER BY valid_until DESC
        LIMIT 1
    """
    return fetch_one(query, (vehicle_id, now, facility_id, facility_id))
