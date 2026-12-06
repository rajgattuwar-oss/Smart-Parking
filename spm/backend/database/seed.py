import os
import sys
from pathlib import Path
from werkzeug.security import generate_password_hash

# Add backend to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config import Config
from database.connection import get_db_cursor

def seed_database(db_name=None):
    target_db = db_name or Config.DB_NAME
    print(f"Seeding database `{target_db}` with initial system configuration and facilities...")

    with get_db_cursor(commit=True, database_name=target_db) as (cursor, conn):
        # 1. System Settings
        settings = [
            ('default_grace_period_mins', '15', 'Grace period in minutes before hourly charges begin or after reservation start'),
            ('waitlist_offer_timeout_mins', '15', 'Time window in minutes for a customer to accept a waitlist offer'),
            ('overstay_penalty_per_hour', '50.00', 'Penalty charge per hour for unreserved overstaying'),
            ('simulated_payment_mode', 'true', 'Enable simulated payment processing for demonstration'),
            ('system_currency', 'INR', 'Currency code for display and processing'),
            ('max_advance_booking_days', '7', 'Maximum days in advance a reservation can be made'),
            ('platform_support_email', 'support@smartpark.com', 'Official support contact email')
        ]
        for key, val, desc in settings:
            cursor.execute("""
                INSERT INTO system_settings (setting_key, setting_value, description)
                VALUES (%s, %s, %s)
                ON DUPLICATE KEY UPDATE setting_value = VALUES(setting_value), description = VALUES(description)
            """, (key, val, desc))

        # 2. Seed Admin User
        admin_email = 'admin@smartpark.com'
        cursor.execute("SELECT id FROM users WHERE email = %s", (admin_email,))
        admin_row = cursor.fetchone()
        if not admin_row:
            admin_pwd = generate_password_hash('Admin@SmartPark2026')
            cursor.execute("""
                INSERT INTO users (role, email, password_hash, full_name, phone, is_active)
                VALUES ('admin', %s, %s, 'System Administrator', '+91 9876543210', TRUE)
            """, (admin_email, admin_pwd))
            admin_id = cursor.lastrowid
            print(f"Created default Admin user: {admin_email} (ID: {admin_id})")
        else:
            admin_id = admin_row['id']
            print(f"Admin user {admin_email} already exists (ID: {admin_id})")

        # 3. Seed Initial Staff User (staff can operate across all lots)
        staff_email = 'staff@smartpark.com'
        cursor.execute("SELECT id FROM users WHERE email = %s", (staff_email,))
        staff_row = cursor.fetchone()
        if not staff_row:
            staff_pwd = generate_password_hash('Staff@SmartPark2026')
            cursor.execute("""
                INSERT INTO users (role, email, password_hash, full_name, phone, is_active)
                VALUES ('staff', %s, %s, 'Chief Operations Staff', '+91 9876543211', TRUE)
            """, (staff_email, staff_pwd))
            staff_id = cursor.lastrowid
            cursor.execute("""
                INSERT INTO staff_profiles (user_id, employee_id, designation, shift)
                VALUES (%s, 'EMP-SP-001', 'Facility Operations Specialist', 'flexible')
            """, (staff_id,))
            print(f"Created default Staff user: {staff_email} (ID: {staff_id})")
        else:
            staff_id = staff_row['id']
            print(f"Staff user {staff_email} already exists (ID: {staff_id})")

        # 4. Facilities, Floors, Zones, and Slots
        # Facility 1: Metro Central Mall & Transit Hub
        cursor.execute("SELECT id FROM parking_facilities WHERE code = 'FAC-METRO-01'")
        fac1 = cursor.fetchone()
        if not fac1:
            cursor.execute("""
                INSERT INTO parking_facilities (name, code, address, city, state, postal_code, total_floors, operating_hours, is_active)
                VALUES ('Metro Central Mall & Transit Hub', 'FAC-METRO-01', '101 Junction Blvd, Central District', 'Metro City', 'Maharashtra', '400001', 2, '24/7', TRUE)
            """)
            fac1_id = cursor.lastrowid
            print(f"Created Facility 1: Metro Central (ID: {fac1_id})")

            # Floors
            cursor.execute("INSERT INTO parking_floors (facility_id, floor_number, floor_name) VALUES (%s, 1, 'Ground Floor')", (fac1_id,))
            floor1_id = cursor.lastrowid
            cursor.execute("INSERT INTO parking_floors (facility_id, floor_number, floor_name) VALUES (%s, 2, 'Level 1')", (fac1_id,))
            floor2_id = cursor.lastrowid

            # Zones on Ground Floor
            cursor.execute("INSERT INTO parking_zones (floor_id, zone_name, zone_type) VALUES (%s, 'Zone A', 'standard')", (floor1_id,))
            zone_a_id = cursor.lastrowid
            cursor.execute("INSERT INTO parking_zones (floor_id, zone_name, zone_type) VALUES (%s, 'Zone B (EV Bay)', 'ev_charging')", (floor1_id,))
            zone_b_id = cursor.lastrowid

            # Zones on Level 1
            cursor.execute("INSERT INTO parking_zones (floor_id, zone_name, zone_type) VALUES (%s, 'Zone C (Two-Wheelers)', 'standard')", (floor2_id,))
            zone_c_id = cursor.lastrowid
            cursor.execute("INSERT INTO parking_zones (floor_id, zone_name, zone_type) VALUES (%s, 'Zone D (VIP & Accessible)', 'vip')", (floor2_id,))
            zone_d_id = cursor.lastrowid

            # Slots in Zone A (Four-wheelers standard)
            for i in range(1, 9):
                slot_no = f"A-{i:02d}"
                cursor.execute("""
                    INSERT INTO parking_slots (zone_id, slot_number, slot_type, supported_vehicle_type, status, base_hourly_rate)
                    VALUES (%s, %s, 'standard', 'four_wheeler', 'available', 40.00)
                """, (zone_a_id, slot_no))

            # Slots in Zone B (EV Charging)
            for i in range(1, 5):
                slot_no = f"B-{i:02d}"
                cursor.execute("""
                    INSERT INTO parking_slots (zone_id, slot_number, slot_type, supported_vehicle_type, status, base_hourly_rate)
                    VALUES (%s, %s, 'ev_charging', 'ev', 'available', 60.00)
                """, (zone_b_id, slot_no))

            # Slots in Zone C (Two-wheelers)
            for i in range(1, 9):
                slot_no = f"C-{i:02d}"
                cursor.execute("""
                    INSERT INTO parking_slots (zone_id, slot_number, slot_type, supported_vehicle_type, status, base_hourly_rate)
                    VALUES (%s, %s, 'compact', 'two_wheeler', 'available', 20.00)
                """, (zone_c_id, slot_no))

            # Slots in Zone D (VIP & Accessible)
            for i in range(1, 3):
                cursor.execute("""
                    INSERT INTO parking_slots (zone_id, slot_number, slot_type, supported_vehicle_type, status, base_hourly_rate)
                    VALUES (%s, %s, 'vip', 'four_wheeler', 'available', 80.00)
                """, (zone_d_id, f"D-VIP-{i:02d}"))
            for i in range(3, 5):
                cursor.execute("""
                    INSERT INTO parking_slots (zone_id, slot_number, slot_type, supported_vehicle_type, status, base_hourly_rate)
                    VALUES (%s, %s, 'handicapped', 'four_wheeler', 'available', 30.00)
                """, (zone_d_id, f"D-ACC-{i:02d}"))

        # Facility 2: Cyber City Tech Park
        cursor.execute("SELECT id FROM parking_facilities WHERE code = 'FAC-CYBER-02'")
        fac2 = cursor.fetchone()
        if not fac2:
            cursor.execute("""
                INSERT INTO parking_facilities (name, code, address, city, state, postal_code, total_floors, operating_hours, is_active)
                VALUES ('Cyber City Tech Park', 'FAC-CYBER-02', '45 Innovation Way, IT Expressway', 'Techopolis', 'Telangana', '500081', 1, '06:00 - 23:00', TRUE)
            """)
            fac2_id = cursor.lastrowid
            print(f"Created Facility 2: Cyber City Tech Park (ID: {fac2_id})")

            # Floors
            cursor.execute("INSERT INTO parking_floors (facility_id, floor_number, floor_name) VALUES (%s, 1, 'Basement Level 1')", (fac2_id,))
            f2_floor1_id = cursor.lastrowid

            # Zones
            cursor.execute("INSERT INTO parking_zones (floor_id, zone_name, zone_type) VALUES (%s, 'Tech Zone Standard', 'standard')", (f2_floor1_id,))
            tz_std_id = cursor.lastrowid
            cursor.execute("INSERT INTO parking_zones (floor_id, zone_name, zone_type) VALUES (%s, 'Tech Zone Heavy & Van', 'standard')", (f2_floor1_id,))
            tz_hvy_id = cursor.lastrowid

            # Standard slots
            for i in range(1, 7):
                cursor.execute("""
                    INSERT INTO parking_slots (zone_id, slot_number, slot_type, supported_vehicle_type, status, base_hourly_rate)
                    VALUES (%s, %s, 'standard', 'four_wheeler', 'available', 35.00)
                """, (tz_std_id, f"T-{i:02d}"))

            # Large / Heavy slots
            for i in range(1, 4):
                cursor.execute("""
                    INSERT INTO parking_slots (zone_id, slot_number, slot_type, supported_vehicle_type, status, base_hourly_rate)
                    VALUES (%s, %s, 'large', 'heavy_vehicle', 'available', 70.00)
                """, (tz_hvy_id, f"HV-{i:02d}"))

        # 5. Rate Rules (Default matrix)
        cursor.execute("SELECT COUNT(*) AS cnt FROM rate_rules")
        if cursor.fetchone()['cnt'] == 0:
            rate_entries = [
                # Global defaults (facility_id = NULL)
                (None, 'two_wheeler', 'compact', 20.00, 15, 200.00),
                (None, 'two_wheeler', 'standard', 20.00, 15, 200.00),
                (None, 'four_wheeler', 'standard', 40.00, 15, 400.00),
                (None, 'four_wheeler', 'compact', 35.00, 15, 350.00),
                (None, 'four_wheeler', 'large', 50.00, 15, 500.00),
                (None, 'four_wheeler', 'vip', 80.00, 15, 800.00),
                (None, 'four_wheeler', 'handicapped', 30.00, 15, 300.00),
                (None, 'ev', 'ev_charging', 60.00, 15, 600.00),
                (None, 'ev', 'standard', 40.00, 15, 400.00),
                (None, 'heavy_vehicle', 'large', 70.00, 15, 700.00)
            ]
            for fac_id, vtype, stype, hrate, grace, dmax in rate_entries:
                cursor.execute("""
                    INSERT INTO rate_rules (facility_id, vehicle_type, slot_type, hourly_rate, grace_period_mins, daily_max_rate, is_active)
                    VALUES (%s, %s, %s, %s, %s, %s, TRUE)
                """, (fac_id, vtype, stype, hrate, grace, dmax))
            print("Seeded baseline rate rules matrix.")

    print(f"Database `{target_db}` seeding completed successfully.")

if __name__ == '__main__':
    target = sys.argv[1] if len(sys.argv) > 1 else Config.DB_NAME
    seed_database(target)
