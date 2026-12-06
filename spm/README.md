# Smart Parking Management System (SmartPark)

A centralized, enterprise-grade, web-based Smart Parking Management System built from scratch using **Python (Flask)**, **MySQL 8.0**, and **Vanilla JavaScript / Chart.js**.

---

## 1. Key Features & Highlights

- **Multi-Facility Hierarchy:** Full spatial hierarchy: Parking Facility ➔ Floors ➔ Zones ➔ Slots with real-time status tracking (Available, Reserved, Occupied, Maintenance).
- **Concurrency-Safe Advance Booking:** MySQL ACID transactions with row-level locks (`SELECT ... FOR UPDATE`) preventing double bookings, simultaneous slot occupancy, and race conditions.
- **Contactless QR Entry & Exit:** Cryptographic 24-byte QR security tokens rendered on client canvas for fast gate scanning.
- **Dynamic Fee & Real-Time Per-Minute Billing Engine:** 
  - Authoritative per-minute billing formula: `Per-minute rate = Hourly rate / 60` with started-minute charging policy (`math.ceil(total_seconds / 60)`).
  - Exact real-time duration billing: e.g. 11 mins @ ₹60/hr = ₹11.00; 15 mins @ ₹120/hr = ₹30.00; 1 min = ₹1.00.
  - Configurable tariff rules: optional grace period (default off for per-minute precision), minimum parking charge enforcement, and 24-hr daily maximum caps.
  - Overstay violation penalties with immutable rate audit snapshots.
  - Real-time customer duration ticker (1-second updates) with timezone-safe date parsing, and live estimated bill polling (30-second automated sync).
- **Dual-Mode Payment Architecture & Gate Settlement:**
  - **Mode 1 (Simulated Demo Engine):** Instant testing with selectable outcomes (`successful`, `failed`, `cancelled`) for demonstration and QA scenarios.
  - **Mode 2 (Razorpay Gateway Provider):** Server-side order creation, HMAC-SHA256 signature verification, and idempotent webhook handling.
  - **Gate Payment Collection:** Staff exit terminal preview (14 fields), instant gate payment recording (`Cash`, `UPI`, `Card`), and automatic barrier release.
  - **Financial Security:** Authoritative server-side pricing (client amounts discarded), unpaid completed sessions remain in pending state until payment, cumulative partial refund tracking, and printable tax receipts with print styles (`@media print`).
- **Universal Camera QR Scanner:**
  - Integrated `BarcodeDetector` API with offscreen HTML5 `<canvas>` `jsQR` fallback for 100% compatibility across all desktop and mobile browsers.
  - Graceful hardware permission handling (`NotAllowedError`, `NotFoundError`), instant token detection, and clean camera stream track teardown.
- **Smart Waitlist System:** Concurrency-safe FIFO queuing with atomic offer acceptance, strict vehicle type compatibility (`two_wheeler` / `four_wheeler`), and automatic rollback on failure.
- **Parking Passes:** Daily, Weekly, Monthly, and Custom prepaid passes with atomic payment activation.
- **Role-Based Portals:**
  - **Customer Portal:** Vehicle management, interactive visual slot grid, booking & QR code generator, live active session card with duration ticker, pending payments banner, printable tax receipts, passes, waitlist, driver reviews, and support tickets.
  - **Staff Terminal:** Multi-facility gate operations, camera-based QR scanner (`BarcodeDetector` API with error handling and stream teardown), manual walk-in entry, vehicle checkout with automated fee computation, gate payment recording, and slot maintenance logging.
  - **Admin Control Center:** Real-time Chart.js revenue & occupancy analytics, user account management (Customer, Staff, Admin), facility/floor/zone/slot CRUD, rate rules matrix, refunds, penalties, feedback moderation, system settings, and CSV report export.
- **Zero Mock / Fake Statistics:** Every statistic, chart, and slot status is queried directly from live MySQL records.
- **Strict 3NF Database Design:** 22 normalized relational tables with full referential integrity and indexes.

---

## 2. Technology Stack

- **Frontend:** HTML5, CSS3 Custom Properties, Vanilla JavaScript (ES6+), Fetch API, Chart.js, QRCode.js.
- **Backend:** Python 3.14 / 3.10+, Flask, Flask Blueprints, PyMySQL with DictCursor, Werkzeug Security (Scrypt password hashing).
- **Database:** MySQL 8.0 Enterprise Relational Database (InnoDB engine, UTF8MB4 charset).
- **Development Environment:** Windows, VS Code / Antigravity, PowerShell.

---

## 3. Directory Structure

