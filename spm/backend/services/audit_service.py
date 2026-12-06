import json
from flask import request
from database.connection import execute_query

def log_audit(user_id, action, entity_type, entity_id=None, details=None, ip_address=None):
    """
    Record an immutable audit entry in audit_logs table.
    """
    try:
        ip = ip_address
        if not ip and request:
            ip = request.headers.get('X-Forwarded-For', request.remote_addr)

        details_json = json.dumps(details) if details is not None else None
        query = """
            INSERT INTO audit_logs (user_id, action, entity_type, entity_id, ip_address, details)
            VALUES (%s, %s, %s, %s, %s, %s)
        """
        execute_query(query, (user_id, action, entity_type, str(entity_id) if entity_id else None, ip, details_json))
    except Exception as e:
        # Audit logging should never crash the main transaction, but log the failure
        print(f"Warning: Failed to write audit log: {e}")
