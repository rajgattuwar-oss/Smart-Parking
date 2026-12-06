# SmartPark — Database Relationships & Join Strategies

## 1. Relational Map & Foreign Key Constraints

This document details all relational links between entities, explaining the business reason and cascade rules.

```
                      +------------------+
                      |      users       |
                      +------------------+
                        │ 1            1 │
        +───────────────┼──────────────┼────────────────+
        │ 1             │ 1            │ 1              │ 1
        ▼               ▼              ▼                ▼
+---------------+ +-------------+ +----------+ +------------------+
|cust_profiles  | |staff_profiles| | vehicles | |  notifications   |
+---------------+ +-------------+ +----------+ +------------------+
                                       │ 1              ▲
                        +──────────────┤                │
                        │ 1            │ 1              │
                        ▼              ▼                │
                 +--------------+ +--------------+      │
                 | reservations | |parking_passes|      │
                 +--------------+ +--------------+      │
                        │ 1                             │
                        ▼                               │
                 +-------------------+                  │
                 | parking_sessions  | ─────────────────+
                 +-------------------+
                   │ 1         │ 1          │ 1
                   ▼           ▼            ▼
             +----------+ +---------+ +-----------+
             | payments | |feedback | | penalties |
             +----------+ +---------+ +-----------+
                   │ 1
                   ▼
             +----------+
             | refunds  |
             +----------+
```

---

## 2. Structural Hierarchy: Facilities to Slots

```
parking_facilities (1) ──[CASCADE]──> (N) parking_floors
parking_floors (1)     ──[CASCADE]──> (N) parking_zones
parking_zones (1)      ──[CASCADE]──> (N) parking_slots
```

- When a facility is deactivated or deleted, child floors, zones, and slots are automatically cascaded.
- Physical unique constraints enforce scope:
  - `parking_floors`: Unique `(facility_id, floor_number)`
  - `parking_zones`: Unique `(floor_id, zone_name)`
  - `parking_slots`: Unique `(zone_id, slot_number)`

---

## 3. Representative SQL Queries Used in the System

### A. Four-Table Hierarchical Join for Slot Availability
```sql
SELECT 
    f.name AS facility_name,
    fl.floor_name,
    z.zone_name,
    s.slot_number,
    s.slot_type,
    s.status,
    s.base_hourly_rate
FROM parking_slots s
JOIN parking_zones z ON s.zone_id = z.id
JOIN parking_floors fl ON z.floor_id = fl.id
JOIN parking_facilities f ON fl.facility_id = f.id
WHERE f.id = 1 AND s.status = 'available'
ORDER BY fl.floor_number ASC, z.zone_name ASC, s.slot_number ASC;
```

### B. Aggregation Query with Conditional Sums for Dashboard Metrics
```sql
SELECT 
    f.id, f.name, f.city,
    COUNT(s.id) AS total_slots,
    SUM(CASE WHEN s.status = 'available' AND s.is_active = TRUE THEN 1 ELSE 0 END) AS available_slots,
    SUM(CASE WHEN s.status = 'occupied' THEN 1 ELSE 0 END) AS occupied_slots,
    SUM(CASE WHEN s.status = 'reserved' THEN 1 ELSE 0 END) AS reserved_slots,
    SUM(CASE WHEN s.status = 'maintenance' THEN 1 ELSE 0 END) AS maintenance_slots,
    ROUND(
        (SUM(CASE WHEN s.status IN ('occupied', 'reserved') THEN 1 ELSE 0 END) / COUNT(s.id)) * 100, 
        1
    ) AS occupancy_percentage
FROM parking_facilities f
LEFT JOIN parking_floors fl ON fl.facility_id = f.id
LEFT JOIN parking_zones z ON z.floor_id = fl.id
LEFT JOIN parking_slots s ON s.zone_id = z.id
WHERE f.is_active = TRUE
GROUP BY f.id
ORDER BY f.name ASC;
```

### C. Concurrency Row-Locking & Overlap Prevention (ACID Transaction)
```sql
START TRANSACTION;

-- 1. Lock slot to prevent concurrent booking race condition
SELECT * FROM parking_slots 
WHERE id = 3 
FOR UPDATE;

-- 2. Verify no overlapping active or confirmed reservations exist
SELECT id, reservation_code FROM reservations
WHERE slot_id = 3
  AND status IN ('confirmed', 'active')
  AND NOT (end_time <= '2026-11-16 14:00:00' OR start_time >= '2026-11-16 16:00:00')
FOR UPDATE;

-- 3. If zero rows returned, insert confirmed reservation
INSERT INTO reservations (reservation_code, customer_id, vehicle_id, slot_id, start_time, end_time, estimated_amount, qr_token, status)
VALUES ('RES-20261116-8912', 4, 2, 3, '2026-11-16 14:00:00', '2026-11-16 16:00:00', 80.00, 'b4e5...91', 'confirmed');

COMMIT;
```

### D. Revenue Time-Series Aggregation for Chart.js
```sql
SELECT 
    DATE(paid_at) AS date_label,
    COALESCE(SUM(amount), 0.00) AS total_amount,
    COUNT(*) AS transaction_count
FROM payments
WHERE status = 'successful' AND paid_at >= DATE_SUB(CURDATE(), INTERVAL 14 DAY)
GROUP BY DATE(paid_at)
ORDER BY date_label ASC;
```
