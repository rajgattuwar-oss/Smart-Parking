# SmartPark — Quality Assurance & Automated Testing Report

## 1. Test Suite Overview

- **Test Framework:** `pytest 9.2.0`
- **Execution Target:** Dedicated test database `smartpark_test_db`
- **Execution Mode:** Automated regression & integration test suite (`backend/tests/test_smartpark.py`)
- **Total Test Cases Executed:** 15
- **Pass Rate:** 100% (15 Passed, 0 Failed, 0 Skipped)

---

## 2. Test Execution Results Matrix

| Test ID | Module / Test Case | Target Tested | Status | Notes |
|---|---|---|---|---|
| TC-01 | `test_database_tables_exist` | Schema Integrity | **PASSED** | Verified all 22 normalized 3NF tables present in live MySQL DB. |
| TC-02 | `test_foreign_key_constraint` | Referential Constraints | **PASSED** | Verified FK violation raises DB exception when referencing non-existent parent. |
| TC-03 | `test_unique_constraint` | Uniqueness Constraints | **PASSED** | Verified unique email constraint blocks duplicate registrations. |
| TC-04 | `test_password_hashing_and_verification` | Security & Cryptography | **PASSED** | Verified Scrypt hashing produces distinct salts and validates valid/invalid credentials. |
| TC-05 | `test_token_generation_and_tamper_detection` | Auth Middleware | **PASSED** | Verified HMAC-SHA256 signature validation and rejection of altered token payloads. |
| TC-06 | `test_customer_registration_and_login_api` | Auth Controller | **PASSED** | Verified end-to-end customer registration, user insertion, profile creation, and login. |
| TC-07 | `test_invalid_login` | Auth Controller | **PASSED** | Verified HTTP 401 Unauthorized returned for non-existent users or wrong passwords. |
| TC-08 | `test_reservation_and_conflict_prevention` | Concurrency & Bookings | **PASSED** | Verified successful reservation creation, confirmed overlapping time window booking raises ValueError, and cancellation re-opens slot. |
| TC-09 | `test_parking_entry_and_exit_workflow` | Gate Operations | **PASSED** | Verified QR check-in, slot occupied transition, duplicate entry rejection, exit fee calculation, slot release, and waitlist trigger. |
| TC-10 | `test_fee_calculator_grace_period` | Tariff Engine | **PASSED** | Verified exit under 15-minute grace period results in INR 0.00 tariff. |
| TC-11 | `test_fee_calculator_hourly_and_overstay_penalty`| Tariff & Penalties | **PASSED** | Verified hourly ceiling rounding and overstay violation penalty calculation past reservation end time. |
| TC-12 | `test_waitlist_queue_and_allocation` | Queuing Engine | **PASSED** | Verified FIFO waitlist entry creation, queue numbering, and duplicate request blocking. |
| TC-13 | `test_parking_pass_purchase_and_validation` | Prepaid Passes | **PASSED** | Verified pass issuance, ledger recording, and active pass verification for customer vehicle. |
| TC-14 | `test_maintenance_reporting_and_resolution` | Defect Management | **PASSED** | Verified reporting marks slot 'maintenance', resolution records notes and safely reopens slot. |
| TC-15 | `test_admin_dashboard_stats` | Live MySQL Analytics | **PASSED** | Verified aggregation queries return non-zero real database counts for slots, users, and facilities. |

---

## 3. Concurrency & Integrity Findings

- **Race Condition Verification:** When two simultaneous reservation requests target the same slot for overlapping time windows, MySQL's `FOR UPDATE` row lock forces sequential evaluation, rejecting the conflicting second request with `ValueError: The slot is already booked for the selected time window.`
- **Safe Slot Reopening:** Slot status is never blindly marked `available` upon closing maintenance. The service inspects for upcoming active bookings before releasing the slot.
- **Zero Mock Data In Regression:** The automated test runner interacts strictly with real MySQL tables, verifying genuine transactional commits and rollbacks.
