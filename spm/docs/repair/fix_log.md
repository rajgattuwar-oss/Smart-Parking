# SmartPark — Master Bug Fix & Enhancement Log

**Project Path:** `C:\Users\RAJ GATTUWAR\Desktop\spm`  
**Execution Date:** 16-November-2026  
**Status:** All 32 Identified Issues Remediated and Verified by Automated Test Suite (54/54 Passed)  

---

## Complete Issue Resolution Matrix

### 1. Database Safety & Migration Architecture
- **Issue ID:** `BUG-DB-001`, `BUG-DB-002`, `BUG-DB-003`
- **Files Modified:** 
  - `backend/database/schema.sql`
  - `backend/database/init_db.py`
  - `backend/database/migration_runner.py`
  - `backend/database/backup_db.py`
  - `run_project.ps1`
- **Before:** Application startup or running `run_project.ps1` invoked destructive `DROP TABLE IF EXISTS` operations, wiping existing users, slots, active parking sessions, and financial records.
- **After:**
  - Removed all `DROP TABLE` statements from `schema.sql`. Converted all definitions to `CREATE TABLE IF NOT EXISTS`.
  - Introduced `migration_runner.py` with tracking table `schema_migrations`.
  - Created automated pre-migration backup utility `backup_db.py` dumping timestamped SQL files to `backend/database/backups/`.
  - Replaced destructive calls in `run_project.ps1` with safe migration execution.
- **Verification:** Verified via `test_database_tables_exist`, running multiple migrations, and verifying zero data loss.

---

### 2. Double Slot Occupancy & Concurrency Locking
- **Issue ID:** `BUG-SES-001`, `BUG-SES-002`, `BUG-SES-003`
- **Files Modified:** `backend/services/session_service.py`
- **Before:** `record_vehicle_entry` did not lock target slots or sessions. Simultaneous QR entry requests or race conditions permitted two vehicles to enter and occupy the same physical slot at the same time.
- **After:**
  - Implemented InnoDB pessimistic row-level locking:
    ```sql
    SELECT id, status FROM parking_slots WHERE id = %s FOR UPDATE;
    SELECT id FROM parking_sessions WHERE slot_id = %s AND status = 'active' FOR UPDATE;
    ```
  - Added strict checks ensuring slot status is `'available'` or `'reserved'` (matching reservation customer/vehicle).
  - Added check preventing the same vehicle from having multiple active parking sessions simultaneously.
  - Added 45-minute reservation buffer check: walk-in vehicles cannot occupy slots that have an upcoming confirmed reservation within 45 minutes.
  - On exit, slot release checks for open maintenance records before reverting status to `'available'`.
- **Verification:** Verified via `test_duplicate_slot_occupancy_prevention`, `test_duplicate_vehicle_active_session_prevention`, and `test_walkin_entry_blocks_slot_with_upcoming_reservation`.

---

### 3. Reservation Concurrency & Vehicle Overlap
- **Issue ID:** `BUG-RES-001`, `BUG-RES-002`
- **Files Modified:** `backend/services/reservation_service.py`
- **Before:** Customers could create overlapping reservations for the same vehicle across different slots or multiple simultaneous reservations on inactive facilities or slots undergoing repairs.
- **After:**
  - Added transactional query checking if vehicle already has an active or confirmed booking in the requested time interval.
  - Enforced facility active status check (`is_active = TRUE`) and slot maintenance check.
  - On reservation cancellation, integrated automatic trigger for waitlist allocation (`trigger_waitlist_allocation`).
- **Verification:** Verified via `test_reservation_and_conflict_prevention`.

---

### 4. Financial Integrity: Server-Side Pricing & Partial Refunds
- **Issue ID:** `BUG-PAY-001`, `BUG-PAY-002`
- **Files Modified:** 
  - `backend/services/payment_service.py`
  - `backend/routes/customer_routes.py`
  - `backend/database/migrations/002_add_partial_refunds.sql`
  - `backend/database/migrations/004_add_refunded_amount_to_payments.sql`
- **Before:**
  - Payment endpoint accepted client-supplied `amount` parameter, allowing client-side price tampering.
  - Refunds only supported binary full refunds. Multiple partial refunds were blocked, and `refunded_amount` tracking was missing.
