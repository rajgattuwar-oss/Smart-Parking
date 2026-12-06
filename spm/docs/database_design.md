# SmartPark — Relational Database Design Specification

## 1. Design Philosophy

The SmartPark database is designed to solve real-world urban parking operational challenges while serving as a textbook reference for **College Database Management System (DBMS)** projects.

### Core Principles
1. **Strict Third Normal Form (3NF):** Elimination of redundant data attributes across all tables.
2. **Referential Integrity:** Mandatory foreign keys with appropriate referential action rules (`CASCADE` for child spatial units, `RESTRICT` for financial and reservation ledgers, `SET NULL` for administrative attributions).
3. **Optimized Indexing:** Targeted composite B-Tree indexes on heavily queried lookup columns (time windows, status filters, license plates, QR tokens).
4. **Historical Immutability:** Preservation of billing rate snapshots (`billed_rate_snapshot`) and audit trails so historical revenue remains accurate even if pricing policies change later.

---

## 2. Table Schemata & Column Descriptions

### Table 1: `users`
Core authentication and user account identity.
- `id` (INT, PK, AUTO_INCREMENT): Surrogate primary key.
- `role` (ENUM: 'customer', 'staff', 'admin', NOT NULL): User authorization tier.
- `email` (VARCHAR(100), UNIQUE, NOT NULL): Login credential.
- `password_hash` (VARCHAR(255), NOT NULL): Scrypt hashed password.
- `full_name` (VARCHAR(100), NOT NULL): Legal name.
- `phone` (VARCHAR(20), NULL): Mobile contact.
- `is_active` (BOOLEAN, DEFAULT TRUE): Account status flag.
- `created_at` / `updated_at` (TIMESTAMP): Temporal metadata.

### Table 2: `customer_profiles`
One-to-one extension for registered customers.
- `id` (INT, PK, AUTO_INCREMENT)
- `user_id` (INT, UNIQUE, NOT NULL, FK -> users.id, ON DELETE CASCADE)
- `address` (VARCHAR(255), NULL)
- `emergency_contact` (VARCHAR(20), NULL)
- `created_at` (TIMESTAMP)

### Table 3: `staff_profiles`
One-to-one extension for parking operations staff.
- `id` (INT, PK, AUTO_INCREMENT)
- `user_id` (INT, UNIQUE, NOT NULL, FK -> users.id, ON DELETE CASCADE)
- `employee_id` (VARCHAR(50), UNIQUE, NOT NULL): Staff badge ID (e.g. 'EMP-SP-001').
- `designation` (VARCHAR(50), DEFAULT 'Parking Attendant')
- `shift` (ENUM: 'morning', 'afternoon', 'night', 'flexible')

### Table 4: `vehicles`
Registered customer vehicles.
- `id` (INT, PK, AUTO_INCREMENT)
- `customer_id` (INT, NOT NULL, FK -> users.id, ON DELETE CASCADE)
- `license_plate` (VARCHAR(20), UNIQUE, NOT NULL): State registration plate.
- `vehicle_type` (ENUM: 'two_wheeler', 'four_wheeler', 'heavy_vehicle', 'ev', NOT NULL)
- `make` (VARCHAR(50)), `model` (VARCHAR(50)), `color` (VARCHAR(30))
- `is_default` (BOOLEAN, DEFAULT FALSE)

### Table 5: `parking_facilities`
Physical parking lots.
- `id` (INT, PK, AUTO_INCREMENT)
- `name` (VARCHAR(100), NOT NULL): Facility display title.
- `code` (VARCHAR(20), UNIQUE, NOT NULL): Short identifier (e.g. 'FAC-METRO-01').
- `address` (VARCHAR(255), NOT NULL), `city` (VARCHAR(50), NOT NULL), `state`, `postal_code`
- `total_floors` (INT, DEFAULT 1)
- `operating_hours` (VARCHAR(100), DEFAULT '24/7')
- `is_active` (BOOLEAN, DEFAULT TRUE)

### Table 6: `parking_floors`
Floors within a facility.
- `id` (INT, PK, AUTO_INCREMENT)
- `facility_id` (INT, NOT NULL, FK -> parking_facilities.id, ON DELETE CASCADE)
- `floor_number` (INT, NOT NULL)
- `floor_name` (VARCHAR(50), NOT NULL): e.g. 'Ground Floor', 'Basement 1'.
- `is_active` (BOOLEAN, DEFAULT TRUE)
- *Constraint:* `UNIQUE (facility_id, floor_number)`

### Table 7: `parking_zones`
Designated sections within a floor.
- `id` (INT, PK, AUTO_INCREMENT)
- `floor_id` (INT, NOT NULL, FK -> parking_floors.id, ON DELETE CASCADE)
- `zone_name` (VARCHAR(50), NOT NULL): e.g. 'Zone A', 'Zone B (EV Bay)'.
- `zone_type` (ENUM: 'standard', 'ev_charging', 'disabled', 'vip', 'valet')
- *Constraint:* `UNIQUE (floor_id, zone_name)`

