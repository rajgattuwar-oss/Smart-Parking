from database.connection import execute_query, fetch_all, fetch_one

def send_notification(user_id, title, message, notification_type='system', reference_id=None):
    """
    Create an in-app notification for a user.
    """
    query = """
        INSERT INTO notifications (user_id, title, message, notification_type, reference_id, is_read)
        VALUES (%s, %s, %s, %s, %s, FALSE)
    """
    result = execute_query(query, (user_id, title, message, notification_type, str(reference_id) if reference_id else None))
    return result.get('lastrowid')

def get_user_notifications(user_id, limit=50, unread_only=False):
    """
    Retrieve user notifications ordered by newest first.
    """
    where_clause = "WHERE user_id = %s"
    params = [user_id]
    if unread_only:
        where_clause += " AND is_read = FALSE"

    query = f"""
        SELECT id, user_id, title, message, notification_type, reference_id, is_read, created_at
        FROM notifications
        {where_clause}
        ORDER BY created_at DESC
        LIMIT %s
    """
    params.append(limit)
    return fetch_all(query, tuple(params))

def mark_notification_as_read(notification_id, user_id):
    """
    Mark single notification as read ensuring ownership.
    """
    query = "UPDATE notifications SET is_read = TRUE WHERE id = %s AND user_id = %s"
    return execute_query(query, (notification_id, user_id))

def mark_all_notifications_read(user_id):
    """
    Mark all user notifications as read.
    """
    query = "UPDATE notifications SET is_read = TRUE WHERE user_id = %s AND is_read = FALSE"
    return execute_query(query, (user_id,))
