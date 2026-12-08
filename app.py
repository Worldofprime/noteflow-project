import os
import sqlite3
from datetime import datetime
from functools import wraps
from flask import Flask, render_template, request, jsonify, session
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "smart-expense-tracker-secret-2026")
DB_NAME = "expenses.db"


def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                amount REAL NOT NULL,
                category TEXT NOT NULL,
                date TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                category TEXT NOT NULL,
                monthly_limit REAL NOT NULL,
                UNIQUE(user_id, category),
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
        """)


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return jsonify({"error": "Unauthorized"}), 401
        return f(*args, **kwargs)
    return decorated


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/me")
def me():
    if "user_id" in session:
        return jsonify({"authenticated": True, "username": session["username"]})
    return jsonify({"authenticated": False})


@app.route("/api/register", methods=["POST"])
def register():
    data = request.get_json() or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""

    if len(username) < 3 or len(password) < 4:
        return jsonify({"error": "Username (min 3) and password (min 4) required"}), 400

    try:
        with get_db() as conn:
            cur = conn.execute(
                "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                (username, generate_password_hash(password)),
            )
            session["user_id"] = cur.lastrowid
            session["username"] = username
        return jsonify({"message": "Registered", "username": username}), 201
    except sqlite3.IntegrityError:
        return jsonify({"error": "Username already taken"}), 409


@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json() or {}
    username = (data.get("username") or "").strip()
    password = data.get("password") or ""

    with get_db() as conn:
        user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()

    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid username or password"}), 401

    session["user_id"] = user["id"]
    session["username"] = user["username"]
    return jsonify({"message": "Logged in", "username": username})


@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"message": "Logged out"})


@app.route("/api/dashboard", methods=["GET"])
@login_required
def dashboard():
    uid = session["user_id"]
    current_month = datetime.now().strftime("%Y-%m")

    with get_db() as conn:
        expenses = conn.execute(
            "SELECT * FROM expenses WHERE user_id = ? ORDER BY date DESC, id DESC",
            (uid,),
        ).fetchall()
        budgets = conn.execute(
            "SELECT category, monthly_limit FROM budgets WHERE user_id = ?",
            (uid,),
        ).fetchall()
        spent_rows = conn.execute(
            """
            SELECT category, SUM(amount) as total_spent
            FROM expenses
            WHERE user_id = ? AND substr(date, 1, 7) = ?
            GROUP BY category
            """,
            (uid, current_month),
        ).fetchall()

    spent_map = {r["category"]: round(r["total_spent"], 2) for r in spent_rows}
    budget_status = []
    for b in budgets:
        cat = b["category"]
        limit_val = b["monthly_limit"]
        spent = spent_map.get(cat, 0.0)
        pct = round((spent / limit_val) * 100, 1) if limit_val > 0 else 0
        status = "Exceeded" if pct >= 100 else ("Warning" if pct >= 80 else "Safe")
        budget_status.append({
            "category": cat,
            "monthly_limit": limit_val,
            "spent": spent,
            "remaining": round(limit_val - spent, 2),
            "percent": pct,
            "status": status,
        })

    total_month_spent = round(sum(spent_map.values()), 2)
    return jsonify({
        "expenses": [dict(e) for e in expenses],
        "budgets": budget_status,
        "total_month_spent": total_month_spent,
        "month": current_month,
    })


@app.route("/api/expenses", methods=["POST"])
@login_required
def add_expense():
    data = request.get_json() or {}
    title = (data.get("title") or "").strip()
    category = (data.get("category") or "Food").strip()
    date_str = (data.get("date") or datetime.now().strftime("%Y-%m-%d")).strip()

    try:
        amount = float(data.get("amount", 0))
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid amount"}), 400

    if not title or amount <= 0:
        return jsonify({"error": "Title and positive amount required"}), 400

    with get_db() as conn:
        conn.execute(
            "INSERT INTO expenses (user_id, title, amount, category, date) VALUES (?, ?, ?, ?, ?)",
            (session["user_id"], title, round(amount, 2), category, date_str),
        )
    return jsonify({"message": "Expense added"}), 201


@app.route("/api/expenses/<int:expense_id>", methods=["DELETE"])
@login_required
def delete_expense(expense_id):
    with get_db() as conn:
        conn.execute(
            "DELETE FROM expenses WHERE id = ? AND user_id = ?",
            (expense_id, session["user_id"]),
        )
    return jsonify({"message": "Deleted"})


@app.route("/api/budgets", methods=["POST"])
@login_required
def set_budget():
    data = request.get_json() or {}
    category = (data.get("category") or "").strip()
    try:
        monthly_limit = float(data.get("monthly_limit", 0))
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid limit"}), 400

    if not category or monthly_limit <= 0:
        return jsonify({"error": "Category and positive limit required"}), 400

    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO budgets (user_id, category, monthly_limit)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id, category) DO UPDATE SET monthly_limit = excluded.monthly_limit
            """,
            (session["user_id"], category, round(monthly_limit, 2)),
        )
    return jsonify({"message": "Budget saved"}), 201


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
