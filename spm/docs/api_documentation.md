# SmartPark — RESTful API Documentation

All API responses follow a uniform JSON structure:
```json
{
  "success": true,
  "message": "Operation description",
  "data": { ... }
}
```
Errors return:
```json
{
  "success": false,
  "message": "Error description",
  "errors": [ "Detailed validation messages" ]
}
```

Protected endpoints require the HTTP header:
`Authorization: Bearer <signed_token>`

---

## 1. Authentication Endpoints (`/api/auth`)

### POST `/api/auth/register`
- **Access:** Public
- **Request Body:**
  ```json
  {
    "full_name": "Rohan Deshmukh",
    "email": "rohan@example.com",
    "password": "Password123!",
    "phone": "+91 9876543210",
    "address": "Pune, Maharashtra"
  }
  ```
- **Response (201):** Returns signed JWT-like token and user identity object.

### POST `/api/auth/login`
- **Access:** Public
- **Request Body:**
  ```json
  {
    "email": "admin@smartpark.com",
    "password": "Admin@SmartPark2026"
  }
  ```
- **Response (200):** Returns signed token and user role (`customer`, `staff`, or `admin`).

### GET `/api/auth/profile`
- **Access:** Customer / Staff / Admin
- **Response (200):** User profile details including role-specific profile attributes.

### PUT `/api/auth/profile`
- **Access:** Customer / Staff / Admin
- **Request Body:** `{ "full_name": "...", "phone": "...", "address": "..." }`

### POST `/api/auth/change-password`
- **Access:** Customer / Staff / Admin
- **Request Body:** `{ "old_password": "...", "new_password": "..." }`

---

## 2. Public Facilities & Slot Endpoints (`/api/public`)

### GET `/api/public/facilities`
- **Query Params:** `search` (optional)
- **Response:** List of facilities with real-time available, occupied, reserved, and maintenance slot counts and occupancy percentage.

### GET `/api/public/facilities/<id>`
- **Response:** Complete hierarchy of floors, zones, and individual parking slots with statuses and dynamic hourly rates.

### GET `/api/public/rates`
- **Query Params:** `facility_id` (optional)
- **Response:** Applicable active rate rules matrix.

---

## 3. Customer Operations (`/api/customer`)

### GET `/api/customer/vehicles`
- **Response:** All registered vehicles for the authenticated customer.

### POST `/api/customer/vehicles`
- **Request Body:**
  ```json
  {
    "license_plate": "MH-12-PQ-4455",
    "vehicle_type": "four_wheeler",
    "make": "Honda",
    "model": "City",
    "color": "Silver",
    "is_default": true
  }
  ```

### POST `/api/customer/reservations/estimate`
- **Request Body:** `{ "facility_id": 1, "vehicle_type": "four_wheeler", "slot_type": "standard", "start_time": "2026-11-16T15:00", "end_time": "2026-11-16T17:00" }`
- **Response:** Estimated amount in INR and duration breakdown.

### POST `/api/customer/reservations`
- **Request Body:**
  ```json
  {
    "slot_id": 1,
    "vehicle_id": 1,
    "start_time": "2026-11-16T15:00:00",
    "end_time": "2026-11-16T17:00:00"
  }
  ```
- **Response (201):** Confirmed reservation with unique `reservation_code` and `qr_token`.

### POST `/api/customer/reservations/<id>/cancel`
- **Request Body:** `{ "reason": "Travel plans changed" }`

### POST `/api/customer/payments/pay`
- **Mode 1 Simulated Payment Processing:**
  ```json
  {
    "session_id": 1,
    "amount": 80.00,
    "payment_method": "upi",
    "simulation_outcome": "successful"
  }
  ```

### POST `/api/customer/passes`
- **Request Body:** `{ "vehicle_id": 1, "pass_type": "daily" }`

### POST `/api/customer/waitlist`
- **Request Body:** `{ "facility_id": 1, "vehicle_type": "four_wheeler", "preferred_slot_type": "standard" }`

### POST `/api/customer/feedback`
- **Request Body:** `{ "session_id": 1, "rating": 5, "comments": "Fast check-in and clean bay!" }`

---

## 4. Staff Operations (`/api/staff`)

### GET `/api/staff/overview`
- **Response:** Facility-wide live counts (active parked vehicles, today exits, maintenance count, waitlist count).

### POST `/api/staff/verify-reservation`
- **Request Body:** `{ "token_or_code": "b4e5fa... / RES-20261116-4891 / MH-12-AB-1234" }`
- **Response:** Customer, vehicle, slot, reservation validity window, and active pass check.

### POST `/api/staff/entry`
- **Request Body:** `{ "token_or_code": "..." }` or `{ "vehicle_plate": "...", "slot_id": 1 }`
- **Response (201):** Initiates active parking session, marks slot occupied.

### POST `/api/staff/exit`
- **Request Body:** `{ "session_identifier": "SES-20261116-0142" }`
- **Response:** Calculates duration, fee, penalties, releases slot to available, triggers waitlist allocation.

### POST `/api/staff/maintenance`
- **Request Body:** `{ "slot_id": 3, "issue_type": "sensor_malfunction", "severity": "high", "description": "Sensor not triggering." }`

---

## 5. System Administrator Operations (`/api/admin`)

### GET `/api/admin/dashboard/stats`
- **Response:** Complete system totals (users, facilities, slots, reservations, sessions, revenue).

### GET `/api/admin/dashboard/charts`
- **Response:** 14-day daily revenue time series, vehicle distribution, facility comparison.

### POST `/api/admin/staff`
- **Request Body:** Creates new staff credentials with hashed password and employee ID.

### POST `/api/admin/facilities`
- **Request Body:** Creates new facility, auto-initializes floors.

### POST `/api/admin/rates`
- **Request Body:** Creates hourly rate rules with grace periods and daily caps.

### POST `/api/admin/payments/<id>/refund`
- **Request Body:** `{ "amount": 80.00, "reason": "Double billing waiver" }`

### GET `/api/admin/export/<report_type>`
- **Export Formats:** `revenue`, `occupancy`, `reservations`. Returns attachment CSV stream.
