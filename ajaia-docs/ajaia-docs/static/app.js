"use strict";

const SAVE_DELAY_MS = 1000;
const POLL_MS = 5000;

const state = {
  user: null, doc: null, canEdit: false,
  editor: null, titleEl: null, statusEl: null, metaEl: null, bannerEl: null, toolButtons: [], blockSelect: null,
  dirty: false, saving: false, conflict: false, rev: 0,
  saveTimer: null, pollTimer: null, savedRange: null,
};

// ------------------------------------------------------------------ helpers
const $ = (sel, root = document) => root.querySelector(sel);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** Tiny DOM builder. Strings are always inserted as text nodes, never parsed as HTML. */
function h(tag, props = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (v === true) el.setAttribute(k, "");
    else if (v !== false && v != null) el.setAttribute(k, v);
  }
  for (const kid of kids.flat()) if (kid != null) el.append(kid);
  return el;
}

function toast(msg, kind = "error") {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "show " + kind;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (t.className = ""), 4500);
}

async function api(path, opts = {}) {
  const o = { credentials: "same-origin", ...opts };
  if (o.body && !(o.body instanceof FormData)) {
    o.headers = { "Content-Type": "application/json", ...(o.headers || {}) };
    o.body = JSON.stringify(o.body);
  }
  let res;
  try {
    res = await fetch("/api" + path, o);
  } catch {
    const err = new Error("Network error. Check your connection.");
    err.status = 0;
    throw err;
  }
  let data = null;
  try { data = await res.json(); } catch { /* non-JSON body */ }
  if (!res.ok) {
    const err = new Error((data && data.error) || `Request failed (${res.status})`);
    err.status = res.status;
    err.data = data;
    throw err;
  }
  return data;
}

function timeAgo(iso) {
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 45) return "just now";
  if (s < 3600) return Math.round(s / 60) + " min ago";
  if (s < 86400) return Math.round(s / 3600) + " h ago";
  return new Date(iso).toLocaleDateString();
}

const mount = (...nodes) => $("#app").replaceChildren(...nodes);

function topbar(...extra) {
  return h("header", { class: "topbar" },
    h("a", { class: "brand", href: "#/" }, "Ajaia Docs"),
    h("div", { class: "spacer" }),
    ...extra,
    state.user && h("span", { class: "who" }, state.user.name),
    state.user && h("button", { class: "btn ghost", onclick: logout }, "Sign out"));
}

// ------------------------------------------------------------------ login
async function renderLogin() {
  stopPolling();
  let users = [];
  try { users = (await api("/demo-users")).users; } catch (e) { toast(e.message); }
  mount(h("main", { class: "login" },
    h("div", { class: "login-card" },
      h("h1", {}, "Ajaia Docs"),
      h("p", { class: "muted" }, "Demo sign-in with seeded accounts (mocked auth, no password). Sign in as different users to try sharing."),
      users.map((u) => h("button", { class: "btn user-btn", onclick: () => login(u.email) },
        h("strong", {}, u.name), h("span", { class: "muted" }, u.email))))));
}

async function login(email) {
  try {
    state.user = await api("/login", { method: "POST", body: { email } });
    await goHome();
  } catch (e) { toast(e.message); }
}

async function logout() {
  await flushSave();
  try { await api("/logout", { method: "POST" }); } catch { /* ignore */ }
  state.user = null; state.doc = null;
  await goHome();
}

/** Navigate to the list; the hashchange event re-runs the router, otherwise run it directly. */
async function goHome() {
  if (location.hash !== "#/" && location.hash !== "") location.hash = "#/";
  else await route();
}