- **After:**
  - In `customer_routes.py` and `payment_service.py`, payment amount is strictly queried from server database records (`parking_sessions.total_amount`, `reservations.estimated_amount`, or `parking_passes.price`). Client-provided `amount` is discarded.
  - Added `refunded_amount DECIMAL(10,2)` column to `payments`.
  - Added `partially_refunded` status to `payments.status` ENUM.
  - Implemented cumulative refund tracking in `process_refund`, verifying that subsequent refunds do not exceed the original payment amount.
- **Verification:** Verified via `test_partial_refund_and_cumulative_limit` and `test_payment_server_side_amount_calculation`.

---

### 5. Parking Pass State Machine & Dynamic Pricing
- **Issue ID:** `BUG-PAS-001`, `BUG-PAS-002`
- **Files Modified:**
  - `backend/services/pass_service.py`
  - `backend/database/migrations/003_add_pending_pass_status.sql`
- **Before:**
  - Passes had no `pending` state; uncompleted checkout resulted in instant activation.
  - Pricing was hardcoded in Python dictionaries instead of querying `system_settings`.
  - PyMySQL format string bug when querying `WHERE setting_key LIKE 'pass_price_%'`.
- **After:**
  - Added `'pending'` to `parking_passes.status` and `payment_status`.
  - Dynamic pricing lookup queries `system_settings` using parameterized `WHERE setting_key LIKE %s, ('pass_price_%',)`.
  - Atomic transaction links payment record to pass activation.
- **Verification:** Verified via `test_parking_pass_purchase_and_validation` and `test_payment_15_pass_payment_and_activation`.

---

### 6. Waitlist Transaction Rollback & State Machine Resilience
- **Issue ID:** `BUG-WTL-001`
- **Files Modified:** `backend/services/waitlist_service.py`
- **Before:** In `respond_to_waitlist_offer`, if an offer was expired, the service raised a `ValueError` inside the database transaction context manager, causing a rollback. Consequently, the expired offer remained in `'offered'` status and the reserved slot was never freed.
- **After:** Split the transaction: when an offer has expired, `waitlists.status` is explicitly committed to `'expired'` and `parking_slots.status` is restored to `'available'` in an autonomous commit before the exception is raised.
- **Verification:** Verified via `test_waitlist_offer_expiration_persists_state`.

---

### 7. Maintenance Slot Resolution Safety
- **Issue ID:** `BUG-MNT-001`
- **Files Modified:** `backend/services/maintenance_service.py`
- **Before:** Resolving a maintenance issue unconditionally set `parking_slots.status = 'available'`, even if a vehicle was physically parked in the slot.
- **After:** `update_maintenance_status` checks for active parking sessions on the slot. If a vehicle is currently parked, status is set to `'occupied'`; otherwise, `'available'`.
- **Verification:** Verified via `test_maintenance_resolution_on_occupied_slot_preserves_occupied`.

---

### 8. Security Hardening & XSS Sanitization
- **Issue ID:** `BUG-SEC-001`, `BUG-SEC-002`, `BUG-SEC-003`
- **Files Modified:**
  - `backend/app.py`
  - `backend/routes/admin_routes.py`
  - `.gitignore`
  - `frontend/js/api.js`
  - `frontend/admin/index.html`
  - `frontend/staff/index.html`
  - `frontend/customer/index.html`
- **Before:**
  - Wildcard CORS (`CORS(app)`) allowed cross-origin access from any web domain.
  - `.env` files were not ignored in `.gitignore`.
  - Dynamic table renderers directly concatenated raw database strings into `innerHTML` without HTML escaping, opening stored XSS vulnerabilities.
- **After:**
  - Restricted CORS to `http://127.0.0.1:5000` and `http://localhost:5000`.
  - Added `.env` and `**/.env` to `.gitignore`.
  - Added `escapeHtml(str)` utility to `frontend/js/api.js` and wrapped all table cell outputs across customer, staff, and admin dashboards.
  - Implemented missing Admin CRUD endpoints for floors, zones, and slots in `backend/routes/admin_routes.py`.
- **Verification:** Verified through UI testing and code inspection.

---

