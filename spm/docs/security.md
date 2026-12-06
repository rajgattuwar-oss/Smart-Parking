# SmartPark — Security Engineering & Hardening

Security is treated as a first-class requirement across the database, network, and application layers.

---

## 1. Authentication & Password Security
- **Password Hashing:** Passwords are never stored in plaintext. They are salted and hashed using **Scrypt** via Werkzeug (`generate_password_hash(password, method='scrypt')`), protecting against GPU and ASIC rainbow-table attacks.
- **Cryptographic Tokens:** Sessions use signed URL-safe tokens with HMAC-SHA256 signatures derived from the server's `SECRET_KEY`.
- **Token Tamper Protection:** Any client modification to payload claims (such as modifying `role` or `uid`) immediately invalidates the signature verification in `verify_token()`.

---

## 2. Authorization & Role-Based Access Control (RBAC)
- **Three Isolated Roles:** `customer`, `staff`, `admin`.
- **Backend Route Guards:** Authorization is strictly enforced at the API controller layer using the `@roles_required('...')` decorator. Frontend hiding of buttons is purely cosmetic; unprivileged API calls are rejected with HTTP 403 Forbidden.
- **Data Ownership Verification:** Customers can only view and modify their own vehicles, reservations, passes, and payments:
  ```python
  fetch_one("SELECT * FROM vehicles WHERE id = %s AND customer_id = %s", (vehicle_id, user_id))
  ```

---

## 3. SQL Injection Prevention
- **100% Parameterized Queries:** All database queries utilize PyMySQL parameter placeholders (`%s`). String interpolation and raw concatenation of user inputs are strictly prohibited across the entire codebase.

---

## 4. Cross-Site Scripting (XSS) & Header Protections
- **Context-Aware DOM Encoding:** Client-side JavaScript binds dynamic data through text nodes and validated property bindings (`innerText`, `textContent`), preventing reflective and persistent XSS.
- **JSON REST Communication:** All controllers communicate strictly via `application/json`, eliminating HTML injection surfaces.

---

## 5. Contactless QR Token Security
- **Opaque Tokens:** QR codes contain a secure random 24-byte hex token (`secrets.token_hex(24)`). Sensitive customer data (names, emails, phone numbers) are never embedded inside QR payloads.
- **Single-Use State Machine:** An entry QR token can only transition a reservation from `confirmed` to `active`. Any re-use of an already active or completed reservation QR token is rejected by the backend.

---

## 6. Financial & Payment Safety
- **Mode 1 Simulated Payment Isolation:** Clearly designated and recorded with `is_simulated = TRUE`. No fake credit card data or fake banking numbers are stored.
- **Mode 2 Real Gateway Interface:** Designed with webhook HMAC signature verification and zero cardholder data footprint (PCI-DSS compliant).
- **Audit Trails:** Sensitive changes (rate updates, slot deactivations, refunds, penalty waivers) are logged into the append-only `audit_logs` table with actor ID, timestamp, and client IP.
