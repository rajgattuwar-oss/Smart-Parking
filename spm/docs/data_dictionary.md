# SmartPark — Data Dictionary

This document details every table, attribute name, data type, nullability, constraints, default values, and operational descriptions for all 22 MySQL tables.

---

### 1. `users`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Unique user identifier |
| `role` | ENUM('customer','staff','admin') | NO | MUL | - | Authorization level |
| `email` | VARCHAR(100) | NO | UNI | - | Unique login email address |
| `password_hash` | VARCHAR(255) | NO | | - | Scrypt password hash |
| `full_name` | VARCHAR(100) | NO | | - | Legal full name |
| `phone` | VARCHAR(20) | YES | | NULL | Phone number |
| `is_active` | TINYINT(1) | NO | | 1 | Account active status flag |
| `created_at` | TIMESTAMP | NO | | CURRENT_TIMESTAMP | Account creation time |
| `updated_at` | TIMESTAMP | NO | | CURRENT_TIMESTAMP ON UPDATE | Last update time |

---

### 2. `customer_profiles`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Profile record ID |
| `user_id` | INT | NO | UNI, FK | - | FK to `users.id` (1:1) |
| `address` | VARCHAR(255) | YES | | NULL | Residential address |
| `emergency_contact` | VARCHAR(20) | YES | | NULL | Emergency phone number |
| `created_at` | TIMESTAMP | NO | | CURRENT_TIMESTAMP | Record timestamp |

---

### 3. `staff_profiles`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Profile record ID |
| `user_id` | INT | NO | UNI, FK | - | FK to `users.id` (1:1) |
| `employee_id` | VARCHAR(50) | NO | UNI | - | Unique badge identifier |
| `designation` | VARCHAR(50) | YES | | 'Parking Attendant' | Operational role title |
| `shift` | ENUM('morning','afternoon','night','flexible') | YES | | 'flexible' | Work shift assignment |
| `created_at` | TIMESTAMP | NO | | CURRENT_TIMESTAMP | Record timestamp |

---

### 4. `vehicles`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Vehicle record ID |
| `customer_id` | INT | NO | MUL, FK | - | FK to `users.id` |
| `license_plate` | VARCHAR(20) | NO | UNI | - | State registration number |
| `vehicle_type` | ENUM('two_wheeler','four_wheeler','heavy_vehicle','ev') | NO | MUL | - | Categorical type |
| `make` | VARCHAR(50) | YES | | NULL | Manufacturer |
| `model` | VARCHAR(50) | YES | | NULL | Model name |
| `color` | VARCHAR(30) | YES | | NULL | Exterior vehicle color |
| `is_default` | TINYINT(1) | NO | | 0 | Default booking vehicle flag |
| `created_at` | TIMESTAMP | NO | | CURRENT_TIMESTAMP | Registration date |
| `updated_at` | TIMESTAMP | NO | | CURRENT_TIMESTAMP ON UPDATE | Update timestamp |

---

### 5. `parking_facilities`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Facility record ID |
| `name` | VARCHAR(100) | NO | | - | Facility name |
| `code` | VARCHAR(20) | NO | UNI | - | Unique alphanumeric code |
| `address` | VARCHAR(255) | NO | | - | Physical street address |
| `city` | VARCHAR(50) | NO | MUL | - | City location |
| `state` | VARCHAR(50) | YES | | NULL | State / Province |
| `postal_code` | VARCHAR(20) | YES | | NULL | Postal PIN code |
| `total_floors` | INT | NO | | 1 | Number of parking levels |
| `operating_hours` | VARCHAR(100) | YES | | '24/7' | Operational hours text |
| `is_active` | TINYINT(1) | NO | | 1 | Operational status flag |
| `created_at` | TIMESTAMP | NO | | CURRENT_TIMESTAMP | Creation timestamp |
| `updated_at` | TIMESTAMP | NO | | CURRENT_TIMESTAMP ON UPDATE | Update timestamp |

---

### 6. `parking_floors`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Floor record ID |
| `facility_id` | INT | NO | MUL, FK | - | FK to `parking_facilities.id` |
| `floor_number` | INT | NO | | - | Integer level number |
| `floor_name` | VARCHAR(50) | NO | | - | Level label (e.g. Ground Floor) |
| `is_active` | TINYINT(1) | NO | | 1 | Floor status flag |

---

