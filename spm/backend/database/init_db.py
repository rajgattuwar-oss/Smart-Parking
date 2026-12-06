import os
import sys
from pathlib import Path

# Add backend to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pymysql
from config import Config
from database.migration_runner import run_migrations

def init_database(db_name=None, force_reset=False):
    target_db = db_name or Config.DB_NAME
    print(f"Connecting to MySQL server at {Config.DB_HOST}:{Config.DB_PORT} as {Config.DB_USER}...")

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
            # Check if database already exists
            cursor.execute(f"CREATE DATABASE IF NOT EXISTS `{target_db}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
            cursor.execute(f"USE `{target_db}`;")

            cursor.execute("SHOW TABLES;")
            tables = [row[0] for row in cursor.fetchall()]

            if tables and not force_reset:
                print(f"[Safety Warning] Database `{target_db}` already contains {len(tables)} tables.")
                print(f"[Safety Protection] Preserving existing records. Running safe migrations instead of dropping tables...")
                conn.close()
                return run_migrations(target_db)

            # If force reset requested
            if force_reset:
                print(f"[CRITICAL] Force reset requested. Dropping all existing tables in `{target_db}`...")
                cursor.execute("SET FOREIGN_KEY_CHECKS = 0;")
                for t in tables:
                    cursor.execute(f"DROP TABLE IF EXISTS `{t}`;")
                cursor.execute("SET FOREIGN_KEY_CHECKS = 1;")
                print(f"All tables dropped in `{target_db}`.")

            # Load non-destructive schema
            schema_file = Path(__file__).resolve().parent / 'schema.sql'
            print(f"Reading schema from {schema_file.name}...")
            with open(schema_file, 'r', encoding='utf-8') as f:
                sql_content = f.read()

            statements = [s.strip() for s in sql_content.split(';') if s.strip() and not s.strip().startswith('--')]

            cursor.execute("SET FOREIGN_KEY_CHECKS = 0;")
            for stmt in statements:
                try:
                    cursor.execute(stmt)
                except Exception as e:
                    print(f"Notice on statement: {stmt[:60]}... -> {e}")
            cursor.execute("SET FOREIGN_KEY_CHECKS = 1;")

            cursor.execute("SHOW TABLES;")
            new_tables = [row[0] for row in cursor.fetchall()]
            print(f"Successfully verified `{target_db}`! Total tables: {len(new_tables)}")
            return new_tables

    finally:
        if not conn._closed:
            conn.close()

if __name__ == '__main__':
    args = sys.argv[1:]
    target = Config.DB_NAME
    force = False
    for a in args:
        if a in ('--force-reset', '--confirm-drop'):
            force = True
        elif not a.startswith('--'):
            target = a

    init_database(target, force_reset=force)
