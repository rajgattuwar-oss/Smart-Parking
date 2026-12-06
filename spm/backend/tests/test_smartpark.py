import pytest
import sys
from pathlib import Path
from datetime import datetime, timedelta
from decimal import Decimal

# Add backend to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import TestConfig, Config
# Switch to test database
Config.DB_NAME = TestConfig.DB_NAME

from database.connection import get_db_cursor, fetch_one, fetch_all, execute_query
from database.init_db import init_database
from database.seed import seed_database
from utils.auth_utils import hash_password, verify_password, generate_token, verify_token
from utils.fee_calculator import calculate_parking_fee, get_applicable_rate_rule
from services.reservation_service import create_reservation, cancel_reservation, calculate_estimated_amount
from services.session_service import record_vehicle_entry, record_vehicle_exit
from services.payment_service import process_simulated_payment, process_refund
from services.waitlist_service import join_waitlist, respond_to_waitlist_offer, trigger_waitlist_allocation
from services.pass_service import purchase_pass, get_active_pass_for_vehicle
from services.maintenance_service import report_maintenance_issue, update_maintenance_status
from services.analytics_service import get_admin_dashboard_stats
from app import create_app

@pytest.fixture(scope='session', autouse=True)
def setup_test_db():
    """Reset and seed test database before running tests."""
    init_database(TestConfig.DB_NAME)
    seed_database(TestConfig.DB_NAME)

@pytest.fixture
def client():
    app = create_app(TestConfig)
    app.config['TESTING'] = True
    with app.test_client() as client:
        yield client

# -----------------------------------------------------------------------------
# 1. Database & Schema Tests
# -----------------------------------------------------------------------------
def test_database_tables_exist():
    """Verify that all 22 required normalized tables exist in test database."""
    tables = fetch_all("SHOW TABLES;", database_name=TestConfig.DB_NAME)
    table_names = [list(r.values())[0] for r in tables]
    expected = [
        'audit_logs', 'complaints', 'customer_profiles', 'feedback',
        'maintenance_records', 'notifications', 'parking_facilities',
        'parking_floors', 'parking_passes', 'parking_sessions',
        'parking_slots', 'parking_zones', 'payments', 'penalties',
        'rate_rules', 'refunds', 'reservations', 'staff_profiles',
        'system_settings', 'users', 'vehicles', 'waitlists'
    ]
    for t in expected:
        assert t in table_names, f"Expected table '{t}' was not found in schema."

def test_foreign_key_constraint():
    """Verify foreign key enforcement (inserting floor with invalid facility fails)."""
    with pytest.raises(Exception):
        execute_query("""
            INSERT INTO parking_floors (facility_id, floor_number, floor_name)
            VALUES (999999, 10, 'Invalid Floor')
        """, database_name=TestConfig.DB_NAME)

def test_unique_constraint():
    """Verify unique constraint on user email."""
    with pytest.raises(Exception):
        execute_query("""
            INSERT INTO users (role, email, password_hash, full_name)
            VALUES ('customer', 'admin@smartpark.com', 'dummy_hash', 'Duplicate Admin')
        """, database_name=TestConfig.DB_NAME)

# -----------------------------------------------------------------------------
# 2. Authentication & Authorization Tests
# -----------------------------------------------------------------------------
def test_password_hashing_and_verification():
    raw_pwd = "MySecretPassword@2026"
    hashed = hash_password(raw_pwd)
    assert hashed != raw_pwd
    assert verify_password(raw_pwd, hashed) is True
    assert verify_password("WrongPassword", hashed) is False

def test_token_generation_and_tamper_detection():
    token = generate_token(user_id=1, role='admin', email='admin@smartpark.com')
    payload = verify_token(token)
    assert payload is not None
    assert payload['uid'] == 1
    assert payload['role'] == 'admin'

    # Tampered token
    tampered = token[:-4] + "abcd"
    assert verify_token(tampered) is None

