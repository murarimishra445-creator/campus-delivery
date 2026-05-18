"""
Campus Delivery System — Flask API
────────────────────────────────────
Routes:
  GET  /            → health check / Hello World
  POST /register    → create User or Commuter-Hero
  POST /login       → returns JWT token
  POST /create-order→ create delivery order + OTP
  POST /verify-otp  → verify pickup / delivery OTP
"""

from flask import Flask, request, jsonify
from flask_jwt_extended import (
    JWTManager, create_access_token,
    jwt_required, get_jwt_identity
)
import bcrypt
import secrets
import string
import uuid
from datetime import timedelta, datetime

from database import connect_db, user_schema, order_schema

# ─────────────────────────────────────────────
# App Setup
# ─────────────────────────────────────────────
app = Flask(__name__)
app.config["JWT_SECRET_KEY"]        = "change-this-in-production-use-env"
app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(hours=24)

jwt = JWTManager(app)
db  = connect_db()        # ← prints "MongoDB Connected Successfully!" on start

# ─────────────────────────────────────────────
# Utility: OTP Generator
# ─────────────────────────────────────────────
def generate_otp(length: int = 6) -> str:
    """
    Returns a cryptographically random numeric OTP.
    length=4  →  e.g. "3871"
    length=6  →  e.g. "849203"
    """
    return "".join(secrets.choice(string.digits) for _ in range(length))

# ─────────────────────────────────────────────
# Routes
# ─────────────────────────────────────────────

@app.route("/")
def hello():
    """Hello World — server health check."""
    return jsonify({
        "message": "🚀 Campus Delivery API is live!",
        "status":  "ok"
    }), 200


# ── REGISTER ──────────────────────────────────
@app.route("/register", methods=["POST"])
def register():
    """
    Body (JSON):
      name, email, phone, college_id,
      password, role  ("user" or "hero")
    """
    data = request.get_json()

    required = ["name", "email", "phone", "college_id", "password", "role"]
    missing  = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400

    role = data["role"].lower()
    if role not in ("user", "hero"):
        return jsonify({"error": "role must be 'user' or 'hero'"}), 400

    # Hash password
    hashed = bcrypt.hashpw(data["password"].encode(), bcrypt.gensalt()).decode()

    new_user = user_schema(
        name            = data["name"],
        email           = data["email"],
        phone           = data["phone"],
        college_id      = data["college_id"],
        role            = role,
        hashed_password = hashed,
    )

    try:
        db.users.insert_one(new_user)
    except Exception as e:
        if "duplicate" in str(e).lower():
            return jsonify({"error": "Email or phone already registered"}), 409
        return jsonify({"error": "Registration failed", "detail": str(e)}), 500

    return jsonify({
        "message": f"Registered successfully as {'Commuter-Hero' if role == 'hero' else 'Normal User'}",
        "role":    role
    }), 201


# ── LOGIN ─────────────────────────────────────
@app.route("/login", methods=["POST"])
def login():
    """
    Body (JSON):  email, password
    Returns:      JWT access token + role
    """
    data = request.get_json()

    if not data.get("email") or not data.get("password"):
        return jsonify({"error": "Email and password are required"}), 400

    user = db.users.find_one({"email": data["email"].lower().strip()})
    if not user:
        return jsonify({"error": "Invalid email or password"}), 401

    if not bcrypt.checkpw(data["password"].encode(), user["password"].encode()):
        return jsonify({"error": "Invalid email or password"}), 401

    token = create_access_token(identity=user["email"])

    return jsonify({
        "message":      "Login successful",
        "access_token": token,
        "role":         user["role"],
        "name":         user["name"],
    }), 200


# ── CREATE ORDER ──────────────────────────────
@app.route("/create-order", methods=["POST"])
@jwt_required()
def create_order():
    """
    Protected route — only 'user' role can create orders.
    Body (JSON):
      pickup_location   (string)
      drop_location     (string)
      item_details      { name, weight, notes }
      otp_length        (optional, 4 or 6, default 6)
    """
    current_email = get_jwt_identity()
    user          = db.users.find_one({"email": current_email})

    if not user:
        return jsonify({"error": "User not found"}), 404

    if user["role"] != "user":
        return jsonify({"error": "Only Normal Users can create orders"}), 403

    data = request.get_json()
    required = ["pickup_location", "drop_location", "item_details"]
    missing  = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing fields: {', '.join(missing)}"}), 400

    otp_length = int(data.get("otp_length", 6))
    if otp_length not in (4, 6):
        return jsonify({"error": "otp_length must be 4 or 6"}), 400

    otp      = generate_otp(otp_length)
    order_id = str(uuid.uuid4())[:8].upper()   # e.g. "A3F2B1C9"

    new_order = order_schema(
        order_id        = order_id,
        user_email      = current_email,
        pickup_location = data["pickup_location"],
        drop_location   = data["drop_location"],
        item_details    = data["item_details"],
        otp             = otp,
    )

    db.orders.insert_one(new_order)

    return jsonify({
        "message":         "Order created successfully",
        "order_id":        order_id,
        "otp":             otp,           # ← show this to user; hero scans at pickup
        "pickup_location": data["pickup_location"],
        "drop_location":   data["drop_location"],
        "status":          "pending",
    }), 201


# ── VERIFY OTP ────────────────────────────────
@app.route("/verify-otp", methods=["POST"])
@jwt_required()
def verify_otp():
    """
    Hero calls this to verify pickup (or delivery).
    Body (JSON):  order_id, otp
    """
    current_email = get_jwt_identity()
    user          = db.users.find_one({"email": current_email})

    if user["role"] != "hero":
        return jsonify({"error": "Only Commuter-Heroes can verify OTPs"}), 403

    data     = request.get_json()
    order    = db.orders.find_one({"order_id": data.get("order_id")})

    if not order:
        return jsonify({"error": "Order not found"}), 404

    if order["otp_used"]:
        return jsonify({"error": "OTP already used"}), 400

    if order["otp"] != data.get("otp"):
        return jsonify({"error": "Incorrect OTP"}), 401

    # Mark OTP used + update status
    new_status = "delivered" if order["status"] == "accepted" else "accepted"
    db.orders.update_one(
        {"order_id": order["order_id"]},
        {"$set": {
            "otp_used":    True,
            "status":      new_status,
            "hero_email":  current_email,
            "updated_at":  datetime.utcnow(),
        }}
    )

    return jsonify({
        "message":  f"OTP verified! Order status → {new_status}",
        "order_id": order["order_id"],
        "status":   new_status,
    }), 200


# ─────────────────────────────────────────────
# Run
# ─────────────────────────────────────────────
if __name__ == "__main__":
    app.run(debug=True, port=5000)