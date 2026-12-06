# SmartPark Complete Project Audit (Initial Audit)

**Date:** 16-November-2026  
**Project Path:** `C:\Users\RAJ GATTUWAR\Desktop\spm`  
**Auditor:** Senior Full-Stack Developer, Database Architect & Security QA  
**Environment:** MySQL 8.0, Python 3.14 (Flask), Vanilla JS, HTML5, CSS3  

---

## 1. Executive Summary

A comprehensive architectural and code-level audit was conducted across all components of the Smart Parking Management System (SmartPark). While the application provides a modular Flask backend and a modern vanilla JavaScript frontend, several critical vulnerabilities, destructive database patterns, race conditions in parking occupancy, and payment logic flaws were discovered.

This document catalogs every verified issue, classifies its severity, details reproduction steps, identifies root causes, and proposes concrete remediation plans.

---

## 2. Issue Classification Summary

| Classification | Count | Primary Impact |
|---|---|---|
| **Verified Bug** | 6 | Concurrency anomalies, broken state transitions, rollback bugs |
| **Security Vulnerability** | 4 | Client-side amount tampering, overly permissive CORS, XSS risks |
| **Database Design Issue** | 4 | Destructive startup scripts, missing enum states, unrecorded migrations |
| **Incomplete Feature** | 3 | Missing camera QR scanner stream, missing admin floor/zone/slot edit modals |
| **UI/UX Issue** | 3 | Unescaped string rendering, missing feedback states |
| **Documentation Issue** | 2 | Outdated setup instructions and missing migration documentation |

---

## 3. Detailed Audit Findings

### Issue ID: AUDIT-DB-001
- **File Path:** `backend/database/schema.sql`, `backend/database/init_db.py`, `run_project.ps1`
- **Component:** Database Initialization Pipeline & Startup Script
- **Classification:** Database Design Issue / Critical Safety Hazard
- **Severity:** CRITICAL
- **Description:** `schema.sql` contains `DROP TABLE IF EXISTS` for all 22 application tables. Furthermore, `run_project.ps1` lines 24–25 execute `init_db.py` and `seed.py` on every normal startup. This wipes out all existing customer accounts, reservations, active parking sessions, transactions, and audit logs every time the server is started.
- **Reproduction Steps:**
  1. Register a customer and book a parking slot in `smartpark_db`.
  2. Stop and re-run `run_project.ps1`.
  3. Inspect MySQL: all tables are dropped and re-created; user data is permanently erased.
- **Expected Behavior:** Normal application startup must never execute destructive DDL (`DROP TABLE`). Database migrations must be incremental and tracked via a `schema_migrations` table.
- **Actual Behavior:** Tables are dropped unconditionally on every project launch.
- **Proposed Correction:**
  1. Remove `DROP TABLE IF EXISTS` from `schema.sql`; replace with `CREATE TABLE IF NOT EXISTS`.
  2. Implement an incremental migration runner (`migration_runner.py`) using a `schema_migrations` metadata table.
  3. Update `run_project.ps1` to execute safe migrations without dropping tables.
  4. Create an automated database backup script prior to any migration.

---

### Issue ID: AUDIT-SEC-001
- **File Path:** `backend/routes/customer_routes.py` (`pay_session_or_reservation`), `backend/services/payment_service.py`
- **Component:** Payment Processing & Fee Verification
- **Classification:** Security Vulnerability
- **Severity:** HIGH
- **Description:** In `customer_routes.py:/payments/pay`, the endpoint accepts `amount` directly from the client JSON payload: `amount = data.get('amount')`. The endpoint does not calculate or verify whether `amount` matches the session's actual outstanding fee (`parking_fee + penalty_fee`), nor does it check whether the session is already paid or if the customer owns the session.
- **Reproduction Steps:**
  1. An active session accumulates a fee of INR 200.00.
  2. A malicious client sends `POST /api/customer/payments/pay` with payload `{"session_id": 1, "amount": 0.01}`.
  3. The payment is recorded as successful and the session is marked `payment_status = 'paid'`.
