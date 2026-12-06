# Database Safety & Safe Migration Architecture

**Date:** 16-November-2026  
**System:** Smart Parking Management System (SmartPark)  
**Database Engine:** MySQL 8.0 (InnoDB Engine with Strict Foreign Keys)  

---

## 1. Overview & Problem Definition

In earlier versions of the startup scripts, `run_project.ps1` called `init_db.py`, which executed `schema.sql` on every launch. Because `schema.sql` originally contained `DROP TABLE IF EXISTS` across all tables, launching the project would inadvertently wipe out all existing data, including customer profiles, reservations, payments, and active parking sessions.

To permanently eliminate destructive startup behavior, a robust **Database Safety Architecture** has been instituted.

---

## 2. Core Safety Guarantees

1. **Non-Destructive Initialization (`CREATE TABLE IF NOT EXISTS`)**:
   - All `DROP TABLE IF EXISTS` statements have been completely eradicated from `schema.sql`.
   - Every table definition employs `CREATE TABLE IF NOT EXISTS`.
   - Safe constraints, indices, and defaults are created without touching existing tables.

2. **Automated Migration Runner (`migration_runner.py`)**:
   - Incremental changes are tracked using an audit table: `schema_migrations`.
   - Before executing any migration, the system inspects `schema_migrations`.
   - Already applied migrations are skipped; only unapplied migrations in `backend/database/migrations/` are applied.
   - Batch numbers track each migration set for auditability and rollbacks.

3. **Pre-Migration Automated Backups (`backup_db.py`)**:
   - Prior to applying any schema change, `backup_database()` is automatically invoked.
   - A complete SQL dump (structure + data with transactional flags) is exported to:
     `backend/database/backups/<database_name>_backup_<timestamp>.sql`.
   - In the event of a migration failure, existing customer records remain intact and recoverable.

4. **Destructive Reset Isolation (`init_db.py`)**:
   - `init_db.py` will NEVER drop tables during normal invocation.
   - If tables already exist, it redirects execution to `migration_runner.py`.
   - Destructive recreation requires explicit manual flags (`--force-reset` or `--confirm-drop`), preventing accidental invocation.

5. **Safe Startup Script (`run_project.ps1`)**:
   - `run_project.ps1` now calls:
     ```powershell
     & $VenvPython backend\database\migration_runner.py smartpark_db
     & $VenvPython backend\database\seed.py smartpark_db
     ```
   - Normal application startup safely preserves all operational data.

---

## 3. Migration Tracking Schema

```sql
CREATE TABLE IF NOT EXISTS schema_migrations (
    id INT AUTO_INCREMENT PRIMARY KEY,
    migration_name VARCHAR(100) NOT NULL UNIQUE,
    batch INT NOT NULL DEFAULT 1,
    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
```

### Applied Migrations

| Migration Name | Batch | Purpose |
|---|---|---|
| `001_initial_schema_baseline.sql` | 1 | Establishes the migration tracking table and baseline checks |
| `002_add_partial_refunds.sql` | 1 | Adds `partially_refunded` state to `payments.status` enum |
| `003_add_pending_pass_status.sql` | 1 | Adds `pending` state to `parking_passes.status` and `payment_status` |

---

## 4. Verification Instructions

To verify that migrations are idempotent and do not destroy data:
```bash
python backend/database/migration_runner.py smartpark_db
```
Output confirms:
```
[Backup] Pre-migration backup verified
[Migration] Applied migrations: 3 | Pending migrations: 0
[Migration] Database `smartpark_db` is completely up-to-date. No migrations pending.
```
Existing records are never modified or dropped.