def test_customer_registration_and_login_api(client):
    unique_email = f"test_customer_{datetime.now().strftime('%H%M%S')}@example.com"
    # Registration
    reg_resp = client.post('/api/auth/register', json={
        "email": unique_email,
        "password": "Password123!",
        "full_name": "John Doe",
        "phone": "+91 9988776655",
        "address": "123 Test Street"
    })
    assert reg_resp.status_code == 201
    reg_data = reg_resp.get_json()
    assert reg_data['success'] is True
    assert 'token' in reg_data['data']

    # Login
    login_resp = client.post('/api/auth/login', json={
        "email": unique_email,
        "password": "Password123!"
    })
    assert login_resp.status_code == 200
    login_data = login_resp.get_json()
    assert login_data['success'] is True
    assert login_data['data']['user']['role'] == 'customer'

def test_invalid_login(client):
    resp = client.post('/api/auth/login', json={
        "email": "nonexistent@smartpark.com",
        "password": "WrongPassword"
    })
    assert resp.status_code == 401
    assert resp.get_json()['success'] is False

# -----------------------------------------------------------------------------
# 3. Reservation & Concurrency Overlap Tests
# -----------------------------------------------------------------------------
def test_reservation_and_conflict_prevention():
    # Setup test customer and vehicle
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE email = 'res_test_user@example.com'")
        u = cursor.fetchone()
        if not u:
            cursor.execute("""
                INSERT INTO users (role, email, password_hash, full_name)
                VALUES ('customer', 'res_test_user@example.com', 'dummy_hash', 'Res Tester')
            """)
            customer_id = cursor.lastrowid
        else:
            customer_id = u['id']

        cursor.execute("SELECT id FROM vehicles WHERE customer_id = %s", (customer_id,))
        v = cursor.fetchone()
        if not v:
            cursor.execute("""
                INSERT INTO vehicles (customer_id, license_plate, vehicle_type)
                VALUES (%s, 'MH-01-AB-9999', 'four_wheeler')
            """, (customer_id,))
            vehicle_id = cursor.lastrowid
        else:
            vehicle_id = v['id']

        # Pick slot A-01 and clean up any lingering test reservations for this customer/slot
        cursor.execute("SELECT id FROM parking_slots WHERE slot_number = 'A-01'")
        slot_id = cursor.fetchone()['id']
        cursor.execute("DELETE FROM reservations WHERE customer_id = %s OR slot_id = %s", (customer_id, slot_id))
        cursor.execute("UPDATE parking_slots SET status = 'available' WHERE id = %s", (slot_id,))

    start_time = datetime.now() + timedelta(hours=1)
    end_time = start_time + timedelta(hours=2)

    # 1. Successful booking
    res1 = create_reservation(customer_id, vehicle_id, slot_id, start_time, end_time)
    assert res1 is not None
    assert res1['reservation_code'].startswith('RES-')
    assert res1['status'] == 'confirmed'
    assert len(res1['qr_token']) > 20

    # 2. Overlapping booking attempt on the same slot -> MUST FAIL
    with pytest.raises(ValueError, match="already booked|already has a reservation"):
        overlap_start = start_time + timedelta(minutes=30)
        overlap_end = end_time + timedelta(minutes=30)
        create_reservation(customer_id, vehicle_id, slot_id, overlap_start, overlap_end)

    # 3. Cancellation test
    cancel_success = cancel_reservation(res1['id'], customer_id, reason="Changed travel plans")
    assert cancel_success is True

    # 4. After cancellation, same time slot is bookable again
    res2 = create_reservation(customer_id, vehicle_id, slot_id, start_time, end_time)
    assert res2 is not None
    assert res2['status'] == 'confirmed'