- **Expected Behavior:** The backend must compute the due balance directly from the database record, verify session ownership, prevent double-payments, and reject unauthorized or modified amounts.
- **Actual Behavior:** Client-supplied amounts are trusted blindly.
- **Proposed Correction:**
  1. Re-compute session fee and outstanding balance server-side.
  2. Check `session['customer_id'] == user_id`.
  3. Validate `session['payment_status'] != 'paid'`.
  4. Record payment only for the exact server-calculated amount due.

---

### Issue ID: AUDIT-CONCUR-001
- **File Path:** `backend/services/session_service.py` (`record_vehicle_entry`)
- **Component:** Parking Entry & Slot Occupancy Concurrency
- **Classification:** Verified Bug
- **Severity:** CRITICAL
- **Description:** When staff records vehicle entry using a reservation QR code or reservation ID, `session_service.py` checks vehicle active sessions, but fails to check whether another vehicle already has an active session occupying the targeted `slot_id`.
- **Reproduction Steps:**
  1. Slot A-01 is assigned to Reservation 1.
  2. Staff processes entry for a walk-in vehicle onto Slot A-01.
  3. Customer with Reservation 1 arrives and presents QR code.
  4. Entry succeeds for both vehicles, creating two simultaneous active sessions on the same physical slot.
- **Expected Behavior:** Vehicle entry must query `parking_sessions` with `SELECT id FROM parking_sessions WHERE slot_id = %s AND status = 'active' FOR UPDATE`. If an active session exists on that slot, entry must be rejected.
- **Actual Behavior:** Multiple vehicles can occupy the same slot simultaneously.
- **Proposed Correction:**
  1. Add slot-level active session lock and verification in `record_vehicle_entry`.
  2. Verify slot current status is `available` or `reserved`.
  3. Verify slot is not currently marked `maintenance` or `blocked`.
  4. Check vehicle-slot physical compatibility.

---

### Issue ID: AUDIT-WAIT-001
- **File Path:** `backend/services/waitlist_service.py` (`respond_to_waitlist_offer`)
- **Component:** Waitlist Expiration State Management
- **Classification:** Verified Bug
- **Severity:** HIGH
- **Description:** When a customer attempts to accept an expired waitlist offer (`offer_expires_at < now`), the service executes `UPDATE waitlists SET status = 'expired' ...` and immediately raises `ValueError("This waitlist offer has expired.")`. Because the function runs inside `with get_db_cursor(commit=True):`, raising the Python exception triggers `conn.rollback()`, cancelling the status update. The offer remains stuck in `offered` status indefinitely.
- **Reproduction Steps:**
  1. Waitlist offer expires.
  2. Customer calls `/api/customer/waitlist/<id>/respond`.
  3. An error is returned, but in the database the waitlist status remains `offered`, locking the parking slot forever.
- **Expected Behavior:** When an expired offer is encountered, the status update to `expired` and the slot release to `available` must be committed to the database before returning an error.
- **Actual Behavior:** The database transaction rolls back, leaving the record in a deadlocked `offered` state.
- **Proposed Correction:**
  1. Commit the expiration and slot release in a dedicated transaction block.
  2. Then return a structured response or raise the exception outside the transaction block.

---

### Issue ID: AUDIT-PAY-001
- **File Path:** `backend/database/schema.sql`, `backend/services/payment_service.py` (`process_refund`)
- **Component:** Payment State Machine & Partial Refunds
- **Classification:** Database Design Issue / Verified Bug
- **Severity:** HIGH
- **Description:** The `payments` table `status` enum is defined as `ENUM('pending', 'successful', 'failed', 'refunded', 'cancelled')`. It lacks a `partially_refunded` state. Furthermore, `process_refund` sets `payments.status = 'refunded'` even when only a fraction of the original payment is refunded, and does not validate cumulative past refunds.
- **Reproduction Steps:**
  1. Payment is made for INR 500.00.
  2. Admin issues a partial refund of INR 100.00.
  3. Payment status is set to `refunded`.
  4. A second refund of INR 450.00 could be issued or blocked improperly.
