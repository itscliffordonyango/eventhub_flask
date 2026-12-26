import os
from dotenv import load_dotenv

load_dotenv()

# Use SQLite by default for a self-contained local setup. Set DATABASE_URL to
# use MySQL or another SQLAlchemy-supported database.
SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-change-me")
SESSION_TYPE = "filesystem"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SQLALCHEMY_DATABASE_URI = os.environ.get(
    "DATABASE_URL", "sqlite:///eventhub.db"
)
SQLALCHEMY_TRACK_MODIFICATIONS = False
MPESA_ENV = os.environ.get("MPESA_ENV", "sandbox")
MPESA_CONSUMER_KEY = os.environ.get("MPESA_CONSUMER_KEY", "")
MPESA_CONSUMER_SECRET = os.environ.get("MPESA_CONSUMER_SECRET", "")
MPESA_SHORTCODE = os.environ.get("MPESA_SHORTCODE", "")
MPESA_PARTY_B = os.environ.get("MPESA_PARTY_B", "")
MPESA_PASSKEY = os.environ.get("MPESA_PASSKEY", "")
MPESA_CALLBACK_URL = os.environ.get("MPESA_CALLBACK_URL", "")
MPESA_CALLBACK_TOKEN = os.environ.get("MPESA_CALLBACK_TOKEN", "")
MPESA_TRANSACTION_TYPE = os.environ.get(
    "MPESA_TRANSACTION_TYPE", "CustomerPayBillOnline"
)
PESAPAL_ENV = os.environ.get("PESAPAL_ENV", "sandbox")
PESAPAL_CONSUMER_KEY = os.environ.get("PESAPAL_CONSUMER_KEY", "")
PESAPAL_CONSUMER_SECRET = os.environ.get("PESAPAL_CONSUMER_SECRET", "")
PESAPAL_IPN_ID = os.environ.get("PESAPAL_IPN_ID", "")
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "").rstrip("/")
