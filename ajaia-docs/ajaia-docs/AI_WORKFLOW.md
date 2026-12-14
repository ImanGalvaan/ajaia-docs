# AI workflow note

> **DRAFT: edit before submitting.** This is written from the build session so the facts are accurate to what happened there. Add or
> correct anything about your own process (your prompts, what you reviewed by hand, what you changed after). Reviewers are checking
> that this note matches your real workflow and that you can explain every part of the code.

## Tools used
- **Claude** (chat with a code-execution sandbox): scaffolding, implementation, test writing, browser smoke test, documentation drafts.
- **Playwright + headless Chromium** (driven by an AI-written script) to exercise the UI like a user.
- `[YOU: add any editor/Copilot/other tools, and where you ran and deployed the project]`

## Where AI materially sped things up
- **Boilerplate and glue:** Flask routes, SQLite schema/seed data, the DOM-builder helper, CSS, Dockerfile/Render config.
- **Fiddly converters:** the allowlist HTML sanitiser, the Markdown-subset converter and the `.docx` → HTML mapper.
- **Test generation:** the permission matrix test (none/viewer/editor/owner), upload rejection cases and the two-user browser test were drafted in minutes.
- **Documentation:** first drafts of README / architecture note, which I then checked against the code.

## What I changed or rejected
- **Rejected a dependency-heavy editor (Tiptap/Quill via CDN/npm)** for this timebox: a dependency-free `contenteditable` editor keeps setup trivial for reviewers. Trade-off documented in `ARCHITECTURE.md`.
- **Rejected rich paste.** Pasting arbitrary HTML would bring styles and markup the product doesn't support, so paste is plain text.
- **Changed the sharing 404/403 behaviour:** users with no access get 404 so a document's existence isn't revealed; viewers/editors lacking a permission get 403.
- **Fixed a real bug in AI-written toolbar code:** it always restored a remembered caret position before formatting. The browser test showed this could apply a stale range, moving text to the wrong place. It now restores only when the selection has left the editor.
- **Fixed smaller issues found during review:** an invalid `font` CSS shorthand (title field rendered in the wrong font) and a doubled route render after navigation.
- `[YOU: add anything else you changed, e.g. naming, UX copy, structure, things you removed as over-engineered]`

## How I verified correctness, UX and reliability
- **Automated:** 11 unit/API tests (sanitiser, imports, permissions, concurrency, upload validation) run with `python -m unittest`.
- **Browser end-to-end:** `tests/e2e_smoke.py` drives Alice and Bob through create → format → autosave → reload → share → viewer is read-only → role upgrade is picked up live → Bob's edit appears for Alice → Markdown upload. This is what exposed the caret bug above.
- **Security checks:** tests confirm scripts, event handlers and inline styles are stripped; the e2e run also confirmed the CSP is enforced (it blocked an `eval`-based test helper, which I rewrote).
- **UX review:** I looked at screenshots of each view rather than trusting that passing tests meant a good interface.
- **Not verified:** `[YOU: be explicit, e.g. the production deploy, other browsers (Safari/Firefox), mobile layout, large documents]`. The Docker image was not built/run in the authoring sandbox, so confirm the deployed URL yourself.
