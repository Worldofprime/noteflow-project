import sqlite3
from functools import wraps
from flask import Flask, render_template, request, jsonify, session
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = "noteflow-enterprise-secret-key-change-in-prod"
DB_NAME = "notes.db"


def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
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
            CREATE TABLE IF NOT EXISTS notes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                category TEXT DEFAULT 'General',
                priority TEXT DEFAULT 'Medium',
                pinned INTEGER DEFAULT 0,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            )
        """)


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            return jsonify({"error": "Unauthorized. Please log in."}), 401
        return f(*args, **kwargs)
    return decorated


@app.route("/")
def index():
    return render_template("index.html")


# --- AUTHENTICATION TIER ---
@app.route("/api/register", methods=["POST"])
def register():
    data = request.get_json()
    username = data.get("username", "").strip().lower()
    password = data.get("password", "").strip()

    if len(username) < 3 or len(password) < 4:
        return jsonify({"error": "Username (3+ chars) and password (4+ chars) required."}), 400

    try:
        with get_db() as conn:
            cursor = conn.execute(
                "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                (username, generate_password_hash(password))
            )
            session["user_id"] = cursor.lastrowid
            session["username"] = username
        return jsonify({"message": "Registered", "username": username}), 201
    except sqlite3.IntegrityError:
        return jsonify({"error": "Username already exists."}), 409


@app.route("/api/login", methods=["POST"])
def login():
    data = request.get_json()
    username = data.get("username", "").strip().lower()
    password = data.get("password", "").strip()

    with get_db() as conn:
        user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()

    if not user or not check_password_hash(user["password_hash"], password):
        return jsonify({"error": "Invalid username or password."}), 401

    session["user_id"] = user["id"]
    session["username"] = user["username"]
    return jsonify({"message": "Logged in", "username": user["username"]})


@app.route("/api/logout", methods=["POST"])
def logout():
    session.clear()
    return jsonify({"message": "Logged out"})


@app.route("/api/me", methods=["GET"])
def me():
    if "user_id" in session:
        return jsonify({"authenticated": True, "username": session["username"]})
    return jsonify({"authenticated": False})


# --- NOTES CRUD & ANALYTICS TIER ---
@app.route("/api/notes", methods=["GET"])
@login_required
def get_notes():
    q = f"%{request.args.get('q', '').strip()}%"
    category = request.args.get("category", "All")
    priority = request.args.get("priority", "All")

    query = """
        SELECT * FROM notes
        WHERE user_id = ? AND (title LIKE ? OR content LIKE ?)
    """
    params = [session["user_id"], q, q]

    if category != "All":
        query += " AND category = ?"
        params.append(category)
    if priority != "All":
        query += " AND priority = ?"
        params.append(priority)

    query += " ORDER BY pinned DESC, updated_at DESC"

    with get_db() as conn:
        rows = conn.execute(query, params).fetchall()
    return jsonify([dict(row) for row in rows])


@app.route("/api/notes", methods=["POST"])
@login_required
def create_note():
    data = request.get_json()
    title = data.get("title", "").strip()
    content = data.get("content", "").strip()
    category = data.get("category", "General")
    priority = data.get("priority", "Medium")

    if not title or not content:
        return jsonify({"error": "Title and content are required."}), 400

    with get_db() as conn:
        cursor = conn.execute(
            "INSERT INTO notes (user_id, title, content, category, priority) VALUES (?, ?, ?, ?, ?)",
            (session["user_id"], title, content, category, priority)
        )
        note_id = cursor.lastrowid
    return jsonify({"id": note_id, "message": "Note created"}), 201


@app.route("/api/notes/<int:note_id>", methods=["PUT"])
@login_required
def update_note(note_id):
    data = request.get_json()
    with get_db() as conn:
        note = conn.execute(
            "SELECT * FROM notes WHERE id = ? AND user_id = ?",
            (note_id, session["user_id"])
        ).fetchone()
        if not note:
            return jsonify({"error": "Note not found"}), 404

        title = data.get("title", note["title"])
        content = data.get("content", note["content"])
        category = data.get("category", note["category"])
        priority = data.get("priority", note["priority"])
        pinned = data.get("pinned", note["pinned"])

        conn.execute("""
            UPDATE notes
            SET title = ?, content = ?, category = ?, priority = ?, pinned = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
        """, (title, content, category, priority, pinned, note_id, session["user_id"]))
    return jsonify({"message": "Updated"})


@app.route("/api/notes/<int:note_id>", methods=["DELETE"])
@login_required
def delete_note(note_id):
    with get_db() as conn:
        conn.execute(
            "DELETE FROM notes WHERE id = ? AND user_id = ?",
            (note_id, session["user_id"])
        )
    return jsonify({"message": "Deleted"})


@app.route("/api/stats", methods=["GET"])
@login_required
def get_stats():
    with get_db() as conn:
        total = conn.execute("SELECT COUNT(*) FROM notes WHERE user_id = ?", (session["user_id"],)).fetchone()[0]
        high = conn.execute("SELECT COUNT(*) FROM notes WHERE user_id = ? AND priority = 'High'", (session["user_id"],)).fetchone()[0]
        pinned = conn.execute("SELECT COUNT(*) FROM notes WHERE user_id = ? AND pinned = 1", (session["user_id"],)).fetchone()[0]
    return jsonify({"total": total, "high_priority": high, "pinned": pinned})


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=True)