### 7. `parking_zones`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Zone record ID |
| `floor_id` | INT | NO | MUL, FK | - | FK to `parking_floors.id` |
| `zone_name` | VARCHAR(50) | NO | | - | Section label (e.g. Zone A) |
| `zone_type` | ENUM('standard','ev_charging','disabled','vip','valet') | YES | | 'standard' | Bay specialization |
| `is_active` | TINYINT(1) | NO | | 1 | Zone status flag |

---

### 8. `parking_slots`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Slot record ID |
| `zone_id` | INT | NO | MUL, FK | - | FK to `parking_zones.id` |
| `slot_number` | VARCHAR(30) | NO | | - | Physical slot ID (e.g. A-01) |
| `slot_type` | ENUM('standard','compact','large','ev_charging','handicapped','vip') | NO | MUL | 'standard' | Space geometry/type |
| `supported_vehicle_type` | ENUM('two_wheeler','four_wheeler','heavy_vehicle','ev','any') | NO | | 'four_wheeler' | Compatible vehicle |
| `status` | ENUM('available','reserved','occupied','maintenance','blocked') | NO | MUL | 'available' | Real-time bay state |
| `base_hourly_rate` | DECIMAL(10,2) | NO | | 20.00 | Base tariff per hour |
| `is_active` | TINYINT(1) | NO | | 1 | Active flag |
| `created_at` | TIMESTAMP | NO | | CURRENT_TIMESTAMP | Creation timestamp |
| `updated_at` | TIMESTAMP | NO | | CURRENT_TIMESTAMP ON UPDATE | Last update timestamp |

---

### 9. `rate_rules`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Pricing rule ID |
| `facility_id` | INT | YES | MUL, FK | NULL | FK to `parking_facilities` (NULL=Global) |
| `vehicle_type` | ENUM(...) | NO | MUL | - | Applicable vehicle type |
| `slot_type` | ENUM(...) | NO | MUL | - | Applicable bay type |
| `hourly_rate` | DECIMAL(10,2) | NO | | - | Tariff in INR/hour |
| `grace_period_mins` | INT | NO | | 15 | Free entry grace window |
| `daily_max_rate` | DECIMAL(10,2) | YES | | NULL | Maximum 24-hr charge cap |
| `effective_from` | DATETIME | NO | | CURRENT_TIMESTAMP | Policy start |
| `effective_to` | DATETIME | YES | | NULL | Policy expiration |
| `is_active` | TINYINT(1) | NO | MUL | 1 | Active rule toggle |

---

### 10. `reservations`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Reservation record ID |
| `reservation_code` | VARCHAR(30) | NO | UNI | - | Human code (e.g. RES-20261116-4891) |
| `customer_id` | INT | NO | MUL, FK | - | FK to `users.id` |
| `vehicle_id` | INT | NO | MUL, FK | - | FK to `vehicles.id` |
| `slot_id` | INT | NO | MUL, FK | - | FK to `parking_slots.id` |
| `start_time` | DATETIME | NO | MUL | - | Booked start time |
| `end_time` | DATETIME | NO | MUL | - | Booked end time |
| `estimated_amount` | DECIMAL(10,2) | NO | | - | Projected tariff in INR |
| `qr_token` | VARCHAR(64) | NO | UNI | - | Cryptographic hex token |
| `status` | ENUM('confirmed','active','completed','cancelled','expired') | NO | MUL | 'confirmed' | Reservation status |
| `cancellation_reason` | VARCHAR(255) | YES | | NULL | Reason text if cancelled |
| `cancelled_at` | DATETIME | YES | | NULL | Cancellation timestamp |

---

### 11. `parking_sessions`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Session record ID |
| `session_code` | VARCHAR(30) | NO | UNI | - | Unique session code (SES-...) |
| `reservation_id` | INT | YES | MUL, FK | NULL | FK to `reservations.id` |
| `slot_id` | INT | NO | MUL, FK | - | FK to `parking_slots.id` |
| `vehicle_id` | INT | NO | MUL, FK | - | FK to `vehicles.id` |
| `customer_id` | INT | NO | MUL, FK | - | FK to `users.id` |
| `entry_staff_id` | INT | YES | MUL, FK | NULL | Staff who verified entry |
| `exit_staff_id` | INT | YES | MUL, FK | NULL | Staff who verified exit |
| `entry_time` | DATETIME | NO | MUL | - | Physical entry timestamp |
| `exit_time` | DATETIME | YES | MUL | NULL | Physical exit timestamp |
| `duration_minutes` | INT | YES | | NULL | Total duration in minutes |
| `billed_rate_snapshot`| JSON | YES | | NULL | Immutable copy of applied rates |
| `parking_fee` | DECIMAL(10,2) | NO | | 0.00 | Computed parking fee |
| `penalty_fee` | DECIMAL(10,2) | NO | | 0.00 | Computed penalty / overstay fee |
| `total_amount` | DECIMAL(10,2) | NO | | 0.00 | Total billable amount |
| `status` | ENUM('active','completed') | NO | MUL | 'active' | Physical session state |
| `payment_status` | ENUM('pending','paid','waived') | NO | | 'pending' | Settlement status |

