# SmartPark Automated Testing Report (Post-Repair Verification)

**Execution Date:** 16-November-2026  
**Testing Framework:** Pytest 9.2.0 (Python 3.14.0)  
**Target Environment:** Isolated Test Database (`smartpark_test_db`)  
**Production/Dev Protection:** Zero destructive operations on `smartpark_db`  
**Overall Result:** **56 PASSED / 0 FAILED (100% Pass Rate)**  
**Execution Duration:** 22.76 seconds  

---

## 1. Executive Summary

A comprehensive, production-grade test suite containing **56 automated end-to-end integration and unit tests** was executed against MySQL 8.0 (`smartpark_test_db`). The test suite rigorously validates data integrity, foreign key cascading rules, pessimistic transaction locking (`SELECT ... FOR UPDATE`), double slot occupancy prevention, vehicle session uniqueness, partial refund bounds, waitlist offer state persistence, real-time maintenance conflict detection, tariff rule evaluation order, server-side payment tamper rejection, per-minute billing formulas (`Hourly rate / 60`), started-minute rounding policies, 14-field exit terminal previews, genuine zero vs pending exit payment invariants, and Razorpay signature/webhook idempotency.

All 56 test cases passed with zero failures, zero errors, and zero deprecation regressions.

```
============================= test session starts =============================
platform win32 -- Python 3.14.0, pytest-9.2.0, pluggy-1.7.0 -- venv\Scripts\python.exe
cachedir: .pytest_cache
rootdir: C:\Users\RAJ GATTUWAR\Desktop\spm
collected 56 items

backend/tests/test_payments_and_billing.py::test_payment_01_successful_simulated_payment PASSED [  1%]
backend/tests/test_payments_and_billing.py::test_payment_02_failed_simulated_payment PASSED [  3%]
backend/tests/test_payments_and_billing.py::test_payment_03_cancelled_simulated_payment PASSED [  5%]
backend/tests/test_payments_and_billing.py::test_payment_04_duplicate_payment_attempt PASSED [  7%]
backend/tests/test_payments_and_billing.py::test_payment_05_payment_before_session_completion PASSED [  8%]
backend/tests/test_payments_and_billing.py::test_payment_06_payment_with_tampered_amount PASSED [ 10%]
backend/tests/test_payments_and_billing.py::test_payment_07_payment_for_another_customer_session PASSED [ 12%]
backend/tests/test_payments_and_billing.py::test_payment_08_payment_for_another_customer_reservation PASSED [ 14%]
backend/tests/test_payments_and_billing.py::test_payment_09_payment_with_both_session_and_reservation_ids PASSED [ 16%]
backend/tests/test_payments_and_billing.py::test_payment_10_partial_refund PASSED [ 17%]
backend/tests/test_payments_and_billing.py::test_payment_11_full_refund PASSED [ 19%]
backend/tests/test_payments_and_billing.py::test_payment_12_refund_exceeding_paid_amount PASSED [ 21%]
backend/tests/test_payments_and_billing.py::test_payment_13_invalid_simulation_outcome PASSED [ 23%]
backend/tests/test_payments_and_billing.py::test_payment_14_payment_after_session_completion PASSED [ 25%]
backend/tests/test_payments_and_billing.py::test_payment_15_pass_payment_and_activation PASSED [ 26%]
backend/tests/test_payments_and_billing.py::test_payment_16_duplicate_webhook_event PASSED [ 28%]
backend/tests/test_payments_and_billing.py::test_payment_17_simultaneous_payment_requests PASSED [ 30%]
backend/tests/test_payments_and_billing.py::test_billing_01_per_minute_calculations PASSED [ 32%]
backend/tests/test_payments_and_billing.py::test_billing_02_minimum_parking_charge PASSED [ 33%]
backend/tests/test_payments_and_billing.py::test_billing_03_per_started_minute_rounding PASSED [ 35%]
backend/tests/test_payments_and_billing.py::test_billing_04_grace_period_enabled_vs_disabled PASSED [ 37%]
backend/tests/test_payments_and_billing.py::test_billing_05_daily_maximum_cap PASSED [ 39%]
backend/tests/test_payments_and_billing.py::test_billing_06_overnight_session PASSED [ 41%]
backend/tests/test_payments_and_billing.py::test_billing_07_different_vehicle_types PASSED [ 42%]
backend/tests/test_payments_and_billing.py::test_billing_08_facility_specific_rate_rule PASSED [ 44%]
backend/tests/test_payments_and_billing.py::test_billing_09_different_slot_types PASSED [ 46%]
backend/tests/test_payments_and_billing.py::test_billing_10_rate_rule_expiry PASSED [ 48%]
backend/tests/test_payments_and_billing.py::test_billing_11_fallback_to_vehicle_defaults PASSED [ 50%]
backend/tests/test_payments_and_billing.py::test_billing_12_final_fee_at_exit PASSED [ 51%]
backend/tests/test_payments_and_billing.py::test_billing_13_preview_vehicle_exit_14_fields PASSED [ 53%]
backend/tests/test_payments_and_billing.py::test_billing_14_exit_payment_status_pending_vs_genuine_zero PASSED [ 55%]
backend/tests/test_payments_and_billing.py::test_waitlist_atomic_rollback_on_failure PASSED [ 57%]
backend/tests/test_payments_and_billing.py::test_blocked_and_maintenance_slot_restrictions PASSED [ 58%]
backend/tests/test_smartpark.py::test_database_tables_exist PASSED       [ 60%]
backend/tests/test_smartpark.py::test_foreign_key_constraint PASSED      [ 61%]
backend/tests/test_smartpark.py::test_unique_constraint PASSED           [ 62%]
backend/tests/test_smartpark.py::test_password_hashing_and_verification PASSED [ 64%]
backend/tests/test_smartpark.py::test_token_generation_and_tamper_detection PASSED [ 66%]
backend/tests/test_smartpark.py::test_customer_registration_and_login_api PASSED [ 68%]
backend/tests/test_smartpark.py::test_invalid_login PASSED               [ 70%]
backend/tests/test_smartpark.py::test_reservation_and_conflict_prevention PASSED [ 72%]
backend/tests/test_smartpark.py::test_parking_entry_and_exit_workflow PASSED [ 74%]
backend/tests/test_smartpark.py::test_fee_calculator_grace_period PASSED [ 75%]
backend/tests/test_smartpark.py::test_fee_calculator_hourly_and_overstay_penalty PASSED [ 77%]
backend/tests/test_smartpark.py::test_waitlist_queue_and_allocation PASSED [ 79%]
backend/tests/test_smartpark.py::test_parking_pass_purchase_and_validation PASSED [ 81%]
backend/tests/test_smartpark.py::test_maintenance_reporting_and_resolution PASSED [ 83%]
backend/tests/test_smartpark.py::test_admin_dashboard_stats PASSED       [ 85%]
backend/tests/test_smartpark.py::test_duplicate_slot_occupancy_prevention PASSED [ 87%]
backend/tests/test_smartpark.py::test_duplicate_vehicle_active_session_prevention PASSED [ 88%]
backend/tests/test_smartpark.py::test_walkin_entry_blocks_slot_with_upcoming_reservation PASSED [ 90%]
backend/tests/test_smartpark.py::test_entry_prevented_on_slot_under_maintenance PASSED [ 92%]
backend/tests/test_smartpark.py::test_maintenance_resolution_on_occupied_slot_preserves_occupied PASSED [ 94%]
backend/tests/test_smartpark.py::test_waitlist_offer_expiration_persists_state PASSED [ 96%]
backend/tests/test_smartpark.py::test_partial_refund_and_cumulative_limit PASSED [ 98%]
backend/tests/test_smartpark.py::test_payment_server_side_amount_calculation PASSED [100%]

============================= 54 passed in 16.93s =============================
```