// ------------------------------------------------------------------ document list
async function renderList() {
  stopPolling();
  state.doc = null; state.editor = null;
  const data = await api("/documents");

  const fileInput = h("input", { type: "file", accept: ".txt,.md,.markdown,.docx", hidden: true, onchange: onUpload });

  const ownedCard = (d) => h("div", { class: "card-wrap" },
    h("a", { class: "card", href: "#/doc/" + d.id },
      h("div", { class: "card-title" }, d.title),
      h("div", { class: "card-meta" }, "Edited " + timeAgo(d.updated_at)),
      h("div", { class: "badges" },
        h("span", { class: "badge owner" }, "Owned by you"),
        d.shared_count > 0 && h("span", { class: "badge" }, `Shared with ${d.shared_count}`))),
    h("button", { class: "icon-btn", title: "Delete document", "aria-label": "Delete " + d.title, onclick: () => deleteDoc(d) }, "🗑"));

  const sharedCard = (d) => h("div", { class: "card-wrap" },
    h("a", { class: "card", href: "#/doc/" + d.id },
      h("div", { class: "card-title" }, d.title),
      h("div", { class: "card-meta" }, "Edited " + timeAgo(d.updated_at)),
      h("div", { class: "badges" },
        h("span", { class: "badge shared" }, "Shared with you"),
        h("span", { class: "badge" }, "Owner: " + d.owner_name),
        h("span", { class: "badge" }, d.role === "editor" ? "Can edit" : "View only"))));

  mount(
    topbar(),
    h("main", { class: "list" },
      h("div", { class: "actions" },
        h("button", { class: "btn primary", onclick: createDoc }, "+ New document"),
        h("button", { class: "btn", onclick: () => fileInput.click() }, "Upload file"),
        h("span", { class: "muted small" }, "Upload .txt, .md or .docx (max 2 MB) to create an editable document."),
        fileInput),
      h("h2", {}, "My documents"),
      data.owned.length ? h("div", { class: "grid" }, data.owned.map(ownedCard))
        : h("p", { class: "muted" }, "No documents yet. Create one or upload a file."),
      h("h2", {}, "Shared with me"),
      data.shared.length ? h("div", { class: "grid" }, data.shared.map(sharedCard))
        : h("p", { class: "muted" }, "Nothing has been shared with you yet.")));
}

async function createDoc() {
  try {
    const doc = await api("/documents", { method: "POST", body: {} });
    location.hash = "#/doc/" + doc.id;
  } catch (e) { toast(e.message); }
}

async function onUpload(e) {
  const file = e.target.files[0];
  e.target.value = "";
  if (!file) return;
  const fd = new FormData();
  fd.append("file", file);
  try {
    const doc = await api("/upload", { method: "POST", body: fd });
    toast(`Imported “${doc.title}”`, "ok");
    location.hash = "#/doc/" + doc.id;
  } catch (err) { toast(err.message); }
}

async function deleteDoc(d) {
  if (!confirm(`Delete “${d.title}”? This also removes access for anyone it is shared with.`)) return;
  try { await api("/documents/" + d.id, { method: "DELETE" }); await renderList(); }
  catch (e) { toast(e.message); }
}

// ------------------------------------------------------------------ editor
const TOOLS = [
  { cmd: "bold", label: "B", title: "Bold (Ctrl/Cmd+B)", cls: "t-b" },
  { cmd: "italic", label: "I", title: "Italic (Ctrl/Cmd+I)", cls: "t-i" },
  { cmd: "underline", label: "U", title: "Underline (Ctrl/Cmd+U)", cls: "t-u" },
  { cmd: "insertUnorderedList", label: "• List", title: "Bulleted list" },
  { cmd: "insertOrderedList", label: "1. List", title: "Numbered list" },
];
const BLOCKS = [["p", "Normal text"], ["h1", "Heading 1"], ["h2", "Heading 2"], ["h3", "Heading 3"]];