### Table 8: `parking_slots`
Individual physical parking bays.
- `id` (INT, PK, AUTO_INCREMENT)
- `zone_id` (INT, NOT NULL, FK -> parking_zones.id, ON DELETE CASCADE)
- `slot_number` (VARCHAR(30), NOT NULL): Unique identifier in zone (e.g. 'A-01').
- `slot_type` (ENUM: 'standard', 'compact', 'large', 'ev_charging', 'handicapped', 'vip')
- `supported_vehicle_type` (ENUM: 'two_wheeler', 'four_wheeler', 'heavy_vehicle', 'ev', 'any')
- `status` (ENUM: 'available', 'reserved', 'occupied', 'maintenance', 'blocked')
- `base_hourly_rate` (DECIMAL(10,2), DEFAULT 20.00)
- *Constraint:* `UNIQUE (zone_id, slot_number)`

### Table 9: `rate_rules`
Dynamic pricing matrix.
- `id` (INT, PK, AUTO_INCREMENT)
- `facility_id` (INT, NULL, FK -> parking_facilities.id, ON DELETE CASCADE): NULL for global rules.
- `vehicle_type` (ENUM: 'two_wheeler', 'four_wheeler', 'heavy_vehicle', 'ev')
- `slot_type` (ENUM: 'standard', 'compact', 'large', 'ev_charging', 'handicapped', 'vip')
- `hourly_rate` (DECIMAL(10,2), NOT NULL)
- `grace_period_mins` (INT, DEFAULT 15)
- `daily_max_rate` (DECIMAL(10,2), NULL): Optional 24-hr fee ceiling.

### Table 10: `reservations`
Advance slot bookings with cryptographic security tokens.
- `id` (INT, PK, AUTO_INCREMENT)
- `reservation_code` (VARCHAR(30), UNIQUE, NOT NULL): Human readable reference.
- `customer_id` (INT, NOT NULL, FK -> users.id, ON DELETE RESTRICT)
- `vehicle_id` (INT, NOT NULL, FK -> vehicles.id, ON DELETE RESTRICT)
- `slot_id` (INT, NOT NULL, FK -> parking_slots.id, ON DELETE RESTRICT)
- `start_time` (DATETIME, NOT NULL), `end_time` (DATETIME, NOT NULL)
- `estimated_amount` (DECIMAL(10,2), NOT NULL)
- `qr_token` (VARCHAR(64), UNIQUE, NOT NULL): Tamper-proof check-in token.
- `status` (ENUM: 'confirmed', 'active', 'completed', 'cancelled', 'expired')

### Table 11: `parking_sessions`
Physical entry-to-exit parking records.
- `id` (INT, PK, AUTO_INCREMENT)
- `session_code` (VARCHAR(30), UNIQUE, NOT NULL)
- `reservation_id` (INT, NULL, FK -> reservations.id, ON DELETE SET NULL)
- `slot_id` (INT, NOT NULL, FK -> parking_slots.id, ON DELETE RESTRICT)
- `vehicle_id` (INT, NOT NULL, FK -> vehicles.id, ON DELETE RESTRICT)
- `customer_id` (INT, NOT NULL, FK -> users.id, ON DELETE RESTRICT)
- `entry_staff_id` (INT, NULL, FK -> users.id, ON DELETE SET NULL)
- `exit_staff_id` (INT, NULL, FK -> users.id, ON DELETE SET NULL)
- `entry_time` (DATETIME, NOT NULL), `exit_time` (DATETIME, NULL)
- `duration_minutes` (INT, NULL)
- `billed_rate_snapshot` (JSON, NULL): Complete rate rules preserved.
- `parking_fee` (DECIMAL(10,2), DEFAULT 0.00), `penalty_fee` (DECIMAL(10,2), DEFAULT 0.00)
- `total_amount` (DECIMAL(10,2), DEFAULT 0.00)
- `status` (ENUM: 'active', 'completed')
- `payment_status` (ENUM: 'pending', 'paid', 'waived')

### Table 12: `parking_passes`
Prepaid long-term passes.
- `id` (INT, PK, AUTO_INCREMENT)
- `pass_code` (VARCHAR(30), UNIQUE, NOT NULL)
- `customer_id` (INT, FK -> users.id), `vehicle_id` (INT, FK -> vehicles.id)
- `facility_id` (INT, NULL, FK -> parking_facilities.id)
- `pass_type` (ENUM: 'daily', 'weekly', 'monthly', 'custom')
- `price` (DECIMAL(10,2), NOT NULL)
- `valid_from` (DATETIME), `valid_until` (DATETIME)
- `status` (ENUM: 'active', 'expired', 'revoked')