---

### 12. `parking_passes`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Pass record ID |
| `pass_code` | VARCHAR(30) | NO | UNI | - | Pass reference code |
| `customer_id` | INT | NO | MUL, FK | - | FK to `users.id` |
| `vehicle_id` | INT | NO | MUL, FK | - | FK to `vehicles.id` |
| `facility_id` | INT | YES | MUL, FK | NULL | NULL = Valid across all lots |
| `pass_type` | ENUM('daily','weekly','monthly','custom') | NO | | - | Pass duration type |
| `price` | DECIMAL(10,2) | NO | | - | Purchase price in INR |
| `valid_from` | DATETIME | NO | MUL | - | Pass activation start |
| `valid_until` | DATETIME | NO | MUL | - | Pass expiration time |
| `status` | ENUM('active','expired','revoked') | NO | MUL | 'active' | Pass status |

---

### 13. `payments`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Payment record ID |
| `payment_reference` | VARCHAR(64) | NO | UNI | - | Unique transaction ref |
| `session_id` | INT | YES | MUL, FK | NULL | FK to `parking_sessions` |
| `reservation_id` | INT | YES | MUL, FK | NULL | FK to `reservations` |
| `pass_id` | INT | YES | MUL, FK | NULL | FK to `parking_passes` |
| `customer_id` | INT | NO | MUL, FK | - | FK to `users.id` |
| `amount` | DECIMAL(10,2) | NO | | - | Payment amount in INR |
| `currency` | VARCHAR(10) | NO | | 'INR' | ISO currency code |
| `payment_mode` | ENUM('simulated','gateway_mock','stripe','razorpay','cash') | NO | | 'simulated' | Processing mode |
| `payment_method` | ENUM('upi','credit_card','debit_card','net_banking','cash','wallet')| NO | | 'upi' | Instrument method |
| `status` | ENUM('pending','successful','failed','refunded','cancelled') | NO | MUL | 'pending' | Settlement status |
| `is_simulated` | TINYINT(1) | NO | | 1 | Simulated payment indicator |
| `paid_at` | DATETIME | YES | MUL | NULL | Settlement timestamp |

---

### 14. `refunds`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Refund record ID |
| `refund_reference` | VARCHAR(64) | NO | UNI | - | Unique refund code |
| `payment_id` | INT | NO | MUL, FK | - | FK to `payments.id` |
| `amount` | DECIMAL(10,2) | NO | | - | Refunded amount |
| `reason` | VARCHAR(255) | NO | | - | Justification for refund |
| `processed_by` | INT | NO | MUL, FK | - | FK to `users.id` (Admin/Staff) |
| `status` | ENUM('requested','approved','processed','rejected') | NO | | 'processed' | Refund state |

---

### 15. `waitlists`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Waitlist record ID |
| `facility_id` | INT | NO | MUL, FK | - | FK to `parking_facilities` |
| `customer_id` | INT | NO | MUL, FK | - | FK to `users.id` |
| `vehicle_type` | ENUM(...) | NO | | - | Required vehicle type |
| `preferred_slot_type`| ENUM(...) | YES | | 'any' | Preferred slot geometry |
| `queue_position` | INT | NO | MUL | - | Sequential FIFO position |
| `status` | ENUM('waiting','offered','accepted','expired','cancelled') | NO | MUL | 'waiting' | Waiting status |
| `offered_slot_id` | INT | YES | MUL, FK | NULL | FK to held `parking_slots` |
| `offer_expires_at` | DATETIME | YES | | NULL | Hold window deadline |

---

### 16. `maintenance_records`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Maintenance record ID |
| `slot_id` | INT | NO | MUL, FK | - | FK to `parking_slots.id` |
| `reported_by` | INT | NO | MUL, FK | - | FK to `users.id` |
| `resolved_by` | INT | YES | MUL, FK | NULL | FK to `users.id` |
| `issue_type` | ENUM(...) | NO | | - | Defect categorization |
| `severity` | ENUM('low','medium','high','critical') | YES | | 'medium' | Urgency tier |
| `description` | TEXT | NO | | - | Detailed description |
| `status` | ENUM('reported','in_progress','resolved','closed') | NO | MUL | 'reported' | Repair status |
| `resolution_notes`| TEXT | YES | | NULL | Attendant resolution text |
| `reported_at` | TIMESTAMP | NO | | CURRENT_TIMESTAMP | Reporting timestamp |
| `resolved_at` | DATETIME | YES | | NULL | Resolution timestamp |

