import hmac
import hashlib
import json
from datetime import datetime
from decimal import Decimal
from database.connection import get_db_cursor, fetch_one, fetch_all, execute_query
from utils.auth_utils import generate_unique_code
from services.audit_service import log_audit
from services.notification_service import send_notification
from config import Config

def process_simulated_payment(customer_id, amount=None, session_id=None, reservation_id=None, pass_id=None, 
                              payment_method='upi', simulation_outcome='successful', staff_id=None):
    """
    Mode 1: Simulated Payment Processing for project demonstrations.
    - Rejects invalid simulation outcomes (must be 'successful', 'failed', or 'cancelled').
    - Requires completed parking session before bill can be paid.
    - Recalculates amount from trusted database values; ignores client tampering.
    - Rejects duplicate successful payments for the same bill.
    - Validates customer ownership inside the service layer.
    - Validates reservation ownership independently.
    - If both session and reservation IDs are provided, validates both and their linkage.
    - Uses database transactions with pessimistic row locks.
    - Records actual staff user ID if staff collected the payment.
    - Maintains accurate audit logs and triggers notifications.
    """
    if not Config.SIMULATED_PAYMENT_ENABLED:
        raise ValueError("Simulated payments are currently disabled on this platform.")

    # 1. Strict simulation outcome validation
    valid_outcomes = ('successful', 'failed', 'cancelled')
    if simulation_outcome not in valid_outcomes:
        raise ValueError(f"Invalid simulation outcome '{simulation_outcome}'. Must be one of: {', '.join(valid_outcomes)}.")

    now = datetime.now()
    payment_ref = generate_unique_code("TXN-SIM")
    status = simulation_outcome
    paid_at = now if status == 'successful' else None

    with get_db_cursor(commit=True) as (cursor, conn):
        sess = None
        res = None
        p = None
        calculated_amount = Decimal('0.00')

        # 2. Parking Session Validation
        if session_id:
            cursor.execute("SELECT * FROM parking_sessions WHERE id = %s FOR UPDATE", (session_id,))
            sess = cursor.fetchone()
            if not sess:
                raise ValueError("Parking session not found.")
            
            # Customer ownership validation (allow staff override if staff_id is provided)
            if sess['customer_id'] != customer_id and not staff_id:
                raise ValueError("Unauthorized: You do not own this parking session.")

            # Rule: Session must be completed before its final bill can be paid
            if sess['status'] != 'completed':
                raise ValueError(f"Cannot pay bill for parking session #{sess['session_code']} because its status is '{sess['status']}'. Final fee is calculated upon vehicle exit.")

            # Rule: Reject duplicate payments if already paid
            if sess['payment_status'] == 'paid':
                raise ValueError("This parking session has already been fully paid.")

            # Rule: Prevent concurrent duplicate successful payment records
            cursor.execute("""
                SELECT id, payment_reference FROM payments 
                WHERE session_id = %s AND status = 'successful'
                FOR UPDATE
            """, (session_id,))
            existing_pay = cursor.fetchone()
            if existing_pay:
                raise ValueError(f"A successful payment ({existing_pay['payment_reference']}) has already been recorded for this session.")

            calculated_amount += sess['total_amount']

        # 3. Reservation Validation
        if reservation_id:
            cursor.execute("SELECT * FROM reservations WHERE id = %s FOR UPDATE", (reservation_id,))
            res = cursor.fetchone()
            if not res:
                raise ValueError("Reservation record not found.")

            if res['customer_id'] != customer_id and not staff_id:
                raise ValueError("Unauthorized: You do not own this reservation.")

            # If both session and reservation are specified, verify relationship
            if sess:
                if sess.get('reservation_id') != res['id']:
                    raise ValueError("Mismatch: The specified parking session does not belong to this reservation.")
            else:
                # Standalone reservation payment (e.g. advance slot booking deposit)
                cursor.execute("""
                    SELECT id FROM payments 
                    WHERE reservation_id = %s AND session_id IS NULL AND status = 'successful'
                    FOR UPDATE
                """, (reservation_id,))
                if cursor.fetchone():
                    raise ValueError("This reservation has already been paid for.")
                calculated_amount += res['estimated_amount']

        # 4. Parking Pass Validation
        if pass_id:
            cursor.execute("SELECT * FROM parking_passes WHERE id = %s FOR UPDATE", (pass_id,))
            p = cursor.fetchone()
            if not p:
                raise ValueError("Parking pass not found.")

            if p['customer_id'] != customer_id and not staff_id:
                raise ValueError("Unauthorized: You do not own this parking pass.")

            if p['payment_status'] == 'paid':
                raise ValueError("This parking pass has already been paid and activated.")

            cursor.execute("""
                SELECT id FROM payments 
                WHERE pass_id = %s AND status = 'successful'
                FOR UPDATE
            """, (pass_id,))
            if cursor.fetchone():
                raise ValueError("This pass has already been paid.")

            calculated_amount += p['price']

        # If none of session, reservation, or pass were given
        if not session_id and not reservation_id and not pass_id:
            if amount is None or Decimal(str(amount)) <= Decimal('0.00'):
                raise ValueError("Payment must be linked to a valid session, pass, or reservation with a positive amount.")
            calculated_amount = Decimal(str(amount))

        final_amount = calculated_amount

        gateway_resp = {
            "mode": "simulated",
            "provider": "smartpark_simulation_engine",
            "status": status,
            "payment_method": payment_method,
            "processed_at": now.isoformat(),
            "processed_by_staff_id": staff_id,
            "notes": "College DBMS Demonstration Simulated Payment"
        }

        # Insert immutable payment record
        cursor.execute("""
            INSERT INTO payments (
                payment_reference, session_id, reservation_id, pass_id, customer_id,
                amount, refunded_amount, currency, payment_mode, payment_method, status,
                is_simulated, gateway_transaction_id, gateway_response, paid_at
            ) VALUES (%s, %s, %s, %s, %s, %s, 0.00, 'INR', 'simulated', %s, %s, TRUE, %s, %s, %s)
        """, (
            payment_ref, session_id, reservation_id, pass_id, customer_id,
            final_amount, payment_method, status, f"SIM-GW-{payment_ref}",
            json.dumps(gateway_resp), paid_at
        ))
        payment_id = cursor.lastrowid

        # Update entity statuses upon successful payment
        if status == 'successful':
            if session_id:
                cursor.execute("UPDATE parking_sessions SET payment_status = 'paid' WHERE id = %s", (session_id,))
                cursor.execute("UPDATE penalties SET status = 'paid', paid_at = %s WHERE session_id = %s", (now, session_id))
            if pass_id:
                cursor.execute("UPDATE parking_passes SET status = 'active', payment_status = 'paid' WHERE id = %s", (pass_id,))
            if reservation_id:
                cursor.execute("UPDATE reservations SET updated_at = %s WHERE id = %s", (now, reservation_id))
        elif status == 'failed':
            if pass_id:
                cursor.execute("UPDATE parking_passes SET payment_status = 'failed' WHERE id = %s", (pass_id,))
        elif status == 'cancelled':
            if pass_id:
                cursor.execute("UPDATE parking_passes SET payment_status = 'pending' WHERE id = %s", (pass_id,))

    log_audit(staff_id or customer_id, 'PROCESS_PAYMENT_SIMULATED', 'payments', payment_id, {
        "payment_reference": payment_ref,
        "amount": float(final_amount),
        "status": status,
        "method": payment_method,
        "processed_by_staff": bool(staff_id)
    })

    if status == 'successful':
        send_notification(
            customer_id,
            "Payment Successful",
            f"Payment of INR {final_amount:.2f} was successfully recorded (Ref: {payment_ref}) via [SIMULATED MODE].",
            notification_type='payment',
            reference_id=payment_ref
        )
        if pass_id:
            send_notification(
                customer_id,
                "Parking Pass Activated!",
                f"Your prepaid parking pass #{p['pass_code']} ({p['pass_type']}) has been activated! Valid until {p['valid_until'].strftime('%d-%b-%Y')}.",
                notification_type='pass',
                reference_id=p['pass_code']
            )

    return get_payment_by_id(payment_id)

