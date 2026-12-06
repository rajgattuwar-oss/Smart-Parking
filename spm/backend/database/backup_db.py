"""
SmartPark Database Backup Utility
Dumps MySQL database structure and rows to a timestamped .sql file in backend/database/backups/
"""

import os
import sys
from pathlib import Path
from datetime import datetime

# Add backend to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pymysql
from config import Config

def backup_database(db_name=None):
    target_db = db_name or Config.DB_NAME
    backup_dir = Path(__file__).resolve().parent / 'backups'
    backup_dir.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_file = backup_dir / f"{target_db}_backup_{timestamp}.sql"

    print(f"[Backup] Connecting to MySQL server to backup `{target_db}`...")

    conn = pymysql.connect(
        host=Config.DB_HOST,
        port=Config.DB_PORT,
        user=Config.DB_USER,
        password=Config.DB_PASSWORD,
        charset='utf8mb4',
        cursorclass=pymysql.cursors.DictCursor
    )

    try:
        with conn.cursor() as cursor:
            # Check if database exists
            cursor.execute(f"SHOW DATABASES LIKE '{target_db}'")
            if not cursor.fetchone():
                print(f"[Backup] Database `{target_db}` does not exist yet. Nothing to backup.")
                return None

            cursor.execute(f"USE `{target_db}`")
            cursor.execute("SHOW TABLES")
            tables = [list(r.values())[0] for r in cursor.fetchall()]

            with open(backup_file, 'w', encoding='utf-8') as f:
                f.write(f"-- SmartPark Automated Database Backup\n")
                f.write(f"-- Database: {target_db}\n")
                f.write(f"-- Timestamp: {datetime.now().isoformat()}\n\n")
                f.write("SET FOREIGN_KEY_CHECKS = 0;\n\n")

                for table in tables:
                    # Write CREATE TABLE DDL
                    cursor.execute(f"SHOW CREATE TABLE `{table}`")
                    create_row = cursor.fetchone()
                    create_sql = create_row['Create Table']
                    f.write(f"-- Structure for table `{table}`\n")
                    f.write(f"{create_sql};\n\n")

                    # Write DATA DML
                    cursor.execute(f"SELECT * FROM `{table}`")
                    rows = cursor.fetchall()
                    if rows:
                        f.write(f"-- Data for table `{table}` ({len(rows)} records)\n")
                        for r in rows:
                            cols = [f"`{k}`" for k in r.keys()]
                            vals = []
                            for v in r.values():
                                if v is None:
                                    vals.append("NULL")
                                elif isinstance(v, (int, float)):
                                    vals.append(str(v))
                                elif isinstance(v, datetime):
                                    vals.append(f"'{v.strftime('%Y-%m-%d %H:%M:%S')}'")
                                else:
                                    escaped = str(v).replace("\\", "\\\\").replace("'", "\\'")
                                    vals.append(f"'{escaped}'")
                            insert_sql = f"INSERT INTO `{table}` ({', '.join(cols)}) VALUES ({', '.join(vals)});\n"
                            f.write(insert_sql)
                        f.write("\n")

                f.write("SET FOREIGN_KEY_CHECKS = 1;\n")

        print(f"[Backup] Successfully backed up `{target_db}` to {backup_file} ({backup_file.stat().st_size} bytes)")
        return str(backup_file)

    finally:
        conn.close()

if __name__ == '__main__':
    target = sys.argv[1] if len(sys.argv) > 1 else Config.DB_NAME
    backup_database(target)
