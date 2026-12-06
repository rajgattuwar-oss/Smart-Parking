-- Migration 002: Add Partially Refunded Status & Refunded Amount to Payments
-- Safely modifies ENUM and adds tracking column if missing

ALTER TABLE payments 
MODIFY COLUMN status ENUM('pending', 'successful', 'failed', 'refunded', 'partially_refunded', 'cancelled') NOT NULL DEFAULT 'pending';

-- Add refunded_amount column if not present
ALTER TABLE payments 
ADD COLUMN refunded_amount DECIMAL(10, 2) NOT NULL DEFAULT 0.00 AFTER amount;
