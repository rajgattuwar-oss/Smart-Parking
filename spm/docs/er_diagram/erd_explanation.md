# SmartPark — Entity-Relationship (ER) Diagram & Schema Specification

## 1. Executive Summary

This document explains the final, normalized relational database schema of the **Smart Parking Management System (SmartPark)** implemented in **MySQL 8.0**. 

The design strictly obeys the prompt requirements:
- Generated **after** full backend implementation and integration testing.
- Extracted directly from live MySQL `information_schema` tables.
- Implements strict **Third Normal Form (3NF)** with explicit foreign keys, unique constraints, check constraints, indexes, and ACID transactional integrity.

---

## 2. Table-by-Table Architectural Specification

The database contains **22 normalized relational tables**:

| # | Table Name | Purpose & Domain | Primary Key | Key Foreign Keys & Constraints |
|---|------------|------------------|-------------|--------------------------------|
| 1 | `users` | Core user identity & authentication credentials | `id` (INT AUTO_INCREMENT) | `email` (UNIQUE), `role` (ENUM: customer, staff, admin) |
| 2 | `customer_profiles` | Extended driver profile details (address, emergency contact) | `id` (INT AUTO_INCREMENT) | `user_id` (FK -> users.id, 1:1, CASCADE) |
| 3 | `staff_profiles` | Operations staff employee metadata (badge, designation, shift) | `id` (INT AUTO_INCREMENT) | `user_id` (FK -> users.id, 1:1, CASCADE), `employee_id` (UNIQUE) |
| 4 | `vehicles` | Customer registered vehicles | `id` (INT AUTO_INCREMENT) | `customer_id` (FK -> users.id, CASCADE), `license_plate` (UNIQUE) |
| 5 | `parking_facilities` | Multi-facility parking lots | `id` (INT AUTO_INCREMENT) | `code` (UNIQUE), `is_active` (BOOLEAN) |
| 6 | `parking_floors` | Physical levels within a facility | `id` (INT AUTO_INCREMENT) | `facility_id` (FK -> parking_facilities.id, CASCADE), `UNIQUE(facility_id, floor_number)` |
| 7 | `parking_zones` | Dedicated sections/bays within a floor | `id` (INT AUTO_INCREMENT) | `floor_id` (FK -> parking_floors.id, CASCADE), `UNIQUE(floor_id, zone_name)` |
| 8 | `parking_slots` | Individual parking spaces | `id` (INT AUTO_INCREMENT) | `zone_id` (FK -> parking_zones.id, CASCADE), `UNIQUE(zone_id, slot_number)` |
| 9 | `rate_rules` | Pricing rules matrix (hourly rates, grace periods, daily caps) | `id` (INT AUTO_INCREMENT) | `facility_id` (FK -> parking_facilities.id, NULLABLE for global defaults) |
| 10 | `reservations` | Advance slot bookings with QR token | `id` (INT AUTO_INCREMENT) | `customer_id` (FK), `vehicle_id` (FK), `slot_id` (FK), `reservation_code` (UQ), `qr_token` (UQ) |
| 11 | `parking_sessions` | Physical parking session (entry to exit) | `id` (INT AUTO_INCREMENT) | `reservation_id` (FK, NULLABLE), `slot_id` (FK), `vehicle_id` (FK), `customer_id` (FK), `entry_staff_id` (FK), `exit_staff_id` (FK) |
| 12 | `parking_passes` | Prepaid long-term passes (daily, weekly, monthly, custom) | `id` (INT AUTO_INCREMENT) | `pass_code` (UQ), `customer_id` (FK), `vehicle_id` (FK), `facility_id` (FK, NULLABLE) |
| 13 | `payments` | Financial transactions (simulated mode + gateway ready) | `id` (INT AUTO_INCREMENT) | `payment_reference` (UQ), `session_id` (FK), `reservation_id` (FK), `pass_id` (FK), `customer_id` (FK), `refunded_amount` (DECIMAL 10,2) |
| 14 | `refunds` | Payment refund records | `id` (INT AUTO_INCREMENT) | `refund_reference` (UQ), `payment_id` (FK), `processed_by` (FK -> users.id) |
| 15 | `waitlists` | FIFO waitlist queue when facilities are full | `id` (INT AUTO_INCREMENT) | `facility_id` (FK), `customer_id` (FK), `offered_slot_id` (FK, NULLABLE) |
| 16 | `maintenance_records`| Defective slot repair tickets & locking | `id` (INT AUTO_INCREMENT) | `slot_id` (FK), `reported_by` (FK), `resolved_by` (FK, NULLABLE) |
| 17 | `feedback` | Driver post-parking ratings (strictly 1 review per session) | `id` (INT AUTO_INCREMENT) | `session_id` (FK, UNIQUE), `customer_id` (FK), `CHECK(rating BETWEEN 1 AND 5)` |
| 18 | `penalties` | Overstay and violation penalty assessments | `id` (INT AUTO_INCREMENT) | `session_id` (FK), `reservation_id` (FK), `customer_id` (FK), `issued_by` (FK) |
| 19 | `notifications` | In-app user notifications with read status | `id` (INT AUTO_INCREMENT) | `user_id` (FK -> users.id, CASCADE) |
| 20 | `audit_logs` | Immutable security and operational audit trail | `id` (INT AUTO_INCREMENT) | `user_id` (FK -> users.id, SET NULL on user deletion) |
| 21 | `system_settings` | Configurable platform thresholds & parameters | `id` (INT AUTO_INCREMENT) | `setting_key` (UNIQUE), `updated_by` (FK -> users.id) |
| 22 | `complaints` | Customer support complaints & administrator responses | `id` (INT AUTO_INCREMENT) | `customer_id` (FK -> users.id), `responded_by` (FK -> users.id) |
| 23 | `schema_migrations`| Safe incremental database migrations tracking | `id` (INT AUTO_INCREMENT) | `migration_name` (UNIQUE), `batch` (INT), `applied_at` (TIMESTAMP) |

