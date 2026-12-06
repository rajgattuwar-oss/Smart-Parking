from database.connection import fetch_all, fetch_one, execute_query

def get_all_facilities(active_only=True, search=None):
    """
    Get all facilities with real-time slot counts and occupancy rate.
    """
    conditions = []
    params = []

    if active_only:
        conditions.append("f.is_active = TRUE")
    if search:
        conditions.append("(f.name LIKE %s OR f.city LIKE %s OR f.address LIKE %s)")
        wildcard = f"%{search}%"
        params.extend([wildcard, wildcard, wildcard])

    where_clause = "WHERE " + " AND ".join(conditions) if conditions else ""

    query = f"""
        SELECT 
            f.id, f.name, f.code, f.address, f.city, f.state, f.postal_code, 
            f.total_floors, f.operating_hours, f.is_active, f.created_at,
            COUNT(s.id) AS total_slots,
            SUM(CASE WHEN s.status = 'available' AND s.is_active = TRUE THEN 1 ELSE 0 END) AS available_slots,
            SUM(CASE WHEN s.status = 'occupied' THEN 1 ELSE 0 END) AS occupied_slots,
            SUM(CASE WHEN s.status = 'reserved' THEN 1 ELSE 0 END) AS reserved_slots,
            SUM(CASE WHEN s.status = 'maintenance' THEN 1 ELSE 0 END) AS maintenance_slots
        FROM parking_facilities f
        LEFT JOIN parking_floors fl ON fl.facility_id = f.id
        LEFT JOIN parking_zones z ON z.floor_id = fl.id
        LEFT JOIN parking_slots s ON s.zone_id = z.id
        {where_clause}
        GROUP BY f.id
        ORDER BY f.name ASC
    """
    facilities = fetch_all(query, tuple(params))
    for f in facilities:
        total = f['total_slots'] or 0
        occupied = (f['occupied_slots'] or 0) + (f['reserved_slots'] or 0)
        f['occupancy_percentage'] = round((occupied / total * 100), 1) if total > 0 else 0.0
    return facilities

def get_facility_details(facility_id):
    """
    Get full facility hierarchy: floors -> zones -> slots.
    """
    facility = fetch_one("SELECT * FROM parking_facilities WHERE id = %s", (facility_id,))
    if not facility:
        return None

    floors = fetch_all("""
        SELECT * FROM parking_floors 
        WHERE facility_id = %s 
        ORDER BY floor_number ASC
    """, (facility_id,))

    for floor in floors:
        zones = fetch_all("""
            SELECT * FROM parking_zones 
            WHERE floor_id = %s 
            ORDER BY zone_name ASC
        """, (floor['id'],))

        for zone in zones:
            slots = fetch_all("""
                SELECT s.*,
                       rr.hourly_rate AS dynamic_rate
                FROM parking_slots s
                LEFT JOIN rate_rules rr ON rr.facility_id = %s 
                     AND rr.slot_type = s.slot_type 
                     AND (rr.vehicle_type = s.supported_vehicle_type OR rr.vehicle_type = 'four_wheeler')
                     AND rr.is_active = TRUE
                WHERE s.zone_id = %s
                ORDER BY s.slot_number ASC
            """, (facility_id, zone['id']))
            zone['slots'] = slots
        floor['zones'] = zones

    facility['floors'] = floors
    return facility

def filter_slots(facility_id, vehicle_type=None, slot_type=None, status=None, max_price=None):
    """
    Filter individual slots across a facility.
    """
    conditions = ["f.id = %s", "s.is_active = TRUE"]
    params = [facility_id]

    if vehicle_type and vehicle_type != 'any':
        conditions.append("(s.supported_vehicle_type = %s OR s.supported_vehicle_type = 'any')")
        params.append(vehicle_type)

    if slot_type and slot_type != 'any':
        conditions.append("s.slot_type = %s")
        params.append(slot_type)

    if status and status != 'any':
        conditions.append("s.status = %s")
        params.append(status)

    if max_price:
        conditions.append("s.base_hourly_rate <= %s")
        params.append(max_price)

    where_sql = " AND ".join(conditions)

    query = f"""
        SELECT 
            s.id AS slot_id, s.slot_number, s.slot_type, s.supported_vehicle_type,
            s.status, s.base_hourly_rate,
            z.id AS zone_id, z.zone_name, z.zone_type,
            fl.id AS floor_id, fl.floor_number, fl.floor_name,
            f.id AS facility_id, f.name AS facility_name
        FROM parking_slots s
        JOIN parking_zones z ON s.zone_id = z.id
        JOIN parking_floors fl ON z.floor_id = fl.id
        JOIN parking_facilities f ON fl.facility_id = f.id
        WHERE {where_sql}
        ORDER BY fl.floor_number ASC, z.zone_name ASC, s.slot_number ASC
    """
    return fetch_all(query, tuple(params))

def update_slot_status(slot_id, new_status, cursor=None, force=False):
    """
    Update slot operational status (available, reserved, occupied, maintenance, blocked).
    Safeguards: Never automatically change a blocked or maintenance slot to available
    if there are active sessions, unresolved maintenance tickets, or administrative blocks.
    """
    def _do_update(c):
        if new_status == 'available' and not force:
            # 1. Check if currently blocked
            c.execute("SELECT status FROM parking_slots WHERE id = %s", (slot_id,))
            row = c.fetchone()
            if row and row['status'] == 'blocked':
                return 'blocked'

            # 2. Check for active sessions
            c.execute("SELECT id FROM parking_sessions WHERE slot_id = %s AND status = 'active'", (slot_id,))
            if c.fetchone():
                c.execute("UPDATE parking_slots SET status = 'occupied' WHERE id = %s", (slot_id,))
                return 'occupied'

            # 3. Check for open maintenance
            c.execute("SELECT id FROM maintenance_records WHERE slot_id = %s AND status IN ('reported', 'in_progress')", (slot_id,))
            if c.fetchone():
                c.execute("UPDATE parking_slots SET status = 'maintenance' WHERE id = %s", (slot_id,))
                return 'maintenance'

        c.execute("UPDATE parking_slots SET status = %s WHERE id = %s", (new_status, slot_id))
        return new_status

    if cursor:
        return _do_update(cursor)
    else:
        from database.connection import get_db_cursor
        with get_db_cursor(commit=True) as (cur, conn):
            return _do_update(cur)

