import sqlite3
import calendar
from datetime import datetime, timedelta
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)
DB_NAME = "expenses.db"


def get_db():
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                amount REAL NOT NULL,
                type TEXT NOT NULL DEFAULT 'expense',
                category TEXT NOT NULL,
                payment_method TEXT NOT NULL DEFAULT 'Card',
                date TEXT NOT NULL,
                notes TEXT DEFAULT ''
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS budgets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT UNIQUE NOT NULL,
                monthly_limit REAL NOT NULL
            )
        """)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/dashboard", methods=["GET"])
def dashboard():
    month = request.args.get("month") or datetime.now().strftime("%Y-%m")
    year, mon = map(int, month.split("-"))
    days_in_month = calendar.monthrange(year, mon)[1]
    today = datetime.now()
    current_day = today.day if (today.year == year and today.month == mon) else days_in_month

    with get_db() as conn:
        txns = conn.execute(
            "SELECT * FROM transactions WHERE substr(date, 1, 7) = ? ORDER BY date DESC, id DESC",
            (month,),
        ).fetchall()
        budgets = conn.execute(
            "SELECT category, monthly_limit FROM budgets"
        ).fetchall()

    total_income = round(sum(t["amount"] for t in txns if t["type"] == "income"), 2)
    total_expense = round(sum(t["amount"] for t in txns if t["type"] == "expense"), 2)
    net_balance = round(total_income - total_expense, 2)
    savings_rate = round(((total_income - total_expense) / total_income) * 100, 1) if total_income > 0 else 0.0

    # Category breakdown (expenses only)
    cat_totals = {}
    daily_totals = {f"{month}-{str(d).zfill(2)}": 0.0 for d in range(1, days_in_month + 1)}

    for t in txns:
        if t["type"] == "expense":
            cat_totals[t["category"]] = round(cat_totals.get(t["category"], 0.0) + t["amount"], 2)
            if t["date"] in daily_totals:
                daily_totals[t["date"]] = round(daily_totals[t["date"]] + t["amount"], 2)

    # Smart Budget Alerts
    budget_status = []
    total_budget_limit = 0.0
    for b in budgets:
        cat = b["category"]
        limit_val = b["monthly_limit"]
        total_budget_limit += limit_val
        spent = cat_totals.get(cat, 0.0)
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

    # Smart Predictive Analytics
    daily_avg = round(total_expense / max(current_day, 1), 2)
    projected_spend = round(daily_avg * days_in_month, 2)
    days_left = max(days_in_month - current_day, 0)
    remaining_budget = max(round(total_budget_limit - total_expense, 2), 0.0)
    safe_daily_spend = round(remaining_budget / max(days_left, 1), 2) if total_budget_limit > 0 else 0.0

    # Smart AI-style Insights Generator
    insights = []
    if total_expense == 0:
        insights.append("No expenses recorded for this month yet. Add a transaction or click 'Load Demo Data' to test analytics.")
    else:
        top_cat = max(cat_totals.items(), key=lambda x: x[1])
        top_share = round((top_cat[1] / total_expense) * 100, 1)
        insights.append(f"Highest spending category is {top_cat[0]} at ${top_cat[1]:.2f} ({top_share}% of total spend).")
        if total_budget_limit > 0:
            if projected_spend > total_budget_limit:
                insights.append(f"Alert: At ${daily_avg:.2f}/day, projected month-end spend (${projected_spend:.2f}) will exceed total budget (${total_budget_limit:.2f}).")
            else:
                insights.append(f"On Track: You can safely spend ${safe_daily_spend:.2f}/day for the remaining {days_left} days.")
        if savings_rate >= 20:
            insights.append(f"Strong Savings Rate: You are saving {savings_rate}% of your monthly income.")
        elif total_income > 0 and savings_rate < 10:
            insights.append(f"Low Savings Margin ({savings_rate}%): Consider trimming discretionary categories.")

    return jsonify({
        "month": month,
        "summary": {
            "total_income": total_income,
            "total_expense": total_expense,
            "net_balance": net_balance,
            "savings_rate": savings_rate,
            "daily_avg": daily_avg,
            "projected_spend": projected_spend,
            "safe_daily_spend": safe_daily_spend,
            "total_budget": round(total_budget_limit, 2),
        },
        "category_breakdown": cat_totals,
        "daily_series": {
            "labels": [d[-2:] for d in daily_totals.keys()],
            "values": list(daily_totals.values()),
        },
        "budgets": budget_status,
        "insights": insights,
        "transactions": [dict(t) for t in txns],
    })


@app.route("/api/transactions", methods=["POST"])
def add_transaction():
    data = request.get_json() or {}
    title = (data.get("title") or "").strip()
    tx_type = data.get("type", "expense")
    category = (data.get("category") or "Food").strip()
    payment_method = (data.get("payment_method") or "Card").strip()
    date_str = (data.get("date") or datetime.now().strftime("%Y-%m-%d")).strip()
    notes = (data.get("notes") or "").strip()

    try:
        amount = float(data.get("amount", 0))
    except (ValueError, TypeError):
        return jsonify({"error": "Invalid amount"}), 400

    if not title or amount <= 0 or tx_type not in ("expense", "income"):
        return jsonify({"error": "Valid title, type, and positive amount required"}), 400

    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO transactions (title, amount, type, category, payment_method, date, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (title, round(amount, 2), tx_type, category, payment_method, date_str, notes),
        )
    return jsonify({"message": "Transaction saved"}), 201


@app.route("/api/transactions/<int:tx_id>", methods=["DELETE"])
def delete_transaction(tx_id):
    with get_db() as conn:
        conn.execute("DELETE FROM transactions WHERE id = ?", (tx_id,))
    return jsonify({"message": "Deleted"})


@app.route("/api/budgets", methods=["POST"])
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
            INSERT INTO budgets (category, monthly_limit)
            VALUES (?, ?)
            ON CONFLICT(category) DO UPDATE SET monthly_limit = excluded.monthly_limit
            """,
            (category, round(monthly_limit, 2)),
        )
    return jsonify({"message": "Budget saved"}), 201