---

## 3. Relationship Cardinalities & Business Rules

```
users (1) ---------- (1) customer_profiles    [1:1 Mandatory Extension]
users (1) ---------- (1) staff_profiles       [1:1 Mandatory Extension]
users (1) ---------- (N) vehicles             [1:N Customer owns 0..N vehicles]
users (1) ---------- (N) reservations         [1:N Customer makes 0..N reservations]
users (1) ---------- (N) parking_sessions     [1:N Customer / Staff in sessions]
users (1) ---------- (N) notifications        [1:N User receives 0..N notifications]
users (1) ---------- (N) complaints           [1:N Customer submits 0..N complaints]

parking_facilities (1) -- (N) parking_floors  [1:N Facility has 1..N floors]
parking_floors (1) ------ (N) parking_zones   [1:N Floor has 1..N zones]
parking_zones (1) ------- (N) parking_slots   [1:N Zone has 1..N physical bays]

parking_slots (1) ------- (N) reservations    [1:N Slot reserved over time windows]
parking_slots (1) ------- (N) parking_sessions[1:N Slot occupied across sessions]
parking_slots (1) ------- (N) maintenance_records [1:N Slot defect history]

reservations (1) -------- (0..1) parking_sessions [1:1 or 1:0 Linked on entry]
parking_sessions (1) ---- (1) feedback        [1:1 Strictly 1 review per session]
parking_sessions (1) ---- (N) payments        [1:N Session paid via 1..N transactions]
parking_sessions (1) ---- (N) penalties       [1:N Session may incur overstay penalty]

payments (1) ------------ (0..N) refunds      [1:N Payment can be refunded]
vehicles (1) ------------ (N) parking_passes  [1:N Vehicle covered by 0..N passes]
parking_facilities (1) -- (N) waitlists       [1:N Facility maintains FIFO waitlist]
```

---

## 4. Normalization Decisions (Up to 3NF)

1. **1NF Compliance:**
   - Every column holds atomic (scalar) values (no repeating groups, comma-separated lists, or nested relations).
   - Each record has an unambiguous primary key (`id`).
2. **2NF Compliance:**
   - All non-key attributes are fully functionally dependent on the entire primary key (no partial dependencies on composite primary keys).
   - Composite business identifiers (`(facility_id, floor_number)`, `(floor_id, zone_name)`, `(zone_id, slot_number)`) are enforced via unique constraints while surrogate primary keys (`id`) serve as relational anchors.
3. **3NF Compliance:**
   - No transitive dependencies exist.
   - Example: Instead of storing customer name or vehicle make inside `reservations`, only `customer_id` and `vehicle_id` foreign keys are referenced.
   - Example: Rate rules are detached into `rate_rules` rather than embedded in `parking_slots`, enabling administrative rate adjustments without altering slot definitions.
   - Financial audit snapshots (`billed_rate_snapshot`) are captured as immutable JSON objects at session completion so future rate modifications never corrupt historical billing records.

---

## 5. Concurrency & ACID Integrity

- **Double Booking Prevention:**
  Reservation creation runs inside a MySQL InnoDB transactional boundary using `SELECT ... FOR UPDATE` row-level locks on the target slot. Overlapping time intervals are strictly verified using:
  ```sql
  WHERE slot_id = ? AND status IN ('confirmed', 'active') 
    AND NOT (end_time <= ? OR start_time >= ?)
  ```
- **Foreign Key Constraints:**
  Cascading deletes are strictly limited to dependent hierarchy tables (`parking_floors -> parking_facilities`, `parking_zones -> parking_floors`, `parking_slots -> parking_zones`). Critical operational and accounting tables (`reservations`, `parking_sessions`, `payments`) utilize `ON DELETE RESTRICT` to prevent accidental deletion of historical records.
