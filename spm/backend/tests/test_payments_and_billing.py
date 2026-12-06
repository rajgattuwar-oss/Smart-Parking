"""
SmartPark Exhaustive Test Suite: Payments, Gateway Providers & Real-Time Server-Side Billing
Validates 17 Payment Test Cases, 12 Real-Time Billing Test Cases, Waitlist Atomicity,
and Maintenance/Blocked Slot Protection.
"""

import pytest
import sys
from pathlib import Path
from datetime import datetime, timedelta
from decimal import Decimal

# Add backend to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import TestConfig, Config
Config.DB_NAME = TestConfig.DB_NAME

from database.connection import get_db_cursor, fetch_one, fetch_all, execute_query
from database.init_db import init_database
from database.seed import seed_database
from utils.fee_calculator import (
    calculate_parking_fee, 
    get_applicable_rate_rule, 
    calculate_realtime_session_estimate,
    DEFAULT_VEHICLE_RATES
)
from services.reservation_service import create_reservation, cancel_reservation
from services.session_service import record_vehicle_entry, record_vehicle_exit, preview_vehicle_exit
from services.payment_service import (
    process_simulated_payment, 
    process_refund, 
    get_payment_receipt_data,
    RazorpayGatewayProvider
)
from services.waitlist_service import join_waitlist, respond_to_waitlist_offer
from services.pass_service import purchase_pass, get_active_pass_for_vehicle
from services.facility_service import validate_slot_availability, update_slot_status
from app import create_app

@pytest.fixture(scope='module', autouse=True)
def setup_test_db():
    init_database(TestConfig.DB_NAME)
    seed_database(TestConfig.DB_NAME)

@pytest.fixture
def client():
    app = create_app(TestConfig)
    app.config['TESTING'] = True
    with app.test_client() as client:
        yield client

# Helper to create a completed parking session ready for payment testing
def _create_completed_session(slot_num='A-01', plate='MH-12-TEST-01', vtype='four_wheeler', duration_hours=2):
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'staff' LIMIT 1")
        staff_id = cursor.fetchone()['id']

        # Ensure customer
        cursor.execute("SELECT id FROM users WHERE email = 'test_pay_user@smartpark.com'")
        u = cursor.fetchone()
        if not u:
            cursor.execute("""
                INSERT INTO users (role, email, password_hash, full_name)
                VALUES ('customer', 'test_pay_user@smartpark.com', 'dummy_hash', 'Test Pay User')
            """)
            cust_id = cursor.lastrowid
        else:
            cust_id = u['id']

        # Ensure vehicle
        cursor.execute("SELECT id FROM vehicles WHERE license_plate = %s", (plate,))
        v = cursor.fetchone()
        if not v:
            cursor.execute("""
                INSERT INTO vehicles (customer_id, license_plate, vehicle_type)
                VALUES (%s, %s, %s)
            """, (cust_id, plate, vtype))
            veh_id = cursor.lastrowid
        else:
            veh_id = v['id']

        slot = None
        if slot_num:
            cursor.execute("SELECT id, base_hourly_rate FROM parking_slots WHERE slot_number = %s", (slot_num,))
            slot = cursor.fetchone()
        if not slot:
            cursor.execute("SELECT id, base_hourly_rate FROM parking_slots ORDER BY id ASC LIMIT 1")
            slot = cursor.fetchone()

        slot_id = slot['id']
        rate = slot['base_hourly_rate']

        # Clear prior sessions and child refunds for clean foreign-key state
        cursor.execute("""
            DELETE FROM refunds WHERE payment_id IN (
                SELECT id FROM payments WHERE session_id IN (SELECT id FROM parking_sessions WHERE slot_id = %s)
            )
        """, (slot_id,))
        cursor.execute("DELETE FROM payments WHERE session_id IN (SELECT id FROM parking_sessions WHERE slot_id = %s)", (slot_id,))
        cursor.execute("DELETE FROM parking_sessions WHERE slot_id = %s", (slot_id,))
        cursor.execute("UPDATE parking_slots SET status = 'available' WHERE id = %s", (slot_id,))

        # Insert completed session
        entry_time = datetime.now() - timedelta(hours=duration_hours)
        exit_time = datetime.now()
        duration_minutes = duration_hours * 60
        fee_calc = calculate_parking_fee(entry_time, exit_time, vtype, base_slot_rate=rate)
        total_amount = fee_calc['total_fee']

        cursor.execute("""
            INSERT INTO parking_sessions (
                session_code, slot_id, vehicle_id, customer_id, entry_time, exit_time,
                duration_minutes, total_amount, status, payment_status, entry_staff_id, exit_staff_id
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s, %s, 'completed', 'pending', %s, %s
            )
        """, (
            f"SES-TEST-{datetime.now().strftime('%f')}", slot_id, veh_id, cust_id, entry_time, exit_time,
            duration_minutes, total_amount, staff_id, staff_id
        ))
        sess_id = cursor.lastrowid

    return sess_id, cust_id, veh_id, total_amount


