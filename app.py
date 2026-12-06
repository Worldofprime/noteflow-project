import sqlite3
from datetime import datetime
from flask import Flask, render_template, request, jsonify

app = Flask(__name__)
DB_FILE = 'notes.db'

def get_db_connection():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db_connection()
    conn.execute('''
        CREATE TABLE IF NOT EXISTS notes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            content TEXT NOT NULL,
            category TEXT NOT NULL,
            pinned INTEGER DEFAULT 0,
            updated_at TEXT NOT NULL
        )
    ''')
    conn.commit()
    conn.close()

# Initialize the database table automatically
init_db()

@app.route('/')
def home():
    return render_template('index.html')

@app.route('/api/notes', methods=['GET'])
def get_notes():
    sort_by = request.args.get('sort', 'newest')
    order_clause = 'id ASC' if sort_by == 'oldest' else 'id DESC'
    
    conn = get_db_connection()
    rows = conn.execute(f'SELECT * FROM notes ORDER BY pinned DESC, {order_clause}').fetchall()
    conn.close()
    
    notes = [dict(row) for row in rows]
    for n in notes:
        n['pinned'] = bool(n['pinned'])
    return jsonify(notes)

@app.route('/api/notes', methods=['POST'])
def add_note():
    data = request.get_json()
    title = data.get('title', 'Untitled')
    content = data.get('content', '')
    category = data.get('category', 'University')
    updated_at = datetime.now().strftime("%b %d, %Y • %I:%M %p")

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        'INSERT INTO notes (title, content, category, pinned, updated_at) VALUES (?, ?, ?, 0, ?)',
        (title, content, category, updated_at)
    )
    new_id = cursor.lastrowid
    conn.commit()
    conn.close()

    return jsonify({
        'id': new_id,
        'title': title,
        'content': content,
        'category': category,
        'pinned': False,
        'updated_at': updated_at
    }), 201

@app.route('/api/notes/<int:note_id>', methods=['PUT'])
def edit_note(note_id):
    data = request.get_json()
    conn = get_db_connection()
    note = conn.execute('SELECT * FROM notes WHERE id = ?', (note_id,)).fetchone()
    
    if not note:
        conn.close()
        return jsonify({'error': 'Note not found'}), 404

    title = data.get('title', note['title'])
    content = data.get('content', note['content'])
    category = data.get('category', note['category'])
    pinned = int(data['pinned']) if 'pinned' in data else note['pinned']
    updated_at = datetime.now().strftime("%b %d, %Y • %I:%M %p")

    conn.execute(
        'UPDATE notes SET title = ?, content = ?, category = ?, pinned = ?, updated_at = ? WHERE id = ?',
        (title, content, category, pinned, updated_at, note_id)
    )
    conn.commit()
    conn.close()

    return jsonify({
        'id': note_id,
        'title': title,
        'content': content,
        'category': category,
        'pinned': bool(pinned),
        'updated_at': updated_at
    })

@app.route('/api/notes/<int:note_id>', methods=['DELETE'])
def delete_note(note_id):
    conn = get_db_connection()
    conn.execute('DELETE FROM notes WHERE id = ?', (note_id,))
    conn.commit()
    conn.close()
    return jsonify({'message': 'Deleted successfully'})

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)