```text
spm/
│
├── backend/
│   ├── app.py                      # Application entrypoint & static server
│   ├── config.py                   # Configuration & environment variables loader
│   ├── requirements.txt            # Python dependencies
│   ├── .env                        # Active environment credentials (git-ignored)
│   ├── .env.example                # Template configuration
│   │
│   ├── database/
│   │   ├── schema.sql              # Clean, normalized MySQL schema (22 tables)
│   │   ├── connection.py           # Database connection & transaction managers
│   │   ├── init_db.py              # Database initialization script
│   │   ├── seed.py                 # Initial system configuration & facility seed
│   │   ├── migration_runner.py     # Safe, non-destructive migration runner
│   │   ├── backup_db.py            # Automated SQL backup utility
│   │   └── generate_erd.py         # Schema-driven Mermaid ERD generator
│   │
│   ├── middleware/
│   │   └── auth_middleware.py      # RBAC guards (@token_required, @roles_required)
│   │
│   ├── services/
│   │   ├── audit_service.py        # Immutable audit logging
│   │   ├── notification_service.py # In-app notification engine
│   │   ├── facility_service.py     # Facility, floor, zone, slot lookup & status
│   │   ├── reservation_service.py  # Concurrency-safe slot reservations
│   │   ├── session_service.py      # Gate entry, exit, and fee calculation
│   │   ├── fee_calculator.py       # Tariff rules, grace period, and penalties
│   │   ├── payment_service.py      # Dual-mode Simulated & Gateway payment engine
│   │   ├── waitlist_service.py     # FIFO waitlist queue and atomic auto-allocation
│   │   ├── pass_service.py         # Prepaid parking passes
│   │   ├── maintenance_service.py  # Defect reporting and safe slot reopening
│   │   └── analytics_service.py    # Live MySQL executive aggregations & charts
│   │
│   ├── routes/
│   │   ├── auth_routes.py          # /api/auth (Register, Login, Profile, Password)
│   │   ├── customer_routes.py      # /api/customer (Vehicles, Bookings, Passes, Waitlist, Payments)
│   │   ├── staff_routes.py         # /api/staff (QR Verify, Entry, Exit, Maintenance)
│   │   ├── admin_routes.py         # /api/admin (Dashboard, Users, Rates, Exports, Refunds)
│   │   └── public_routes.py        # /api/public (Facilities, Rates, Reviews, Contact)
│   │
│   ├── scheduled_jobs/
│   │   └── expiration_runner.py    # Background auto-expiration worker
│   │
│   ├── utils/
│   │   ├── auth_utils.py           # Cryptographic tokens & Scrypt hashing
│   │   ├── fee_calculator.py       # Tariff rule engine & duration calculations
│   │   ├── validator.py            # Input validation (Email, Phone, License Plate)
│   │   └── response_utils.py       # Standardized JSON response envelope
│   │
│   └── tests/
│       ├── test_smartpark.py               # 23 Core System Regression & Integration Tests
│       └── test_payments_and_billing.py    # 31 Payments, Billing & Concurrency Tests
│
├── frontend/
│   ├── index.html                  # Public landing page with live facility search
│   ├── login.html                  # Unified portal sign-in with quick demo buttons
│   ├── register.html               # Customer self-registration
│   │
│   ├── customer/
│   │   └── index.html              # Customer Dashboard (Live Sessions, Bookings, Receipts)
│   ├── staff/
│   │   └── index.html              # Operations Staff Gate Terminal (Camera QR Scanner)
│   ├── admin/
│   │   └── index.html              # System Administrator Control Center (Fixed JS syntax)
│   │
│   ├── pages/
│   │   ├── about.html              # System architecture & overview page
│   │   └── contact.html            # Public support & inquiry form
│   │
│   ├── css/
│   │   └── main.css                # Polished responsive design system
│   └── js/
│       ├── api.js                  # Unified API client & state manager (XSS sanitized)
│       ├── chart.min.js            # Offline Chart.js library
│       └── qrcode.min.js           # Offline QRCode generator library
│
├── docs/
│   ├── project_overview.md         # Problem statement and objectives
│   ├── system_architecture.md      # Three-tier architectural specification
│   ├── database_design.md          # Database design & column descriptions
│   ├── data_dictionary.md          # Comprehensive data dictionary for 22 tables
│   ├── relationships.md            # Relationships, foreign keys, and SQL queries
│   ├── api_documentation.md        # Complete REST API reference
│   ├── security.md                 # Security hardening & audit safeguards
│   ├── final_project_report.md     # Academic DBMS project report & viva guide
│   │
│   ├── repair/                     # Repair, Audit, and Safety Documentation
│   │   ├── initial_audit.md        # Comprehensive 22-point audit matrix
│   │   ├── database_safety.md      # Safe migration & data preservation specification
│   │   ├── testing_report.md       # Pytest 54/54 end-to-end verification report
│   │   └── fix_log.md              # Complete bug fix log and before/after behaviors
│   │
│   └── er_diagram/
│       ├── smartpark_final_erd.mmd # Live Mermaid ERD source (22 tables + migrations)
│       ├── smartpark_final_erd.png # High-resolution diagram graphic
│       ├── smartpark_final_erd.pdf # Printable PDF specification & dictionary
│       └── erd_explanation.md      # Detailed ERD & cardinality analysis
│
├── generate_erd.py                 # Root-level ER diagram generator
├── run_project.ps1                 # Automated one-click Windows startup script
├── .gitignore                      # Git exclusion rules
└── README.md                       # Master project readme
```

