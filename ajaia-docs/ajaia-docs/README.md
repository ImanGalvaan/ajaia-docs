# Ajaia Docs

A lightweight collaborative document editor (Google Docs-inspired): rich-text editing, file import, sharing with
owner/editor/viewer roles, and SQLite persistence. Flask + SQLite backend, dependency-free vanilla JS frontend.

**Live app:** `<PASTE LIVE URL>` &nbsp;·&nbsp; **Walkthrough video:** see `VIDEO_URL.txt`

## Review in 2 minutes

Sign-in is mocked (no passwords) so reviewers can switch users instantly. Seeded accounts:

| User | Email | Seeded state |
|------|-------|--------------|
| Alice Archer | `alice@example.com` | Owns "Welcome to Ajaia Docs" (shared with Bob as **editor**) and a private note. Has **view-only** access to Bob's "Q1 planning". |
| Bob Brooks | `bob@example.com` | Owns "Q1 planning" (shared with Alice as **viewer**). Can edit Alice's welcome doc. |
| Carol Chen | `carol@example.com` | Nothing yet. Good target for new shares. |

Suggested path: sign in as Alice → open the welcome doc, format text → **Share** it with Carol → sign out → sign in as Carol and
see it under **Shared with me** → try uploading a `.md`/`.docx` file from the home page.
To see live sync, open two browsers (or a private window) as Alice and Bob on the same document.

## Features

- **Documents:** create, rename (title field), edit, autosave (1 s debounce), reopen. Home page separates **My documents** from **Shared with me**.
- **Rich text:** bold, italic, underline, Normal/Heading 1-3, bulleted and numbered lists (`contenteditable` + `execCommand`).
- **File upload → new editable document.** Supported: **`.txt`, `.md`/`.markdown`, `.docx`**, up to 2 MB (stated in the UI).
  `.docx` import keeps headings, paragraphs, bold/italic/underline and lists; tables and images are skipped. Markdown supports headings, bold, italic, lists.
- **Sharing:** owner can grant another user **Can edit** or **View only**, change the role, or remove access. Badges show *Owned by you*,
  *Shared with you*, owner name and permission. Viewers get a read-only editor.
- **Persistence:** SQLite. Content is stored as sanitised HTML, so formatting survives refresh.
- **Collaboration safety (small stretch):** optimistic concurrency (`version` column). If two people save from the same base version the
  second gets a conflict banner (*Load latest* / *Keep mine*). Open, unedited pages poll every 5 s and pick up others' changes and role changes.
- **Validation & errors:** server-side checks on titles, roles, content size, upload type/size/readability; JSON errors surface as toasts; failed saves retry.

## Run locally

Requires Python 3.10+.

```bash
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py                                          # http://localhost:5000
```

The SQLite file is created and seeded on first start at `data/docs.db`. Delete it to reset the demo data.

| Env var | Default | Purpose |
|---------|---------|---------|
| `PORT` | `5000` | Dev server port (`python app.py`) |
| `DB_PATH` | `data/docs.db` | SQLite file location |
| `SECRET_KEY` | dev value | **Set in production**: signs session cookies |
| `COOKIE_SECURE` | off | Set `1` behind HTTPS |
| `DEMO_LOGIN` | `1` | Enables the passwordless demo sign-in. See limitations. |

## Tests

```bash
python -m unittest discover -s tests -v          # 11 backend/unit tests, no extra deps
pip install playwright && playwright install chromium
python tests/e2e_smoke.py                        # optional browser test of the whole flow
```

The unit tests cover the HTML sanitiser, Markdown/TXT/DOCX import, the permission matrix (no access / viewer / editor / owner), share
validation, optimistic-concurrency conflicts, and upload rejection. The e2e script drives two users through
create → format → autosave → reload → share → viewer lockout → role upgrade → live sync → Markdown upload.

## Deploy

A `Dockerfile` and `render.yaml` are included (written for Render "Blueprint" deploys from a GitHub repo; any Docker host works).
Set `SECRET_KEY` and `COOKIE_SECURE=1`. **Persistence caveat:** free tiers usually have an ephemeral disk, so the SQLite file resets when the
container is rebuilt or recycled. Seed accounts are recreated automatically; for durable data, mount a volume and point `DB_PATH` at it.

## Known limitations / deliberately cut

- **Auth is mocked** (pick-a-user, no password) so reviewers can test sharing quickly. Production would need real auth (SSO/OIDC); `DEMO_LOGIN=0` disables the demo endpoints.
- No real-time co-editing (no OT/CRDT). Mitigated by versioned saves, conflict banner and polling.
- Pasted content is inserted as plain text (keeps stored HTML predictable and safe).
- `execCommand` is deprecated but still universally supported; a library such as Tiptap/ProseMirror is the next step for a production editor.
- No comments, history, export, attachments or email invites. Share targets must already be registered users.

See `ARCHITECTURE.md` for the reasoning and `AI_WORKFLOW.md` for how AI was used.