### Table 13: `payments`
Financial transactions ledger.
- `id` (INT, PK, AUTO_INCREMENT)
- `payment_reference` (VARCHAR(64), UNIQUE, NOT NULL)
- `session_id` (INT, NULL, FK -> parking_sessions.id)
- `reservation_id` (INT, NULL, FK -> reservations.id)
- `pass_id` (INT, NULL, FK -> parking_passes.id)
- `customer_id` (INT, FK -> users.id)
- `amount` (DECIMAL(10,2), NOT NULL)
- `payment_mode` (ENUM: 'simulated', 'gateway_mock', 'stripe', 'razorpay', 'cash')
- `status` (ENUM: 'pending', 'successful', 'failed', 'refunded', 'cancelled')
- `is_simulated` (BOOLEAN, DEFAULT TRUE)
- `paid_at` (DATETIME, NULL)

### Table 14: `refunds`
Refund transactions.
- `id` (INT, PK, AUTO_INCREMENT)
- `refund_reference` (VARCHAR(64), UNIQUE, NOT NULL)
- `payment_id` (INT, FK -> payments.id)
- `amount` (DECIMAL(10,2), NOT NULL), `reason` (VARCHAR(255))
- `processed_by` (INT, FK -> users.id)
- `status` (ENUM: 'requested', 'approved', 'processed', 'rejected')

### Table 15: `waitlists`
Automated waiting queue.
- `id` (INT, PK, AUTO_INCREMENT)
- `facility_id` (INT, FK -> parking_facilities.id)
- `customer_id` (INT, FK -> users.id)
- `vehicle_type` (ENUM), `preferred_slot_type` (ENUM)
- `queue_position` (INT, NOT NULL)
- `status` (ENUM: 'waiting', 'offered', 'accepted', 'expired', 'cancelled')
- `offered_slot_id` (INT, NULL, FK -> parking_slots.id)
- `offer_expires_at` (DATETIME, NULL)

### Table 16: `maintenance_records`
Slot defect reporting & restoration.
- `id` (INT, PK, AUTO_INCREMENT)
- `slot_id` (INT, FK -> parking_slots.id)
- `reported_by` (INT, FK -> users.id), `resolved_by` (INT, NULL, FK -> users.id)
- `issue_type` (ENUM), `severity` (ENUM: 'low', 'medium', 'high', 'critical')
- `description` (TEXT), `status` (ENUM: 'reported', 'in_progress', 'resolved', 'closed')

### Table 17: `feedback`
Verified driver ratings (1 review per session).
- `id` (INT, PK, AUTO_INCREMENT)
- `session_id` (INT, UNIQUE, FK -> parking_sessions.id)
- `customer_id` (INT, FK -> users.id)
- `rating` (INT, CHECK (rating >= 1 AND rating <= 5))
- `comments` (TEXT)
- `is_approved` (BOOLEAN, DEFAULT TRUE)

### Table 18: `penalties`
Overstay & physical damage assessments.
- `id` (INT, PK, AUTO_INCREMENT)
- `session_id` (INT, NULL, FK), `reservation_id` (INT, NULL, FK), `customer_id` (INT, FK)
- `penalty_type` (ENUM: 'overstay', 'unauthorized_parking', 'slot_damage', 'late_exit', 'lost_ticket', 'other')
- `amount` (DECIMAL(10,2)), `reason` (VARCHAR(255)), `status` ('pending', 'paid', 'waived')

### Table 19: `notifications`
In-app notification messages.
- `id` (INT, PK, AUTO_INCREMENT)
- `user_id` (INT, FK -> users.id, ON DELETE CASCADE)
- `title` (VARCHAR(150)), `message` (TEXT), `notification_type` (ENUM), `is_read` (BOOLEAN)

### Table 20: `audit_logs`
Immutable security trail.
- `id` (INT, PK, AUTO_INCREMENT)
- `user_id` (INT, NULL, FK -> users.id, ON DELETE SET NULL)
- `action` (VARCHAR(100)), `entity_type` (VARCHAR(50)), `entity_id` (VARCHAR(50))
- `ip_address` (VARCHAR(45)), `details` (JSON)

### Table 21: `system_settings`
Configurable operational parameters.
- `id` (INT, PK, AUTO_INCREMENT)
- `setting_key` (VARCHAR(50), UNIQUE, NOT NULL)
- `setting_value` (VARCHAR(255), NOT NULL), `description` (VARCHAR(255))
- `updated_by` (INT, NULL, FK -> users.id)

### Table 22: `complaints`
Customer support grievances.
- `id` (INT, PK, AUTO_INCREMENT)
- `customer_id` (INT, FK -> users.id)
- `subject` (VARCHAR(150)), `message` (TEXT), `status` ('open', 'under_review', 'resolved', 'closed')
- `admin_response` (TEXT, NULL), `responded_by` (INT, NULL, FK -> users.id)