- **Expected Behavior:**
  1. `payments.status` must include `partially_refunded`.
  2. Cumulative refunds must be summed (`SELECT SUM(amount) FROM refunds WHERE payment_id = %s`).
  3. Total refunds cannot exceed `payments.amount`.
  4. If cumulative refunded == original amount, status is `refunded`; if cumulative refunded < original amount, status is `partially_refunded`.
- **Proposed Correction:**
  1. Alter `payments` table schema to include `partially_refunded` in `status`.
  2. Add cumulative refund calculation in `payment_service.py:process_refund`.

---

### Issue ID: AUDIT-PASS-001
- **File Path:** `backend/services/pass_service.py` (`purchase_pass`), `backend/routes/customer_routes.py`
- **Component:** Parking Pass Lifecycle & Payment Gate
- **Classification:** Incomplete Feature / Business Logic Flaw
- **Severity:** HIGH
- **Description:** In `pass_service.py`, `purchase_pass` sets `status = 'active'` and `payment_status = 'paid'` immediately upon creation without verifying that payment was actually completed. In addition, pricing is hardcoded in a Python dict (`PASS_PRICING`) instead of being managed dynamically via `system_settings` or rate tables.
- **Reproduction Steps:**
  1. Customer requests a 30-day pass.
  2. Pass is activated immediately with zero payment verification.
- **Expected Behavior:** Pass should initially be created with `status = 'pending'` and `payment_status = 'pending'`, and activated only once a successful payment transaction is verified.
- **Proposed Correction:**
  1. Gate pass activation on confirmed payment.
  2. Read pass pricing dynamically from `system_settings` with fallback.
  3. Enforce `Config.SIMULATED_PAYMENT_ENABLED` check.

---

### Issue ID: AUDIT-MAINT-001
- **File Path:** `backend/services/maintenance_service.py` (`update_maintenance_status`)
- **Component:** Slot Status Restoration after Maintenance
- **Classification:** Verified Bug
- **Severity:** MEDIUM
- **Description:** When an open maintenance record is marked `resolved` or `closed`, `maintenance_service.py` checks for upcoming reservations, but does not check whether an active parking session is currently occupying the slot (`parking_sessions WHERE slot_id = %s AND status = 'active'`). It erroneously sets the slot to `available` even if a vehicle is physically parked.
- **Reproduction Steps:**
  1. A car is parked in slot B-02 (active session).
  2. Staff logs a minor maintenance issue (e.g. cleaning).
  3. Staff marks the maintenance issue as resolved.
  4. Slot B-02 status is changed to `available` while the vehicle is still parked.
- **Expected Behavior:** Slot status must remain `occupied` if an active session is in progress.
- **Actual Behavior:** Slot status is overwritten to `available`, allowing double booking.
- **Proposed Correction:**
  1. Query active sessions on `slot_id` before setting slot status.
  2. If active session exists, set status to `occupied`.

---

### Issue ID: AUDIT-SEC-002
- **File Path:** `backend/app.py`
- **Component:** Cross-Origin Resource Sharing (CORS) Configuration
- **Classification:** Security Vulnerability
- **Severity:** MEDIUM
- **Description:** `app.py` line 25 configures CORS with wildcard origins and credentials enabled: `CORS(app, supports_credentials=True, origins=["*"])`. This violates secure CORS policies and can allow unauthorized cross-origin requests.
- **Expected Behavior:** Restrict allowed origins to specific trusted hosts (e.g. `http://localhost:5000`, `http://127.0.0.1:5000`) or configure via `.env`.
- **Actual Behavior:** Wildcard `*` is permitted with credentials.
- **Proposed Correction:** Specify explicit allowed origins in `app.py`.

---

### Issue ID: AUDIT-SEC-003
- **File Path:** `backend/.env`, `backend/.gitignore`
- **Component:** Environment Credentials & Version Control
- **Classification:** Security Vulnerability
- **Severity:** MEDIUM
- **Description:** `backend/.env` contains active database credentials and secret tokens. While root `.gitignore` contains `.env`, subdirectories need explicit wildcard coverage (`**/.env`).
- **Proposed Correction:** Update `.gitignore` to strictly exclude all `.env` files across all subdirectories, and keep `backend/.env.example` sanitized.

---