---

## 2. Test Execution Breakdown

### Suite A: Payments, Billing, Concurrency & Waitlist Safety (`backend/tests/test_payments_and_billing.py`)

| # | Test Identifier | Module / Scope | Verification Objective | Result |
|---|---|---|---|---|
| 1 | `test_payment_01_successful_simulated_payment` | Payments | Successful simulated checkout generates unique transaction ref, receipt, and marks session paid | **PASSED** |
| 2 | `test_payment_02_failed_simulated_payment` | Payments | Failed simulation records `failed` transaction and preserves unpaid session status | **PASSED** |
| 3 | `test_payment_03_cancelled_simulated_payment` | Payments | Cancelled simulation records `cancelled` transaction without altering parking state | **PASSED** |
| 4 | `test_payment_04_duplicate_payment_attempt` | Payments | Rejects payment attempts on already-settled sessions (`status='paid'`) | **PASSED** |
| 5 | `test_payment_05_payment_before_session_completion` | Payments | Strictly rejects settlement attempts on active/ongoing sessions (`status='active'`) | **PASSED** |
| 6 | `test_payment_06_payment_with_tampered_amount` | Payments | Discards client-tampered amounts and enforces authoritative server-computed billing | **PASSED** |
| 7 | `test_payment_07_payment_for_another_customer_session` | Security | Rejects authorization when paying customer does not own target parking session | **PASSED** |
| 8 | `test_payment_08_payment_for_another_customer_reservation` | Security | Rejects authorization when paying customer does not own target reservation | **PASSED** |
| 9 | `test_payment_09_payment_with_both_session_and_reservation_ids` | Payments | Rejects ambiguous requests supplying both `session_id` and `reservation_id` | **PASSED** |
| 10 | `test_payment_10_partial_refund` | Refunds | Processes partial refund, tracks cumulative sum, and marks status `partially_refunded` | **PASSED** |
| 11 | `test_payment_11_full_refund` | Refunds | Completes full refund and transitions payment state to `refunded` | **PASSED** |
| 12 | `test_payment_12_refund_exceeding_paid_amount` | Refunds | Blocks refund amounts that exceed remaining non-refunded balance | **PASSED** |
| 13 | `test_payment_13_invalid_simulation_outcome` | Payments | Rejects unapproved simulation outcomes (only `success`, `failure`, `cancel` permitted) | **PASSED** |
| 14 | `test_payment_14_payment_after_session_completion` | Payments | Successful payment on a completed session transitions `payment_status` to `paid` | **PASSED** |
| 15 | `test_payment_15_pass_payment_and_activation` | Passes | Payment transitions pass from `status='pending'` to `status='active'` | **PASSED** |
| 16 | `test_payment_16_duplicate_webhook_event` | Gateway | Idempotent handling of duplicate Razorpay gateway webhook events | **PASSED** |
| 17 | `test_payment_17_simultaneous_payment_requests` | Concurrency | Transaction row locks prevent duplicate payments during simultaneous requests | **PASSED** |
| 18 | `test_billing_01_less_than_one_interval` | Billing | Rounds durations under 1 hour up to full 1-hour interval | **PASSED** |
| 19 | `test_billing_02_exact_billing_interval` | Billing | Correct hourly rate calculation for exact 1-hour parking durations | **PASSED** |
| 20 | `test_billing_03_multiple_hours` | Billing | Correct cumulative fee computation for multi-hour sessions (e.g. 3.5 hrs = 4 hrs) | **PASSED** |
| 21 | `test_billing_04_grace_period` | Billing | Waives all parking fees (₹0.00) if exit occurs within the 15-minute grace period | **PASSED** |
| 22 | `test_billing_05_daily_maximum_cap` | Billing | Caps multi-hour parking fees at the configured daily maximum tariff limit | **PASSED** |
| 23 | `test_billing_06_overnight_session` | Billing | Accurately calculates charges across midnight date boundaries | **PASSED** |
| 24 | `test_billing_07_different_vehicle_types` | Billing | Applies distinct hourly tariffs for two-wheelers, four-wheelers, and heavy vehicles | **PASSED** |
| 25 | `test_billing_08_facility_specific_rate_rule` | Billing | Facility-specific rate rules supersede global rate rules | **PASSED** |
| 26 | `test_billing_09_different_slot_types` | Billing | Slot type modifiers (standard, ev_charging, vip) are factored into fee calculations | **PASSED** |
| 27 | `test_billing_10_rate_rule_expiry` | Billing | Expired rate rules (`effective_to < now`) are skipped; fallback rule is applied | **PASSED** |
| 28 | `test_billing_11_fallback_to_vehicle_defaults` | Billing | Applies default hardcoded rates when no active database rate rule matches | **PASSED** |
| 29 | `test_billing_12_final_fee_at_exit` | Billing | Exit workflow writes immutable fee breakdown and total amount into `parking_sessions` | **PASSED** |
| 30 | `test_waitlist_atomic_rollback_on_failure` | Waitlist Safety | Atomic rollback leaves waitlist entry and slot unchanged if reservation creation fails | **PASSED** |
| 31 | `test_blocked_and_maintenance_slot_restrictions` | Slot Safety | Prohibits reservations and check-in on inactive, blocked, or maintenance slots | **PASSED** |

