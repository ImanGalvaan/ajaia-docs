"""Backend tests. Run with:  python -m unittest discover -s tests -v"""
import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DB_PATH", os.path.join(tempfile.gettempdir(), "ajaia-import-check.db"))

import content  # noqa: E402
from app import create_app  # noqa: E402


class ContentTests(unittest.TestCase):
    def test_sanitizer_strips_scripts_attributes_and_handlers(self):
        dirty = '<p onclick="x()">Hi <script>alert(1)</script><b style="color:red">there</b><img src=x onerror=alert(1)></p>'
        clean = content.sanitize_html(dirty)
        self.assertEqual(clean, "<p>Hi <strong>there</strong></p>")

    def test_sanitizer_escapes_text(self):
        self.assertEqual(content.sanitize_html("<p>1 &lt; 2 &amp; <i>3</i></p>"), "<p>1 &lt; 2 &amp; <em>3</em></p>")

    def test_markdown_subset(self):
        html = content.md_to_html("# Title\n\nSome **bold** and *italic* text.\n\n- a\n- b\n\n1. one\n2. two\n")
        self.assertEqual(
            html,
            "<h1>Title</h1><p>Some <strong>bold</strong> and <em>italic</em> text.</p>"
            "<ul><li>a</li><li>b</li></ul><ol><li>one</li><li>two</li></ol>")

    def test_markdown_does_not_inject_html(self):
        self.assertNotIn("<script>", content.sanitize_html(content.md_to_html("<script>alert(1)</script>")))


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.app = create_app(db_path=os.path.join(self.tmp.name, "t.db"), secret_key="test")

    def tearDown(self):
        self.tmp.cleanup()

    def client(self, email):
        c = self.app.test_client()
        self.assertEqual(c.post("/api/login", json={"email": email}).status_code, 200)
        return c

    def test_requires_login(self):
        c = self.app.test_client()
        self.assertEqual(c.get("/api/documents").status_code, 401)
        self.assertEqual(c.post("/api/login", json={"email": "nobody@example.com"}).status_code, 401)

    def test_create_rename_edit_and_persist(self):
        alice = self.client("alice@example.com")
        doc = alice.post("/api/documents", json={}).get_json()
        self.assertEqual(doc["title"], "Untitled document")
        r = alice.patch(f"/api/documents/{doc['id']}",
                        json={"title": "Plan", "content": "<h1>Hi</h1><p><b>x</b></p>", "version": doc["version"]})
        self.assertEqual(r.status_code, 200)
        again = alice.get(f"/api/documents/{doc['id']}").get_json()
        self.assertEqual((again["title"], again["content"]), ("Plan", "<h1>Hi</h1><p><strong>x</strong></p>"))
        self.assertEqual(alice.patch(f"/api/documents/{doc['id']}", json={"title": "  "}).status_code, 400)

    def test_sharing_permissions(self):
        alice, bob = self.client("alice@example.com"), self.client("bob@example.com")
        doc = alice.post("/api/documents", json={"title": "Secret"}).get_json()
        url = f"/api/documents/{doc['id']}"

        self.assertEqual(bob.get(url).status_code, 404)                         # no access, existence hidden
        self.assertEqual(alice.post(url + "/shares", json={"email": "bob@example.com", "role": "viewer"}).status_code, 201)

        got = bob.get(url).get_json()
        self.assertEqual(got["role"], "viewer")
        self.assertEqual(bob.patch(url, json={"content": "<p>hack</p>"}).status_code, 403)
        self.assertEqual(bob.post(url + "/shares", json={"email": "carol@example.com"}).status_code, 403)
        self.assertEqual(bob.delete(url).status_code, 403)

        listing = bob.get("/api/documents").get_json()
        self.assertIn(doc["id"], [d["id"] for d in listing["shared"]])
        self.assertNotIn(doc["id"], [d["id"] for d in listing["owned"]])
        self.assertEqual(alice.get("/api/documents").get_json()["owned"][0]["shared_count"], 1)

        alice.post(url + "/shares", json={"email": "bob@example.com", "role": "editor"})   # upgrade
        self.assertEqual(bob.patch(url, json={"content": "<p>ok</p>"}).status_code, 200)

        bob_id = bob.get("/api/me").get_json()["id"]
        alice.delete(f"{url}/shares/{bob_id}")                                              # revoke access
        self.assertEqual(bob.get(url).status_code, 404)

    def test_share_validation(self):
        alice = self.client("alice@example.com")
        doc = alice.post("/api/documents", json={}).get_json()
        url = f"/api/documents/{doc['id']}/shares"
        self.assertEqual(alice.post(url, json={"email": "ghost@example.com"}).status_code, 404)
        self.assertEqual(alice.post(url, json={"email": "alice@example.com"}).status_code, 400)
        self.assertEqual(alice.post(url, json={"email": "bob@example.com", "role": "admin"}).status_code, 400)

    def test_version_conflict_and_force(self):
        alice, bob = self.client("alice@example.com"), self.client("bob@example.com")
        doc = alice.post("/api/documents", json={}).get_json()
        url = f"/api/documents/{doc['id']}"
        alice.post(url + "/shares", json={"email": "bob@example.com", "role": "editor"})
        self.assertEqual(alice.patch(url, json={"content": "<p>A</p>", "version": 1}).status_code, 200)
        stale = bob.patch(url, json={"content": "<p>B</p>", "version": 1})
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.get_json()["version"], 2)
        forced = bob.patch(url, json={"content": "<p>B</p>", "force": True})
        self.assertEqual(forced.status_code, 200)

    def test_upload_markdown_txt_docx(self):
        alice = self.client("alice@example.com")
        md = alice.post("/api/upload", data={"file": (io.BytesIO(b"# Notes\n\n- one\n- **two**"), "notes.md")},
                        content_type="multipart/form-data")
        self.assertEqual(md.status_code, 201)
        self.assertEqual(md.get_json()["title"], "notes")
        self.assertIn("<h1>Notes</h1>", md.get_json()["content"])
        self.assertIn("<li><strong>two</strong></li>", md.get_json()["content"])

        txt = alice.post("/api/upload", data={"file": (io.BytesIO(b"a\nb\n\nc"), "t.txt")}, content_type="multipart/form-data")
        self.assertEqual(txt.get_json()["content"], "<p>a<br>b</p><p>c</p>")

        from docx import Document
        d = Document()
        d.add_heading("Report", level=1)
        p = d.add_paragraph()
        p.add_run("bold").bold = True
        d.add_paragraph("item", style="List Bullet")
        buf = io.BytesIO()
        d.save(buf)
        buf.seek(0)
        up = alice.post("/api/upload", data={"file": (buf, "r.docx")}, content_type="multipart/form-data")
        self.assertEqual(up.status_code, 201)
        html = up.get_json()["content"]
        self.assertIn("<h1>Report</h1>", html)
        self.assertIn("<strong>bold</strong>", html)
        self.assertIn("<ul><li>item</li></ul>", html)

    def test_upload_rejections(self):
        alice = self.client("alice@example.com")
        def post(data, name):
            return alice.post("/api/upload", data={"file": (io.BytesIO(data), name)}, content_type="multipart/form-data")
        self.assertEqual(post(b"x", "evil.exe").status_code, 400)
        self.assertEqual(post(b"not a zip", "bad.docx").status_code, 400)
        self.assertEqual(post(b"   \n", "empty.txt").status_code, 400)
        self.assertEqual(post(b"x" * (2 * 1024 * 1024 + 1), "big.txt").status_code, 413)
        self.assertEqual(alice.post("/api/upload", data={}, content_type="multipart/form-data").status_code, 400)


if __name__ == "__main__":
    unittest.main()