async function renderEditor(id) {
  const doc = await api("/documents/" + id);
  stopPolling();
  Object.assign(state, { doc, dirty: false, saving: false, conflict: false, rev: 0, canEdit: doc.role !== "viewer" });
  document.execCommand("defaultParagraphSeparator", false, "p");

  state.titleEl = h("input", {
    class: "title-input", value: doc.title, maxlength: 200, "aria-label": "Document title",
    disabled: !state.canEdit, oninput: onEdit,
    onblur: () => { if (!state.titleEl.value.trim()) state.titleEl.value = state.doc.title; },
  });
  state.statusEl = h("span", { class: "status" }, "");
  state.metaEl = h("div", { class: "meta muted small" });
  state.bannerEl = h("div", { class: "banner-slot" });

  state.editor = h("div", {
    class: "editor", contenteditable: state.canEdit ? "true" : "false", spellcheck: "true",
    role: "textbox", "aria-multiline": "true", "aria-label": "Document body",
    oninput: onEdit, onpaste: onPaste,
  });
  state.editor.innerHTML = doc.content || "<p><br></p>";   // content is sanitised server-side on every write

  const roleBadge = doc.role === "owner" ? h("span", { class: "badge owner" }, "Owner")
    : h("span", { class: "badge shared" }, doc.role === "editor" ? `Shared by ${doc.owner.name} · Can edit` : `Shared by ${doc.owner.name} · View only`);

  state.toolButtons = [];
  const toolbar = state.canEdit ? h("div", { class: "toolbar", role: "toolbar", "aria-label": "Formatting" },
    (state.blockSelect = h("select", { class: "block-select", "aria-label": "Text style", onchange: (e) => exec("formatBlock", `<${e.target.value}>`) },
      BLOCKS.map(([v, l]) => h("option", { value: v }, l)))),
    h("span", { class: "sep" }),
    TOOLS.map((t) => {
      const b = h("button", { class: "tool " + (t.cls || ""), type: "button", title: t.title, "aria-label": t.title,
        onmousedown: (e) => e.preventDefault(), onclick: () => exec(t.cmd) }, t.label);
      state.toolButtons.push([t.cmd, b]);
      return b;
    })) : h("div", { class: "toolbar readonly" }, "You have view-only access to this document.");

  mount(
    topbar(),
    h("main", { class: "doc-page" },
      h("div", { class: "doc-head" },
        h("a", { class: "btn ghost", href: "#/" }, "← All documents"),
        state.titleEl, roleBadge, state.statusEl,
        doc.role === "owner" && h("button", { class: "btn primary", onclick: openShare }, "Share")),
      toolbar, state.bannerEl,
      h("div", { class: "paper" }, state.editor),
      state.metaEl));
  updateMeta();
  setStatus(state.canEdit ? "Saved" : "");
  state.pollTimer = setInterval(poll, POLL_MS);
}

document.addEventListener("selectionchange", () => {
  if (!state.editor) return;
  const sel = getSelection();
  if (sel.rangeCount && state.editor.contains(sel.anchorNode)) {
    state.savedRange = sel.getRangeAt(0).cloneRange();
    updateToolbar();
  }
});

function exec(cmd, arg = null) {
  if (!state.canEdit) return;
  const sel = getSelection();
  const inEditor = sel.rangeCount && state.editor.contains(sel.anchorNode);
  state.editor.focus();
  // Only restore the remembered caret if the selection actually left the editor (e.g. focus moved to the
  // style <select>). Restoring unconditionally can apply a stale range and move the caret.
  if (!inEditor && state.savedRange) {
    sel.removeAllRanges();
    sel.addRange(state.savedRange);
  }
  document.execCommand(cmd, false, arg);
  onEdit();
}

function updateToolbar() {
  for (const [cmd, btn] of state.toolButtons) {
    let on = false;
    try { on = document.queryCommandState(cmd); } catch { /* unsupported */ }
    btn.classList.toggle("active", on);
  }
  if (state.blockSelect) {
    let v = "p";
    try { v = String(document.queryCommandValue("formatBlock")).replace(/[<>]/g, "").toLowerCase(); } catch { /* ignore */ }
    state.blockSelect.value = ["h1", "h2", "h3"].includes(v) ? v : "p";
  }
}