# -----------------------------------------------------------------------------
# 4. Parking Operations: QR Verification, Entry, Exit & Fee Calculation
# -----------------------------------------------------------------------------
def test_parking_entry_and_exit_workflow():
    # Setup test customer, staff, vehicle, and reservation
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'staff' LIMIT 1")
        staff_id = cursor.fetchone()['id']

        cursor.execute("SELECT id FROM users WHERE email = 'flow_user@example.com'")
        u = cursor.fetchone()
        if not u:
            cursor.execute("""
                INSERT INTO users (role, email, password_hash, full_name)
                VALUES ('customer', 'flow_user@example.com', 'dummy_hash', 'Flow User')
            """)
            customer_id = cursor.lastrowid
        else:
            customer_id = u['id']

        cursor.execute("SELECT id FROM vehicles WHERE customer_id = %s", (customer_id,))
        v = cursor.fetchone()
        if not v:
            cursor.execute("""
                INSERT INTO vehicles (customer_id, license_plate, vehicle_type)
                VALUES (%s, 'DL-01-XY-5555', 'four_wheeler')
            """, (customer_id,))
            vehicle_id = cursor.lastrowid
        else:
            vehicle_id = v['id']

        # Pick slot A-02
        cursor.execute("SELECT id FROM parking_slots WHERE slot_number = 'A-02'")
        slot_id = cursor.fetchone()['id']

        # Clear prior test records for isolation
        cursor.execute("DELETE FROM payments WHERE session_id IN (SELECT id FROM parking_sessions WHERE slot_id = %s OR vehicle_id = %s)", (slot_id, vehicle_id))
        cursor.execute("DELETE FROM parking_sessions WHERE slot_id = %s OR vehicle_id = %s", (slot_id, vehicle_id))
        cursor.execute("DELETE FROM reservations WHERE slot_id = %s OR vehicle_id = %s", (slot_id, vehicle_id))
        cursor.execute("UPDATE parking_slots SET status = 'available' WHERE id = %s", (slot_id,))

    # Create confirmed reservation starting now
    start_time = datetime.now()
    end_time = start_time + timedelta(hours=2)
    res = create_reservation(customer_id, vehicle_id, slot_id, start_time, end_time)

    # 1. Entry via QR token
    entry_sess = record_vehicle_entry(staff_id, token_or_code=res['qr_token'])
    assert entry_sess is not None
    assert entry_sess['status'] == 'active'
    assert entry_sess['session_code'].startswith('SES-')

    # Verify slot is occupied
    slot_row = fetch_one("SELECT status FROM parking_slots WHERE id = %s", (slot_id,))
    assert slot_row['status'] == 'occupied'

    # Duplicate entry on active session MUST FAIL
    with pytest.raises(ValueError, match="already been used for vehicle entry"):
        record_vehicle_entry(staff_id, token_or_code=res['qr_token'])

    # 2. Exit via Session Code
    exit_sess = record_vehicle_exit(staff_id, entry_sess['session_code'])
    assert exit_sess is not None
    assert exit_sess['status'] == 'completed'
    assert exit_sess['exit_time'] is not None
    assert exit_sess['billed_rate_snapshot'] is not None

    # Verify slot is back to available
    slot_row_after = fetch_one("SELECT status FROM parking_slots WHERE id = %s", (slot_id,))
    assert slot_row_after['status'] == 'available'

# -----------------------------------------------------------------------------
# 5. Fee Calculator Unit Tests
# -----------------------------------------------------------------------------
def test_fee_calculator_grace_period():
    entry = datetime(2026, 11, 16, 10, 0, 0)
    exit_under_grace = datetime(2026, 11, 16, 10, 12, 0) # 12 mins (< 15 mins grace)
    total, fee, penalty, mins, snapshot = calculate_parking_fee(
        entry, exit_under_grace, 'four_wheeler', 'standard', apply_grace_period=True
    )
    assert mins == 12
    assert fee == Decimal('0.00')
    assert total == Decimal('0.00')