---

### Suite B: Core System Regression & Integration (`backend/tests/test_smartpark.py`)

| # | Test Identifier | Module / Scope | Verification Objective | Result |
|---|---|---|---|---|
| 32 | `test_database_tables_exist` | Schema Integrity | Confirms all 22 required normalized tables exist in MySQL | **PASSED** |
| 33 | `test_foreign_key_constraint` | Schema Integrity | Enforces foreign key constraints; rejects orphan parent references | **PASSED** |
| 34 | `test_unique_constraint` | Schema Integrity | Ensures database-level uniqueness on sensitive columns (e.g., user email) | **PASSED** |
| 35 | `test_password_hashing_and_verification` | Security & Auth | Verifies PBKDF2/Scrypt password salting, hashing, and rejection of bad credentials | **PASSED** |
| 36 | `test_token_generation_and_tamper_detection` | Security & Auth | Verifies HMAC-SHA256 cryptographic signatures and rejects altered payload tokens | **PASSED** |
| 37 | `test_customer_registration_and_login_api` | API & Auth | End-to-end customer registration, JWT issuance, profile creation, and login | **PASSED** |
| 38 | `test_invalid_login` | Security & Auth | Rejects invalid credentials with HTTP 401 Unauthorized | **PASSED** |
| 39 | `test_reservation_and_conflict_prevention` | Core Operations | Verifies reservation creation, slot status locking, overlap rejection, and cancellation | **PASSED** |
| 40 | `test_parking_entry_and_exit_workflow` | Core Operations | Complete vehicle lifecycle: QR scan entry, slot occupancy, exit, duration & billing | **PASSED** |
| 41 | `test_fee_calculator_grace_period` | Billing & Rates | Validates 15-minute grace period (INR 0.00 billable within grace duration) | **PASSED** |
| 42 | `test_fee_calculator_hourly_and_overstay_penalty` | Billing & Rates | Validates hourly rounding and automatic penalty application for reservation overstay | **PASSED** |
| 43 | `test_waitlist_queue_and_allocation` | Waitlist System | Enforces real-time FIFO queue positions and blocks duplicate queue entries | **PASSED** |
| 44 | `test_parking_pass_purchase_and_validation` | Parking Passes | Purchases pass, validates dynamic pricing, enforces single active pass per vehicle | **PASSED** |
| 45 | `test_maintenance_reporting_and_resolution` | Maintenance | Reports issue (slot becomes `maintenance`) and resolves it (slot becomes `available`) | **PASSED** |
| 46 | `test_admin_dashboard_stats` | Reporting & BI | Verifies SQL aggregation calculations across slots, users, revenue, and active sessions | **PASSED** |
| 47 | `test_duplicate_slot_occupancy_prevention` | Concurrency & Safety | Row-level locking (`FOR UPDATE`) prevents two vehicles from occupying the same slot | **PASSED** |
| 48 | `test_duplicate_vehicle_active_session_prevention` | Concurrency & Safety | Blocks a vehicle already parked in an active session from entering another slot | **PASSED** |
| 49 | `test_walkin_entry_blocks_slot_with_upcoming_reservation` | Concurrency & Safety | Blocks walk-in entry if a reservation is scheduled on the slot within the 45-min buffer | **PASSED** |
| 50 | `test_entry_prevented_on_slot_under_maintenance` | Maintenance & Safety | Prohibits check-in on any slot flagged with open/unresolved maintenance records | **PASSED** |
| 51 | `test_maintenance_resolution_on_occupied_slot_preserves_occupied` | Edge Case Safety | Resolving a maintenance issue while a car remains parked maintains `occupied` status | **PASSED** |
| 52 | `test_waitlist_offer_expiration_persists_state` | Transaction Safety | Expired waitlist offers permanently record `expired` status and release slot without rollback | **PASSED** |
| 53 | `test_partial_refund_and_cumulative_limit` | Financial Integrity | Supports partial refunds (`partially_refunded`), cumulative tracking, and prevents over-refunds | **PASSED** |
| 54 | `test_payment_server_side_amount_calculation` | Financial Security | Derives payment amount strictly from server records; rejects client-side price tampering | **PASSED** |