/** Paste as plain text so pasted web content can't smuggle in styles/markup. */
function onPaste(e) {
  e.preventDefault();
  const text = (e.clipboardData || window.clipboardData).getData("text/plain");
  document.execCommand("insertText", false, text);
}

function setStatus(text, cls = "") {
  if (!state.statusEl) return;
  state.statusEl.textContent = text;
  state.statusEl.className = "status " + cls;
}

function updateMeta() {
  if (!state.metaEl || !state.doc) return;
  const d = state.doc;
  state.metaEl.textContent = `Last edited ${d.updated_by_name ? "by " + d.updated_by_name + " " : ""}${timeAgo(d.updated_at)} · Owner: ${d.owner.name}`;
}

function onEdit() {
  if (!state.canEdit) return;
  state.dirty = true;
  state.rev++;
  setStatus("Unsaved changes");
  clearTimeout(state.saveTimer);
  state.saveTimer = setTimeout(() => save(), SAVE_DELAY_MS);
  updateToolbar();
}

async function save(force = false) {
  const d = state.doc;
  if (!d || !state.dirty || !state.canEdit) return;
  if (state.conflict && !force) return;
  if (state.saving) { state.saveTimer = setTimeout(() => save(force), 300); return; }
  state.saving = true;
  setStatus("Saving…");
  const rev = state.rev;
  const body = { content: state.editor.innerHTML, version: d.version };
  const title = state.titleEl.value.trim();
  if (title && title !== d.title) body.title = title;
  if (force) body.force = true;
  try {
    const res = await api("/documents/" + d.id, { method: "PATCH", body });
    if (state.doc !== d) return;                      // navigated away mid-request
    Object.assign(d, { version: res.version, title: res.title, updated_at: res.updated_at, updated_by_name: res.updated_by_name });
    state.conflict = false;
    if (state.rev === rev) { state.dirty = false; setStatus("Saved", "ok"); }
    else { state.saveTimer = setTimeout(() => save(), 200); }   // more edits arrived during the request
    updateMeta();
  } catch (err) {
    if (state.doc !== d) return;
    if (err.status === 409) { state.conflict = true; showConflict(err.message); setStatus("Not saved: conflict", "err"); }
    else if (err.status === 403 || err.status === 404) { toast(err.message); setStatus("Not saved", "err"); await renderListSafe(); }
    else { setStatus("Save failed, retrying…", "err"); state.saveTimer = setTimeout(() => save(), 4000); }
  } finally {
    state.saving = false;
  }
}

async function flushSave() {
  clearTimeout(state.saveTimer);
  while (state.saving) await sleep(50);
  if (state.dirty && !state.conflict) await save();
  while (state.saving) await sleep(50);
}

function showConflict(message) {
  state.bannerEl.replaceChildren(h("div", { class: "banner" },
    h("span", {}, message + " What would you like to do?"),
    h("button", { class: "btn", onclick: loadLatest }, "Load latest (discard mine)"),
    h("button", { class: "btn primary", onclick: () => { state.bannerEl.replaceChildren(); save(true); } }, "Keep mine (overwrite)")));
}

async function loadLatest() {
  try {
    const latest = await api("/documents/" + state.doc.id);
    applyRemote(latest);
    state.dirty = false; state.conflict = false;
    state.bannerEl.replaceChildren();
    setStatus("Saved", "ok");
  } catch (e) { toast(e.message); }
}

function applyRemote(latest) {
  state.doc = latest;
  state.editor.innerHTML = latest.content || "<p><br></p>";
  state.titleEl.value = latest.title;
  updateMeta();
}

async function poll() {
  const d = state.doc;
  if (!d || state.dirty || state.saving || state.conflict) return;
  try {
    const latest = await api("/documents/" + d.id);
    if (state.doc !== d || state.dirty) return;
    if (latest.role !== d.role) { toast("Your access to this document changed."); await renderEditor(d.id); return; }
    if (latest.version > d.version) {
      applyRemote(latest);
      toast(`Updated by ${latest.updated_by_name || "someone"}`, "ok");
    } else updateMeta();
  } catch (e) {
    if (e.status === 404 || e.status === 403) { toast("This document is no longer available to you."); await renderListSafe(); }
  }
}

