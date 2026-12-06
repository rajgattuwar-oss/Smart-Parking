# Smart Parking Management System (SmartPark) — Final Project Report

## Academic & Engineering Report for College DBMS Project

---

## 1. Abstract

Urban population growth and vehicle density have made finding parking a major source of urban gridlock, fuel wastage, and carbon emissions. Traditional parking management relies heavily on manual paper-based issuance, uncoordinated attendants, and physical cash settlement.

**SmartPark** is an end-to-end, enterprise-grade Smart Parking Management System designed and implemented from scratch using **Python (Flask)** and **MySQL 8.0**. The system features real-time slot vacancy tracking across multi-level facilities, race-condition-free advance reservation locking via `SELECT ... FOR UPDATE`, contactless QR-code entry and exit verification, automated duration-based tariff computation with grace period logic, smart FIFO waitlist queues, prepaid parking passes, defect maintenance management, customer feedback moderation, and live administrative analytics powered by Chart.js.

The database is built on a strict **Third Normal Form (3NF)** relational architecture comprising **22 normalized tables**, ensuring referential integrity, zero data redundancy, and tamper-proof financial auditability.

---

## 2. Existing System Limitations vs. Proposed SmartPark System

| Operational Area | Legacy / Existing Manual System | Proposed SmartPark Solution |
|---|---|---|
| **Slot Discovery** | Physical cruising; high uncertainty and congestion. | Real-time visual floor & zone slot grid showing availability. |
| **Reservations** | Paper logbook or uncoordinated telephone booking. | Advance online reservation with strict overlap concurrency locking. |
| **Check-in / Gate** | Paper slips prone to loss, damage, and manipulation. | Single-use cryptographic QR code verification via scanner. |
| **Fee Calculation** | Hand calculations; error-prone; ignores dynamic rates. | Backend-calculated duration, hourly rates, grace period, and penalties. |
| **Waitlist Handling**| Verbal turnaways; drivers block entry gates. | Automated FIFO waitlist queue with instant notifications and holds. |
| **Payments** | Unaudited cash exchange; revenue leakage. | Mode 1 Simulated payment ledger + Mode 2 Gateway readiness. |
| **Staff Coordination**| Attendant bound to single booth with zero network visibility. | Staff operates seamlessly across all parking facilities. |
| **Auditability** | Vulnerable to paper record destruction or loss. | Immutable database audit logs with IP and actor tracking. |

---

## 3. Technology Stack & Architectural Rationale

1. **Backend — Python 3.14 & Flask:**
   - Lightweight microframework architecture using Flask Blueprints for modular route segregation (`auth`, `customer`, `staff`, `admin`, `public`).
   - Clean separation of concerns between API Controllers, Services, and Data Access.
2. **Database — MySQL 8.0 (InnoDB):**
   - True ACID transactional guarantee.
   - 22 normalized 3NF tables with strict Foreign Keys, Check constraints, and composite unique indexes.
   - Row-level locking (`FOR UPDATE`) to prevent concurrent booking conflicts.
3. **Frontend — HTML5, CSS3, Vanilla JavaScript (ES6+):**
   - Zero framework overhead (No React, Angular, or Vue).
   - Fast initial paint times and straightforward deployment.
   - Native `fetch()` API with authorization header interception.
4. **Visual Analytics & Utility Libraries:**
   - **Chart.js:** Responsive executive charts for revenue time series, vehicle distribution, and facility comparisons.
   - **QRCode.js:** Client-side generation of high-density QR codes from cryptographic security tokens.

---

## 4. Database Architecture & Normalization Analysis

### 4.1 First Normal Form (1NF)
- All attribute values are atomic (scalar numbers, strings, dates, and timestamps).
- Repeating groups and multi-valued comma-separated lists are eliminated.
- Every table has an unambiguous primary key (`id`).

### 4.2 Second Normal Form (2NF)
- All non-key columns are fully dependent on the primary key.
- Spatial entities are separated into dedicated hierarchy tables:
  `parking_facilities` (1) ➔ `parking_floors` (N) ➔ `parking_zones` (N) ➔ `parking_slots` (N).

### 4.3 Third Normal Form (3NF)
- Transitive dependencies are removed.
- Customer vehicle information is normalized in `vehicles`, rather than stored redundantly inside `reservations` or `parking_sessions`.
- Rate rules are isolated into `rate_rules` rather than statically stored on each parking slot, enabling dynamic tariff changes without altering slot records.
- Historical integrity is preserved: completed parking sessions capture a JSON `billed_rate_snapshot` recording the exact hourly rate, grace period, and calculation applied at checkout.

