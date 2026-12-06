# SmartPark — System Architecture Specification

## 1. Architectural Model

SmartPark follows a classic **Three-Tier Service-Oriented Web Architecture** designed for high modularity, transactional reliability, and separation of concerns:

```
+-----------------------------------------------------------------------------------+
|                            PRESENTATION TIER (Frontend)                           |
|   HTML5 Semantic Structure + CSS3 Custom Properties + Vanilla JavaScript (ES6+)   |
|   Chart.js (Interactive Dashboards) + QRCode.js (Contactless QR Verification)    |
|   Role-Protected Views: Public Pages | Customer Portal | Staff Terminal | Admin   |
+-----------------------------------------------------------------------------------+
                                      │  ▲
              RESTful JSON APIs       │  │ HTTP / JSON Responses
         (Bearer Authentication)      ▼  │
+-----------------------------------------------------------------------------------+
|                             APPLICATION TIER (Backend)                            |
|                            Python 3.14 & Flask Framework                          |
|                                                                                   |
|  [Controllers / Blueprints]                                                       |
|   - auth_routes.py        - customer_routes.py    - staff_routes.py               |
|   - admin_routes.py       - public_routes.py                                      |
|                                                                                   |
|  [Middleware & Security]                                                          |
|   - auth_middleware.py (RBAC Guard)    - Token Verifier (HMAC-SHA256)             |
|                                                                                   |
|  [Service & Business Logic Layer]                                                 |
|   - reservation_service.py             - session_service.py (Entry/Exit)          |
|   - fee_calculator.py (Rate Rules)     - payment_service.py (Mode 1 & 2)          |
|   - waitlist_service.py (FIFO Queue)   - pass_service.py (Prepaid Passes)         |
|   - maintenance_service.py             - audit_service.py                         |
|   - analytics_service.py               - notification_service.py                  |
|                                                                                   |
|  [Scheduled Background Worker]                                                    |
|   - expiration_runner.py (Auto-cancellation of unclaimed bookings & waitlists)   |
+-----------------------------------------------------------------------------------+
                                      │  ▲
                 PyMySQL (InnoDB)     │  │ DictCursor Result Sets
              ACID Transactions &     ▼  │ Parameterized Queries
              SELECT ... FOR UPDATE
+-----------------------------------------------------------------------------------+
|                              DATA TIER (Database)                                 |
|                       MySQL 8.0 Enterprise Relational DB                          |
|                                                                                   |
|  - 22 Normalized 3NF Tables                                                       |
|  - Foreign Key Constraints (CASCADE / RESTRICT / SET NULL)                        |
|  - Row-Level Locking on Slots for Concurrency Conflict Prevention                 |
|  - Indexes on (slot_id, start_time, end_time), QR Tokens, Vehicle Plates          |
|  - JSON Data Type for Billed Rate Snapshots & Audit Payloads                      |
+-----------------------------------------------------------------------------------+
```

---

## 2. Component Breakdown

### A. Presentation Tier
- **Lightweight, Native Web Standards:** Uses zero bulky client frameworks (No React, Vue, Angular), ensuring instantaneous initial page load times and zero compilation overhead.
- **Dynamic DOM Rendering:** Vanilla JavaScript uses the native `fetch()` API with async/await to communicate with Flask endpoints.
- **Role Isolation:** Client-side route guards verify JWT-like session tokens stored in `localStorage` and redirect unauthorized users before rendering protected tabs.

### B. Application Tier (Flask Backend)
- **Flask Blueprints:** Routes are divided into five isolated modules (`auth`, `customer`, `staff`, `admin`, `public`).
- **Stateless Authentication:** Cryptographically signed tokens using HMAC-SHA256 carry the user's ID, role, and expiration timestamp.
- **Service Layer Abstraction:** Controllers only handle HTTP request parsing and response formatting; all transactional business logic resides strictly in `/services`.

### C. Data Tier (MySQL 8.0)
- **Engine:** InnoDB is enforced for all tables to ensure full ACID compliance (Atomicity, Consistency, Isolation, Durability).
- **Isolation Level:** `REPEATABLE READ` combined with explicit `FOR UPDATE` clauses during booking prevents dirty reads, non-repeatable reads, and phantom slots.
- **Audit Immutability:** Sensitive operational events are permanently logged with staff IDs and client IP addresses.