def test_fee_calculator_hourly_and_overstay_penalty():
    entry = datetime(2026, 11, 16, 10, 0, 0)
    exit_time = datetime(2026, 11, 16, 12, 30, 0) # 2.5 hours -> 150 billable minutes
    res_end = datetime(2026, 11, 16, 11, 0, 0) # Overstayed by 90 mins

    total, fee, penalty, mins, snapshot = calculate_parking_fee(
        entry, exit_time, 'four_wheeler', 'standard',
        reservation_end_time=res_end
    )
    assert mins == 150
    # Per-minute: 150 minutes * (40.00 / 60) = 100.00
    assert fee == Decimal('100.00')
    # Overstayed by 90 mins (90 mins * 1.5x penalty per min)
    assert penalty > Decimal('0.00')
    assert total == fee + penalty

# -----------------------------------------------------------------------------
# 6. Waitlist Workflow Tests
# -----------------------------------------------------------------------------
def test_waitlist_queue_and_allocation():
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'customer' LIMIT 1")
        customer_id = cursor.fetchone()['id']
        cursor.execute("SELECT id FROM parking_facilities LIMIT 1")
        facility_id = cursor.fetchone()['id']
        # Clear existing waitlist entry for test customer to ensure test isolation
        cursor.execute("DELETE FROM waitlists WHERE customer_id = %s", (customer_id,))

    # Join waitlist
    entry = join_waitlist(customer_id, facility_id, 'four_wheeler')
    assert entry is not None
    assert entry['status'] == 'waiting'
    assert entry['queue_position'] >= 1

    # Duplicate join MUST FAIL
    with pytest.raises(ValueError, match="already on the waitlist"):
        join_waitlist(customer_id, facility_id, 'four_wheeler')

# -----------------------------------------------------------------------------
# 7. Parking Passes Tests
# -----------------------------------------------------------------------------
def test_parking_pass_purchase_and_validation():
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id, customer_id FROM vehicles LIMIT 1")
        v = cursor.fetchone()
        vehicle_id = v['id']
        customer_id = v['customer_id']
        # Clear existing passes for this vehicle to ensure test isolation
        cursor.execute("DELETE FROM parking_passes WHERE vehicle_id = %s", (vehicle_id,))

    # Purchase daily pass (created in pending status awaiting payment)
    p = purchase_pass(customer_id, vehicle_id, 'daily')
    assert p is not None
    assert p['pass_code'].startswith('PASS-D')
    assert p['status'] == 'pending'
    assert p['payment_status'] == 'pending'

    # Settle payment to activate pass
    pay = process_simulated_payment(customer_id, pass_id=p['id'], payment_method='upi', simulation_outcome='successful')
    assert pay['status'] == 'successful'

    # Check active pass verification
    active_pass = get_active_pass_for_vehicle(vehicle_id)
    assert active_pass is not None
    assert active_pass['id'] == p['id']
    assert active_pass['status'] == 'active'

# -----------------------------------------------------------------------------
# 8. Maintenance Workflow Tests
# -----------------------------------------------------------------------------
def test_maintenance_reporting_and_resolution():
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'staff' LIMIT 1")
        staff_id = cursor.fetchone()['id']
        cursor.execute("SELECT id FROM parking_slots WHERE slot_number = 'A-03'")
        slot_id = cursor.fetchone()['id']

    # Report issue
    rec = report_maintenance_issue(slot_id, staff_id, 'sensor_malfunction', 'Sensor wire cut', 'high')
    assert rec['status'] == 'reported'

    # Slot must be marked 'maintenance'
    slot_row = fetch_one("SELECT status FROM parking_slots WHERE id = %s", (slot_id,))
    assert slot_row['status'] == 'maintenance'

    # Resolve issue
    resolved = update_maintenance_status(rec['id'], staff_id, 'resolved', 'Sensor replaced and calibrated')
    assert resolved['status'] == 'resolved'

    # Slot must be safely restored to 'available'
    slot_row_restored = fetch_one("SELECT status FROM parking_slots WHERE id = %s", (slot_id,))
    assert slot_row_restored['status'] == 'available'