---

## 4. Installation & Setup

### Prerequisites
- Windows OS
- Python 3.10+ (tested on Python 3.14)
- MySQL Server 8.0 running on `127.0.0.1:3306`

### Step 1: Clone or Navigate to Project
```powershell
cd 'C:\Users\RAJ GATTUWAR\Desktop\spm'
```

### Step 2: Configure Environment (`backend/.env`)
Verify or adjust your MySQL database credentials in `backend/.env`:
```ini
FLASK_ENV=development
PORT=5000
SECRET_KEY=smartpark_sec_dev_token_key_99381745_jwt_hash

DB_HOST=127.0.0.1
DB_PORT=3306
DB_USER=root
DB_PASSWORD=your_mysql_password
DB_NAME=smartpark_db
TEST_DB_NAME=smartpark_test_db

# Optional Razorpay Gateway Credentials
RAZORPAY_KEY_ID=rzp_test_mock_key_id
RAZORPAY_KEY_SECRET=rzp_test_mock_key_secret
RAZORPAY_WEBHOOK_SECRET=rzp_test_mock_webhook_secret
```

### Step 3: Run Database Migrations (Zero Data Loss)
```powershell
.\venv\Scripts\python.exe backend\database\migration_runner.py smartpark_db
.\venv\Scripts\python.exe backend\database\seed.py smartpark_db
```
*Note: `migration_runner.py` is safe and idempotent. It creates automated timestamped SQL backups in `backend/database/backups/` and never executes `DROP TABLE` on application data.*

### Step 4: Run the Application
You can run the safe one-click startup script:
```powershell
.\run_project.ps1
```
Or start manually:
```powershell
.\venv\Scripts\python.exe backend\app.py
```
Open your browser to: **`http://127.0.0.1:5000`**

---

## 5. Pre-Seeded Default Demo Credentials

| Role | Email | Password | Access Capabilities |
|---|---|---|---|
| **Administrator** | `admin@smartpark.com` | `Admin@SmartPark2026` | Full system control, analytics, users, pricing, refunds |
| **Operations Staff** | `staff@smartpark.com` | `Staff@SmartPark2026` | Multi-facility entry/exit, Camera QR scan, billing, maintenance |
| **Customer** | Self-register via `/register.html` | User chosen | Book slots, live session tracker, receipts, payments, passes |

*Tip: The login page at `http://127.0.0.1:5000/login.html` features quick-fill buttons for instant demo sign-in.*

---

## 6. Running Automated Tests

Run the complete 54-test automated Pytest verification suite against the isolated `smartpark_test_db`:
```powershell
.\venv\Scripts\pytest.exe backend\tests -v
```

**Results:** **54 passed in 16.93s (100% success rate)**
- `test_payments_and_billing.py`: 31 tests passed (17 payment scenarios, 12 billing scenarios, waitlist rollback, maintenance restrictions)
- `test_smartpark.py`: 23 tests passed (Schema integrity, auth, reservations, sessions, passes, refunds, concurrency locks)

*Detailed verification logs: `docs/repair/testing_report.md`.*

---

## 7. Relational ER Diagram Generation

The Entity-Relationship diagram is introspected directly from the live MySQL schema:
```powershell
.\venv\Scripts\python.exe generate_erd.py
```

The generator inspects `information_schema.key_column_usage` and `information_schema.statistics` to determine exact relational cardinalities:
- `||--||` / `||--o|` for One-to-One relationships.
- `||--|{` / `||--o{` for One-to-Many relationships.

Output artifacts:
- **Mermaid Source:** `docs/er_diagram/smartpark_final_erd.mmd`
- **High-Res PNG Graphic:** `docs/er_diagram/smartpark_final_erd.png`
- **PDF Document:** `docs/er_diagram/smartpark_final_erd.pdf`
- **Detailed Specification:** `docs/er_diagram/erd_explanation.md`

---

## 8. License

Academic & Open Source Project for College Database Management System (DBMS) Demonstrations.  
© 2026 SmartPark System.