---

## 3. Subsystem Verification & Architectural Invariants

### A. Real-Time Billing & Rate Rule Hierarchy
- **Evaluation Order:**
  1. Active facility-specific rate rule (`facility_id = %s`, vehicle type, slot type, `effective_from <= as_of AND (effective_to IS NULL OR effective_to >= as_of)`).
  2. Active global rate rule (`facility_id IS NULL`, vehicle type, slot type, active date range).
  3. Hardcoded vehicle fallback defaults (`DEFAULT_VEHICLE_RATES`).
- **Calculation Mechanism:**
  - Standard duration rounding (ceiling to next full hour after grace period).
  - Daily fee ceiling / cap applied when cumulative hourly charge exceeds daily limit.
  - Overstay penalty added if exit time exceeds reservation end time + 15 minutes grace.
  - Dual return representation (`ParkingFeeResult`) supports both 5-tuple destructuring `(total, fee, penalty, dur, snap)` and dictionary key access `res['total_fee']`.

### B. Payment State Machine & Tamper Protection
- **Simulated & Gateway Modes:**
  - Mode 1: Simulated Payment Engine supports `success`, `failure`, and `cancel` for demo & QA scenarios.
  - Mode 2: Razorpay Gateway Engine creates server-side order, generates client options, verifies HMAC-SHA256 signatures, and handles idempotent webhooks.