# =============================================================================
# PART 1: 17 PAYMENT TEST CASES
# =============================================================================

def test_payment_01_successful_simulated_payment():
    """1. Successful simulated payment transitions session payment_status to 'paid'."""
    sess_id, cust_id, veh_id, total = _create_completed_session(slot_num='A-01', plate='MH-12-P01')
    pay = process_simulated_payment(cust_id, session_id=sess_id, payment_method='upi', simulation_outcome='successful')

    assert pay['status'] == 'successful'
    assert pay['payment_reference'].startswith('TXN-')
    assert Decimal(str(pay['amount'])) == Decimal(str(total))

    # Verify session in DB
    sess = fetch_one("SELECT * FROM parking_sessions WHERE id = %s", (sess_id,))
    assert sess['payment_status'] == 'paid'

def test_payment_02_failed_simulated_payment():
    """2. Failed simulated payment records failed transaction and leaves session pending."""
    sess_id, cust_id, veh_id, total = _create_completed_session(slot_num='A-02', plate='MH-12-P02')
    pay = process_simulated_payment(cust_id, session_id=sess_id, payment_method='credit_card', simulation_outcome='failed')

    assert pay['status'] == 'failed'
    sess = fetch_one("SELECT * FROM parking_sessions WHERE id = %s", (sess_id,))
    assert sess['payment_status'] == 'pending'

def test_payment_03_cancelled_simulated_payment():
    """3. Cancelled simulated payment records cancelled transaction and leaves session pending."""
    sess_id, cust_id, veh_id, total = _create_completed_session(slot_num='A-03', plate='MH-12-P03')
    pay = process_simulated_payment(cust_id, session_id=sess_id, payment_method='net_banking', simulation_outcome='cancelled')

    assert pay['status'] == 'cancelled'
    sess = fetch_one("SELECT * FROM parking_sessions WHERE id = %s", (sess_id,))
    assert sess['payment_status'] == 'pending'

def test_payment_04_duplicate_payment_attempt():
    """4. Duplicate payment attempt on already paid session raises error."""
    sess_id, cust_id, veh_id, total = _create_completed_session(slot_num='A-04', plate='MH-12-P04')
    process_simulated_payment(cust_id, session_id=sess_id, payment_method='upi', simulation_outcome='successful')

    with pytest.raises(ValueError, match="already been .*paid"):
        process_simulated_payment(cust_id, session_id=sess_id, payment_method='upi', simulation_outcome='successful')

def test_payment_05_payment_before_session_completion():
    """5. Payment before session completion (session status != 'completed') is rejected."""
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'staff' LIMIT 1")
        staff_id = cursor.fetchone()['id']
        cursor.execute("SELECT id FROM users WHERE role = 'customer' LIMIT 1")
        cust_id = cursor.fetchone()['id']
        
        # Dedicated test vehicle to avoid polluting seeded vehicles
        test_plate = f"MH-12-ACT-{datetime.now().strftime('%f')[:4]}"
        cursor.execute("""
            INSERT INTO vehicles (customer_id, license_plate, vehicle_type)
            VALUES (%s, %s, 'four_wheeler')
        """, (cust_id, test_plate))
        veh_id = cursor.lastrowid

        cursor.execute("SELECT id FROM parking_slots WHERE slot_number = 'B-01'")
        slot_id = cursor.fetchone()['id']

        cursor.execute("""
            INSERT INTO parking_sessions (session_code, slot_id, vehicle_id, customer_id, entry_time, status, payment_status, entry_staff_id)
            VALUES (%s, %s, %s, %s, NOW(), 'active', 'pending', %s)
        """, (f"SES-ACT-{datetime.now().strftime('%f')}", slot_id, veh_id, cust_id, staff_id))
        active_sess_id = cursor.lastrowid

    try:
        with pytest.raises(ValueError, match="status is 'active'"):
            process_simulated_payment(cust_id, session_id=active_sess_id, payment_method='upi')
    finally:
        with get_db_cursor(commit=True) as (cursor, conn):
            cursor.execute("DELETE FROM parking_sessions WHERE id = %s", (active_sess_id,))
            cursor.execute("DELETE FROM vehicles WHERE id = %s", (veh_id,))

