"""Optional browser smoke test (needs `pip install playwright && playwright install chromium`).

Usage: python tests/e2e_smoke.py   (starts its own server on a temp database)
"""
import os, subprocess, sys, tempfile, time, urllib.request
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PORT = 5057
BASE = f"http://127.0.0.1:{PORT}"
SHOTS = os.environ.get("SHOTS_DIR")


def shot(page, name):
    if SHOTS:
        os.makedirs(SHOTS, exist_ok=True)
        page.screenshot(path=os.path.join(SHOTS, name))


def main():
    tmp = tempfile.TemporaryDirectory()
    env = dict(os.environ, DB_PATH=os.path.join(tmp.name, "e2e.db"), PORT=str(PORT))
    server = subprocess.Popen([sys.executable, os.path.join(ROOT, "app.py")], env=env, cwd=ROOT,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(BASE + "/healthz"); break
            except Exception:
                time.sleep(0.2)
        with sync_playwright() as p:
            browser = p.chromium.launch()
            errors = []
            alice_ctx = browser.new_context(viewport={"width": 1200, "height": 800})
            page = alice_ctx.new_page()
            page.on("pageerror", lambda e: errors.append(str(e)))

            page.goto(BASE)
            shot(page, "01-login.png")
            page.get_by_role("button", name="Alice Archer").click()
            page.get_by_text("My documents").wait_for()
            shot(page, "02-list.png")

            # create + format + rename
            page.get_by_role("button", name="+ New document").click()
            editor = page.locator(".editor")
            editor.wait_for()
            editor.click()
            page.get_by_label("Text style").select_option("h1")
            page.keyboard.type("Launch plan")
            page.keyboard.press("Enter")
            page.get_by_label("Text style").select_option("p")
            page.get_by_role("button", name="Bold (Ctrl/Cmd+B)").click()
            page.keyboard.type("Important")
            page.get_by_role("button", name="Bold (Ctrl/Cmd+B)").click()
            page.keyboard.type(" and plain. ")
            page.keyboard.press("Enter")
            page.get_by_role("button", name="Bulleted list").click()
            page.keyboard.type("first")
            page.keyboard.press("Enter")
            page.keyboard.type("second")
            page.locator(".title-input").fill("Launch plan doc")
            page.get_by_text("Saved", exact=True).wait_for(timeout=5000)
            shot(page, "03-editor.png")

            # persistence after reload
            page.reload()
            page.locator(".editor").wait_for()
            html = page.locator(".editor").inner_html()
            assert "<h1>Launch plan</h1>" in html, html
            assert "<strong>Important</strong>" in html, html
            assert "<ul><li>first</li><li>second</li></ul>" in html, html
            assert page.locator(".title-input").input_value() == "Launch plan doc"

            # share with Bob as viewer
            page.get_by_role("button", name="Share", exact=True).click()
            page.get_by_label("Email address").fill("bob@example.com")
            page.get_by_label("Permission", exact=True).select_option("viewer")
            page.locator("dialog").get_by_role("button", name="Share", exact=True).click()
            page.locator(".share-row").get_by_text("Bob Brooks").wait_for()
            shot(page, "04-share.png")
            page.locator("dialog").get_by_role("button", name="Done").click()

            # Bob sees it as shared + view-only
            bob = browser.new_context(viewport={"width": 1200, "height": 800}).new_page()
            bob.goto(BASE)
            bob.get_by_role("button", name="Bob Brooks").click()
            bob.get_by_text("Shared with me").wait_for()
            card = bob.locator(".card", has_text="Launch plan doc")
            card.wait_for()
            assert "View only" in card.inner_text() and "Owner: Alice Archer" in card.inner_text()
            shot(bob, "05-bob-list.png")
            card.click()
            bob.locator(".editor").wait_for()
            assert bob.locator(".editor").get_attribute("contenteditable") == "false"
            assert bob.locator(".title-input").is_disabled()
            assert bob.get_by_role("button", name="Share", exact=True).count() == 0
            shot(bob, "06-bob-viewer.png")

            # Alice upgrades Bob to editor; Bob's open page picks up the role change on next poll
            page.get_by_role("button", name="Share", exact=True).click()
            page.locator(".share-row select").select_option("editor")
            time.sleep(0.5)
            page.locator("dialog").get_by_role("button", name="Done").click()
            bob.locator('.editor[contenteditable="true"]').wait_for(timeout=9000)

            # Bob edits; Alice's open (clean) page receives the change via polling
            bob.locator(".editor").click()
            bob.keyboard.press("Control+End")
            bob.keyboard.type(" Bob was here")
            bob.get_by_text("Saved", exact=True).wait_for(timeout=5000)
            page.locator(".editor", has_text="Bob was here").wait_for(timeout=9000)

            # upload a markdown file from the list
            page.get_by_role("link", name="← All documents").click()
            page.get_by_text("My documents").wait_for()
            page.locator("input[type=file]").set_input_files({"name": "meeting.md", "mimeType": "text/markdown",
                                                              "buffer": b"# Meeting\n\n- **ship** it\n- test it"})
            page.locator(".editor").wait_for()
            assert "<h1>Meeting</h1>" in page.locator(".editor").inner_html()
            assert page.locator(".title-input").input_value() == "meeting"

            assert not errors, errors
            print("E2E OK")
            browser.close()
    finally:
        server.terminate()
        tmp.cleanup()


if __name__ == "__main__":
    main()
