# Architecture note

## What I prioritised, and why

The brief rewards a coherent, working slice over breadth, so I optimised for **one complete path that works end to end**:
create → edit/format → autosave → reload → share → another user opens it with the right permissions. Everything else was cut or kept minimal.

1. **Correct access logic first.** Every document route goes through one function (`load_doc(id, need=role)`) that resolves the caller's
   role (owner / editor / viewer / none) and enforces the minimum role. No-access returns **404**, not 403, so document existence doesn't leak.
2. **Safe, durable content model.** Documents are stored as an allowlisted subset of HTML (`p, h1-h3, strong, em, u, ul, ol, li, blockquote, br`).
   All writes are sanitised server-side (attributes and scripts removed), so shared documents can't carry XSS to other users. A CSP header is defence in depth.
3. **A usable editor, with minimal moving parts.** `contenteditable` + `execCommand`, no build step, no frontend dependencies.
4. **Import that is genuinely useful.** Upload converts `.txt`/`.md`/`.docx` into a new editable document and runs through the same sanitiser.
5. **Just enough multi-user safety.** Optimistic concurrency + polling instead of real-time CRDTs.

## Stack

| Layer | Choice | Reason |
|-------|--------|--------|
| Backend | Flask | Small surface, quick to review, easy to deploy |
| Storage | SQLite (WAL) | Zero setup for reviewers; relational model fits owner/share logic. Swappable for Postgres. |
| Frontend | Vanilla JS, hash router | No toolchain for reviewers to install; ~450 lines |
| Import | `python-docx`, a small Markdown subset converter | Avoids heavy dependencies; behaviour documented and tested |
| Hosting | Docker (Render blueprint included) | Portable and free |

## Data model

```
users(id, email, name)
documents(id, owner_id → users, title, content[html], version, created_at, updated_at, updated_by → users)
shares(doc_id → documents ON DELETE CASCADE, user_id → users, role ∈ {editor, viewer}, PK(doc_id, user_id))
```

Owner is a column on the document (single source of truth); shares only hold *other* people's access. Sharing again upserts the role.

## API (all JSON, session cookie)

`POST /api/login` · `GET /api/me` · `GET /api/users`  
`GET|POST /api/documents` · `GET|PATCH|DELETE /api/documents/:id`  
`GET|POST /api/documents/:id/shares` · `DELETE /api/documents/:id/shares/:userId`  
`POST /api/upload` (multipart) · `GET /healthz`

`PATCH` takes `{title?, content?, version?, force?}`. The version check is part of the `UPDATE ... WHERE version = ?` statement, so it is atomic (no read-then-write race).

## Key trade-offs

- **Mocked auth** (deliberate): lets reviewers exercise sharing in seconds. Isolated behind `login_required` and one flag, so swapping in real auth doesn't touch document logic.
- **Polling + versions rather than WebSockets/CRDT:** a realistic multi-user story in a fraction of the time; honest about last-writer conflicts by surfacing them instead of silently merging.
- **HTML as the storage format:** simplest way to preserve formatting from a browser editor; sanitising on write is the cost. A structured JSON model (ProseMirror) would be the long-term choice.
- **Plain-text paste:** guarantees only supported formatting ever exists in a document.
- **Whole-document saves:** fine at this scale; would move to operational deltas with real-time editing.

## What I'd build next (2-4 more hours)

1. Swap `execCommand` for Tiptap (ProseMirror) and add real-time presence via SSE/WebSocket.
2. Real authentication (OIDC) and invite-by-email for people without accounts.
3. Version history (a `document_versions` table, written on save, with restore) and Markdown/PDF export.
4. Persistent Postgres on deploy and CSRF tokens for the multipart upload route (cookies are `SameSite=Lax` today).
