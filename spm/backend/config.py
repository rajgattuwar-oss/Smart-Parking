import os
from pathlib import Path
from dotenv import load_dotenv

# Load .env file from backend directory
base_dir = Path(__file__).resolve().parent
env_path = base_dir / '.env'
load_dotenv(dotenv_path=env_path)

class Config:
    SECRET_KEY = os.getenv('SECRET_KEY', 'smartpark_default_super_secret_dev_key_2026')
    FLASK_ENV = os.getenv('FLASK_ENV', 'development')
    DEBUG = os.getenv('FLASK_ENV') == 'development'
    PORT = int(os.getenv('PORT', 5000))

    # MySQL Configuration
    DB_HOST = os.getenv('DB_HOST', '127.0.0.1')
    DB_PORT = int(os.getenv('DB_PORT', 3306))
    DB_USER = os.getenv('DB_USER', 'root')
    DB_PASSWORD = os.getenv('DB_PASSWORD', '')
    DB_NAME = os.getenv('DB_NAME', 'smartpark_db')

    # Payment Gateway Configuration
    SIMULATED_PAYMENT_ENABLED = os.getenv('SIMULATED_PAYMENT_ENABLED', 'true').lower() == 'true'
    GATEWAY_PROVIDER = os.getenv('GATEWAY_PROVIDER', 'razorpay')
    GATEWAY_API_KEY = os.getenv('GATEWAY_API_KEY', '')
    GATEWAY_WEBHOOK_SECRET = os.getenv('GATEWAY_WEBHOOK_SECRET', '')
    
    # Razorpay Specific Credentials
    RAZORPAY_KEY_ID = os.getenv('RAZORPAY_KEY_ID', os.getenv('GATEWAY_API_KEY', ''))
    RAZORPAY_KEY_SECRET = os.getenv('RAZORPAY_KEY_SECRET', '')
    RAZORPAY_WEBHOOK_SECRET = os.getenv('RAZORPAY_WEBHOOK_SECRET', os.getenv('GATEWAY_WEBHOOK_SECRET', ''))

    # Smart Rules & Scheduler
    EXPIRATION_CHECK_INTERVAL_SECONDS = int(os.getenv('EXPIRATION_CHECK_INTERVAL_SECONDS', 60))
    OFFER_TIMEOUT_MINUTES = int(os.getenv('OFFER_TIMEOUT_MINUTES', 15))
    AUTO_CANCEL_GRACE_PERIOD_MINUTES = int(os.getenv('AUTO_CANCEL_GRACE_PERIOD_MINUTES', 30))

class TestConfig(Config):
    TESTING = True
    DB_NAME = os.getenv('TEST_DB_NAME', 'smartpark_test_db')