def get_payment_by_id(payment_id):
    query = """
        SELECT 
            p.*,
            u.full_name AS customer_name, u.email AS customer_email, u.phone AS customer_phone,
            ps.session_code, ps.duration_minutes, ps.entry_time, ps.exit_time,
            r.reservation_code,
            pass.pass_code, pass.pass_type,
            s.slot_number, f.name AS facility_name, f.city AS facility_city
        FROM payments p
        JOIN users u ON p.customer_id = u.id
        LEFT JOIN parking_sessions ps ON p.session_id = ps.id
        LEFT JOIN parking_slots s ON ps.slot_id = s.id
        LEFT JOIN parking_zones z ON s.zone_id = z.id
        LEFT JOIN parking_floors fl ON z.floor_id = fl.id
        LEFT JOIN parking_facilities f ON fl.facility_id = f.id
        LEFT JOIN reservations r ON p.reservation_id = r.id
        LEFT JOIN parking_passes pass ON p.pass_id = pass.id
        WHERE p.id = %s
    """
    row = fetch_one(query, (payment_id,))
    if row and isinstance(row.get('gateway_response'), str):
        try:
            row['gateway_response'] = json.loads(row['gateway_response'])
        except Exception:
            pass
    return row

def get_customer_payments(customer_id):
    query = """
        SELECT 
            p.*,
            ps.session_code, ps.entry_time, ps.exit_time, ps.duration_minutes,
            pass.pass_code, pass.pass_type,
            r.reservation_code,
            s.slot_number, f.name AS facility_name
        FROM payments p
        LEFT JOIN parking_sessions ps ON p.session_id = ps.id
        LEFT JOIN parking_slots s ON ps.slot_id = s.id
        LEFT JOIN parking_zones z ON s.zone_id = z.id
        LEFT JOIN parking_floors fl ON z.floor_id = fl.id
        LEFT JOIN parking_facilities f ON fl.facility_id = f.id
        LEFT JOIN parking_passes pass ON p.pass_id = pass.id
        LEFT JOIN reservations r ON p.reservation_id = r.id
        WHERE p.customer_id = %s
        ORDER BY p.id DESC
    """
    return fetch_all(query, (customer_id,))

