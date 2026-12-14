"""SQLite schema, connection helper and demo seed data."""
import sqlite3
from datetime import datetime, timezone

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id    INTEGER PRIMARY KEY,
    email TEXT UNIQUE NOT NULL,
    name  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
    id         INTEGER PRIMARY KEY,
    owner_id   INTEGER NOT NULL REFERENCES users(id),
    title      TEXT NOT NULL,
    content    TEXT NOT NULL DEFAULT '',
    version    INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    updated_by INTEGER REFERENCES users(id)
);
CREATE TABLE IF NOT EXISTS shares (
    doc_id     INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    user_id    INTEGER NOT NULL REFERENCES users(id),
    role       TEXT NOT NULL CHECK (role IN ('editor', 'viewer')),
    created_at TEXT NOT NULL,
    PRIMARY KEY (doc_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_docs_owner  ON documents(owner_id);
CREATE INDEX IF NOT EXISTS idx_shares_user ON shares(user_id);
"""

SEED_USERS = [
    ("alice@example.com", "Alice Archer"),
    ("bob@example.com", "Bob Brooks"),
    ("carol@example.com", "Carol Chen"),
]

WELCOME_HTML = (
    "<h1>Welcome to Ajaia Docs</h1>"
    "<p>This document is owned by <strong>Alice</strong> and shared with <strong>Bob</strong> as an "
    "<em>editor</em>. Sign in as Bob to see it under <u>Shared with me</u>.</p>"
    "<h2>Things to try</h2>"
    "<ul><li>Format text with the toolbar</li><li>Rename the document from the title field</li>"
    "<li>Upload a .txt, .md or .docx file from the home page</li></ul>"
    "<ol><li>Share a document with Carol</li><li>Switch accounts and compare what each person can do</li></ol>"
)


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(path: str) -> None:
    conn = connect(path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        conn.executescript(SCHEMA)
        if conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
            _seed(conn)
        conn.commit()
    finally:
        conn.close()


def _seed(conn: sqlite3.Connection) -> None:
    now = utcnow()
    for email, name in SEED_USERS:
        conn.execute("INSERT INTO users (email, name) VALUES (?, ?)", (email, name))
    ids = {r["email"]: r["id"] for r in conn.execute("SELECT id, email FROM users")}
    alice, bob = ids["alice@example.com"], ids["bob@example.com"]

    def add_doc(owner, title, html):
        cur = conn.execute(
            "INSERT INTO documents (owner_id, title, content, created_at, updated_at, updated_by) "
            "VALUES (?, ?, ?, ?, ?, ?)", (owner, title, html, now, now, owner))
        return cur.lastrowid

    welcome = add_doc(alice, "Welcome to Ajaia Docs", WELCOME_HTML)
    add_doc(alice, "Alice's private notes", "<p>Only Alice can see this one.</p>")
    q1 = add_doc(bob, "Q1 planning (view only for Alice)",
                 "<h1>Q1 planning</h1><p>Alice has <strong>viewer</strong> access to this document.</p>")
    conn.execute("INSERT INTO shares VALUES (?, ?, 'editor', ?)", (welcome, bob, now))
    conn.execute("INSERT INTO shares VALUES (?, ?, 'viewer', ?)", (q1, alice, now))