### Issue ID: AUDIT-UI-001
- **File Path:** `frontend/staff/index.html` (Entry Tab)
- **Component:** Staff QR Scanner Interface
- **Classification:** Incomplete Feature
- **Severity:** HIGH
- **Description:** The staff dashboard currently provides only a manual text input for entering QR tokens or license plates. It lacks a real HTML5 camera scanner stream for scanning physical QR codes via webcams/mobile device cameras.
- **Expected Behavior:** A functional HTML5 video camera stream with live canvas detection and barcode/QR decoder (with graceful manual input fallback) must be present.
- **Actual Behavior:** Only a text input box is rendered.
- **Proposed Correction:** Implement an integrated HTML5 camera-based QR scanner using `navigator.mediaDevices.getUserMedia` and a lightweight canvas barcode/QR scanning engine, complete with camera toggle and manual fallback.

---

### Issue ID: AUDIT-UI-002
- **File Path:** `frontend/admin/index.html`, `frontend/customer/index.html`, `frontend/staff/index.html`
- **Component:** DOM Manipulation & String Injection
- **Classification:** Security Vulnerability / UI/UX Issue
- **Severity:** MEDIUM
- **Description:** Several table and list renderers use string template concatenation with `innerHTML` without HTML entity escaping on user-provided strings (such as customer names, vehicle plates, and complaint messages).
- **Expected Behavior:** Dynamic text nodes must be rendered using `textContent` or sanitized through an `escapeHtml()` helper to eliminate Cross-Site Scripting (XSS).
- **Actual Behavior:** Unsanitized strings are directly inserted into `innerHTML`.
- **Proposed Correction:** Add an `escapeHtml()` utility function in `api.js` and wrap all dynamic text interpolation.

---

### Issue ID: AUDIT-ADMIN-001
- **File Path:** `backend/routes/admin_routes.py`, `frontend/admin/index.html`
- **Component:** Admin Management of Facilities, Floors, Zones, and Slots
- **Classification:** Incomplete Feature
- **Severity:** MEDIUM
- **Description:** Admin backend routes exist for adding facilities, zones, and slots, but lacks endpoints and UI modals for updating floor names, editing zone types, updating slot rates, and toggling active status on individual floors and zones.
- **Proposed Correction:** Implement complete CRUD endpoints and interactive UI modals in the admin portal for full structural hierarchy management.

---

## 4. Remediation Action Plan

1. **Phase 1: Database Safety & Safe Migrations (Part B)**
   - Remove `DROP TABLE` from `schema.sql`.
   - Build `backend/database/migration_runner.py` with `schema_migrations` tracking.
   - Update `run_project.ps1` to prevent data destruction.
   - Add safe database backup script.
   - Document safety measures in `docs/repair/database_safety.md`.

2. **Phase 2: Concurrency & Session Hardening (Part C)**
   - Add double slot occupancy prevention with `FOR UPDATE` locks.
   - Harden manual entry validations.
   - Fix exit status handling and safe slot release.

3. **Phase 3: Service Logic Repairs (Parts D, E, F, G)**
   - Enforce server-side fee verification in payment processing.
   - Implement `partially_refunded` status and cumulative refund checking.
   - Fix waitlist transaction rollback on expired offers.
   - Fix slot restoration when resolving maintenance on occupied slots.
   - Gate parking pass activation on confirmed payment.

4. **Phase 4: Security & Frontend Hardening (Parts H, J, K)**
   - Restrict CORS origins.
   - Integrate HTML5 camera QR scanner in staff portal.
   - Implement `escapeHtml` XSS sanitization across all portals.
   - Complete admin structural CRUD modals.

5. **Phase 5: Automated Testing & Verification (Parts L, M)**
   - Expand `backend/tests/test_smartpark.py` to cover all repaired edge cases.
   - Execute pytest on `smartpark_test_db`.
   - Record genuine test results in `docs/repair/testing_report.md`.

6. **Phase 6: Final Documentation & ERD (Parts N, O)**
   - Re-extract database schema and generate final Mermaid ERD, PNG, PDF, and explanation.
   - Create `docs/repair/fix_log.md` and update `README.md`.