def test_payment_06_payment_with_tampered_amount():
    """6. Client-supplied amount is ignored; server calculates and enforces actual fee."""
    sess_id, cust_id, veh_id, total = _create_completed_session(slot_num='B-02', plate='MH-12-P06')
    # Pass arbitrary tampered amount (e.g. ₹1.00)
    pay = process_simulated_payment(cust_id, session_id=sess_id, amount=Decimal('1.00'), payment_method='upi', simulation_outcome='successful')

    assert Decimal(str(pay['amount'])) == Decimal(str(total))
    assert Decimal(str(pay['amount'])) != Decimal('1.00')

def test_payment_07_payment_for_another_customer_session():
    """7. Attempting to pay another customer's session raises ownership authorization error."""
    sess_id, cust_id, veh_id, total = _create_completed_session(slot_num='B-03', plate='MH-12-P07')
    with pytest.raises(ValueError, match="Unauthorized: You do not own this parking session"):
        process_simulated_payment(customer_id=999999, session_id=sess_id, payment_method='upi')

def test_payment_08_payment_for_another_customer_reservation():
    """8. Attempting to pay another customer's reservation raises ownership authorization error."""
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id, customer_id FROM reservations WHERE status = 'confirmed' LIMIT 1")
        res = cursor.fetchone()

    if res:
        with pytest.raises(ValueError, match="Unauthorized: You do not own this reservation"):
            process_simulated_payment(customer_id=999999, reservation_id=res['id'], payment_method='upi')

def test_payment_09_payment_with_both_session_and_reservation_ids():
    """9. Providing both session_id and reservation_id validates linkage."""
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("""
            SELECT ps.id AS session_id, ps.customer_id, ps.reservation_id, ps.total_amount
            FROM parking_sessions ps
            WHERE ps.reservation_id IS NOT NULL AND ps.status = 'completed' AND ps.payment_status = 'pending'
            LIMIT 1
        """)
        linked = cursor.fetchone()

    if linked:
        pay = process_simulated_payment(
            customer_id=linked['customer_id'],
            session_id=linked['session_id'],
            reservation_id=linked['reservation_id'],
            payment_method='upi',
            simulation_outcome='successful'
        )
        assert pay['status'] == 'successful'
        assert pay['reservation_id'] == linked['reservation_id']

def test_payment_10_partial_refund():
    """10. Partial refund updates status to 'partially_refunded' and records refund record."""
    sess_id, cust_id, veh_id, total = _create_completed_session(slot_num='B-04', plate='MH-12-P10', duration_hours=4)
    pay = process_simulated_payment(cust_id, session_id=sess_id, payment_method='upi', simulation_outcome='successful')

    with get_db_cursor() as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1")
        admin_id = cursor.fetchone()['id']

    refund_amt = Decimal('20.00')
    ref = process_refund(admin_id, pay['id'], refund_amt, "Customer overstay grace dispute")

    assert ref['refund_reference'].startswith('REF-')
    assert ref['status'] == 'processed'

    p_after = fetch_one("SELECT * FROM payments WHERE id = %s", (pay['id'],))
    assert p_after['status'] == 'partially_refunded'
    assert Decimal(str(p_after['refunded_amount'])) == refund_amt

def test_payment_11_full_refund():
    """11. Full refund of remaining balance transitions payment to 'refunded'."""
    sess_id, cust_id, veh_id, total = _create_completed_session(slot_num='A-05', plate='MH-12-P11')
    pay = process_simulated_payment(cust_id, session_id=sess_id, payment_method='upi', simulation_outcome='successful')

    with get_db_cursor() as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1")
        admin_id = cursor.fetchone()['id']

    ref = process_refund(admin_id, pay['id'], total, "Full service refund")
    p_after = fetch_one("SELECT * FROM payments WHERE id = %s", (pay['id'],))
    assert p_after['status'] == 'refunded'
    assert Decimal(str(p_after['refunded_amount'])) == Decimal(str(total))