---

## 5. Core Algorithms & Real-World Workflows

### 5.1 Concurrency-Safe Reservation Algorithm
```python
with get_db_cursor(commit=True) as (cursor, conn):
    # 1. Lock slot row against concurrent booking attempts
    cursor.execute("SELECT * FROM parking_slots WHERE id = %s FOR UPDATE", (slot_id,))
    
    # 2. Check for overlapping reservations
    cursor.execute("""
        SELECT id FROM reservations
        WHERE slot_id = %s
          AND status IN ('confirmed', 'active')
          AND NOT (end_time <= %s OR start_time >= %s)
        FOR UPDATE
    """, (slot_id, start_time, end_time))
    
    if cursor.fetchall():
        raise ValueError("Slot already booked for the selected time window.")
    
    # 3. Create confirmed reservation with unique QR token
    cursor.execute("INSERT INTO reservations (...) VALUES (...)")
```

### 5.2 Dynamic Fee & Penalty Calculation Algorithm
- **Duration:** $\Delta t = \text{exit\_time} - \text{entry\_time}$ (in minutes).
- **Grace Period Check:** If $\Delta t \le \text{grace\_period\_mins}$, $\text{Parking Fee} = 0.00$.
- **Hourly Ceiling:** $\text{Billable Hours} = \lceil \Delta t / 60 \rceil$.
- **Tariff:** $\text{Parking Fee} = \min(\text{Billable Hours} \times \text{Hourly Rate}, \text{Daily Max Cap})$.
- **Overstay Penalty:** If $\text{exit\_time} > \text{reservation\_end\_time} + \text{grace\_period}$, penalty is assessed per overstay hour at 1.5x regular tariff.
- **Pass Waiver:** If customer holds an active prepaid pass for the vehicle, standard parking fee is waived ($\text{Fee} = 0.00$), and only violation penalties apply.

---

## 6. Project Testing & Verification Summary

The system underwent automated regression and integration testing using `pytest`:
- **Schema Validation:** Verified existence of all 22 tables and foreign key constraints.
- **Authentication & Security:** Tested Scrypt password hashing, signature validation, tamper rejection, and role-based middleware protection.
- **Reservation Integrity:** Confirmed successful booking, rejection of overlapping time windows, and slot release upon cancellation.
- **Operational Cycle:** Tested QR check-in, slot state transitions (`available` ➔ `occupied` ➔ `available`), exit duration calculation, and automated waitlist triggers.
- **100% Pass Rate:** 15 automated test cases passed without a single failure.

---

## 7. College Project Demonstration & Viva Q&A Guide

**Q1: How does your system prevent two users from booking the exact same slot at the same time?**  
*Answer:* We use MySQL InnoDB ACID transactions with `SELECT ... FOR UPDATE` row-level locks on the target slot. Before inserting the booking, our query checks for overlapping intervals: `NOT (end_time <= new_start OR start_time >= new_end)`. If a conflict exists, the transaction rolls back and returns an informative error.

**Q2: What is the purpose of storing `billed_rate_snapshot` in the `parking_sessions` table?**  
*Answer:* In real-world parking, administrators frequently adjust hourly tariffs. If we calculated historical bills by joining current rate tables, past receipts would retroactively change! Storing an immutable JSON rate snapshot preserves historical accounting integrity.

**Q3: How does the system handle a vehicle with a prepaid parking pass?**  
*Answer:* During vehicle exit calculation, `session_service.py` calls `get_active_pass_for_vehicle()`. If a valid active pass covers the vehicle and facility, the standard parking fee is waived to INR 0.00 with the pass code annotated in the session record.

**Q4: Can staff operate across multiple parking lots?**  
*Answer:* Yes. Staff members are not restricted to any single lot. They can scan reservation QR codes, verify passes, log maintenance, and process exits across all facilities in the city.

---

## 8. Conclusion

SmartPark demonstrates a complete, production-ready, database-driven solution for modern urban parking operations. By combining clean Python Flask APIs, strict 3NF MySQL database engineering, responsive Vanilla JS interfaces, and cryptographic QR verification, the application delivers operational reliability, financial transparency, and a superior user experience.