# -----------------------------------------------------------------------------
# 9. Real Analytics & Aggregations Test
# -----------------------------------------------------------------------------
def test_admin_dashboard_stats():
    stats = get_admin_dashboard_stats()
    assert 'users' in stats
    assert 'slots' in stats
    assert 'reservations' in stats
    assert 'revenue' in stats
    assert stats['slots']['total'] > 0
    assert stats['users']['admins'] >= 1

# -----------------------------------------------------------------------------
# 10. Concurrency & Duplicate Occupancy Prevention Tests
# -----------------------------------------------------------------------------
def test_duplicate_slot_occupancy_prevention():
    """Verify that two vehicles cannot occupy the same physical slot simultaneously."""
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'staff' LIMIT 1")
        staff_id = cursor.fetchone()['id']
        cursor.execute("SELECT id FROM users WHERE role = 'customer' LIMIT 1")
        customer_id = cursor.fetchone()['id']

        # Ensure slot A-04 is available
        cursor.execute("SELECT id FROM parking_slots WHERE slot_number = 'A-04'")
        slot_id = cursor.fetchone()['id']
        cursor.execute("UPDATE parking_slots SET status = 'available' WHERE id = %s", (slot_id,))
        cursor.execute("DELETE FROM parking_sessions WHERE slot_id = %s AND status = 'active'", (slot_id,))

        # Create two test vehicles
        cursor.execute("""
            INSERT INTO vehicles (customer_id, license_plate, vehicle_type)
            VALUES (%s, 'KA-01-AA-1111', 'four_wheeler')
            ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)
        """, (customer_id,))
        v1_id = cursor.lastrowid

        cursor.execute("""
            INSERT INTO vehicles (customer_id, license_plate, vehicle_type)
            VALUES (%s, 'KA-01-BB-2222', 'four_wheeler')
            ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)
        """, (customer_id,))
        v2_id = cursor.lastrowid

    # 1. First vehicle enters slot A-04 via walk-in
    s1 = record_vehicle_entry(staff_id, slot_id=slot_id, vehicle_plate='KA-01-AA-1111')
    assert s1['status'] == 'active'

    # 2. Second vehicle attempts to enter the same slot A-04 -> MUST FAIL
    with pytest.raises(ValueError, match="already occupied|not available"):
        record_vehicle_entry(staff_id, slot_id=slot_id, vehicle_plate='KA-01-BB-2222')

    # Cleanup: exit first vehicle
    record_vehicle_exit(staff_id, s1['session_code'])

def test_duplicate_vehicle_active_session_prevention():
    """Verify that the same vehicle cannot have two active parking sessions simultaneously."""
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'staff' LIMIT 1")
        staff_id = cursor.fetchone()['id']
        cursor.execute("SELECT id FROM users WHERE role = 'customer' LIMIT 1")
        customer_id = cursor.fetchone()['id']

        cursor.execute("SELECT id FROM parking_slots WHERE slot_number = 'A-05'")
        slot5_id = cursor.fetchone()['id']
        cursor.execute("SELECT id FROM parking_slots WHERE slot_number = 'A-06'")
        slot6_id = cursor.fetchone()['id']

        cursor.execute("UPDATE parking_slots SET status = 'available' WHERE id IN (%s, %s)", (slot5_id, slot6_id))
        cursor.execute("DELETE FROM parking_sessions WHERE slot_id IN (%s, %s) AND status = 'active'", (slot5_id, slot6_id))

        cursor.execute("""
            INSERT INTO vehicles (customer_id, license_plate, vehicle_type)
            VALUES (%s, 'MH-04-CC-3333', 'four_wheeler')
            ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)
        """, (customer_id,))

    # Vehicle enters slot 5
    s1 = record_vehicle_entry(staff_id, slot_id=slot5_id, vehicle_plate='MH-04-CC-3333')
    assert s1['status'] == 'active'

    # Same vehicle attempts to enter slot 6 -> MUST FAIL
    with pytest.raises(ValueError, match="already parked in active session"):
        record_vehicle_entry(staff_id, slot_id=slot6_id, vehicle_plate='MH-04-CC-3333')

    # Cleanup
    record_vehicle_exit(staff_id, s1['session_code'])