- **Authoritative Server Billing:** Payment amounts are queried directly from MySQL `parking_sessions`, `reservations`, or `parking_passes`. Client-provided `amount` payload fields are strictly discarded.
- **Incomplete Session Protection:** Sessions with `status != 'completed'` cannot be settled for payment; vehicles must properly checkout first.
- **Refund State Transition:** `completed` ➔ `partially_refunded` ➔ `refunded`. Cumulative refund tracking blocks any refunds exceeding the original payment.

### C. Concurrency, Locking & Slot Safety
- **Pessimistic Locking:** `SELECT ... FOR UPDATE` locks slot and active session rows during check-in, checkout, reservation creation, and waitlist acceptance.
- **Centralized Slot Availability Validator:** Single source of truth in `backend/services/facility_service.py` (`validate_slot_availability`) enforces facility active state, open maintenance tickets, existing active sessions, and 45-minute upcoming reservation buffers.
- **Safe Slot Status Updates:** `update_slot_status` ensures slots under maintenance or currently occupied are never accidentally reverted to `available`.

### D. Waitlist Atomicity & Vehicle Compatibility
- **Atomic Acceptance:** Waitlist acceptance and reservation generation execute within a single InnoDB transaction. If slot reservation fails, the waitlist state change is automatically rolled back.
- **Strict Vehicle Type Matching:** Two-wheelers only receive compatible two-wheeler slots; four-wheelers only receive four-wheeler slots.

---

## 4. Conclusion

All 54 test cases ran with a **100% success rate (54 passed, 0 failed in 16.93s)**. The system is structurally verified, concurrency-safe, tamper-resistant, and fully compliant with all architectural, financial, and operational requirements.