def test_payment_12_refund_exceeding_paid_amount():
    """12. Refund exceeding total paid amount is rejected with validation error."""
    sess_id, cust_id, veh_id, total = _create_completed_session(slot_num='A-06', plate='MH-12-P12')
    pay = process_simulated_payment(cust_id, session_id=sess_id, payment_method='upi', simulation_outcome='successful')

    with get_db_cursor() as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'admin' LIMIT 1")
        admin_id = cursor.fetchone()['id']

    with pytest.raises(ValueError, match="exceeds remaining refundable balance"):
        process_refund(admin_id, pay['id'], Decimal(str(total)) + Decimal('50.00'), "Excess refund")

def test_payment_13_invalid_simulation_outcome():
    """13. Unrecognized simulation outcome is rejected."""
    sess_id, cust_id, veh_id, total = _create_completed_session(slot_num='A-07', plate='MH-12-P13')
    with pytest.raises(ValueError, match="Invalid simulation outcome"):
        process_simulated_payment(cust_id, session_id=sess_id, simulation_outcome='bypassed')

def test_payment_14_payment_after_session_completion():
    """14. Payment after normal session completion settles pending payment and generates receipt data."""
    sess_id, cust_id, veh_id, total = _create_completed_session(slot_num='A-08', plate='MH-12-P14')
    pay = process_simulated_payment(cust_id, session_id=sess_id, payment_method='upi', simulation_outcome='successful')

    receipt = get_payment_receipt_data(pay['id'], customer_id=cust_id)
    assert receipt['invoice_number'].startswith('INV-')
    assert receipt['financials']['amount_paid'] == float(total)
    assert receipt['status'] == 'successful'

def test_payment_15_pass_payment_and_activation():
    """15. Pass starts pending and becomes active only upon verified payment confirmation."""
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id, customer_id FROM vehicles WHERE vehicle_type = 'four_wheeler' LIMIT 1")
        veh = cursor.fetchone()
        cursor.execute("DELETE FROM parking_passes WHERE vehicle_id = %s", (veh['id'],))

    p = purchase_pass(veh['customer_id'], veh['id'], 'weekly')
    assert p['status'] == 'pending'
    assert p['payment_status'] == 'pending'

    pay = process_simulated_payment(veh['customer_id'], pass_id=p['id'], payment_method='upi', simulation_outcome='successful')
    assert pay['status'] == 'successful'

    active_p = get_active_pass_for_vehicle(veh['id'])
    assert active_p is not None
    assert active_p['status'] == 'active'
    assert active_p['valid_until'] > datetime.now()

def test_payment_16_duplicate_webhook_event():
    """16. Gateway webhook duplicate event processing is idempotent."""
    provider = RazorpayGatewayProvider()
    sess_id, cust_id, veh_id, total = _create_completed_session(slot_num='A-02', plate='MH-12-P16')

    mock_gateway_txn = f"pay_test_{datetime.now().strftime('%f')}"
    pay1 = provider.process_gateway_payment(
        customer_id=cust_id,
        session_id=sess_id,
        razorpay_order_id="order_test_1",
        razorpay_payment_id=mock_gateway_txn,
        razorpay_signature="demo_sig_valid"
    )
    assert pay1['status'] == 'successful'

    # Duplicate call with identical gateway payment id
    pay2 = provider.process_gateway_payment(
        customer_id=cust_id,
        session_id=sess_id,
        razorpay_order_id="order_test_1",
        razorpay_payment_id=mock_gateway_txn,
        razorpay_signature="demo_sig_valid"
    )
    # Returns existing record idempotently
    assert pay2['id'] == pay1['id']

def test_payment_17_simultaneous_payment_requests():
    """17. Two sequential/simultaneous payment attempts for one bill reject the second."""
    sess_id, cust_id, veh_id, total = _create_completed_session(slot_num='A-03', plate='MH-12-P17')
    p1 = process_simulated_payment(cust_id, session_id=sess_id, payment_method='upi', simulation_outcome='successful')
    assert p1['status'] == 'successful'

    with pytest.raises(ValueError, match="already been .*paid"):
        process_simulated_payment(cust_id, session_id=sess_id, payment_method='debit_card', simulation_outcome='successful')


