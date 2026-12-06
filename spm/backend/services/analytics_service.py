from database.connection import fetch_one, fetch_all

def get_admin_dashboard_stats():
    """
    Compute real-time summary statistics strictly from live MySQL data.
    """
    # 1. User counts
    users_stats = fetch_one("""
        SELECT 
            SUM(CASE WHEN role = 'customer' THEN 1 ELSE 0 END) AS total_customers,
            SUM(CASE WHEN role = 'staff' THEN 1 ELSE 0 END) AS total_staff,
            SUM(CASE WHEN role = 'admin' THEN 1 ELSE 0 END) AS total_admins
        FROM users
    """) or {}

    # 2. Facility & Slot counts
    slot_stats = fetch_one("""
        SELECT 
            COUNT(s.id) AS total_slots,
            SUM(CASE WHEN s.status = 'available' AND s.is_active = TRUE THEN 1 ELSE 0 END) AS available_slots,
            SUM(CASE WHEN s.status = 'occupied' THEN 1 ELSE 0 END) AS occupied_slots,
            SUM(CASE WHEN s.status = 'reserved' THEN 1 ELSE 0 END) AS reserved_slots,
            SUM(CASE WHEN s.status = 'maintenance' THEN 1 ELSE 0 END) AS maintenance_slots
        FROM parking_slots s
    """) or {}

    facility_count = fetch_one("SELECT COUNT(*) AS total_facilities FROM parking_facilities WHERE is_active = TRUE") or {}

    # 3. Reservation counts
    res_stats = fetch_one("""
        SELECT 
            COUNT(*) AS total_reservations,
            SUM(CASE WHEN status = 'confirmed' THEN 1 ELSE 0 END) AS confirmed_reservations,
            SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END) AS active_reservations,
            SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed_reservations,
            SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled_reservations,
            SUM(CASE WHEN status = 'expired' THEN 1 ELSE 0 END) AS expired_reservations
        FROM reservations
    """) or {}

    # 4. Session counts
    session_stats = fetch_one("""
        SELECT 
            COUNT(*) AS total_sessions,
            SUM(CASE WHEN status = 'active' THEN 1 ELSE 0 END) AS active_sessions,
            SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed_sessions
        FROM parking_sessions
    """) or {}

    # 5. Financial revenue totals from successful payments
    revenue_stats = fetch_one("""
        SELECT 
            COALESCE(SUM(amount), 0.00) AS total_revenue,
            COALESCE(SUM(CASE WHEN paid_at >= CURDATE() THEN amount ELSE 0 END), 0.00) AS today_revenue,
            COALESCE(SUM(CASE WHEN paid_at >= DATE_SUB(CURDATE(), INTERVAL 7 DAY) THEN amount ELSE 0 END), 0.00) AS weekly_revenue,
            COALESCE(SUM(CASE WHEN paid_at >= DATE_SUB(CURDATE(), INTERVAL 30 DAY) THEN amount ELSE 0 END), 0.00) AS monthly_revenue
        FROM payments
        WHERE status = 'successful'
    """) or {}

    # 6. Overall occupancy percentage
    total_slots = slot_stats.get('total_slots') or 0
    occupied = (slot_stats.get('occupied_slots') or 0) + (slot_stats.get('reserved_slots') or 0)
    occupancy_pct = round((occupied / total_slots * 100), 1) if total_slots > 0 else 0.0

    return {
        "users": {
            "customers": int(users_stats.get('total_customers') or 0),
            "staff": int(users_stats.get('total_staff') or 0),
            "admins": int(users_stats.get('total_admins') or 0)
        },
        "facilities": {
            "total_facilities": int(facility_count.get('total_facilities') or 0)
        },
        "slots": {
            "total": int(total_slots),
            "available": int(slot_stats.get('available_slots') or 0),
            "occupied": int(slot_stats.get('occupied_slots') or 0),
            "reserved": int(slot_stats.get('reserved_slots') or 0),
            "maintenance": int(slot_stats.get('maintenance_slots') or 0),
            "occupancy_percentage": occupancy_pct
        },
        "reservations": {
            "total": int(res_stats.get('total_reservations') or 0),
            "confirmed": int(res_stats.get('confirmed_reservations') or 0),
            "active": int(res_stats.get('active_reservations') or 0),
            "completed": int(res_stats.get('completed_reservations') or 0),
            "cancelled": int(res_stats.get('cancelled_reservations') or 0),
            "expired": int(res_stats.get('expired_reservations') or 0)
        },
        "sessions": {
            "total": int(session_stats.get('total_sessions') or 0),
            "active": int(session_stats.get('active_sessions') or 0),
            "completed": int(session_stats.get('completed_sessions') or 0)
        },
        "revenue": {
            "total": float(revenue_stats.get('total_revenue') or 0.0),
            "today": float(revenue_stats.get('today_revenue') or 0.0),
            "weekly": float(revenue_stats.get('weekly_revenue') or 0.0),
            "monthly": float(revenue_stats.get('monthly_revenue') or 0.0)
        }
    }

def get_revenue_time_series(days=14):
    """
    Get daily revenue breakdown for charts.
    """
    query = """
        SELECT 
            DATE(paid_at) AS date_label,
            COALESCE(SUM(amount), 0.00) AS total_amount,
            COUNT(*) AS transaction_count
        FROM payments
        WHERE status = 'successful' AND paid_at >= DATE_SUB(CURDATE(), INTERVAL %s DAY)
        GROUP BY DATE(paid_at)
        ORDER BY date_label ASC
    """
    rows = fetch_all(query, (days,))
    return [{"date": str(r['date_label']), "amount": float(r['total_amount']), "count": r['transaction_count']} for r in rows]

def get_vehicle_type_distribution():
    """
    Get vehicle breakdown parked or registered.
    """
    query = """
        SELECT 
            vehicle_type,
            COUNT(*) AS count
        FROM vehicles
        GROUP BY vehicle_type
    """
    rows = fetch_all(query)
    return [{"vehicle_type": r['vehicle_type'], "count": r['count']} for r in rows]

def get_facility_comparison():
    """
    Compare facilities by slots, occupancy, and session count.
    """
    query = """
        SELECT 
            f.id, f.name, f.city,
            COUNT(DISTINCT s.id) AS total_slots,
            SUM(CASE WHEN s.status = 'occupied' THEN 1 ELSE 0 END) AS occupied_slots,
            COUNT(DISTINCT ps.id) AS total_sessions,
            COALESCE(SUM(ps.total_amount), 0.00) AS total_revenue
        FROM parking_facilities f
        LEFT JOIN parking_floors fl ON fl.facility_id = f.id
        LEFT JOIN parking_zones z ON z.floor_id = fl.id
        LEFT JOIN parking_slots s ON s.zone_id = z.id
        LEFT JOIN parking_sessions ps ON ps.slot_id = s.id AND ps.status = 'completed'
        WHERE f.is_active = TRUE
        GROUP BY f.id
        ORDER BY total_slots DESC
    """
    rows = fetch_all(query)
    res = []
    for r in rows:
        total = r['total_slots'] or 0
        occ = r['occupied_slots'] or 0
        pct = round((occ / total * 100), 1) if total > 0 else 0.0
        res.append({
            "facility_id": r['id'],
            "name": r['name'],
            "city": r['city'],
            "total_slots": total,
            "occupied_slots": occ,
            "occupancy_percentage": pct,
            "total_sessions": r['total_sessions'],
            "total_revenue": float(r['total_revenue'] or 0.0)
        })
    return res
