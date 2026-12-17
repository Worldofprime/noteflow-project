import csv
import io
import sqlite3
from flask import Flask, Response, jsonify, render_template, request

app = Flask(__name__)
DB_PATH = "planner.db"

GRADE_POINTS = {
    "A": 4.0,
    "A-": 3.7,
    "B+": 3.3,
    "B": 3.0,
    "B-": 2.7,
    "C+": 2.3,
    "C": 2.0,
    "D": 1.0,
    "F": 0.0,
}


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS courses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL,
                title TEXT NOT NULL,
                credits REAL NOT NULL,
                target_hours REAL NOT NULL,
                grade TEXT NOT NULL DEFAULT 'A'
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS study_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                course_id INTEGER NOT NULL,
                topic TEXT NOT NULL,
                hours REAL NOT NULL,
                log_date TEXT NOT NULL,
                FOREIGN KEY (course_id) REFERENCES courses (id) ON DELETE CASCADE
            )
            """
        )
        conn.commit()


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/courses", methods=["GET", "POST"])
def courses():
    with get_db() as conn:
        if request.method == "POST":
            data = request.get_json(force=True)
            code = str(data.get("code", "")).strip().upper()
            title = str(data.get("title", "")).strip()
            credits = float(data.get("credits", 3))
            target_hours = float(data.get("target_hours", 20))
            grade = str(data.get("grade", "A")).strip().upper()

            if not code or not title or credits <= 0 or target_hours <= 0:
                return jsonify({"error": "Invalid course details"}), 400
            if grade not in GRADE_POINTS:
                grade = "A"

            cur = conn.execute(
                """
                INSERT INTO courses (code, title, credits, target_hours, grade)
                VALUES (?, ?, ?, ?, ?)
                """,
                (code, title, credits, target_hours, grade),
            )
            conn.commit()
            return jsonify({"id": cur.lastrowid}), 201

        rows = conn.execute(
            """
            SELECT c.*, COALESCE(SUM(s.hours), 0) AS logged_hours
            FROM courses c
            LEFT JOIN study_logs s ON s.course_id = c.id
            GROUP BY c.id
            ORDER BY c.id DESC
            """
        ).fetchall()
        return jsonify([dict(r) for r in rows])


@app.route("/api/courses/<int:course_id>", methods=["DELETE"])
def delete_course(course_id):
    with get_db() as conn:
        conn.execute("DELETE FROM study_logs WHERE course_id = ?", (course_id,))
        conn.execute("DELETE FROM courses WHERE id = ?", (course_id,))
        conn.commit()
    return jsonify({"status": "deleted"})


@app.route("/api/logs", methods=["GET", "POST"])
def study_logs():
    with get_db() as conn:
        if request.method == "POST":
            data = request.get_json(force=True)
            course_id = int(data.get("course_id", 0))
            topic = str(data.get("topic", "")).strip()
            hours = float(data.get("hours", 0))
            log_date = str(data.get("log_date", "")).strip()

            if course_id <= 0 or not topic or hours <= 0 or not log_date:
                return jsonify({"error": "Invalid study log details"}), 400

            course = conn.execute("SELECT id FROM courses WHERE id = ?", (course_id,)).fetchone()
            if not course:
                return jsonify({"error": "Course not found"}), 404

            cur = conn.execute(
                """
                INSERT INTO study_logs (course_id, topic, hours, log_date)
                VALUES (?, ?, ?, ?)
                """,
                (course_id, topic, hours, log_date),
            )
            conn.commit()
            return jsonify({"id": cur.lastrowid}), 201

        rows = conn.execute(
            """
            SELECT s.id, s.course_id, c.code, c.title, s.topic, s.hours, s.log_date
            FROM study_logs s
            JOIN courses c ON c.id = s.course_id
            ORDER BY s.log_date DESC, s.id DESC
            """
        ).fetchall()
        return jsonify([dict(r) for r in rows])


@app.route("/api/logs/<int:log_id>", methods=["DELETE"])
def delete_log(log_id):
    with get_db() as conn:
        conn.execute("DELETE FROM study_logs WHERE id = ?", (log_id,))
        conn.commit()
    return jsonify({"status": "deleted"})


@app.route("/api/dashboard")
def dashboard():
    with get_db() as conn:
        courses_rows = conn.execute(
            """
            SELECT c.*, COALESCE(SUM(s.hours), 0) AS logged_hours
            FROM courses c
            LEFT JOIN study_logs s ON s.course_id = c.id
            GROUP BY c.id
            ORDER BY c.id ASC
            """
        ).fetchall()

        total_credits = 0.0
        quality_points = 0.0
        total_target_hours = 0.0
        total_logged_hours = 0.0
        labels = []
        logged_series = []
        target_series = []

        for c in courses_rows:
            credits = float(c["credits"])
            logged = float(c["logged_hours"])
            target = float(c["target_hours"])
            gp = GRADE_POINTS.get(c["grade"], 4.0)

            total_credits += credits
            quality_points += credits * gp
            total_target_hours += target
            total_logged_hours += logged

            labels.append(c["code"])
            logged_series.append(round(logged, 2))
            target_series.append(round(target, 2))

        gpa = round(quality_points / total_credits, 2) if total_credits > 0 else 0.0
        completion_pct = (
            round((total_logged_hours / total_target_hours) * 100, 1)
            if total_target_hours > 0
            else 0.0
        )

        return jsonify(
            {
                "gpa": gpa,
                "total_credits": total_credits,
                "total_logged_hours": round(total_logged_hours, 2),
                "total_target_hours": round(total_target_hours, 2),
                "completion_pct": completion_pct,
                "chart": {
                    "labels": labels,
                    "logged": logged_series,
                    "target": target_series,
                },
            }
        )


@app.route("/api/export")
def export_csv():
    with get_db() as conn:
        rows = conn.execute(
            """
            SELECT s.log_date, c.code, c.title, s.topic, s.hours, c.grade
            FROM study_logs s
            JOIN courses c ON c.id = s.course_id
            ORDER BY s.log_date DESC
            """
        ).fetchall()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Date", "Course Code", "Course Title", "Topic", "Hours", "Target Grade"])
    for r in rows:
        writer.writerow([r["log_date"], r["code"], r["title"], r["topic"], r["hours"], r["grade"]])

    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=study_plan_report.csv"},
    )


if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000)