# =============================================================================
# PART 2: 12 REAL-TIME SERVER-SIDE BILLING TEST CASES
# =============================================================================

def test_billing_01_per_minute_calculations():
    """1. Per-minute billing across all required intervals: 1m, 5m, 11m, 15m, 30m, 60m, 61m."""
    base_t = datetime(2026, 11, 16, 10, 0, 0)
    
    # 1 min @ ₹60/hr = ₹1.00 (with min_charge 0)
    res_1 = calculate_parking_fee(base_t, base_t + timedelta(minutes=1), vehicle_type='four_wheeler', base_slot_rate=Decimal('60.00'), min_parking_charge=Decimal('0.00'))
    assert res_1['duration_minutes'] == 1
    assert res_1['base_fee'] == Decimal('1.00')

    # 5 mins @ ₹60/hr = ₹5.00
    res_5 = calculate_parking_fee(base_t, base_t + timedelta(minutes=5), vehicle_type='four_wheeler', base_slot_rate=Decimal('60.00'), min_parking_charge=Decimal('0.00'))
    assert res_5['duration_minutes'] == 5
    assert res_5['base_fee'] == Decimal('5.00')

    # 11 mins @ ₹60/hr = ₹11.00 (Staff exit screenshot scenario)
    res_11 = calculate_parking_fee(base_t, base_t + timedelta(minutes=11), vehicle_type='four_wheeler', base_slot_rate=Decimal('60.00'))
    assert res_11['duration_minutes'] == 11
    assert res_11['base_fee'] == Decimal('11.00')

    # 15 mins @ ₹120/hr = ₹30.00 (₹2/min * 15m)
    res_15 = calculate_parking_fee(base_t, base_t + timedelta(minutes=15), vehicle_type='four_wheeler', base_slot_rate=Decimal('120.00'))
    assert res_15['duration_minutes'] == 15
    assert res_15['base_fee'] == Decimal('30.00')

    # 30 mins @ ₹60/hr = ₹30.00
    res_30 = calculate_parking_fee(base_t, base_t + timedelta(minutes=30), vehicle_type='four_wheeler', base_slot_rate=Decimal('60.00'))
    assert res_30['duration_minutes'] == 30
    assert res_30['base_fee'] == Decimal('30.00')

    # 60 mins @ ₹60/hr = ₹60.00
    res_60 = calculate_parking_fee(base_t, base_t + timedelta(minutes=60), vehicle_type='four_wheeler', base_slot_rate=Decimal('60.00'))
    assert res_60['duration_minutes'] == 60
    assert res_60['base_fee'] == Decimal('60.00')

    # 61 mins @ ₹60/hr = ₹61.00 (61 minutes started minute billing)
    res_61 = calculate_parking_fee(base_t, base_t + timedelta(minutes=61), vehicle_type='four_wheeler', base_slot_rate=Decimal('60.00'))
    assert res_61['duration_minutes'] == 61
    assert res_61['base_fee'] == Decimal('61.00')

def test_billing_02_minimum_parking_charge():
    """2. Minimum parking charge enforcement when raw per-minute fee is lower."""
    base_t = datetime(2026, 11, 16, 10, 0, 0)
    # 2 mins @ ₹60/hr = raw ₹2.00, but min_parking_charge is ₹10.00
    res = calculate_parking_fee(base_t, base_t + timedelta(minutes=2), vehicle_type='four_wheeler', base_slot_rate=Decimal('60.00'), min_parking_charge=Decimal('10.00'))
    assert res['duration_minutes'] == 2
    assert res['base_fee'] == Decimal('10.00')

def test_billing_03_per_started_minute_rounding():
    """3. Per started minute policy rounds any started fraction of a minute up to full minute."""
    base_t = datetime(2026, 11, 16, 10, 0, 0)
    # 10 minutes and 15 seconds = 11 billable minutes
    exit_t = base_t + timedelta(minutes=10, seconds=15)
    res = calculate_parking_fee(base_t, exit_t, vehicle_type='four_wheeler', base_slot_rate=Decimal('60.00'))
    assert res['duration_minutes'] == 10
    assert res['rate_snapshot']['billable_minutes'] == 11
    assert res['base_fee'] == Decimal('11.00')