@app.route("/api/demo", methods=["POST"])
def load_demo():
    month = (request.get_json() or {}).get("month") or datetime.now().strftime("%Y-%m")
    sample_budgets = [
        ("Food", 600.0),
        ("Transport", 250.0),
        ("Utilities", 300.0),
        ("Shopping", 400.0),
        ("Entertainment", 200.0),
    ]
    sample_txns = [
        ("Monthly Salary", 4200.00, "income", "Salary", "Bank Transfer", f"{month}-01", "Primary payroll"),
        ("Freelance UI Audit", 650.00, "income", "Freelance", "Bank Transfer", f"{month}-05", "Client milestone"),
        ("Whole Foods Groceries", 185.40, "expense", "Food", "Card", f"{month}-02", "Weekly groceries"),
        ("Electric & Fiber Internet", 210.00, "expense", "Utilities", "Auto-Debit", f"{month}-03", "Monthly bills"),
        ("Metro Pass & Fuel", 145.00, "expense", "Transport", "Card", f"{month}-04", "Commute"),
        ("Wireless Headphones", 340.00, "expense", "Shopping", "Card", f"{month}-06", "Tech upgrade"),
        ("Coffee & Team Lunch", 112.50, "expense", "Food", "Apple Pay", f"{month}-07", "Client lunch"),
        ("Cinema & Concert Tickets", 195.00, "expense", "Entertainment", "Card", f"{month}-08", "Weekend"),
        ("Organic Market & Dining", 240.00, "expense", "Food", "Card", f"{month}-10", "Dinner"),
        ("Cloud Server & SaaS Tools", 89.00, "expense", "Utilities", "Card", f"{month}-12", "AWS + GitHub"),
    ]
    with get_db() as conn:
        conn.execute("DELETE FROM transactions WHERE substr(date, 1, 7) = ?", (month,))
        for cat, lim in sample_budgets:
            conn.execute(
                """
                INSERT INTO budgets (category, monthly_limit) VALUES (?, ?)
                ON CONFLICT(category) DO UPDATE SET monthly_limit = excluded.monthly_limit
                """,
                (cat, lim),
            )
        conn.executemany(
            """
            INSERT INTO transactions (title, amount, type, category, payment_method, date, notes)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            sample_txns,
        )
    return jsonify({"message": "Demo data loaded"}), 201


init_db()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