function stopPolling() { clearInterval(state.pollTimer); clearTimeout(state.saveTimer); state.pollTimer = null; }
async function renderListSafe() { state.dirty = false; await goHome(); }

window.addEventListener("beforeunload", (e) => { if (state.dirty) { e.preventDefault(); e.returnValue = ""; } });

// ------------------------------------------------------------------ share dialog (owner only)
async function openShare() {
  const doc = state.doc;
  const dlg = h("dialog", { class: "dialog" });
  const list = h("div", { class: "share-list" });
  const err = h("p", { class: "error small" });
  const emailInput = h("input", { type: "email", placeholder: "Email address", required: true, list: "user-options", "aria-label": "Email address" });
  const roleSelect = h("select", { "aria-label": "Permission" },
    h("option", { value: "editor" }, "Can edit"), h("option", { value: "viewer" }, "View only"));
  const datalist = h("datalist", { id: "user-options" });

  async function refresh() {
    const { shares } = await api(`/documents/${doc.id}/shares`);
    list.replaceChildren(...(shares.length ? shares.map((s) => h("div", { class: "share-row" },
      h("div", {}, h("strong", {}, s.name), h("div", { class: "muted small" }, s.email)),
      h("select", { "aria-label": `Permission for ${s.name}`, onchange: (e) => setRole(s.email, e.target.value) },
        h("option", { value: "editor", selected: s.role === "editor" }, "Can edit"),
        h("option", { value: "viewer", selected: s.role === "viewer" }, "View only")),
      h("button", { class: "btn ghost", onclick: () => removeShare(s.user_id) }, "Remove")))
      : [h("p", { class: "muted" }, "Not shared with anyone yet.")]));
  }
  async function setRole(email, role) {
    try { await api(`/documents/${doc.id}/shares`, { method: "POST", body: { email, role } }); err.textContent = ""; }
    catch (e) { err.textContent = e.message; }
  }
  async function removeShare(uid) {
    try { await api(`/documents/${doc.id}/shares/${uid}`, { method: "DELETE" }); await refresh(); }
    catch (e) { err.textContent = e.message; }
  }
  async function submit(e) {
    e.preventDefault();
    err.textContent = "";
    try {
      await api(`/documents/${doc.id}/shares`, { method: "POST", body: { email: emailInput.value, role: roleSelect.value } });
      emailInput.value = "";
      await refresh();
    } catch (ex) { err.textContent = ex.message; }
  }

  dlg.append(
    h("h2", {}, "Share “" + doc.title + "”"),
    h("form", { class: "share-form", onsubmit: submit }, emailInput, roleSelect, h("button", { class: "btn primary", type: "submit" }, "Share"), datalist),
    err, list,
    h("div", { class: "dialog-actions" }, h("button", { class: "btn", onclick: () => dlg.close() }, "Done")));
  dlg.addEventListener("close", () => dlg.remove());
  document.body.append(dlg);
  dlg.showModal();
  try {
    const { users } = await api("/users");
    datalist.replaceChildren(...users.map((u) => h("option", { value: u.email }, u.name)));
    await refresh();
  } catch (e) { err.textContent = e.message; }
}

// ------------------------------------------------------------------ router
async function route() {
  await flushSave();
  const m = location.hash.match(/^#\/doc\/(\d+)$/);
  try {
    if (!state.user) { try { state.user = await api("/me"); } catch { state.user = null; } }
    if (!state.user) return renderLogin();
    if (m) await renderEditor(m[1]); else await renderList();
  } catch (err) {
    toast(err.message);
    if (m) { location.hash = "#/"; }
    else if (err.status === 401) { state.user = null; renderLogin(); }
  }
}

window.addEventListener("hashchange", route);
route();
