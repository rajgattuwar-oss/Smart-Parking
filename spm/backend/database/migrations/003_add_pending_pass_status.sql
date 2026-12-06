-- Migration 003: Add Pending Status to Parking Passes
ALTER TABLE parking_passes
MODIFY COLUMN status ENUM('pending', 'active', 'expired', 'revoked') NOT NULL DEFAULT 'pending';

ALTER TABLE parking_passes
MODIFY COLUMN payment_status ENUM('pending', 'paid', 'failed') NOT NULL DEFAULT 'pending';
