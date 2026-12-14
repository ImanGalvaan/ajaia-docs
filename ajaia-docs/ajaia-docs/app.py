"""Ajaia Docs: a lightweight collaborative document editor (Flask + SQLite)."""
import os
from functools import wraps
from pathlib import PurePath

from flask import Flask, g, jsonify, request, send_from_directory, session
from werkzeug.exceptions import HTTPException

import content
from db import connect, init_db, utcnow

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
MAX_CONTENT_CHARS = 1_000_000
MAX_TITLE = 200
ALLOWED_UPLOADS = {".txt", ".md", ".markdown", ".docx"}
RANK = {"viewer": 1, "editor": 2, "owner": 3}
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


class ApiError(Exception):
    def __init__(self, status, message, **extra):
        super().__init__(message)
        self.status, self.message, self.extra = status, message, extra


def create_app(db_path=None, secret_key=None):
    app = Flask(__name__, static_folder="static", static_url_path="/static")
    app.config.update(
        SECRET_KEY=secret_key or os.environ.get("SECRET_KEY", "dev-only-change-me"),
        DB_PATH=db_path or os.environ.get("DB_PATH", os.path.join(BASE_DIR, "data", "docs.db")),
        MAX_CONTENT_LENGTH=6 * 1024 * 1024,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE") == "1",
        DEMO_LOGIN=os.environ.get("DEMO_LOGIN", "1") == "1",
    )
    os.makedirs(os.path.dirname(os.path.abspath(app.config["DB_PATH"])), exist_ok=True)
    init_db(app.config["DB_PATH"])

    # ------------------------------------------------------------ plumbing
    def db():
        if "db" not in g:
            g.db = connect(app.config["DB_PATH"])
        return g.db

    @app.teardown_appcontext
    def close_db(_exc):
        conn = g.pop("db", None)
        if conn is not None:
            conn.close()

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        return resp

    @app.errorhandler(ApiError)
    def handle_api_error(err):
        return jsonify(error=err.message, **err.extra), err.status

    @app.errorhandler(HTTPException)
    def handle_http_error(err):
        if err.code == 413:
            return jsonify(error="That request is too large."), 413
        if request.path.startswith("/api/"):
            return jsonify(error=err.description or err.name), err.code
        return err

    def login_required(fn):
        @wraps(fn)
        def wrapper(*args, **kwargs):
            uid = session.get("uid")
            user = db().execute("SELECT id, email, name FROM users WHERE id = ?", (uid,)).fetchone() if uid else None
            if not user:
                raise ApiError(401, "Please sign in.")
            g.user = user
            return fn(*args, **kwargs)
        return wrapper

    def load_doc(doc_id, need="viewer"):
        """Fetch a document the current user may access. Hides existence from users with no access."""
        row = db().execute(
            "SELECT d.*, o.name AS owner_name, o.email AS owner_email, u.name AS updated_by_name "
            "FROM documents d JOIN users o ON o.id = d.owner_id "
            "LEFT JOIN users u ON u.id = d.updated_by WHERE d.id = ?", (doc_id,)).fetchone()
        if not row:
            raise ApiError(404, "Document not found.")
        if row["owner_id"] == g.user["id"]:
            role = "owner"
        else:
            share = db().execute("SELECT role FROM shares WHERE doc_id = ? AND user_id = ?",
                                 (doc_id, g.user["id"])).fetchone()
            if not share:
                raise ApiError(404, "Document not found.")
            role = share["role"]
        if RANK[role] < RANK[need]:
            raise ApiError(403, "You don't have permission to do that.")
        return row, role

    def doc_json(row, role):
        return {
            "id": row["id"], "title": row["title"], "content": row["content"], "version": row["version"],
            "role": role, "updated_at": row["updated_at"], "updated_by_name": row["updated_by_name"],
            "owner": {"id": row["owner_id"], "name": row["owner_name"], "email": row["owner_email"]},
        }

    def body_json():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ApiError(400, "Expected a JSON object.")
        return data

    def clean_title(value):
        if not isinstance(value, str) or not value.strip():
            raise ApiError(400, "Title can't be empty.")
        if len(value.strip()) > MAX_TITLE:
            raise ApiError(400, f"Title must be {MAX_TITLE} characters or fewer.")
        return value.strip()

    def insert_doc(title, html):
        now = utcnow()
        cur = db().execute(
            "INSERT INTO documents (owner_id, title, content, created_at, updated_at, updated_by) "
            "VALUES (?, ?, ?, ?, ?, ?)", (g.user["id"], title, html, now, now, g.user["id"]))
        db().commit()
        row, role = load_doc(cur.lastrowid)
        return doc_json(row, role)

    # ------------------------------------------------------------ auth (mocked)
    @app.get("/api/demo-users")
    def demo_users():
        if not app.config["DEMO_LOGIN"]:
            raise ApiError(404, "Not found.")
        rows = db().execute("SELECT id, email, name FROM users ORDER BY id").fetchall()
        return jsonify(users=[dict(r) for r in rows])

    @app.post("/api/login")
    def login():
        if not app.config["DEMO_LOGIN"]:
            raise ApiError(404, "Not found.")
        email = str(body_json().get("email", "")).strip().lower()
        user = db().execute("SELECT id, email, name FROM users WHERE email = ?", (email,)).fetchone()
        if not user:
            raise ApiError(401, "Unknown account.")
        session.clear()
        session["uid"] = user["id"]
        return jsonify(dict(user))

    @app.post("/api/logout")
    def logout():
        session.clear()
        return jsonify(ok=True)

    @app.get("/api/me")
    @login_required
    def me():
        return jsonify(dict(g.user))

    @app.get("/api/users")
    @login_required
    def list_users():
        rows = db().execute("SELECT id, email, name FROM users WHERE id != ? ORDER BY name", (g.user["id"],))
        return jsonify(users=[dict(r) for r in rows])

    # ------------------------------------------------------------ documents
    @app.get("/api/documents")
    @login_required
    def list_documents():
        uid = g.user["id"]
        owned = db().execute(
            "SELECT d.id, d.title, d.updated_at, "
            "(SELECT COUNT(*) FROM shares s WHERE s.doc_id = d.id) AS shared_count "
            "FROM documents d WHERE d.owner_id = ? ORDER BY d.updated_at DESC, d.id DESC", (uid,)).fetchall()
        shared = db().execute(
            "SELECT d.id, d.title, d.updated_at, s.role, o.name AS owner_name "
            "FROM shares s JOIN documents d ON d.id = s.doc_id JOIN users o ON o.id = d.owner_id "
            "WHERE s.user_id = ? ORDER BY d.updated_at DESC, d.id DESC", (uid,)).fetchall()
        return jsonify(owned=[dict(r) for r in owned], shared=[dict(r) for r in shared])

    @app.post("/api/documents")
    @login_required
    def create_document():
        data = request.get_json(silent=True) or {}
        title = clean_title(data["title"]) if data.get("title") else "Untitled document"
        return jsonify(insert_doc(title, "<p><br></p>")), 201

    @app.get("/api/documents/<int:doc_id>")
    @login_required
    def get_document(doc_id):
        row, role = load_doc(doc_id)
        return jsonify(doc_json(row, role))

    @app.patch("/api/documents/<int:doc_id>")
    @login_required
    def update_document(doc_id):
        row, role = load_doc(doc_id, need="editor")
        data = body_json()
        if "title" not in data and "content" not in data:
            raise ApiError(400, "Nothing to update.")
        title = clean_title(data["title"]) if "title" in data else row["title"]
        html = row["content"]
        if "content" in data:
            if not isinstance(data["content"], str):
                raise ApiError(400, "Content must be a string.")
            if len(data["content"]) > MAX_CONTENT_CHARS:
                raise ApiError(413, "Document is too large.")
            html = content.sanitize_html(data["content"])

        sql = ("UPDATE documents SET title = ?, content = ?, version = version + 1, "
               "updated_at = ?, updated_by = ? WHERE id = ?")
        params = [title, html, utcnow(), g.user["id"], doc_id]
        if not data.get("force") and "version" in data:
            sql += " AND version = ?"          # optimistic concurrency: atomic in SQL
            params.append(data["version"])
        cur = db().execute(sql, params)
        db().commit()
        if cur.rowcount == 0:
            latest, _ = load_doc(doc_id)
            raise ApiError(409, f"{latest['updated_by_name'] or 'Someone'} changed this document while you were editing.",
                           version=latest["version"])
        row, role = load_doc(doc_id)
        return jsonify(doc_json(row, role))

    @app.delete("/api/documents/<int:doc_id>")
    @login_required
    def delete_document(doc_id):
        load_doc(doc_id, need="owner")
        db().execute("DELETE FROM documents WHERE id = ?", (doc_id,))
        db().commit()
        return jsonify(ok=True)

    # ------------------------------------------------------------ sharing
    @app.get("/api/documents/<int:doc_id>/shares")
    @login_required
    def list_shares(doc_id):
        load_doc(doc_id, need="owner")
        rows = db().execute(
            "SELECT u.id AS user_id, u.name, u.email, s.role FROM shares s JOIN users u ON u.id = s.user_id "
            "WHERE s.doc_id = ? ORDER BY u.name", (doc_id,)).fetchall()
        return jsonify(shares=[dict(r) for r in rows])

    @app.post("/api/documents/<int:doc_id>/shares")
    @login_required
    def add_share(doc_id):
        row, _ = load_doc(doc_id, need="owner")
        data = body_json()
        email = str(data.get("email", "")).strip().lower()
        role = data.get("role", "editor")
        if role not in ("editor", "viewer"):
            raise ApiError(400, "Role must be 'editor' or 'viewer'.")
        target = db().execute("SELECT id, name, email FROM users WHERE email = ?", (email,)).fetchone()
        if not target:
            raise ApiError(404, "No user with that email.")
        if target["id"] == row["owner_id"]:
            raise ApiError(400, "You already own this document.")
        db().execute(
            "INSERT INTO shares (doc_id, user_id, role, created_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(doc_id, user_id) DO UPDATE SET role = excluded.role",
            (doc_id, target["id"], role, utcnow()))
        db().commit()
        return jsonify(user_id=target["id"], name=target["name"], email=target["email"], role=role), 201

    @app.delete("/api/documents/<int:doc_id>/shares/<int:user_id>")
    @login_required
    def remove_share(doc_id, user_id):
        load_doc(doc_id, need="owner")
        db().execute("DELETE FROM shares WHERE doc_id = ? AND user_id = ?", (doc_id, user_id))
        db().commit()
        return jsonify(ok=True)

    # ------------------------------------------------------------ upload -> new document
    @app.post("/api/upload")
    @login_required
    def upload():
        file = request.files.get("file")
        if not file or not file.filename:
            raise ApiError(400, "Choose a file to upload.")
        name = PurePath(file.filename.replace("\\", "/")).name
        ext = os.path.splitext(name)[1].lower()
        if ext not in ALLOWED_UPLOADS:
            raise ApiError(400, "Unsupported file type. Upload a .txt, .md or .docx file.")
        data = file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise ApiError(413, "File too large (max 2 MB).")
        try:
            if ext == ".docx":
                html = content.docx_to_html(data)
            elif ext == ".txt":
                html = content.txt_to_html(content.decode_text(data))
            else:
                html = content.md_to_html(content.decode_text(data))
        except Exception:
            raise ApiError(400, "Couldn't read that file. Is it a valid document?")
        html = content.sanitize_html(html)
        if not html.strip():
            raise ApiError(400, "No readable text found in that file.")
        title = (os.path.splitext(name)[0].strip() or "Imported document")[:MAX_TITLE]
        return jsonify(insert_doc(title, html)), 201

    # ------------------------------------------------------------ misc
    @app.get("/healthz")
    def healthz():
        return jsonify(ok=True)

    @app.get("/")
    def index():
        return send_from_directory(app.static_folder, "index.html")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=os.environ.get("FLASK_DEBUG") == "1")