---

### 17. `feedback`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Review ID |
| `session_id` | INT | NO | UNI, FK | - | FK to `parking_sessions` (1:1) |
| `customer_id` | INT | NO | MUL, FK | - | FK to `users.id` |
| `rating` | INT | NO | | - | Rating between 1 and 5 |
| `comments` | TEXT | YES | | NULL | Customer review remarks |
| `is_approved` | TINYINT(1) | NO | | 1 | Moderation flag |

---

### 18. `penalties`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Penalty assessment ID |
| `session_id` | INT | YES | MUL, FK | NULL | FK to `parking_sessions` |
| `reservation_id` | INT | YES | MUL, FK | NULL | FK to `reservations` |
| `customer_id` | INT | NO | MUL, FK | - | FK to `users.id` |
| `penalty_type` | ENUM('overstay','unauthorized_parking','slot_damage','late_exit','lost_ticket','other') | NO | | - | Category |
| `amount` | DECIMAL(10,2) | NO | | - | Fine assessment in INR |
| `reason` | VARCHAR(255) | NO | | - | Factual justification |
| `status` | ENUM('pending','paid','waived') | NO | MUL | 'pending' | Settlement status |
| `issued_by` | INT | YES | MUL, FK | NULL | FK to `users.id` |

---

### 19. `notifications`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Notification ID |
| `user_id` | INT | NO | MUL, FK | - | Recipient FK to `users.id` |
| `title` | VARCHAR(150) | NO | | - | Notification subject |
| `message` | TEXT | NO | | - | Notification body |
| `notification_type` | ENUM(...) | NO | | - | Event classification |
| `reference_id` | VARCHAR(50) | YES | | NULL | Associated entity code |
| `is_read` | TINYINT(1) | NO | MUL | 0 | Read flag |
| `created_at` | TIMESTAMP | NO | MUL | CURRENT_TIMESTAMP | Generation timestamp |

---

### 20. `audit_logs`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Log record ID |
| `user_id` | INT | YES | MUL, FK | NULL | Acting user ID (NULL=Guest) |
| `action` | VARCHAR(100) | NO | MUL | - | Action name (e.g. VEHICLE_ENTRY) |
| `entity_type` | VARCHAR(50) | NO | | - | Target table/model |
| `entity_id` | VARCHAR(50) | YES | | NULL | Affected record ID |
| `ip_address` | VARCHAR(45) | YES | | NULL | Client IP address |
| `details` | JSON | YES | | NULL | Snapshot payload metadata |
| `created_at` | TIMESTAMP | NO | MUL | CURRENT_TIMESTAMP | Audit timestamp |

---

### 21. `system_settings`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Setting record ID |
| `setting_key` | VARCHAR(50) | NO | UNI | - | Unique config key |
| `setting_value` | VARCHAR(255) | NO | | - | Active configuration value |
| `description` | VARCHAR(255) | YES | | NULL | Human description |
| `updated_by` | INT | YES | MUL, FK | NULL | Last editor user ID |
| `updated_at` | TIMESTAMP | NO | | CURRENT_TIMESTAMP ON UPDATE | Last modified |

---

### 22. `complaints`
| Column | Type | Nullable | Key | Default | Description |
|---|---|---|---|---|---|
| `id` | INT | NO | PRI | AUTO_INCREMENT | Ticket record ID |
| `customer_id` | INT | NO | MUL, FK | - | Submitter FK to `users.id` |
| `subject` | VARCHAR(150) | NO | | - | Ticket title |
| `message` | TEXT | NO | | - | Grievance narrative |
| `status` | ENUM('open','under_review','resolved','closed') | NO | MUL | 'open' | Resolution status |
| `admin_response`| TEXT | YES | | NULL | Administrator reply |
| `responded_by` | INT | YES | MUL, FK | NULL | Responding admin FK to `users` |
| `created_at` | TIMESTAMP | NO | | CURRENT_TIMESTAMP | Filing timestamp |
| `updated_at` | TIMESTAMP | NO | | CURRENT_TIMESTAMP ON UPDATE | Last updated |
