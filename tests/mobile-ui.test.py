"""Public UI regression checks against the PHP production bundle, with isolated fixtures.

Setup: python -m pip install playwright
       python -m playwright install chromium webkit
Run: npm run build:php && python tests/mobile-ui.test.py
"""
import argparse
import json
import re
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import sync_playwright


ROOT = Path(__file__).resolve().parents[1] / "dist-php"
ASSETS = json.loads((ROOT / "server/assets.json").read_text())
BASE = "/seretiny"
DATA = {
    "page": "public", "base": BASE, "csrf": "test-only", "form": None,
    "data": {"chapters": [{"id": 1, "title_fr": "La construction", "start_date": "2024-01-01"}],
             "days": [{
                 "id": day, "date": f"2024-01-{day:02d}", "published": 1,
                 "title_fr": "Une longue journée de construction de la petite maison",
                 "body_fr": "Le récit de cette journée sur le chantier. " * 80,
                 "chapter_id": 1, "chapter_fr": "La structure en bois",
                 "photos": [{"id": f"{day}-{photo}", "kind": "photo",
                             "caption_fr": "Une légende de photo qui occupe plusieurs lignes sur un petit écran. " * 3}
                            for photo in range(12)], "comments": []
             } for day in range(1, 13)]}
}
HTML = ("<!doctype html><html lang='fr'><head><meta name='viewport' "
        "content='width=device-width,initial-scale=1,viewport-fit=cover'>"
        + "".join(f'<link rel="stylesheet" href="{BASE}/{css}">' for css in ASSETS["css"])
        + '</head><body><div id="app"></div><script id="seretiny-data" type="application/json">'
        + json.dumps(DATA) + f'</script><script type="module" src="{BASE}/{ASSETS["js"]}"></script></body></html>')


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def do_GET(self):
        if self.path.split("?")[0] in (BASE, BASE + "/"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(HTML.encode())
        elif self.path.startswith(BASE + "/media/"):
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml")
            self.end_headers()
            self.wfile.write(b'<svg xmlns="http://www.w3.org/2000/svg" width="800" height="600"><rect width="800" height="600" fill="tan"/></svg>')
        else:
            self.path = self.path.removeprefix(BASE)
            super().do_GET()

    def do_POST(self):
        assert self.path == BASE + "/api/comments"
        payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert payload["dayId"] == 1 and payload["author"] == "Alice"
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{}')


def check(page, origin, legacy=False, screenshots=None):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    if legacy:
        # Simulate missing APIs/units; this is not an actual old Safari engine.
        page.add_init_script("""
            delete Array.prototype.at;
            window.ResizeObserver = undefined;
            const match = window.matchMedia.bind(window);
            window.matchMedia = query => {
                const media = match(query);
                media.addEventListener = undefined;
                media.removeEventListener = undefined;
                return media;
            };
        """)
        def old_css(route):
            response = route.fetch()
            css = re.sub(r"[\w-]+\s*:[^;{}]*dvh[^;{}]*(?:;|(?=}))", "", response.text())
            route.fulfill(response=response, body=css)
        page.route("**/*.css", old_css)

    page.goto(origin + BASE + "/#2024-01-01")
    page.locator(".hero-image").wait_for()
    page.evaluate("document.fonts.ready")
    page.wait_for_timeout(550)
    bounds = page.evaluate("""() => {
        const box = selector => {
            const r = document.querySelector(selector).getBoundingClientRect();
            return {top:r.top, bottom:r.bottom, width:r.width, height:r.height};
        };
        return {height:innerHeight, width:innerWidth,
            scrollHeight:document.documentElement.scrollHeight,
            scrollWidth:document.documentElement.scrollWidth,
            experience:box('.experience'), frame:box('.photo-frame'), timeline:box('.timeline-shell')};
    }""")
    assert not errors, errors
    assert bounds["scrollHeight"] <= bounds["height"] + 1, bounds
    assert bounds["scrollWidth"] <= bounds["width"] + 1, bounds
    assert bounds["timeline"]["bottom"] <= bounds["height"] + 1, bounds
    assert bounds["frame"]["height"] >= 80, bounds
    if screenshots:
        screenshots.mkdir(parents=True, exist_ok=True)
        size = page.viewport_size
        page.screenshot(path=str(screenshots / f"{size['width']}x{size['height']}-legacy-{legacy}.png"))
    page.get_by_role("button", name="Photo 12", exact=True).tap()
    page.wait_for_timeout(650)
    assert "12 / 12" in page.locator(".image-count").inner_text()
    selected = page.locator(".photo-thumbs .chosen").bounding_box()
    strip = page.locator(".photo-thumbs").bounding_box()
    assert selected and strip
    assert abs(selected["x"] + selected["width"] / 2 - strip["x"] - strip["width"] / 2) < 3
    page.get_by_role("button", name="Agrandir le média").tap()
    page.get_by_role("dialog").wait_for()
    page.get_by_role("button", name="Média suivant", exact=True).last.tap()
    page.get_by_role("button", name="Fermer", exact=True).first.tap()
    page.locator(".lightbox").wait_for(state="detached")
    page.get_by_role("button", name="Lire la suite").tap()
    page.get_by_role("dialog").wait_for()
    page.get_by_role("button", name="Fermer", exact=True).last.tap()
    page.locator(".story-dialog").wait_for(state="detached")
    page.get_by_role("button", name="Laisser un mot", exact=False).tap()
    page.get_by_label("Ton prénom").fill("Alice")
    page.get_by_label("Ton commentaire").fill("Bravo pour la construction !")
    page.get_by_role("button", name="Envoyer mon commentaire", exact=False).tap()
    page.get_by_role("status").filter(has_text="Merci").wait_for()
    # Tab wrapping used Array.at before the compatibility fix.
    page.get_by_role("button", name="Fermer", exact=True).last.focus()
    page.keyboard.press("Shift+Tab")
    page.keyboard.press("Escape")
    page.locator('.tick[data-tick="1"]').tap()
    page.wait_for_timeout(550)
    assert page.locator(".tick.current").get_attribute("data-tick") == "1"
    page.get_by_role("button", name="English", exact=True).tap()
    assert page.get_by_role("button", name="Leave a note", exact=False).count() == 1
    # Rotation must reflow the page without resetting the selected day.
    size = page.viewport_size
    page.set_viewport_size({"width": size["height"], "height": size["width"]})
    page.wait_for_timeout(550)
    assert page.locator(".tick.current").get_attribute("data-tick") == "1"
    assert page.evaluate("document.documentElement.scrollHeight <= innerHeight + 1")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth + 1")
    assert not errors, errors
    print(f"  PASS {size} legacy={legacy} frame={bounds['frame']['height']:.0f}px")


def check_desktop(page, origin):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(origin + BASE + "/#2024-01-01")
    page.locator(".hero-image").wait_for()
    assert page.locator(".arrows").is_visible()
    assert page.locator(".day-navigation").is_visible()
    page.keyboard.press("ArrowRight")
    assert "02 / 12" in page.locator(".image-count").inner_text()
    page.get_by_role("button", name="Journée suivante", exact=True).click()
    assert page.locator(".tick.current").get_attribute("data-tick") == "1"
    assert page.evaluate("document.documentElement.scrollHeight <= innerHeight + 1")
    assert not errors, errors
    print("  PASS desktop controls and keyboard")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--browser", choices=["chromium", "webkit", "all"], default="all")
    parser.add_argument("--screenshots", type=Path)
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(ROOT)))
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as playwright:
            for name in (["chromium", "webkit"] if args.browser == "all" else [args.browser]):
                print(name)
                browser = getattr(playwright, name).launch()
                for width, height, legacy in [(375, 667, False), (375, 553, False), (667, 375, False),
                                              (320, 460, False), (390, 664, False), (375, 553, True)]:
                    context = browser.new_context(viewport={"width": width, "height": height},
                                                  is_mobile=True, has_touch=True)
                    try:
                        check(context.new_page(), f"http://127.0.0.1:{server.server_port}", legacy,
                              args.screenshots / name if args.screenshots else None)
                    finally:
                        context.close()
                context = browser.new_context(viewport={"width": 1280, "height": 800})
                try:
                    check_desktop(context.new_page(), f"http://127.0.0.1:{server.server_port}")
                finally:
                    context.close()
                browser.close()
    finally:
        server.shutdown()