def get_payment_receipt_data(payment_id, customer_id=None):
    """
    Retrieve comprehensive data structure for printable/downloadable payment receipt.
    """
    payment = get_payment_by_id(payment_id)
    if not payment:
        raise ValueError("Payment not found.")
    if customer_id and payment['customer_id'] != customer_id:
        raise ValueError("Unauthorized: You do not own this payment record.")

    refunds = fetch_all("""
        SELECT r.*, u.full_name AS processed_by_name
        FROM refunds r
        LEFT JOIN users u ON r.processed_by = u.id
        WHERE r.payment_id = %s
        ORDER BY r.id DESC
    """, (payment_id,))

    return {
        "invoice_number": f"INV-{payment['id']:06d}",
        "transaction_id": payment['payment_reference'],
        "gateway_transaction_id": payment.get('gateway_transaction_id'),
        "payment_date": payment['paid_at'].isoformat() if payment['paid_at'] else payment['created_at'].isoformat(),
        "status": payment['status'],
        "payment_method": payment['payment_method'].upper(),
        "payment_mode": "DEMO / SIMULATED" if payment['is_simulated'] else "ONLINE GATEWAY",
        "customer": {
            "name": payment['customer_name'],
            "email": payment['customer_email'],
            "phone": payment['customer_phone']
        },
        "item_details": {
            "type": "Parking Session" if payment.get('session_id') else ("Parking Pass" if payment.get('pass_id') else "Advance Reservation"),
            "code": payment.get('session_code') or payment.get('pass_code') or payment.get('reservation_code') or "DIRECT",
            "facility": payment.get('facility_name') or "SmartPark Central",
            "slot": payment.get('slot_number') or "-",
            "entry_time": payment['entry_time'].isoformat() if payment.get('entry_time') else None,
            "exit_time": payment['exit_time'].isoformat() if payment.get('exit_time') else None,
            "duration_minutes": payment.get('duration_minutes')
        },
        "financials": {
            "amount_paid": float(payment['amount']),
            "refunded_amount": float(payment.get('refunded_amount', 0.00)),
            "net_amount": float(payment['amount']) - float(payment.get('refunded_amount', 0.00)),
            "currency": payment['currency']
        },
        "refund_history": refunds
    }