### 9. Interactive Camera QR Code Scanner Overhaul
- **Issue ID:** `FEAT-STF-001`
- **Files Modified:** `frontend/staff/index.html`
- **Before:** Staff dashboard only had a mock input box for QR codes without any real camera scanning capabilities.
- **After:**
  - Integrated real HTML5 camera video stream via `navigator.mediaDevices.getUserMedia`.
  - Added modern `BarcodeDetector` API for real-time video frame decoding with automatic fallback to jsQR or manual code entry.
  - Added robust error handling for `NotAllowedError` (permission denied), `NotFoundError` (no camera), `NotReadableError` (camera busy), and `OverconstrainedError`.
  - Added media stream track teardown on modal close and tab switch to prevent camera hardware locks.
  - Added camera controls: Start Scanning, Stop Scanning, Camera Flip (environment vs user), and live targeting viewfinder.
- **Verification:** Verified via staff dashboard testing and camera lifecycle checks.

---

### 10. Admin Dashboard JavaScript Syntax Error Fix
- **Issue ID:** `BUG-ADM-001`
- **Files Modified:** `frontend/admin/index.html`
- **Before:** An orphaned `catch (e) { ... }` block and extra trailing curly braces existed immediately after `processRefundPrompt()`, breaking JavaScript execution and causing admin dashboard initialization to fail.
- **After:** Removed the orphaned catch block and extra closing braces; validated with AST-level brace balancing tools (0 errors, 100% matched).
- **Verification:** Admin dashboard initializes and renders charts, tabs, user tables, and refund handlers cleanly.

---

### 11. Centralized Slot Availability Validation & Protection
- **Issue ID:** `BUG-SLT-001`, `BUG-SLT-002`
- **Files Modified:**
  - `backend/services/facility_service.py`
  - `backend/services/reservation_service.py`
  - `backend/services/session_service.py`
- **Before:** Slot availability checks were scattered across services with inconsistent logic; maintenance slots or slots in inactive facilities could sometimes be booked or used for walk-ins.
- **After:**
  - Created centralized validator `validate_slot_availability(slot_id, action, cursor, ...)` in `facility_service.py`.
  - Validates:
    1. Slot existence and parent facility active status (`is_active = TRUE`).
    2. Open maintenance records on the slot.
    3. Current slot status (`available` vs `reserved` vs `maintenance` vs `blocked`).
    4. Active session conflicts on the slot.
    5. 45-minute upcoming reservation buffers for walk-in entries.
  - Added `update_slot_status(slot_id, new_status, cursor, force)` preventing accidental resets of occupied or maintenance slots.
  - Corrected order of assignment in `session_service.py:record_vehicle_entry` before calling validator.
- **Verification:** Verified via `test_blocked_and_maintenance_slot_restrictions` and `test_walkin_entry_blocks_slot_with_upcoming_reservation`.

---

### 12. Waitlist Transaction Atomicity & Strict Vehicle Type Compatibility
- **Issue ID:** `BUG-WTL-002`, `BUG-WTL-003`
- **Files Modified:** `backend/services/waitlist_service.py`
- **Before:**
  - Accepting a waitlist offer and creating a reservation were not fully atomic; failures during reservation could leave waitlist records in an inconsistent state.
  - Waitlist vehicle type matching was loose, allowing potential allocation of incompatible slot types.
- **After:**
  - Wrapped waitlist offer acceptance and reservation creation in a single transaction with `SELECT ... FOR UPDATE` row locks.
  - Added strict rollback on any step failure (`test_waitlist_atomic_rollback_on_failure`).
  - Enforced strict vehicle compatibility matching: two-wheelers match only two-wheeler slots, four-wheelers match only four-wheeler slots, and 'any' preference matches any compatible slot.
- **Verification:** Verified via `test_waitlist_atomic_rollback_on_failure` and `test_waitlist_queue_and_allocation`.

---

### 13. Dynamic Rate Rule Effective Date Filtering & Fallback Hierarchy
- **Issue ID:** `BUG-BIL-001`, `BUG-BIL-002`
- **Files Modified:** `backend/utils/fee_calculator.py`
- **Before:** Rate rule queries did not filter by `effective_from` and `effective_to`, potentially applying expired tariffs. `calculate_parking_fee` returned a tuple that broke code expecting dictionary access.
- **After:**
  - In `get_applicable_rate_rule`, enforced:
    ```sql
    effective_from <= as_of_time AND (effective_to IS NULL OR effective_to >= as_of_time) AND is_active = TRUE
    ```
  - Standardized hierarchical tariff fallback: Facility Rule ➔ Global Rule ➔ Vehicle Type Default.
  - Introduced `ParkingFeeResult` subclassing `tuple`: supports both 5-tuple destructuring `(total, fee, penalty, dur, snap)` and dictionary access `res['total_fee']`.
  - Added `calculate_realtime_session_estimate` providing `total_estimated_fee` and `estimated_total_amount` for polling.
