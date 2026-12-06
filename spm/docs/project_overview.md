# Smart Parking Management System (SmartPark) — Project Overview

## 1. Project Title & Introduction

**Project Title:** Smart Parking Management System (SmartPark)  
**Target Domain:** Urban Mobility, IoT-Ready Parking Infrastructure, Intelligent Transportation Systems (ITS)  
**Implementation:** Full-Stack Web Application (Python Flask + MySQL 8.0 + Vanilla JS + Chart.js)

Urban areas and modern transit hubs face acute parking congestion due to inadequate real-time visibility of available bays, manual gate operations, ticket losses, and lack of advance reservation mechanisms. **SmartPark** is a centralized, database-driven enterprise application designed to replace legacy manual parking operations with real-time digital management.

---

## 2. Problem Statement

Manual parking facilities suffer from several major operational bottlenecks:
1. **Uncertainty & Traffic Congestion:** Drivers waste an estimated 15–20 minutes circulating in search of vacant spaces, exacerbating urban emissions and traffic jams.
2. **Double Booking & Slot Conflicts:** Without centralized transactional locking, multiple drivers or attendants can claim the same slot simultaneously.
3. **Billing Discrepancies & Revenue Leakage:** Manual paper slips and cash collection lead to unbilled hours, lost ticket disputes, and unverified collection.
4. **Lack of Specialization:** Facilities cannot dynamically prioritize EV fast chargers, accessible/handicapped bays, or compact two-wheeler parking spaces.
5. **Waitlist Chaos:** When a lot fills up, drivers are turned away without an organized, fair queuing mechanism.

---

## 3. Project Objectives

1. **Centralized Multi-Facility Management:** Manage multiple independent parking lots, each structured into floors, zones, and individual slots with distinct rate profiles.
2. **ACID Transactional Slot Booking:** Provide a reservation engine with MySQL row-level locks (`SELECT ... FOR UPDATE`) to guarantee zero double bookings or overlapping reservations.
3. **Contactless QR-Based Entry & Exit:** Issue cryptographic, tamper-proof QR tokens to drivers for rapid check-in and check-out by operations staff.
4. **Automated Fee & Penalty Computation:** Calculate final fees based on duration, vehicle type, slot rate rules, grace periods, and overstay violations with immutable rate snapshots.
5. **Two-Tier Payment Processing:** Support **Mode 1 (Simulated Payment)** for academic demonstrations and **Mode 2 (Real Payment Gateway)** interface layer for production gateway integration.
6. **Smart Waitlist System:** Automatically manage a FIFO queue when slots are full, holding released bays and notifying customers with configurable expiration windows.
7. **Long-Term Parking Passes:** Issue prepaid Daily, Weekly, Monthly, and Custom-duration passes linked to customer vehicles.
8. **Role-Based Operational Workflows:** Provide dedicated, tailored portals for Customers, Operations Staff, and System Administrators.

---

## 4. Key Differentiators

- **Zero Mock / Fake Statistics:** All dashboard numbers, occupancy gauges, revenue charts, and vacancy counts are queried live from normalized MySQL tables.
- **Strict 3NF Database Design:** 22 relational tables designed with exact primary keys, foreign keys, unique constraints, and indexes.
- **Single Staff Multi-Facility Coverage:** Operations staff can verify reservations and manage entry/exit across all parking facilities.
- **Immutable Audit Trail:** Sensitive actions (logins, bookings, rate changes, refunds, penalties) are permanently recorded in `audit_logs`.