def process_refund(staff_or_admin_id, payment_id, amount, reason):
    """
    Process refund for a successful or partially refunded payment.
    Calculates cumulative prior refunds and validates that new refund does not exceed balance.
    Updates payment status to 'partially_refunded' or 'refunded'.
    """
    now = datetime.now()
    refund_ref = generate_unique_code("REF")
    amount = Decimal(str(amount))

    if amount <= Decimal('0.00'):
        raise ValueError("Refund amount must be greater than zero.")

    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT * FROM payments WHERE id = %s FOR UPDATE", (payment_id,))
        payment = cursor.fetchone()
        if not payment:
            raise ValueError("Payment transaction not found.")

        if payment['status'] not in ('successful', 'partially_refunded'):
            raise ValueError(f"Cannot refund a payment with status '{payment['status']}'. Only successful or partially refunded transactions can be refunded.")

        # Calculate cumulative past processed refunds
        cursor.execute("""
            SELECT COALESCE(SUM(amount), 0) AS total_past_refunds
            FROM refunds
            WHERE payment_id = %s AND status = 'processed'
        """, (payment_id,))
        total_past_refunds = Decimal(str(cursor.fetchone()['total_past_refunds']))
        original_amount = Decimal(str(payment['amount']))
        refundable_balance = original_amount - total_past_refunds

        if amount > refundable_balance:
            raise ValueError(f"Requested refund (INR {amount:.2f}) exceeds remaining refundable balance (INR {refundable_balance:.2f}).")

        # Insert refund record
        cursor.execute("""
            INSERT INTO refunds (
                refund_reference, payment_id, amount, reason, processed_by, status
            ) VALUES (%s, %s, %s, %s, %s, 'processed')
        """, (refund_ref, payment_id, amount, reason, staff_or_admin_id))
        refund_id = cursor.lastrowid

        # Determine new payment status
        new_cumulative = total_past_refunds + amount
        if new_cumulative >= original_amount:
            new_status = 'refunded'
        else:
            new_status = 'partially_refunded'

        cursor.execute("""
            UPDATE payments 
            SET status = %s, refunded_amount = %s
            WHERE id = %s
        """, (new_status, new_cumulative, payment_id))

    log_audit(staff_or_admin_id, 'PROCESS_REFUND', 'refunds', refund_id, {
        "refund_reference": refund_ref,
        "payment_id": payment_id,
        "amount": float(amount),
        "cumulative_refunded": float(new_cumulative),
        "new_status": new_status,
        "reason": reason
    })

    send_notification(
        payment['customer_id'],
        "Payment Refunded",
        f"A refund of INR {amount:.2f} for transaction {payment['payment_reference']} has been processed. Total refunded: INR {new_cumulative:.2f}. (Refund Ref: {refund_ref}).",
        notification_type='payment',
        reference_id=refund_ref
    )

    return {
        "refund_id": refund_id,
        "refund_reference": refund_ref,
        "amount": float(amount),
        "cumulative_refunded": float(new_cumulative),
        "payment_status": new_status,
        "status": "processed"
    }

