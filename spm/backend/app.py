import os
import sys
from pathlib import Path
from flask import Flask, send_from_directory, jsonify
from flask_cors import CORS

# Add backend directory to sys.path
BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from config import Config
from routes.auth_routes import auth_bp
from routes.customer_routes import customer_bp
from routes.staff_routes import staff_bp
from routes.admin_routes import admin_bp
from routes.public_routes import public_bp
from scheduled_jobs.expiration_runner import BackgroundScheduler

def create_app(config_class=Config):
    frontend_dir = BASE_DIR.parent / 'frontend'
    app = Flask(__name__, static_folder=str(frontend_dir), static_url_path='')
    app.config.from_object(config_class)

    # Enable CORS with strict origins
    allowed_origins = os.getenv('ALLOWED_ORIGINS', 'http://127.0.0.1:5000,http://localhost:5000').split(',')
    CORS(app, supports_credentials=True, origins=[o.strip() for o in allowed_origins])

    # Register API Blueprints
    app.register_blueprint(auth_bp)
    app.register_blueprint(customer_bp)
    app.register_blueprint(staff_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(public_bp)

    # Serve Frontend Pages & Static Assets
    @app.route('/')
    def serve_index():
        return send_from_directory(str(frontend_dir), 'index.html')

    @app.route('/<path:filename>')
    def serve_static(filename):
        target_path = frontend_dir / filename
        if target_path.exists() and target_path.is_file():
            return send_from_directory(str(frontend_dir), filename)
        # If it's a directory with index.html
        if (target_path / 'index.html').exists():
            return send_from_directory(str(target_path), 'index.html')
        # Fallback to index.html for Single-Page Navigation
        return send_from_directory(str(frontend_dir), 'index.html')

    # Centralized Error Handlers
    @app.errorhandler(400)
    def bad_request(e):
        return jsonify({"success": False, "message": str(e.description or "Bad request")}), 400

    @app.errorhandler(401)
    def unauthorized(e):
        return jsonify({"success": False, "message": "Unauthorized access."}), 401

    @app.errorhandler(403)
    def forbidden(e):
        return jsonify({"success": False, "message": "Access forbidden."}), 403

    @app.errorhandler(404)
    def not_found(e):
        return jsonify({"success": False, "message": "The requested resource was not found."}), 404

    @app.errorhandler(500)
    def internal_error(e):
        return jsonify({"success": False, "message": "An internal server error occurred."}), 500

    return app

app = create_app()

if __name__ == '__main__':
    # Start background scheduler safely (prevent double startup in Flask debug reloader)
    if os.environ.get('WERKZEUG_RUN_MAIN') == 'true' or not Config.DEBUG:
        BackgroundScheduler.start(interval_seconds=Config.EXPIRATION_CHECK_INTERVAL_SECONDS)

    print(f"===============================================================")
    print(f" SmartPark Backend Server Running on http://127.0.0.1:{Config.PORT}")
    print(f" Environment: {Config.FLASK_ENV} | DB: {Config.DB_NAME}")
    print(f"===============================================================")
    app.run(host='0.0.0.0', port=Config.PORT, debug=Config.DEBUG)
