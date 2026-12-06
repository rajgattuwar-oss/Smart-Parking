import time
import threading
import logging
from datetime import datetime, timedelta
from database.connection import get_db_cursor, fetch_all
from services.audit_service import log_audit
from services.notification_service import send_notification
from services.waitlist_service import trigger_waitlist_allocation
from config import Config

logger = logging.getLogger(__name__)

def run_expiration_check():
    """
    Scans for:
    1. Unclaimed reservations past their grace period -> mark expired & release slot.
    2. Expired waitlist offers -> mark expired, release slot, & re-allocate.
    """
    now = datetime.now()
    # 1. Check expired reservations
    # Rule: If reservation is still 'confirmed' and current time > start_time + grace_period (e.g. 30 mins)
    grace_mins = Config.AUTO_CANCEL_GRACE_PERIOD_MINUTES or 30
    cutoff_time = now - timedelta(minutes=grace_mins)

    released_slots = []
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("""
            SELECT r.id, r.reservation_code, r.customer_id, r.slot_id, r.start_time,
                   s.slot_number, f.name AS facility_name
            FROM reservations r
            JOIN parking_slots s ON r.slot_id = s.id
            JOIN parking_zones z ON s.zone_id = z.id
            JOIN parking_floors fl ON z.floor_id = fl.id
            JOIN parking_facilities f ON fl.facility_id = f.id
            WHERE r.status = 'confirmed' AND r.start_time <= %s
            FOR UPDATE
        """, (cutoff_time,))
        expired_reservations = cursor.fetchall()

        for res in expired_reservations:
            cursor.execute("UPDATE reservations SET status = 'expired' WHERE id = %s", (res['id'],))
            # Check slot: if status is 'reserved', release it to 'available'
            cursor.execute("SELECT status FROM parking_slots WHERE id = %s", (res['slot_id'],))
            slot_row = cursor.fetchone()
            if slot_row and slot_row['status'] == 'reserved':
                cursor.execute("UPDATE parking_slots SET status = 'available' WHERE id = %s", (res['slot_id'],))
                released_slots.append(res['slot_id'])

            send_notification(
                res['customer_id'],
                "Reservation Expired",
                f"Your reservation {res['reservation_code']} for slot {res['slot_number']} at {res['facility_name']} has expired due to no vehicle entry within the grace period.",
                notification_type='expiration',
                reference_id=res['reservation_code']
            )
            log_audit(res['customer_id'], 'AUTO_EXPIRE_RESERVATION', 'reservations', res['id'], {
                "reservation_code": res['reservation_code']
            })

    # Trigger waitlist allocation for any slots that were released
    for slot_id in released_slots:
        trigger_waitlist_allocation(slot_id)

    # 2. Check expired waitlist offers
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("""
            SELECT id, customer_id, offered_slot_id, facility_id
            FROM waitlists
            WHERE status = 'offered' AND offer_expires_at <= %s
            FOR UPDATE
        """, (now,))
        expired_offers = cursor.fetchall()

        for off in expired_offers:
            cursor.execute("UPDATE waitlists SET status = 'expired' WHERE id = %s", (off['id'],))
            slot_id = off['offered_slot_id']
            cursor.execute("UPDATE parking_slots SET status = 'available' WHERE id = %s", (slot_id,))
            released_slots.append(slot_id)

            send_notification(
                off['customer_id'],
                "Waitlist Offer Expired",
                "Your offered parking slot has expired as the response window elapsed.",
                notification_type='waitlist',
                reference_id=str(off['id'])
            )

    for slot_id in set(released_slots):
        trigger_waitlist_allocation(slot_id)

class BackgroundScheduler:
    """
    Background worker thread running expiration checks periodically.
    Guards against duplicate workers in Flask reloaders.
    """
    _instance = None
    _running = False

    @classmethod
    def start(cls, interval_seconds=60):
        if cls._running:
            return
        cls._running = True

        def _worker():
            while cls._running:
                try:
                    run_expiration_check()
                except Exception as e:
                    logger.error(f"Error in background expiration check: {e}")
                time.sleep(interval_seconds)

        thread = threading.Thread(target=_worker, daemon=True, name="SmartParkExpirationWorker")
        thread.start()
        logger.info(f"Background expiration scheduler started (interval: {interval_seconds}s).")

    @classmethod
    def stop(cls):
        cls._running = False