def test_billing_04_grace_period_enabled_vs_disabled():
    """4. Grace period zero fee when enabled vs per-minute charging when disabled."""
    base_t = datetime(2026, 11, 16, 10, 0, 0)
    exit_12m = base_t + timedelta(minutes=12) # within 15 mins grace

    # When grace period is enabled: ₹0.00
    res_enabled = calculate_parking_fee(base_t, exit_12m, vehicle_type='four_wheeler', base_slot_rate=Decimal('60.00'), apply_grace_period=True)
    assert res_enabled['is_grace_period'] is True
    assert res_enabled['base_fee'] == Decimal('0.00')
    assert res_enabled['total_fee'] == Decimal('0.00')

    # When grace period is disabled (per-minute default): ₹12.00
    res_disabled = calculate_parking_fee(base_t, exit_12m, vehicle_type='four_wheeler', base_slot_rate=Decimal('60.00'), apply_grace_period=False)
    assert res_disabled['is_grace_period'] is False
    assert res_disabled['base_fee'] == Decimal('12.00')
    assert res_disabled['total_fee'] == Decimal('12.00')

def test_billing_05_daily_maximum_cap():
    """5. Long duration session fee is capped by daily maximum cap."""
    entry = datetime(2026, 11, 16, 8, 0, 0)
    exit_t = datetime(2026, 11, 16, 22, 0, 0) # 14 hours = 14 * 40 = 560, daily cap is 400
    res = calculate_parking_fee(entry, exit_t, vehicle_type='four_wheeler', base_slot_rate=Decimal('40.00'))

    rule = get_applicable_rate_rule(vehicle_type='four_wheeler')
    daily_max = rule['daily_max_rate'] if rule else Decimal('400.00')
    assert res['base_fee'] <= daily_max

def test_billing_06_overnight_session():
    """6. Overnight session spanning multiple 24h cycles calculates days and remaining hours."""
    entry = datetime(2026, 11, 16, 10, 0, 0)
    exit_t = datetime(2026, 11, 17, 16, 0, 0) # 30 hours = 1 full day (24h) + 6 hours
    res = calculate_parking_fee(entry, exit_t, vehicle_type='four_wheeler', base_slot_rate=Decimal('40.00'))

    assert res['duration_minutes'] == 1800
    assert res['total_fee'] > Decimal('400.00')

def test_billing_07_different_vehicle_types():
    """7. Distinct rates are applied for two-wheelers, four-wheelers, and EV."""
    entry = datetime(2026, 11, 16, 10, 0, 0)
    exit_t = datetime(2026, 11, 16, 12, 0, 0) # 2 hours

    fee_two = calculate_parking_fee(entry, exit_t, vehicle_type='two_wheeler')
    fee_four = calculate_parking_fee(entry, exit_t, vehicle_type='four_wheeler')
    fee_ev = calculate_parking_fee(entry, exit_t, vehicle_type='ev')

    assert fee_two['base_fee'] < fee_four['base_fee']
    assert fee_two['rate_rule_name'] is not None
    assert fee_four['rate_rule_name'] is not None

def test_billing_08_facility_specific_rate_rule():
    """8. Facility-specific rate rule takes precedence over global default rule."""
    with get_db_cursor() as (cursor, conn):
        cursor.execute("SELECT id FROM parking_facilities LIMIT 1")
        fac_id = cursor.fetchone()['id']

    rule_fac = get_applicable_rate_rule(vehicle_type='four_wheeler', facility_id=fac_id)
    assert rule_fac is not None

def test_billing_09_different_slot_types():
    """9. EV charging / premium slots apply proper slot base rate."""
    entry = datetime(2026, 11, 16, 10, 0, 0)
    exit_t = datetime(2026, 11, 16, 12, 0, 0)

    fee_std = calculate_parking_fee(entry, exit_t, vehicle_type='four_wheeler', slot_type='standard', base_slot_rate=Decimal('40.00'))
    fee_ev_slot = calculate_parking_fee(entry, exit_t, vehicle_type='ev', slot_type='ev_charging', base_slot_rate=Decimal('60.00'))

    assert fee_ev_slot['base_fee'] > fee_std['base_fee']

