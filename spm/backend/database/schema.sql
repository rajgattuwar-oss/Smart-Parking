-- ============================================================================
-- Smart Parking Management System (SmartPark)
-- Relational Database Schema (MySQL 8.0)
-- Strict 3NF Normalized Design with Foreign Keys, Constraints, and Indexes
-- SAFE INITIALIZATION: Uses CREATE TABLE IF NOT EXISTS. No DROP TABLE statements.
-- ============================================================================

-- Disable foreign key checks during initial creation
SET FOREIGN_KEY_CHECKS = 0;

-- ----------------------------------------------------------------------------
-- Table: schema_migrations
-- Tracks database schema migration history and prevents re-execution
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS schema_migrations (
    id INT AUTO_INCREMENT PRIMARY KEY,
    migration_name VARCHAR(100) NOT NULL UNIQUE,
    batch INT NOT NULL DEFAULT 1,
    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: users
-- Core authentication and user account identity
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    role ENUM('customer', 'staff', 'admin') NOT NULL,
    email VARCHAR(100) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    full_name VARCHAR(100) NOT NULL,
    phone VARCHAR(20) NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_user_role (role),
    INDEX idx_user_email (email)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: staff_profiles
-- Extended details for staff members
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS staff_profiles (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL UNIQUE,
    employee_id VARCHAR(50) NOT NULL UNIQUE,
    designation VARCHAR(50) DEFAULT 'Parking Attendant',
    shift ENUM('morning', 'afternoon', 'night', 'flexible') DEFAULT 'flexible',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_staff_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: customer_profiles
-- Extended details for registered customers
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS customer_profiles (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL UNIQUE,
    address VARCHAR(255) NULL,
    emergency_contact VARCHAR(20) NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_customer_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: vehicles
-- Registered customer vehicles
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vehicles (
    id INT AUTO_INCREMENT PRIMARY KEY,
    customer_id INT NOT NULL,
    license_plate VARCHAR(20) NOT NULL UNIQUE,
    vehicle_type ENUM('two_wheeler', 'four_wheeler', 'heavy_vehicle', 'ev') NOT NULL,
    make VARCHAR(50) NULL,
    model VARCHAR(50) NULL,
    color VARCHAR(30) NULL,
    is_default BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_vehicle_customer FOREIGN KEY (customer_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_vehicle_type (vehicle_type)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: parking_facilities
-- Physical parking locations / lots
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS parking_facilities (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    code VARCHAR(20) NOT NULL UNIQUE,
    address VARCHAR(255) NOT NULL,
    city VARCHAR(50) NOT NULL,
    state VARCHAR(50) NULL,
    postal_code VARCHAR(20) NULL,
    total_floors INT NOT NULL DEFAULT 1,
    operating_hours VARCHAR(100) DEFAULT '24/7',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_facility_city (city)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: parking_floors
-- Floors within a parking facility
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS parking_floors (
    id INT AUTO_INCREMENT PRIMARY KEY,
    facility_id INT NOT NULL,
    floor_number INT NOT NULL,
    floor_name VARCHAR(50) NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT fk_floor_facility FOREIGN KEY (facility_id) REFERENCES parking_facilities(id) ON DELETE CASCADE,
    CONSTRAINT uk_facility_floor UNIQUE (facility_id, floor_number)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: parking_zones
-- Designated sections / zones within a floor
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS parking_zones (
    id INT AUTO_INCREMENT PRIMARY KEY,
    floor_id INT NOT NULL,
    zone_name VARCHAR(50) NOT NULL,
    zone_type ENUM('standard', 'ev_charging', 'disabled', 'vip', 'valet') DEFAULT 'standard',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    CONSTRAINT fk_zone_floor FOREIGN KEY (floor_id) REFERENCES parking_floors(id) ON DELETE CASCADE,
    CONSTRAINT uk_floor_zone UNIQUE (floor_id, zone_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: parking_slots
-- Individual physical parking bays
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS parking_slots (
    id INT AUTO_INCREMENT PRIMARY KEY,
    zone_id INT NOT NULL,
    slot_number VARCHAR(30) NOT NULL,
    slot_type ENUM('standard', 'compact', 'large', 'ev_charging', 'handicapped', 'vip') NOT NULL DEFAULT 'standard',
    supported_vehicle_type ENUM('two_wheeler', 'four_wheeler', 'heavy_vehicle', 'ev', 'any') NOT NULL DEFAULT 'four_wheeler',
    status ENUM('available', 'reserved', 'occupied', 'maintenance', 'blocked') NOT NULL DEFAULT 'available',
    base_hourly_rate DECIMAL(10, 2) NOT NULL DEFAULT 20.00,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_slot_zone FOREIGN KEY (zone_id) REFERENCES parking_zones(id) ON DELETE CASCADE,
    CONSTRAINT uk_zone_slot UNIQUE (zone_id, slot_number),
    INDEX idx_slot_status (status),
    INDEX idx_slot_type (slot_type)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: rate_rules
-- Pricing logic, vehicle/slot rates, grace period, and daily caps
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS rate_rules (
    id INT AUTO_INCREMENT PRIMARY KEY,
    facility_id INT NULL,
    vehicle_type ENUM('two_wheeler', 'four_wheeler', 'heavy_vehicle', 'ev') NOT NULL,
    slot_type ENUM('standard', 'compact', 'large', 'ev_charging', 'handicapped', 'vip') NOT NULL,
    hourly_rate DECIMAL(10, 2) NOT NULL,
    grace_period_mins INT NOT NULL DEFAULT 15,
    daily_max_rate DECIMAL(10, 2) NULL,
    effective_from DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    effective_to DATETIME NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_rate_facility FOREIGN KEY (facility_id) REFERENCES parking_facilities(id) ON DELETE CASCADE,
    INDEX idx_rate_lookup (facility_id, vehicle_type, slot_type, is_active)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: reservations
-- Slot pre-bookings with QR security tokens
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS reservations (
    id INT AUTO_INCREMENT PRIMARY KEY,
    reservation_code VARCHAR(30) NOT NULL UNIQUE,
    customer_id INT NOT NULL,
    vehicle_id INT NOT NULL,
    slot_id INT NOT NULL,
    start_time DATETIME NOT NULL,
    end_time DATETIME NOT NULL,
    estimated_amount DECIMAL(10, 2) NOT NULL,
    qr_token VARCHAR(64) NOT NULL UNIQUE,
    status ENUM('confirmed', 'active', 'completed', 'cancelled', 'expired') NOT NULL DEFAULT 'confirmed',
    cancellation_reason VARCHAR(255) NULL,
    cancelled_at DATETIME NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_res_customer FOREIGN KEY (customer_id) REFERENCES users(id) ON DELETE RESTRICT,
    CONSTRAINT fk_res_vehicle FOREIGN KEY (vehicle_id) REFERENCES vehicles(id) ON DELETE RESTRICT,
    CONSTRAINT fk_res_slot FOREIGN KEY (slot_id) REFERENCES parking_slots(id) ON DELETE RESTRICT,
    INDEX idx_res_slot_time (slot_id, start_time, end_time, status),
    INDEX idx_res_status (status),
    INDEX idx_res_qr (qr_token)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: parking_sessions
-- Real-time physical parking sessions (Entry to Exit)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS parking_sessions (
    id INT AUTO_INCREMENT PRIMARY KEY,
    session_code VARCHAR(30) NOT NULL UNIQUE,
    reservation_id INT NULL,
    slot_id INT NOT NULL,
    vehicle_id INT NOT NULL,
    customer_id INT NOT NULL,
    entry_staff_id INT NULL,
    exit_staff_id INT NULL,
    entry_time DATETIME NOT NULL,
    exit_time DATETIME NULL,
    duration_minutes INT NULL,
    billed_rate_snapshot JSON NULL,
    parking_fee DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    penalty_fee DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    total_amount DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    status ENUM('active', 'completed') NOT NULL DEFAULT 'active',
    payment_status ENUM('pending', 'paid', 'waived') NOT NULL DEFAULT 'pending',
    notes TEXT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_session_res FOREIGN KEY (reservation_id) REFERENCES reservations(id) ON DELETE SET NULL,
    CONSTRAINT fk_session_slot FOREIGN KEY (slot_id) REFERENCES parking_slots(id) ON DELETE RESTRICT,
    CONSTRAINT fk_session_vehicle FOREIGN KEY (vehicle_id) REFERENCES vehicles(id) ON DELETE RESTRICT,
    CONSTRAINT fk_session_customer FOREIGN KEY (customer_id) REFERENCES users(id) ON DELETE RESTRICT,
    CONSTRAINT fk_session_entry_staff FOREIGN KEY (entry_staff_id) REFERENCES users(id) ON DELETE SET NULL,
    CONSTRAINT fk_session_exit_staff FOREIGN KEY (exit_staff_id) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_session_status (status),
    INDEX idx_session_slot_status (slot_id, status),
    INDEX idx_session_times (entry_time, exit_time)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: parking_passes
-- Long-term prepaid passes (Daily, Weekly, Monthly, Custom)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS parking_passes (
    id INT AUTO_INCREMENT PRIMARY KEY,
    pass_code VARCHAR(30) NOT NULL UNIQUE,
    customer_id INT NOT NULL,
    vehicle_id INT NOT NULL,
    facility_id INT NULL,
    pass_type ENUM('daily', 'weekly', 'monthly', 'custom') NOT NULL,
    price DECIMAL(10, 2) NOT NULL,
    valid_from DATETIME NOT NULL,
    valid_until DATETIME NOT NULL,
    status ENUM('pending', 'active', 'expired', 'revoked') NOT NULL DEFAULT 'pending',
    payment_status ENUM('pending', 'paid', 'failed') NOT NULL DEFAULT 'pending',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_pass_customer FOREIGN KEY (customer_id) REFERENCES users(id) ON DELETE RESTRICT,
    CONSTRAINT fk_pass_vehicle FOREIGN KEY (vehicle_id) REFERENCES vehicles(id) ON DELETE RESTRICT,
    CONSTRAINT fk_pass_facility FOREIGN KEY (facility_id) REFERENCES parking_facilities(id) ON DELETE SET NULL,
    INDEX idx_pass_validity (vehicle_id, status, valid_until)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: payments
-- Financial transactions (Simulated and Gateway-ready)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS payments (
    id INT AUTO_INCREMENT PRIMARY KEY,
    payment_reference VARCHAR(64) NOT NULL UNIQUE,
    session_id INT NULL,
    reservation_id INT NULL,
    pass_id INT NULL,
    customer_id INT NOT NULL,
    amount DECIMAL(10, 2) NOT NULL,
    refunded_amount DECIMAL(10, 2) NOT NULL DEFAULT 0.00,
    currency VARCHAR(10) NOT NULL DEFAULT 'INR',
    payment_mode ENUM('simulated', 'gateway_mock', 'stripe', 'razorpay', 'cash') NOT NULL DEFAULT 'simulated',
    payment_method ENUM('upi', 'credit_card', 'debit_card', 'net_banking', 'cash', 'wallet') NOT NULL DEFAULT 'upi',
    status ENUM('pending', 'successful', 'failed', 'refunded', 'partially_refunded', 'cancelled') NOT NULL DEFAULT 'pending',
    gateway_transaction_id VARCHAR(100) NULL,
    gateway_response JSON NULL,
    is_simulated BOOLEAN NOT NULL DEFAULT TRUE,
    paid_at DATETIME NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_payment_session FOREIGN KEY (session_id) REFERENCES parking_sessions(id) ON DELETE SET NULL,
    CONSTRAINT fk_payment_res FOREIGN KEY (reservation_id) REFERENCES reservations(id) ON DELETE SET NULL,
    CONSTRAINT fk_payment_pass FOREIGN KEY (pass_id) REFERENCES parking_passes(id) ON DELETE SET NULL,
    CONSTRAINT fk_payment_customer FOREIGN KEY (customer_id) REFERENCES users(id) ON DELETE RESTRICT,
    INDEX idx_payment_status (status),
    INDEX idx_payment_ref (payment_reference)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: refunds
-- Payment refund records
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS refunds (
    id INT AUTO_INCREMENT PRIMARY KEY,
    refund_reference VARCHAR(64) NOT NULL UNIQUE,
    payment_id INT NOT NULL,
    amount DECIMAL(10, 2) NOT NULL,
    reason VARCHAR(255) NOT NULL,
    processed_by INT NOT NULL,
    status ENUM('requested', 'approved', 'processed', 'rejected') NOT NULL DEFAULT 'processed',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_refund_payment FOREIGN KEY (payment_id) REFERENCES payments(id) ON DELETE RESTRICT,
    CONSTRAINT fk_refund_staff FOREIGN KEY (processed_by) REFERENCES users(id) ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: waitlists
-- Real-time waiting list queue when facilities/slots are full
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS waitlists (
    id INT AUTO_INCREMENT PRIMARY KEY,
    facility_id INT NOT NULL,
    customer_id INT NOT NULL,
    vehicle_type ENUM('two_wheeler', 'four_wheeler', 'heavy_vehicle', 'ev') NOT NULL,
    preferred_slot_type ENUM('standard', 'compact', 'large', 'ev_charging', 'handicapped', 'vip', 'any') DEFAULT 'any',
    queue_position INT NOT NULL,
    status ENUM('waiting', 'offered', 'accepted', 'expired', 'cancelled') NOT NULL DEFAULT 'waiting',
    offered_slot_id INT NULL,
    offer_expires_at DATETIME NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_waitlist_facility FOREIGN KEY (facility_id) REFERENCES parking_facilities(id) ON DELETE CASCADE,
    CONSTRAINT fk_waitlist_customer FOREIGN KEY (customer_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_waitlist_slot FOREIGN KEY (offered_slot_id) REFERENCES parking_slots(id) ON DELETE SET NULL,
    INDEX idx_waitlist_queue (facility_id, status, queue_position)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: maintenance_records
-- Slot defects, repair reports, and maintenance states
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS maintenance_records (
    id INT AUTO_INCREMENT PRIMARY KEY,
    slot_id INT NOT NULL,
    reported_by INT NOT NULL,
    resolved_by INT NULL,
    issue_type ENUM('sensor_malfunction', 'surface_damage', 'ev_charger_fault', 'paint_marking', 'cleaning', 'obstruction', 'other') NOT NULL,
    severity ENUM('low', 'medium', 'high', 'critical') DEFAULT 'medium',
    description TEXT NOT NULL,
    status ENUM('reported', 'in_progress', 'resolved', 'closed') NOT NULL DEFAULT 'reported',
    resolution_notes TEXT NULL,
    reported_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    resolved_at DATETIME NULL,
    CONSTRAINT fk_maint_slot FOREIGN KEY (slot_id) REFERENCES parking_slots(id) ON DELETE CASCADE,
    CONSTRAINT fk_maint_reporter FOREIGN KEY (reported_by) REFERENCES users(id) ON DELETE RESTRICT,
    CONSTRAINT fk_maint_resolver FOREIGN KEY (resolved_by) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_maint_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: feedback
-- Customer ratings & comments post-parking (strictly 1 review per session)
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS feedback (
    id INT AUTO_INCREMENT PRIMARY KEY,
    session_id INT NOT NULL UNIQUE,
    customer_id INT NOT NULL,
    rating INT NOT NULL,
    comments TEXT NULL,
    is_approved BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_feedback_session FOREIGN KEY (session_id) REFERENCES parking_sessions(id) ON DELETE CASCADE,
    CONSTRAINT fk_feedback_customer FOREIGN KEY (customer_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT chk_rating CHECK (rating >= 1 AND rating <= 5)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: penalties
-- Overstaying, unauthorized parking, damage charges
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS penalties (
    id INT AUTO_INCREMENT PRIMARY KEY,
    session_id INT NULL,
    reservation_id INT NULL,
    customer_id INT NOT NULL,
    penalty_type ENUM('overstay', 'unauthorized_parking', 'slot_damage', 'late_exit', 'lost_ticket', 'other') NOT NULL,
    amount DECIMAL(10, 2) NOT NULL,
    reason VARCHAR(255) NOT NULL,
    status ENUM('pending', 'paid', 'waived') NOT NULL DEFAULT 'pending',
    issued_by INT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    paid_at DATETIME NULL,
    CONSTRAINT fk_penalty_session FOREIGN KEY (session_id) REFERENCES parking_sessions(id) ON DELETE SET NULL,
    CONSTRAINT fk_penalty_res FOREIGN KEY (reservation_id) REFERENCES reservations(id) ON DELETE SET NULL,
    CONSTRAINT fk_penalty_customer FOREIGN KEY (customer_id) REFERENCES users(id) ON DELETE RESTRICT,
    CONSTRAINT fk_penalty_issuer FOREIGN KEY (issued_by) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_penalty_customer (customer_id, status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: notifications
-- In-app notification messages
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS notifications (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    title VARCHAR(150) NOT NULL,
    message TEXT NOT NULL,
    notification_type ENUM('booking', 'cancellation', 'expiration', 'payment', 'waitlist', 'maintenance', 'pass', 'penalty', 'system') NOT NULL,
    reference_id VARCHAR(50) NULL,
    is_read BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_notif_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    INDEX idx_user_unread (user_id, is_read, created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: audit_logs
-- Immutable action & security audit trail
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS audit_logs (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NULL,
    action VARCHAR(100) NOT NULL,
    entity_type VARCHAR(50) NOT NULL,
    entity_id VARCHAR(50) NULL,
    ip_address VARCHAR(45) NULL,
    details JSON NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_audit_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_audit_created (created_at),
    INDEX idx_audit_action (action)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: system_settings
-- Configurable platform thresholds, grace periods, and policies
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS system_settings (
    id INT AUTO_INCREMENT PRIMARY KEY,
    setting_key VARCHAR(50) NOT NULL UNIQUE,
    setting_value VARCHAR(255) NOT NULL,
    description VARCHAR(255) NULL,
    updated_by INT NULL,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_settings_user FOREIGN KEY (updated_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- ----------------------------------------------------------------------------
-- Table: complaints
-- Customer support tickets and grievances
-- ----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS complaints (
    id INT AUTO_INCREMENT PRIMARY KEY,
    customer_id INT NOT NULL,
    subject VARCHAR(150) NOT NULL,
    message TEXT NOT NULL,
    status ENUM('open', 'under_review', 'resolved', 'closed') NOT NULL DEFAULT 'open',
    admin_response TEXT NULL,
    responded_by INT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    CONSTRAINT fk_complaint_customer FOREIGN KEY (customer_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_complaint_admin FOREIGN KEY (responded_by) REFERENCES users(id) ON DELETE SET NULL,
    INDEX idx_complaint_status (status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

SET FOREIGN_KEY_CHECKS = 1;
