from functools import wraps
from flask import request, g
from utils.auth_utils import verify_token
from utils.response_utils import api_error
from database.connection import fetch_one

def token_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        token = None
        auth_header = request.headers.get('Authorization')
        if auth_header:
            parts = auth_header.split()
            if len(parts) == 2 and parts[0].lower() == 'bearer':
                token = parts[1]
            elif len(parts) == 1:
                token = parts[0]

        if not token:
            token = request.cookies.get('smartpark_token')

        if not token:
            return api_error("Authentication token is missing. Please log in.", status_code=401)

        payload = verify_token(token)
        if not payload:
            return api_error("Authentication token is invalid or has expired.", status_code=401)

        user_id = payload.get('uid')
        user = fetch_one("SELECT id, role, email, full_name, phone, is_active FROM users WHERE id = %s", (user_id,))
        if not user:
            return api_error("User account not found.", status_code=401)

        if not user.get('is_active'):
            return api_error("Your account has been deactivated. Please contact support.", status_code=403)

        g.current_user = user
        return f(*args, **kwargs)
    return decorated

def roles_required(*allowed_roles):
    def decorator(f):
        @wraps(f)
        @token_required
        def decorated(*args, **kwargs):
            current_user = getattr(g, 'current_user', None)
            if not current_user:
                return api_error("Authentication required.", status_code=401)

            if current_user.get('role') not in allowed_roles:
                return api_error(
                    f"Access forbidden: requires one of the following roles: {', '.join(allowed_roles)}.",
                    status_code=403
                )
            return f(*args, **kwargs)
        return decorated
    return decorator