def test_walkin_entry_blocks_slot_with_upcoming_reservation():
    """Verify that walk-in entry is blocked if a confirmed reservation starts within 45 minutes."""
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'staff' LIMIT 1")
        staff_id = cursor.fetchone()['id']
        cursor.execute("SELECT id FROM users WHERE role = 'customer' LIMIT 1")
        customer_id = cursor.fetchone()['id']

        cursor.execute("SELECT id FROM parking_slots WHERE slot_number = 'A-07'")
        slot7_id = cursor.fetchone()['id']
        cursor.execute("UPDATE parking_slots SET status = 'available' WHERE id = %s", (slot7_id,))
        cursor.execute("DELETE FROM reservations WHERE slot_id = %s", (slot7_id,))

        cursor.execute("""
            INSERT INTO vehicles (customer_id, license_plate, vehicle_type)
            VALUES (%s, 'TS-07-DD-4444', 'four_wheeler')
            ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)
        """, (customer_id,))
        v_res_id = cursor.lastrowid

        cursor.execute("""
            INSERT INTO vehicles (customer_id, license_plate, vehicle_type)
            VALUES (%s, 'TS-07-EE-5555', 'four_wheeler')
            ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)
        """, (customer_id,))

    # Create confirmed reservation starting in 20 minutes
    start_time = datetime.now() + timedelta(minutes=20)
    end_time = start_time + timedelta(hours=2)
    create_reservation(customer_id, v_res_id, slot7_id, start_time, end_time)

    # Walk-in vehicle attempts to check into slot 7 -> MUST BE REJECTED
    with pytest.raises(ValueError, match="upcoming confirmed reservation|not available for walk-in entry|reserved"):
        record_vehicle_entry(staff_id, slot_id=slot7_id, vehicle_plate='TS-07-EE-5555')

def test_entry_prevented_on_slot_under_maintenance():
    """Verify that entry cannot be recorded on a slot under maintenance."""
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'staff' LIMIT 1")
        staff_id = cursor.fetchone()['id']
        cursor.execute("SELECT id FROM users WHERE role = 'customer' LIMIT 1")
        customer_id = cursor.fetchone()['id']

        cursor.execute("SELECT id FROM parking_slots WHERE slot_number = 'A-08'")
        slot8_id = cursor.fetchone()['id']

        cursor.execute("""
            INSERT INTO vehicles (customer_id, license_plate, vehicle_type)
            VALUES (%s, 'GJ-01-FF-6666', 'four_wheeler')
            ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id)
        """, (customer_id,))

    # Report maintenance on slot 8
    report_maintenance_issue(slot8_id, staff_id, 'surface_damage', 'Pothole in slot', 'medium')

    # Entry attempt -> MUST FAIL
    with pytest.raises(ValueError, match="under maintenance|not available"):
        record_vehicle_entry(staff_id, slot_id=slot8_id, vehicle_plate='GJ-01-FF-6666')