def validate_slot_availability(slot_id, action='reserve', cursor=None, customer_id=None, vehicle_id=None, 
                               start_time=None, end_time=None, vehicle_type=None):
    """
    Unified slot availability validation across booking, QR entry, manual entry, and waitlist allocation.
    Actions:
      - 'reserve': Customer advance reservation
      - 'qr_entry': QR gate entry
      - 'manual_entry': Staff manual walk-in entry
      - 'waitlist_allocate': Auto-allocation for waitlist candidate
    Returns:
      slot dictionary
    Raises:
      ValueError if the slot cannot be used for the requested action.
    """
    from datetime import datetime, timedelta

    def _validate(c):
        # 1. Fetch and lock slot with facility hierarchy
        c.execute("""
            SELECT s.*, z.floor_id, fl.facility_id, f.name AS facility_name, f.is_active AS facility_is_active
            FROM parking_slots s
            JOIN parking_zones z ON s.zone_id = z.id
            JOIN parking_floors fl ON z.floor_id = fl.id
            JOIN parking_facilities f ON fl.facility_id = f.id
            WHERE s.id = %s
            FOR UPDATE
        """, (slot_id,))
        slot = c.fetchone()
        if not slot:
            raise ValueError("Selected parking slot does not exist.")

        # 2. Facility active check
        if not slot.get('facility_is_active', True):
            raise ValueError(f"Parking facility '{slot['facility_name']}' is currently inactive.")

        # 3. Slot active check
        if not slot.get('is_active', True):
            raise ValueError(f"Parking slot #{slot['slot_number']} is currently deactivated.")

        # 4. Blocked slot check
        if slot['status'] == 'blocked':
            raise ValueError(f"Parking slot #{slot['slot_number']} is administratively blocked and unavailable.")

        # 5. Maintenance status & active ticket check
        if slot['status'] == 'maintenance':
            raise ValueError(f"Parking slot #{slot['slot_number']} is currently under maintenance.")

        c.execute("""
            SELECT id, issue_type, severity FROM maintenance_records 
            WHERE slot_id = %s AND status IN ('reported', 'in_progress')
            FOR UPDATE
        """, (slot_id,))
        open_maint = c.fetchone()
        if open_maint:
            raise ValueError(f"Parking slot #{slot['slot_number']} has active maintenance ({open_maint['issue_type']}, {open_maint['severity']}).")

        # 6. Action specific checks
        now = datetime.now()

        if action == 'manual_entry':
            if slot['status'] != 'available':
                raise ValueError(f"Selected slot {slot['slot_number']} is currently '{slot['status']}' and not available for walk-in entry.")

            # Check active session on slot
            c.execute("SELECT id, session_code FROM parking_sessions WHERE slot_id = %s AND status = 'active' FOR UPDATE", (slot_id,))
            active_sess = c.fetchone()
            if active_sess:
                raise ValueError(f"Parking slot #{slot['slot_number']} is already occupied by active session '{active_sess['session_code']}'.")

            # Check for upcoming reservation starting within 45 minutes
            upcoming_cutoff = now + timedelta(minutes=45)
            c.execute("""
                SELECT id, reservation_code, start_time FROM reservations
                WHERE slot_id = %s AND status = 'confirmed' AND start_time <= %s
                FOR UPDATE
            """, (slot_id, upcoming_cutoff))
            upcoming_res = c.fetchone()
            if upcoming_res:
                raise ValueError(f"Slot {slot['slot_number']} has an upcoming confirmed reservation ({upcoming_res['reservation_code']}) starting at {upcoming_res['start_time'].strftime('%H:%M')}.")

        elif action == 'qr_entry':
            # Check slot is not occupied by another vehicle
            c.execute("SELECT id, session_code FROM parking_sessions WHERE slot_id = %s AND status = 'active' FOR UPDATE", (slot_id,))
            active_sess = c.fetchone()
            if active_sess:
                raise ValueError(f"Parking slot #{slot['slot_number']} is already occupied by active session '{active_sess['session_code']}'.")

        elif action == 'reserve':
            if start_time and end_time:
                c.execute("""
                    SELECT id, reservation_code, start_time, end_time, status
                    FROM reservations
                    WHERE slot_id = %s
                      AND status IN ('confirmed', 'active')
                      AND NOT (end_time <= %s OR start_time >= %s)
                    FOR UPDATE
                """, (slot_id, start_time, end_time))
                conflicts = c.fetchall()
                if conflicts:
                    raise ValueError(f"The slot is already booked for the selected time window (Conflict with reservation {conflicts[0]['reservation_code']}).")

        elif action == 'waitlist_allocate':
            if slot['status'] != 'available':
                raise ValueError(f"Slot {slot['slot_number']} is not available for allocation.")
            c.execute("SELECT id FROM parking_sessions WHERE slot_id = %s AND status = 'active' FOR UPDATE", (slot_id,))
            if c.fetchone():
                raise ValueError(f"Slot {slot['slot_number']} has an active session.")

        return slot

    if cursor:
        return _validate(cursor)
    else:
        from database.connection import get_db_cursor
        with get_db_cursor(commit=False) as (cur, conn):
            return _validate(cur)
