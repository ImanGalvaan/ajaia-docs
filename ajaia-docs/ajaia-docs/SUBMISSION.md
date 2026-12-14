# Submission contents

| Item | Location |
|------|----------|
| Source code | `app.py`, `db.py`, `content.py`, `static/` (index.html, app.js, styles.css), `tests/`, `Dockerfile`, `render.yaml`, `requirements.txt` |
| Setup & run instructions | `README.md` |
| Architecture note | `ARCHITECTURE.md` |
| AI workflow note | `AI_WORKFLOW.md` |
| Live product URL | `<PASTE LIVE URL>` |
| Walkthrough video URL | `VIDEO_URL.txt` |
| Screenshots | `docs/screenshots/` (home, editor, share dialog, view-only user) |

## Test accounts (mocked sign-in, no password)
`alice@example.com`, `bob@example.com`, `carol@example.com`. Seed data and a suggested review path are in the README.

## Status
**Working end to end:** create / rename / edit / save / reopen; bold, italic, underline, headings, bullet and numbered lists; `.txt` / `.md` / `.docx` upload to a new document;
sharing with Can edit / View only roles and owned vs shared distinction; SQLite persistence; autosave with retry; conflict detection; live pickup of others' changes (5 s polling);
input validation and error handling; 11 automated tests + a browser smoke test.

**Incomplete / deliberately cut:** real authentication, real-time co-editing, comments, version history, export, rich paste, `.docx` tables/images.

**Next with 2-4 more hours:** Tiptap/ProseMirror editor, presence indicators, version history + Markdown/PDF export, real auth with invite-by-email, Postgres on deploy.