def test_maintenance_resolution_on_occupied_slot_preserves_occupied():
    """Verify that resolving maintenance while a car is parked restores status to 'occupied' (not 'available')."""
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'staff' LIMIT 1")
        staff_id = cursor.fetchone()['id']
        cursor.execute("SELECT id FROM users WHERE role = 'customer' LIMIT 1")
        customer_id = cursor.fetchone()['id']

        cursor.execute("SELECT id FROM parking_slots WHERE slot_number = 'B-01'")
        slot9_id = cursor.fetchone()['id']
        cursor.execute("UPDATE parking_slots SET status = 'available' WHERE id = %s", (slot9_id,))
        cursor.execute("DELETE FROM parking_sessions WHERE slot_id = %s", (slot9_id,))
        cursor.execute("DELETE FROM maintenance_records WHERE slot_id = %s", (slot9_id,))
        cursor.execute("DELETE FROM reservations WHERE slot_id = %s", (slot9_id,))

        cursor.execute("""
            INSERT INTO vehicles (customer_id, license_plate, vehicle_type)
            VALUES (%s, 'UP-32-GG-7777', 'ev')
            ON DUPLICATE KEY UPDATE id=LAST_INSERT_ID(id), vehicle_type='ev'
        """, (customer_id,))
        v_id = cursor.lastrowid
        cursor.execute("DELETE FROM parking_sessions WHERE vehicle_id = %s", (v_id,))

    # 1. Park vehicle
    sess = record_vehicle_entry(staff_id, slot_id=slot9_id, vehicle_plate='UP-32-GG-7777')
    assert sess['status'] == 'active'

    # 2. Report maintenance issue (e.g. EV charger fault or cleaning needed)
    rec = report_maintenance_issue(slot9_id, staff_id, 'cleaning', 'Oil spill cleanup needed', 'low')

    # 3. Resolve maintenance issue
    update_maintenance_status(rec['id'], staff_id, 'resolved', 'Cleaned up spill')

    # 4. Slot status must remain 'occupied' because vehicle is still parked!
    slot_row = fetch_one("SELECT status FROM parking_slots WHERE id = %s", (slot9_id,))
    assert slot_row['status'] == 'occupied', "Slot status must remain 'occupied' when vehicle is still parked."

    # Cleanup
    record_vehicle_exit(staff_id, sess['session_code'])

def test_waitlist_offer_expiration_persists_state():
    """Verify that expired waitlist offer commits status='expired' and releases slot to 'available'."""
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'customer' LIMIT 1")
        customer_id = cursor.fetchone()['id']
        cursor.execute("SELECT id FROM parking_facilities LIMIT 1")
        fac_id = cursor.fetchone()['id']

        cursor.execute("SELECT id FROM parking_slots WHERE slot_number = 'B-02'")
        slot10_id = cursor.fetchone()['id']
        cursor.execute("DELETE FROM waitlists WHERE customer_id = %s OR offered_slot_id = %s", (customer_id, slot10_id))
        cursor.execute("UPDATE parking_slots SET status = 'reserved' WHERE id = %s", (slot10_id,))

        # Insert a waitlist offer that has expired 10 minutes ago
        past_time = datetime.now() - timedelta(minutes=10)
        cursor.execute("""
            INSERT INTO waitlists (
                facility_id, customer_id, vehicle_type, preferred_slot_type,
                queue_position, status, offered_slot_id, offer_expires_at
            ) VALUES (%s, %s, 'four_wheeler', 'any', 99, 'offered', %s, %s)
        """, (fac_id, customer_id, slot10_id, past_time))
        wl_id = cursor.lastrowid

    # Customer attempts to accept expired offer -> MUST RAISE ValueError
    with pytest.raises(ValueError, match="expired"):
        respond_to_waitlist_offer(wl_id, customer_id, accept=True)

    # CRITICAL CHECK: In DB, status MUST be 'expired' (not rolled back to 'offered'!)
    wl_row = fetch_one("SELECT status FROM waitlists WHERE id = %s", (wl_id,))
    assert wl_row['status'] == 'expired', "Waitlist status must be permanently saved as 'expired'."

    # Slot must be released back to 'available'
    slot_row = fetch_one("SELECT status FROM parking_slots WHERE id = %s", (slot10_id,))
    assert slot_row['status'] == 'available', "Slot must be restored to 'available' after offer expiration."

