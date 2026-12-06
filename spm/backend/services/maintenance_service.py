from datetime import datetime, timedelta
from database.connection import get_db_cursor, fetch_all, fetch_one, execute_query
from services.audit_service import log_audit
from services.notification_service import send_notification

def report_maintenance_issue(slot_id, reported_by, issue_type, description, severity='medium'):
    """
    Report an issue on a parking slot and immediately mark the slot as 'maintenance'.
    """
    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT * FROM parking_slots WHERE id = %s FOR UPDATE", (slot_id,))
        slot = cursor.fetchone()
        if not slot:
            raise ValueError("Parking slot not found.")

        cursor.execute("""
            INSERT INTO maintenance_records (
                slot_id, reported_by, issue_type, severity, description, status, reported_at
            ) VALUES (%s, %s, %s, %s, %s, 'reported', %s)
        """, (slot_id, reported_by, issue_type, severity, description, datetime.now()))
        record_id = cursor.lastrowid

        # Mark slot status as maintenance
        cursor.execute("UPDATE parking_slots SET status = 'maintenance' WHERE id = %s", (slot_id,))

    log_audit(reported_by, 'REPORT_MAINTENANCE', 'maintenance_records', record_id, {
        "slot_id": slot_id,
        "issue_type": issue_type,
        "severity": severity
    })

    # Notify administrators
    cursor_res = fetch_all("SELECT id FROM users WHERE role = 'admin'")
    for adm in cursor_res:
        send_notification(
            adm['id'],
            "New Maintenance Issue Reported",
            f"Slot #{slot['slot_number']} reported under maintenance ({issue_type}, Severity: {severity}).",
            notification_type='maintenance',
            reference_id=str(record_id)
        )

    return get_maintenance_record(record_id)

def update_maintenance_status(record_id, user_id, new_status, resolution_notes=None):
    """
    Update status of maintenance issue (reported -> in_progress -> resolved -> closed).
    When resolving/closing: carefully restore slot ONLY after checking:
    1. No active parking session currently parked in the slot (must stay 'occupied')
    2. No open maintenance issues on this slot
    3. Confirmed reservation starting soon / active (must become 'reserved')
    4. Otherwise restore to 'available' and trigger waitlist allocation.
    """
    reopened_available = False
    slot_id = None

    with get_db_cursor(commit=True) as (cursor, conn):
        cursor.execute("SELECT * FROM maintenance_records WHERE id = %s FOR UPDATE", (record_id,))
        record = cursor.fetchone()
        if not record:
            raise ValueError("Maintenance record not found.")

        now = datetime.now()
        resolved_at = now if new_status in ('resolved', 'closed') else None

        cursor.execute("""
            UPDATE maintenance_records
            SET status = %s, resolved_by = %s, resolution_notes = %s, resolved_at = %s
            WHERE id = %s
        """, (new_status, user_id, resolution_notes, resolved_at, record_id))

        # Check if slot should be restored
        if new_status in ('resolved', 'closed'):
            slot_id = record['slot_id']
            # Check if there are other open maintenance issues on this slot
            cursor.execute("""
                SELECT COUNT(*) AS open_cnt 
                FROM maintenance_records 
                WHERE slot_id = %s AND status IN ('reported', 'in_progress') AND id != %s
            """, (slot_id, record_id))
            open_count = cursor.fetchone()['open_cnt']

            if open_count == 0:
                # 1. Check if an active session is currently parked on this slot
                cursor.execute("""
                    SELECT id, session_code FROM parking_sessions
                    WHERE slot_id = %s AND status = 'active'
                """, (slot_id,))
                active_sess = cursor.fetchone()

                if active_sess:
                    new_slot_status = 'occupied'
                else:
                    # 2. Check if there is an active reservation starting soon (next 30 mins)
                    soon_window = now + timedelta(minutes=30)
                    cursor.execute("""
                        SELECT id, reservation_code FROM reservations 
                        WHERE slot_id = %s AND status = 'confirmed' AND start_time <= %s AND end_time > %s
                    """, (slot_id, soon_window, now))
                    active_res = cursor.fetchone()

                    if active_res:
                        new_slot_status = 'reserved'
                    else:
                        new_slot_status = 'available'
                        reopened_available = True

                cursor.execute("UPDATE parking_slots SET status = %s WHERE id = %s", (new_slot_status, slot_id))

    if reopened_available and slot_id:
        from services.waitlist_service import trigger_waitlist_allocation
        trigger_waitlist_allocation(slot_id)

    log_audit(user_id, 'UPDATE_MAINTENANCE', 'maintenance_records', record_id, {
        "status": new_status,
        "resolution_notes": resolution_notes
    })

    return get_maintenance_record(record_id)

def get_maintenance_record(record_id):
    query = """
        SELECT 
            m.*,
            s.slot_number, s.slot_type,
            z.zone_name, fl.floor_name,
            f.id AS facility_id, f.name AS facility_name,
            rep.full_name AS reported_by_name,
            res.full_name AS resolved_by_name
        FROM maintenance_records m
        JOIN parking_slots s ON m.slot_id = s.id
        JOIN parking_zones z ON s.zone_id = z.id
        JOIN parking_floors fl ON z.floor_id = fl.id
        JOIN parking_facilities f ON fl.facility_id = f.id
        JOIN users rep ON m.reported_by = rep.id
        LEFT JOIN users res ON m.resolved_by = res.id
        WHERE m.id = %s
    """
    return fetch_one(query, (record_id,))

def list_maintenance_records(status=None, facility_id=None):
    conditions = []
    params = []
    if status and status != 'all':
        conditions.append("m.status = %s")
        params.append(status)
    if facility_id:
        conditions.append("f.id = %s")
        params.append(facility_id)

    where_sql = ("WHERE " + " AND ".join(conditions)) if conditions else ""
    query = f"""
        SELECT 
            m.*,
            s.slot_number, s.slot_type,
            z.zone_name, fl.floor_name,
            f.id AS facility_id, f.name AS facility_name,
            rep.full_name AS reported_by_name,
            res.full_name AS resolved_by_name
        FROM maintenance_records m
        JOIN parking_slots s ON m.slot_id = s.id
        JOIN parking_zones z ON s.zone_id = z.id
        JOIN parking_floors fl ON z.floor_id = fl.id
        JOIN parking_facilities f ON fl.facility_id = f.id
        JOIN users rep ON m.reported_by = rep.id
        LEFT JOIN users res ON m.resolved_by = res.id
        {where_sql}
        ORDER BY m.reported_at DESC
    """
    return fetch_all(query, tuple(params))