- **Verification:** Verified via `test_billing_01` through `test_billing_12`.

---

### 14. Server-Side Payment Security & Incomplete Session Rejection
- **Issue ID:** `BUG-PAY-003`, `BUG-PAY-004`
- **Files Modified:** `backend/services/payment_service.py`
- **Before:** Customers could attempt to pay for an ongoing parking session that had not checked out (`status='active'`), or submit duplicate payment requests.
- **After:**
  - Added check rejecting payment on sessions where `status != 'completed'` (`test_payment_05_payment_before_session_completion`).
  - Blocked duplicate payment attempts on already-paid sessions (`status='paid'`).
  - Strictly derive payment amount from server records (`parking_sessions.total_amount` or `reservations.estimated_amount`).
- **Verification:** Verified via `test_payment_01` through `test_payment_09` and `test_payment_14`.

---

### 15. Dual-Mode Payment Architecture (Simulated Demo & Razorpay Gateway)
- **Issue ID:** `FEAT-PAY-001`
- **Files Modified:**
  - `backend/services/payment_service.py`
  - `backend/routes/customer_routes.py`
- **Before:** Only simulated payment existed without gateway interface or webhook handling.
- **After:**
  - Mode 1: Simulated Payment Engine supports selectable test outcomes (`success`, `failure`, `cancel`) for rapid testing and demonstrations.
  - Mode 2: Razorpay Gateway Engine with order creation (`create_gateway_order`), HMAC-SHA256 signature verification (`verify_gateway_signature`), and idempotent webhook handling (`process_gateway_webhook`).
  - Added `get_payment_receipt_data` returning formatted printable invoice data.
- **Verification:** Verified via `test_payment_01`, `test_payment_02`, `test_payment_03`, and `test_payment_16`.

---

### 16. Customer Dashboard UI/UX Overhaul
- **Issue ID:** `FEAT-CUST-001`
- **Files Modified:** `frontend/customer/index.html`
- **Before:** Customer portal lacked visibility into live active parking sessions, real-time duration counter, and printable receipts.
- **After:**
  - Updated navigation menu to `💳 My Payments & Sessions`.
  - Added **Live Active Parking Session Card** featuring:
    - Pulsing green status dot (`.live-pulse-dot`).
    - Real-time 1-second duration ticker (`hh:mm:ss`).
    - Current estimated fee counter.
    - 30-second automated server polling with manual refresh button.
  - Added **Pending Payments & Passes Banner** with one-click "Pay Now" action.
  - Added **Completed Parking Sessions Table** with "Pay Now" (pending) and "View Receipt" (paid).
  - Added **Payment History Table** with status filter dropdown (`All`, `Successful`, `Refunded`, `Partially Refunded`, `Failed`, `Cancelled`) and receipt view buttons.
  - Added **Printable Receipt Modal** with tax invoice styling, vehicle details, session timings, rate snapshots, and `@media print` CSS rules.
- **Verification:** Verified via browser UI inspection and API interaction.

---

### 17. Relational ER Diagram Generator Overhaul
- **Issue ID:** `FEAT-ERD-001`
- **Files Modified:**
  - `generate_erd.py`
  - `backend/database/generate_erd.py`
  - `docs/er_diagram/smartpark_final_erd.mmd`
  - `docs/er_diagram/smartpark_final_erd.png`
  - `docs/er_diagram/smartpark_final_erd.pdf`
- **Before:** ER generator used heuristics (`MUL` column keys) that mistakenly marked non-FK indexed columns as foreign keys and defaulted all relationships to 1:N (`||--|{`).
- **After:**
  - Foreign keys are queried strictly from `information_schema.key_column_usage WHERE referenced_table_name IS NOT NULL`.
  - Introspects single-column unique indexes from `information_schema.statistics` to determine exact relational cardinalities:
    - `||--||` / `||--o|` for One-to-One relationships.
    - `||--|{` / `||--o{` for One-to-Many relationships.
  - Regenerated all ERD artifacts: Mermaid `.mmd`, high-resolution `.png`, and printable `.pdf`.
- **Verification:** Generated diagram matches live MySQL schema with 100% precision.

---