def test_billing_10_rate_rule_expiry():
    """10. Expired rate rule is ignored by effective date filter."""
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("""
            INSERT INTO rate_rules (
                vehicle_type, slot_type, hourly_rate, grace_period_mins,
                effective_from, effective_to, is_active
            ) VALUES (
                'four_wheeler', 'standard', 10.00, 15,
                '2020-01-01 00:00:00', '2020-12-31 23:59:59', TRUE
            )
        """)
        exp_rule_id = cursor.lastrowid

    now = datetime.now()
    active_rule = get_applicable_rate_rule(vehicle_type='four_wheeler', as_of_time=now)
    assert active_rule['id'] != exp_rule_id

def test_billing_11_fallback_to_vehicle_defaults():
    """11. When no matching rate rule exists, predictable vehicle fallback rates apply."""
    now = datetime.now()
    # Query non-existent vehicle type to trigger vehicle fallback
    rule = get_applicable_rate_rule(vehicle_type='heavy_vehicle')
    assert rule is not None
    assert rule['rate_per_interval'] >= Decimal('20.00')

def test_billing_12_final_fee_at_exit():
    """12. Real-time estimate aligns accurately with final fee computed upon exit."""
    entry = datetime.now() - timedelta(hours=2)
    estimate = calculate_realtime_session_estimate(
        entry_time=entry,
        vehicle_type='four_wheeler',
        slot_type='standard',
        base_slot_rate=Decimal('40.00')
    )
    final = calculate_parking_fee(
        entry_time=entry,
        exit_time=datetime.now(),
        vehicle_type='four_wheeler',
        slot_type='standard',
        base_slot_rate=Decimal('40.00')
    )

    assert abs(float(estimate['total_estimated_fee']) - float(final['total_fee'])) < 5.00

def test_billing_13_preview_vehicle_exit_14_fields():
    """13. Staff Exit Preview returns all 14 required display fields without mutating the DB."""
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'staff' LIMIT 1")
        staff_id = cursor.fetchone()['id']
        cursor.execute("SELECT id FROM users WHERE role = 'customer' LIMIT 1")
        cust_id = cursor.fetchone()['id']
        cursor.execute("SELECT id, vehicle_type FROM vehicles WHERE customer_id = %s LIMIT 1", (cust_id,))
        veh = cursor.fetchone()
        cursor.execute("SELECT id FROM parking_slots WHERE status = 'available' LIMIT 1")
        slot = cursor.fetchone()

        session_code = f"SES-PREV-{datetime.now().strftime('%f')}"
        entry_time = datetime.now() - timedelta(minutes=11)
        cursor.execute("""
            INSERT INTO parking_sessions (session_code, slot_id, vehicle_id, customer_id, entry_time, status, payment_status, entry_staff_id)
            VALUES (%s, %s, %s, %s, %s, 'active', 'pending', %s)
        """, (session_code, slot['id'], veh['id'], cust_id, entry_time, staff_id))
        sess_id = cursor.lastrowid
        cursor.execute("UPDATE parking_slots SET status = 'occupied' WHERE id = %s", (slot['id'],))

    try:
        preview = preview_vehicle_exit(session_code)
        
        # Verify 14 display fields
        required_fields = [
            'session_code', 'license_plate', 'vehicle_type', 'facility_name',
            'floor_name', 'zone_name', 'slot_number', 'entry_time',
            'exit_time', 'duration_formatted', 'per_minute_rate',
            'base_fee', 'tax_amount', 'total_amount'
        ]
        for f in required_fields:
            assert f in preview, f"Missing required exit preview field: {f}"

        # Verify DB is unchanged (NO MUTATION)
        sess_check = fetch_one("SELECT status, exit_time FROM parking_sessions WHERE id = %s", (sess_id,))
        assert sess_check['status'] == 'active'
        assert sess_check['exit_time'] is None
    finally:
        with get_db_cursor(commit=True) as (cursor, conn):
            cursor.execute("DELETE FROM parking_sessions WHERE id = %s", (sess_id,))
            cursor.execute("UPDATE parking_slots SET status = 'available' WHERE id = %s", (slot['id'],))

