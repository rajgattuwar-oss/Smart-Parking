from flask import jsonify

def api_success(data=None, message="Success", status_code=200):
    response = {
        "success": True,
        "message": message,
        "data": data
    }
    return jsonify(response), status_code

def api_error(message="An error occurred", status_code=400, errors=None):
    response = {
        "success": False,
        "message": message,
        "errors": errors if errors is not None else []
    }
    return jsonify(response), status_code
