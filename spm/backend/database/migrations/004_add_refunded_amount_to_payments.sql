-- Migration 004: Add Refunded Amount Column to Payments Table
-- Tracks partial refund amounts cumulative total

ALTER TABLE payments 
ADD COLUMN refunded_amount DECIMAL(10, 2) NOT NULL DEFAULT 0.00 AFTER amount;
