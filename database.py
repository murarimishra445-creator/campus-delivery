from pymongo import MongoClient
from datetime import datetime
import os
from dotenv import load_dotenv

load_dotenv()

# ─────────────────────────────────────────────
# MongoDB Connection
# ─────────────────────────────────────────────
MONGO_URI = os.getenv("MONGO_URI", "mongodb://localhost:27017/")
DB_NAME   = os.getenv("DB_NAME",   "campus_delivery")

client = None
db     = None

def connect_db():
    global client, db
    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        client.server_info()          # force connection check
        db = client[DB_NAME]
        print("✅  MongoDB Connected Successfully!")
        _ensure_indexes()
        return db
    except Exception as e:
        print(f"❌  MongoDB Connection Failed: {e}")
        raise

def _ensure_indexes():
    """Create indexes for fast lookups."""
    db.users.create_index("email",      unique=True)
    db.users.create_index("phone",      unique=True)
    db.orders.create_index("order_id",  unique=True)
    db.orders.create_index("user_email")
    db.otps.create_index("order_id")

def get_db():
    if db is None:
        connect_db()
    return db

# ─────────────────────────────────────────────
# Schema Helpers  (dict factories — not ODM)
# ─────────────────────────────────────────────

def user_schema(name, email, phone, college_id, role, hashed_password):
    """
    role: "user"  → Normal User  (sender)
          "hero"  → Commuter-Hero (carrier)
    """
    assert role in ("user", "hero"), "role must be 'user' or 'hero'"
    return {
        "name":          name,
        "email":         email.lower().strip(),
        "phone":         phone.strip(),
        "college_id":    college_id.strip(),
        "role":          role,
        "password":      hashed_password,
        "is_active":     True,
        "created_at":    datetime.utcnow(),
        "updated_at":    datetime.utcnow(),
    }

def order_schema(order_id, user_email,
                 pickup_location, drop_location,
                 item_details, otp):
    return {
        "order_id":        order_id,
        "user_email":      user_email.lower().strip(),
        "pickup_location": pickup_location,
        "drop_location":   drop_location,
        "item_details":    item_details,       # {"name", "weight", "notes"}
        "otp":             otp,
        "otp_used":        False,
        "status":          "pending",          # pending → accepted → delivered
        "hero_email":      None,
        "created_at":      datetime.utcnow(),
        "updated_at":      datetime.utcnow(),
    }