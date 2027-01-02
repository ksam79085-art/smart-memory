"""Run from repository root: python tests/test_landing.py (Playwright + Chromium)."""
import functools
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import threading
import unittest
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parent.parent/"docs"
class LandingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        class Quiet(SimpleHTTPRequestHandler):
            def log_message(self,*a): pass
        cls.server=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Quiet,directory=str(ROOT)))
        threading.Thread(target=cls.server.serve_forever,daemon=True).start()
        cls.url=f"http://127.0.0.1:{cls.server.server_port}/"
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close()
    def run_viewport(self,w,h,mobile=False):
        with sync_playwright() as pw:
            executable=os.getenv("CHROMIUM_PATH")
            browser=pw.chromium.launch(executable_path=executable or None,headless=True,args=["--no-sandbox"])
            context=browser.new_context(viewport={"width":w,"height":h},is_mobile=mobile,has_touch=mobile,permissions=["clipboard-read","clipboard-write"])
            page=context.new_page()
            errors=[]; unexpected=[]; page.on("pageerror",lambda e:errors.append(str(e)))
            def route(r):
                if r.request.url.startswith(self.url): r.continue_()
                else: unexpected.append(r.request.url); r.abort()
            page.route("**/*",route)
            page.goto(self.url); page.locator("#run").wait_for()
            self.assertIn("Browser-local simulation",page.locator("body").inner_text())
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),w)
            expected=["Two sample records saved","1 matching fictional record","Preference updated","Version timeline","Undo preview","Deletion preview","Portable JSON preview"]
            for i,label in enumerate(expected):
                page.locator("#run").click()
                self.assertIn(label,page.locator("#result").inner_text())
                self.assertEqual(page.locator("#progress").get_attribute("value"),str(i+1))
                if i>=2: self.assertIn("Green",page.locator("#records").inner_text())
                if i>=4: self.assertEqual(page.locator(".record").count(),2)
                if i<6: page.locator("#next").click()
            self.assertIn("Demo complete",page.locator("#progress-text").inner_text())
            self.assertIn('"demo": true',page.locator("#result").inner_text())
            self.assertIn("[EMAIL]",page.locator("#result").inner_text())
            page.locator("#copy-handoff").click()
            expect(page.locator("#toast")).to_have_text("Copied to clipboard.")
            self.assertIn('"to": "Claude"',page.evaluate("navigator.clipboard.readText()"))
            page.locator("#copy-endpoint").click()
            page.wait_for_function("async () => (await navigator.clipboard.readText()).endsWith('/mcp')")
            page.get_by_text("Copyable OAuth setup and troubleshooting",exact=True).click()
            page.locator("#copy-config").click()
            page.wait_for_function("async () => (await navigator.clipboard.readText()).includes('Client ID: <operator-approved client>')")
            self.assertEqual(page.locator('a[href$="/issues/9"]').count(),4)
            self.assertEqual(page.evaluate("localStorage.length + sessionStorage.length"),0)
            self.assertLessEqual(page.evaluate("document.documentElement.scrollWidth"),w)
            page.locator("#reset").click(); self.assertEqual(page.locator(".record").count(),0)
            page.locator("#run").click(); page.reload()
            self.assertEqual(page.locator(".record").count(),0)
            self.assertEqual(errors,[]); self.assertEqual(unexpected,[])
            browser.close()
    def test_desktop(self): self.run_viewport(1440,900)
    def test_mobile(self): self.run_viewport(390,844,True)
    def test_small_phone(self): self.run_viewport(320,640,True)
if __name__=="__main__":
    unittest.main(verbosity=2)