def test_partial_refund_and_cumulative_limit():
    """Verify that partial refunds update status to partially_refunded and enforce cumulative limits."""
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1")
        admin_id = cursor.fetchone()['id']
        cursor.execute("SELECT id FROM users WHERE role = 'customer' LIMIT 1")
        customer_id = cursor.fetchone()['id']

    # 1. Process simulated payment of INR 500.00
    p = process_simulated_payment(customer_id, amount=Decimal('500.00'), payment_method='upi')
    assert p['status'] == 'successful'
    assert p['amount'] == Decimal('500.00')

    # 2. Process partial refund of INR 150.00
    r1 = process_refund(admin_id, p['id'], amount=Decimal('150.00'), reason='Customer requested partial adjustment')
    assert r1['payment_status'] == 'partially_refunded'
    assert r1['cumulative_refunded'] == 150.0

    # 3. Attempt refund exceeding remaining balance (remaining = 350.00, requested = 400.00) -> MUST FAIL
    with pytest.raises(ValueError, match="exceeds remaining refundable balance"):
        process_refund(admin_id, p['id'], amount=Decimal('400.00'), reason='Excessive refund')

    # 4. Refund exact remaining balance of INR 350.00
    r2 = process_refund(admin_id, p['id'], amount=Decimal('350.00'), reason='Final settlement')
    assert r2['payment_status'] == 'refunded'
    assert r2['cumulative_refunded'] == 500.0

    # 5. Subsequent refund attempt on fully refunded payment -> MUST FAIL
    with pytest.raises(ValueError, match="Cannot refund a payment with status 'refunded'"):
        process_refund(admin_id, p['id'], amount=Decimal('10.00'), reason='Extra refund')

def test_payment_server_side_amount_calculation(client):
    """Verify that payment API endpoint derives due amount from server record and rejects tampering."""
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id, email FROM users WHERE role = 'customer' LIMIT 1")
        cust = cursor.fetchone()
        cust_id = cust['id']
        cust_email = cust['email']

        cursor.execute("SELECT id FROM vehicles WHERE customer_id = %s LIMIT 1", (cust_id,))
        veh_id = cursor.fetchone()['id']

        cursor.execute("SELECT id FROM parking_slots LIMIT 1")
        slot_id = cursor.fetchone()['id']

        # Create a completed parking session with fee of 160.00
        now = datetime.now()
        cursor.execute("""
            INSERT INTO parking_sessions (
                session_code, slot_id, vehicle_id, customer_id, entry_time, exit_time,
                duration_minutes, parking_fee, penalty_fee, total_amount, status, payment_status
            ) VALUES (%s, %s, %s, %s, %s, %s, 120, 160.00, 0.00, 160.00, 'completed', 'pending')
        """, (f"SES-PAY-TEST-{datetime.now().strftime('%H%M%S')}", slot_id, veh_id, cust_id, now - timedelta(hours=2), now))
        sess_id = cursor.lastrowid

    # Authenticate as customer
    token = generate_token(cust_id, 'customer', cust_email)
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    # Attempt to tamper amount to 0.01 in request payload
    resp = client.post('/api/customer/payments/pay', json={
        "session_id": sess_id,
        "amount": 0.01,
        "payment_method": "upi"
    }, headers=headers)

    assert resp.status_code == 200
    data = resp.get_json()['data']
    # Server MUST charge full total_amount of 160.00, ignoring 0.01
    assert Decimal(str(data['amount'])) == Decimal('160.00')
    assert data['status'] == 'successful'

    # Duplicate payment attempt on the same already-paid session -> MUST FAIL
    dup_resp = client.post('/api/customer/payments/pay', json={
        "session_id": sess_id,
        "payment_method": "upi"
    }, headers=headers)
    assert dup_resp.status_code == 400
    assert "already been fully paid" in dup_resp.get_json()['message']