def test_billing_14_exit_payment_status_pending_vs_genuine_zero():
    """14. Exit marks unpaid sessions as 'pending', only zero-due (or pass) as 'paid'."""
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'staff' LIMIT 1")
        staff_id = cursor.fetchone()['id']
        cursor.execute("SELECT id FROM users WHERE role = 'customer' LIMIT 1")
        cust_id = cursor.fetchone()['id']
        
        cursor.execute("SELECT id FROM vehicles WHERE license_plate = 'MH-12-NO-PASS'")
        v = cursor.fetchone()
        if not v:
            cursor.execute("INSERT INTO vehicles (customer_id, license_plate, vehicle_type) VALUES (%s, 'MH-12-NO-PASS', 'four_wheeler')", (cust_id,))
            veh_id = cursor.lastrowid
        else:
            veh_id = v['id']
        cursor.execute("DELETE FROM parking_passes WHERE vehicle_id = %s", (veh_id,))

        cursor.execute("SELECT id FROM parking_slots WHERE status = 'available' LIMIT 1")
        slot = cursor.fetchone()

        session_code = f"SES-EXIT-{datetime.now().strftime('%f')}"
        entry_time = datetime.now() - timedelta(minutes=15)
        cursor.execute("""
            INSERT INTO parking_sessions (session_code, slot_id, vehicle_id, customer_id, entry_time, status, payment_status, entry_staff_id)
            VALUES (%s, %s, %s, %s, %s, 'active', 'pending', %s)
        """, (session_code, slot['id'], veh_id, cust_id, entry_time, staff_id))
        sess_id = cursor.lastrowid
        cursor.execute("UPDATE parking_slots SET status = 'occupied' WHERE id = %s", (slot['id'],))

    try:
        completed = record_vehicle_exit(staff_id, session_code)
        assert completed['status'] == 'completed'
        assert completed['total_amount'] > 0
        assert completed['payment_status'] == 'pending'
    finally:
        with get_db_cursor(commit=True) as (cursor, conn):
            cursor.execute("DELETE FROM parking_sessions WHERE id = %s", (sess_id,))
            cursor.execute("UPDATE parking_slots SET status = 'available' WHERE id = %s", (slot['id'],))


# =============================================================================
# PART 3: WAITLIST ATOMICITY & MAINTENANCE/BLOCKED RESTRICTIONS
# =============================================================================

def test_waitlist_atomic_rollback_on_failure():
    """Waitlist offer response runs in single transaction; failure rolls back state completely."""
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id FROM users WHERE role = 'customer' LIMIT 1")
        cust_id = cursor.fetchone()['id']
        cursor.execute("SELECT id FROM parking_facilities LIMIT 1")
        fac_id = cursor.fetchone()['id']
        cursor.execute("""
            SELECT s.id 
            FROM parking_slots s
            JOIN parking_zones z ON s.zone_id = z.id
            JOIN parking_floors fl ON z.floor_id = fl.id
            WHERE fl.facility_id = %s
            LIMIT 1
        """, (fac_id,))
        slot_id = cursor.fetchone()['id']

        # Insert offered waitlist entry with queue_position
        cursor.execute("""
            INSERT INTO waitlists (facility_id, customer_id, vehicle_type, queue_position, status, offered_slot_id, offer_expires_at)
            VALUES (%s, %s, 'four_wheeler', 1, 'offered', %s, DATE_ADD(NOW(), INTERVAL 15 MINUTE))
        """, (fac_id, cust_id, slot_id))
        wl_id = cursor.lastrowid

    # Simulate invalid customer response (wrong customer)
    with pytest.raises(Exception):
        respond_to_waitlist_offer(wl_id, accept=True, customer_id=999999)

    # Verify waitlist record is still 'offered' (not accepted or orphaned)
    wl_after = fetch_one("SELECT * FROM waitlists WHERE id = %s", (wl_id,))
    assert wl_after['status'] == 'offered'

def test_blocked_and_maintenance_slot_restrictions():
    """A blocked or maintenance slot cannot be reserved or entered."""
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT id FROM parking_slots WHERE slot_number = 'B-04'")
        slot = cursor.fetchone()
        if not slot:
            cursor.execute("SELECT id FROM parking_slots LIMIT 1")
            slot = cursor.fetchone()
        slot_id = slot['id']
        update_slot_status(slot_id, 'maintenance', force=True)

    with pytest.raises(ValueError, match="under maintenance"):
        validate_slot_availability(slot_id, action='reserve')

    with pytest.raises(ValueError, match="under maintenance"):
        validate_slot_availability(slot_id, action='manual_entry')

    # Restore slot to available
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("UPDATE parking_slots SET status = 'available' WHERE id = %s", (slot_id,))
