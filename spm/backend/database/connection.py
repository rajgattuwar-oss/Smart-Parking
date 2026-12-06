import pymysql
from pymysql.cursors import DictCursor
from contextlib import contextmanager
import logging
from config import Config

logger = logging.getLogger(__name__)

def get_db_connection(database_name=None):
    """
    Establish and return a new MySQL connection.
    """
    db_name = database_name or Config.DB_NAME
    return pymysql.connect(
        host=Config.DB_HOST,
        port=Config.DB_PORT,
        user=Config.DB_USER,
        password=Config.DB_PASSWORD,
        database=db_name,
        cursorclass=DictCursor,
        autocommit=False,
        charset='utf8mb4'
    )

@contextmanager
def get_db_cursor(commit=False, database_name=None):
    """
    Context manager that yields a cursor and manages commit/rollback and connection closing.
    """
    conn = get_db_connection(database_name)
    cursor = conn.cursor()
    try:
        yield cursor, conn
        if commit:
            conn.commit()
    except Exception as e:
        conn.rollback()
        logger.error(f"Database error occurred: {e}")
        raise
    finally:
        cursor.close()
        conn.close()

def execute_query(query, params=None, commit=True, database_name=None):
    """
    Execute an INSERT, UPDATE, DELETE or DDL statement.
    Returns lastrowid for INSERT or rowcount for UPDATE/DELETE.
    """
    with get_db_cursor(commit=commit, database_name=database_name) as (cursor, conn):
        cursor.execute(query, params or ())
        last_id = cursor.lastrowid
        row_count = cursor.rowcount
        return {'lastrowid': last_id, 'rowcount': row_count}

def fetch_one(query, params=None, database_name=None):
    """
    Execute a SELECT query and return a single row dictionary or None.
    """
    with get_db_cursor(commit=False, database_name=database_name) as (cursor, conn):
        cursor.execute(query, params or ())
        return cursor.fetchone()

def fetch_all(query, params=None, database_name=None):
    """
    Execute a SELECT query and return all matching row dictionaries.
    """
    with get_db_cursor(commit=False, database_name=database_name) as (cursor, conn):
        cursor.execute(query, params or ())
        return cursor.fetchall()