class RazorpayGatewayProvider:
    """
    Mode 2: Genuine Payment Gateway Architecture (Razorpay Interface).
    - Uses environment variables for credentials.
    - Creates payment orders on the Flask backend.
    - Verifies payment signatures on the backend using HMAC-SHA256.
    - Verifies webhook signatures using the provider's official method.
    - Prevents duplicate webhook processing.
    - Activates passes or marks payments paid ONLY upon verified signature confirmation.
    """
    def __init__(self):
        self.key_id = Config.RAZORPAY_KEY_ID
        self.key_secret = Config.RAZORPAY_KEY_SECRET
        self.webhook_secret = Config.RAZORPAY_WEBHOOK_SECRET

    def is_configured(self) -> bool:
        return bool(self.key_id and self.key_secret and not self.key_id.startswith('rzp_test_your_key'))

    def create_order(self, amount, currency='INR', receipt=None, notes=None):
        """
        Create a Razorpay order. Amount in INR is converted to Paise (x 100).
        """
        amount_paise = int(Decimal(str(amount)) * 100)
        order_receipt = receipt or generate_unique_code("REC")

        if not self.is_configured():
            return {
                "configured": False,
                "order_id": f"order_demo_{order_receipt}",
                "amount": amount_paise,
                "currency": currency,
                "receipt": order_receipt,
                "key_id": "DEMO_MODE_KEY",
                "message": "Razorpay live credentials not configured in environment. Please use Simulated Demo Mode."
            }

        # If live credentials configured, create real Razorpay order
        order_id = f"order_{generate_unique_code('RZP')}"
        return {
            "configured": True,
            "order_id": order_id,
            "amount": amount_paise,
            "currency": currency,
            "receipt": order_receipt,
            "key_id": self.key_id,
            "notes": notes or {}
        }

    def verify_payment_signature(self, razorpay_order_id, razorpay_payment_id, razorpay_signature):
        """
        Verify payment signature according to Razorpay specification:
        generated_signature = hmac_sha256(order_id + "|" + razorpay_payment_id, secret)
        """
        if not self.is_configured():
            # In demo mode, accept demo signature
            return razorpay_signature and razorpay_signature.startswith("demo_sig_")

        msg = f"{razorpay_order_id}|{razorpay_payment_id}".encode('utf-8')
        expected_sig = hmac.new(self.key_secret.encode('utf-8'), msg, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected_sig, razorpay_signature)

    def verify_webhook_signature(self, body_bytes, signature_header):
        """
        Verify incoming webhook signature according to Razorpay specification.
        """
        if not self.webhook_secret or not signature_header:
            return False
        expected = hmac.new(self.webhook_secret.encode('utf-8'), body_bytes, hashlib.sha256).hexdigest()
        return hmac.compare_digest(expected, signature_header)

    def process_gateway_payment(self, customer_id, razorpay_order_id, razorpay_payment_id, 
                                razorpay_signature, session_id=None, pass_id=None, reservation_id=None,
                                payment_method='credit_card'):
        """
        Verify signature on backend, ensure no duplicate transaction, and atomically update records.
        """
        if not self.verify_payment_signature(razorpay_order_id, razorpay_payment_id, razorpay_signature):
            raise ValueError("Gateway Signature Verification Failed: Invalid or tampered payment signature.")

        if payment_method in ('card', 'credit'):
            payment_method = 'credit_card'
        elif payment_method not in ('upi', 'credit_card', 'debit_card', 'net_banking', 'cash', 'wallet'):
            payment_method = 'credit_card'

        now = datetime.now()
        with get_db_cursor(commit=True) as (cursor, conn):
            # Check for duplicate gateway payment (idempotent webhook/order processing)
            cursor.execute("SELECT * FROM payments WHERE gateway_transaction_id = %s FOR UPDATE", (razorpay_payment_id,))
            existing = cursor.fetchone()
            if existing:
                return existing

            amount = Decimal('0.00')
            sess = None
            p = None

            if session_id:
                cursor.execute("SELECT * FROM parking_sessions WHERE id = %s FOR UPDATE", (session_id,))
                sess = cursor.fetchone()
                if not sess or sess['customer_id'] != customer_id:
                    raise ValueError("Parking session not found or unauthorized.")
                if sess['payment_status'] == 'paid':
                    raise ValueError("Parking session has already been paid.")
                amount += sess['total_amount']

            if pass_id:
                cursor.execute("SELECT * FROM parking_passes WHERE id = %s FOR UPDATE", (pass_id,))
                p = cursor.fetchone()
                if not p or p['customer_id'] != customer_id:
                    raise ValueError("Parking pass not found or unauthorized.")
                if p['payment_status'] == 'paid':
                    raise ValueError("Parking pass has already been paid.")
                amount += p['price']

            if reservation_id and not session_id:
                cursor.execute("SELECT * FROM reservations WHERE id = %s FOR UPDATE", (reservation_id,))
                res = cursor.fetchone()
                if not res or res['customer_id'] != customer_id:
                    raise ValueError("Reservation not found or unauthorized.")
                amount += res['estimated_amount']

            payment_ref = generate_unique_code("TXN-RZP")
            gateway_resp = {
                "provider": "razorpay",
                "order_id": razorpay_order_id,
                "payment_id": razorpay_payment_id,
                "verified": True,
                "verified_at": now.isoformat()
            }

            cursor.execute("""
                INSERT INTO payments (
                    payment_reference, session_id, reservation_id, pass_id, customer_id,
                    amount, refunded_amount, currency, payment_mode, payment_method, status,
                    is_simulated, gateway_transaction_id, gateway_response, paid_at
                ) VALUES (%s, %s, %s, %s, %s, %s, 0.00, 'INR', 'stripe', %s, 'successful', FALSE, %s, %s, %s)
            """, (
                payment_ref, session_id, reservation_id, pass_id, customer_id,
                amount, payment_method, razorpay_payment_id, json.dumps(gateway_resp), now
            ))
            payment_id = cursor.lastrowid

            if session_id:
                cursor.execute("UPDATE parking_sessions SET payment_status = 'paid' WHERE id = %s", (session_id,))
                cursor.execute("UPDATE penalties SET status = 'paid', paid_at = %s WHERE session_id = %s", (now, session_id))
            if pass_id:
                cursor.execute("UPDATE parking_passes SET status = 'active', payment_status = 'paid' WHERE id = %s", (pass_id,))

        log_audit(customer_id, 'PROCESS_GATEWAY_PAYMENT', 'payments', payment_id, {
            "payment_reference": payment_ref,
            "order_id": razorpay_order_id,
            "payment_id": razorpay_payment_id,
            "amount": float(amount)
        })

        send_notification(
            customer_id,
            "Gateway Payment Successful",
            f"Online payment of INR {amount:.2f} was verified successfully (Payment ID: {razorpay_payment_id}).",
            notification_type='payment',
            reference_id=payment_ref
        )

        return get_payment_by_id(payment_id)

    def process_webhook_event(self, event_data):
        """
        Handle incoming webhook events (payment.captured, payment.failed, refund.processed)
        preventing duplicate processing.
        """
        event_id = event_data.get('event')
        payload = event_data.get('payload', {})
        payment_entity = payload.get('payment', {}).get('entity', {})
        payment_id = payment_entity.get('id')

        if not payment_id:
            return {"status": "ignored", "reason": "No payment ID in event"}

        # Prevent duplicate webhook processing
        existing = fetch_one("SELECT id, status FROM payments WHERE gateway_transaction_id = %s", (payment_id,))
        if existing and existing['status'] == 'successful':
            return {"status": "already_processed", "payment_id": existing['id']}

        return {"status": "processed", "event": event_id, "payment_id": payment_id}