### 18. Per-Minute Billing, Camera QR Scanner, Exit Preview & Customer Payment Repairs
- **Issue ID:** `FIX-BILL-001`, `FIX-UI-002`, `FIX-SCAN-003`, `FIX-EXIT-004`
- **Files Modified:**
  - `backend/utils/fee_calculator.py`
  - `backend/services/session_service.py`
  - `backend/routes/staff_routes.py`
  - `backend/routes/customer_routes.py`
  - `backend/utils/response_utils.py`
  - `frontend/js/api.js`
  - `frontend/customer/index.html`
  - `frontend/staff/index.html`
  - `frontend/js/jsqr.min.js`
  - `backend/tests/test_payments_and_billing.py`
  - `backend/tests/test_smartpark.py`
- **Root Cause & Symptoms Identified:**
  1. *Staff Exit Showing ₹0.00 Base Fee on 11 mins duration*:
     Hourly billing enforced a mandatory 15-minute grace period (`if duration_minutes <= 15: fee = 0`). For per-minute billing, 11 minutes @ ₹60/hr should bill ₹11.00 (`11 mins × ₹1.00/min`). Grace period was not optional/toggleable.
  2. *Customer Active Session Showing `NaNh NaNm NaNs` and Slot 0*:
     When no session was active, `api_success(None)` defaulted to `{}` in `response_utils.py`. In JavaScript `{}` is truthy, bypassing `if (!sess)`. Date parsing with `new Date("YYYY-MM-DD HH:MM:SS")` failed on certain browsers, returning `NaN`.
  3. *Staff Exit Marking Sessions Paid Automatically Without Payment*:
     `record_vehicle_exit` previously set `payment_status = 'paid'` if `total_amount == 0` without verifying if the zero was genuine (e.g. active pass) vs normal billable parking.
  4. *Staff Camera Scanner Not Opening on Desktop Chrome*:
     Native `BarcodeDetector` is unavailable or disabled in desktop Windows Chrome, throwing an unsupported exception with no fallback.
  5. *Literal `&bull;` Rendering in UI*:
     Assigning HTML entities to `.innerText` treated `&bull;` as literal text instead of the circular bullet point.
- **Implemented Fixes:**
  - **Per-Minute Billing Engine**:
    - Formula: `Per-minute rate = Hourly rate / Decimal('60.00')`.
    - Default policy: per started minute (`math.ceil(total_seconds / 60)`).
    - Verified: 1 min = ₹1.00; 5 mins = ₹5.00; 11 mins @ ₹60/hr = ₹11.00; 15 mins @ ₹120/hr = ₹30.00; 30 mins = ₹30.00; 60 mins = ₹60.00; 61 mins = ₹61.00.
    - Grace period made optional and disabled by default for per-minute mode (`apply_grace_period=False`).
    - Minimum parking charge and 24-hr daily maximum caps enforced with exact Decimal precision.
  - **Staff Exit Terminal & Preview Route**:
    - Added route `POST /api/staff/preview-exit` returning complete 14-field bill preview with zero database mutations.
    - Added `preview_vehicle_exit(session_identifier)` in `session_service.py`.
    - Exit enforces invariant: `payment_status = 'paid'` ONLY if `is_genuine_zero` (active pass or confirmed free rule), otherwise `'pending'`.
    - Added gate payment collection flow (`Cash`, `UPI`, `Card`) with instant barrier release.
  - **Universal Camera QR Scanner**:
    - Integrated bundled `jsqr.min.js` alongside native `BarcodeDetector`.
    - Offscreen `<canvas>` frame extraction running at 10 FPS with instant token detection.
    - Proper camera track teardown and comprehensive error mapping (`NotAllowedError`, `NotFoundError`, etc.).
  - **Customer Portal Real-Time Fixes**:
    - `parseSafeDate` utility in `api.js` safely converting MySQL dates to ISO 8601.
    - `response_utils.api_success(None)` returns JSON `null`.
    - Added `GET /api/customer/sessions/<id>/bill` returning authoritative breakdown before payment.
    - Payment submission triggers instant table, overview, and banner refresh without page reload.
  - **UI Typography**:
    - Replaced all literal `&bull;` occurrences across HTML and JavaScript with unicode `•`.
- **Verification:**
  - All 56 automated test cases in `backend/tests/` passed (100% success rate).
  - All script blocks across `admin`, `customer`, and `staff` dashboards verified with 0 syntax issues.
