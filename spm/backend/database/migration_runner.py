"""
SmartPark Safe Database Migration Runner
Applies incremental, idempotent migrations without data loss.
Tracks applied migrations in `schema_migrations`.
Automatically creates backups before executing changes.
"""

import os
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pymysql
from config import Config
from database.backup_db import backup_database

def run_migrations(db_name=None, dry_run=False):
    target_db = db_name or Config.DB_NAME
    print(f"==============================================================")
    print(f" SmartPark Migration Runner -> Target: `{target_db}`")
    print(f"==============================================================")

    # 1. Connect to MySQL Server
    conn = pymysql.connect(
        host=Config.DB_HOST,
        port=Config.DB_PORT,
        user=Config.DB_USER,
        password=Config.DB_PASSWORD,
        charset='utf8mb4',
        autocommit=True
    )

    try:
        with conn.cursor() as cursor:
            # Ensure database exists
            cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{target_db}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
            cursor.execute(f"USE `{target_db}`;")

            # Check existing tables
            cursor.execute("SHOW TABLES;")
            existing_tables = [list(r.values())[0] if isinstance(r, dict) else r[0] for r in cursor.fetchall()]

            # 2. Automated pre-migration backup if database has existing tables
            # Strict safety requirement: Backup failure must stop migrations on existing database
            if existing_tables and not dry_run:
                try:
                    backup_path = backup_database(target_db)
                    print(f"[Migration] Pre-migration backup verified: {backup_path}")
                except Exception as b_err:
                    raise RuntimeError(f"Pre-migration backup failed for `{target_db}`: {b_err}. Aborting migration to protect application data.")

            # 3. If base tables don't exist, apply schema.sql baseline safely
            schema_file = Path(__file__).resolve().parent / 'schema.sql'
            if len(existing_tables) < 5:
                print(f"[Migration] New or uninitialized database detected. Creating base tables via {schema_file.name}...")
                with open(schema_file, 'r', encoding='utf-8') as f:
                    schema_sql = f.read()
                
                cursor.execute("SET FOREIGN_KEY_CHECKS = 0;")
                for stmt in [s.strip() for s in schema_sql.split(';') if s.strip()]:
                    lines = [line for line in stmt.splitlines() if not line.strip().startswith('--')]
                    cleaned = '\n'.join(lines).strip()
                    if cleaned:
                        cursor.execute(cleaned)
                cursor.execute("SET FOREIGN_KEY_CHECKS = 1;")
                print(f"[Migration] Base tables initialized safely.")

            # 4. Ensure schema_migrations table exists
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    migration_name VARCHAR(100) NOT NULL UNIQUE,
                    batch INT NOT NULL DEFAULT 1,
                    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
            """)

            # 5. Fetch applied migrations
            cursor.execute("SELECT migration_name FROM schema_migrations;")
            applied = set([r[0] for r in cursor.fetchall()])

            # 6. Discover migration files
            migrations_dir = Path(__file__).resolve().parent / 'migrations'
            migrations_dir.mkdir(parents=True, exist_ok=True)
            files = sorted(migrations_dir.glob('*.sql'))

            pending = [f for f in files if f.name not in applied]
            print(f"[Migration] Applied migrations: {len(applied)} | Pending migrations: {len(pending)}")

            if not pending:
                print(f"[Migration] Database `{target_db}` is completely up-to-date. No migrations pending.")
                return True

            if dry_run:
                print(f"[Migration DRY-RUN] Pending to apply:")
                for f in pending:
                    print(f"  - {f.name}")
                return True

            # Determine next batch number
            cursor.execute("SELECT COALESCE(MAX(batch), 0) + 1 FROM schema_migrations;")
            next_batch = cursor.fetchone()[0]

            # 7. Apply pending migrations
            for m_file in pending:
                print(f"[Migration] Applying: {m_file.name} (Batch #{next_batch})...")
                with open(m_file, 'r', encoding='utf-8') as f:
                    m_content = f.read()

                raw_statements = [s.strip() for s in m_content.split(';') if s.strip()]
                statements = []
                for s in raw_statements:
                    # Strip leading comments from the statement
                    lines = [line for line in s.splitlines() if not line.strip().startswith('--')]
                    cleaned = '\n'.join(lines).strip()
                    if cleaned:
                        statements.append(cleaned)

                cursor.execute("SET FOREIGN_KEY_CHECKS = 0;")
                for stmt in statements:
                    try:
                        cursor.execute(stmt)
                    except Exception as err:
                        # If error is duplicate column or duplicate enum, ignore gracefully
                        if 'Duplicate column' in str(err) or 'already exists' in str(err):
                            print(f"[Migration Info] Notice on {m_file.name}: {err}")
                        else:
                            cursor.execute("SET FOREIGN_KEY_CHECKS = 1;")
                            raise RuntimeError(f"Migration {m_file.name} failed: {err}")
                cursor.execute("SET FOREIGN_KEY_CHECKS = 1;")

                # Record migration as applied
                cursor.execute("""
                    INSERT INTO schema_migrations (migration_name, batch)
                    VALUES (%s, %s);
                """, (m_file.name, next_batch))
                print(f"[Migration] Successfully applied and recorded: {m_file.name}")

            print(f"==============================================================")
            print(f" All migrations applied successfully to `{target_db}`!")
            print(f"==============================================================")
            return True

    finally:
        conn.close()

if __name__ == '__main__':
    target = sys.argv[1] if len(sys.argv) > 1 and not sys.argv[1].startswith('--') else Config.DB_NAME
    is_dry = '--dry-run' in sys.argv
    run_migrations(target, dry_run=is_dry)
