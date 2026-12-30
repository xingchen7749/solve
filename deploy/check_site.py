"""Run against the local static site. Browsers receive synthetic version metadata only."""
import functools
import http.server
import os
from pathlib import Path
import threading

from playwright.sync_api import sync_playwright


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


def check():
    site = Path(__file__).resolve().parents[1] / "website"
    handler = functools.partial(QuietHandler, directory=str(site))
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler) as server, sync_playwright() as p:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = p.chromium.launch(executable_path=os.getenv("CHROME_BIN"))
        base = f"http://127.0.0.1:{server.server_port}"
        api = "https://api.github.com/repos/xingchen7749/solve/releases"
        asset = dict(name="Solve-0.6.1-10.apk", state="uploaded", digest="sha256:"+"a"*64,
                     size=55*1024**2, browser_download_url="https://untrusted.invalid/other.apk")
        release = dict(tag_name="android-v0.6.1-10", draft=False, prerelease=False, assets=[asset],
                       body="首次发布 <b>测试</b>", published_at="2026-12-29T16:30:00Z")
        preview = dict(release, tag_name="site-2-1", prerelease=True)
        for width in (1440, 768, 390, 360, 320):
            page = browser.new_page(viewport={"width": width, "height": 900}, reduced_motion="reduce")
            page.set_default_timeout(4000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.route(api+"**", lambda r: r.fulfill(
                json=release if r.request.url == api+"/latest" else [preview, release]))
            page.goto(base)
            page.wait_for_function("document.querySelector('#platform').textContent.includes('0.6.1')")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if output := os.getenv("SOLVE_PREVIEWS"):
                page.screenshot(path=str(Path(output) / f"solve-{width}.png"), full_page=True)
            if width > 760:
                page.locator("#scan").focus()
                page.keyboard.press("Enter")
                page.wait_for_selector("dialog[open]")
                page.keyboard.press("Escape")
                page.wait_for_selector("dialog", state="hidden")
                assert page.evaluate("document.activeElement.id==='scan'")
            for index in (1, 2, 0):
                page.locator(".choices button").nth(index).click()
                page.wait_for_function("document.querySelector('#screen').naturalWidth > 0")
                if output and width == 1440:
                    page.locator("#screen").screenshot(path=str(Path(output) / f"solve-tab-{index}.png"))
            page.locator(".primary").click()
            page.wait_for_selector("#apk")
            assert page.locator("#apk").get_attribute("href") == (
                "https://github.com/xingchen7749/solve/releases/download/android-v0.6.1-10/Solve-0.6.1-10.apk")
            assert page.locator("#github").text_content() == "GitHub · 版本查询成功"
            assert page.locator("#verify code").text_content() == "a"*64
            assert "2026-12-30" in page.locator("#status").text_content()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.get_by_text("查看更新日志", exact=False).click()
            page.wait_for_selector("article")
            assert page.locator("article p").text_content() == release["body"]
            assert page.locator("article").count() == 1
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.unroute(api+"**")
            for invalid in (preview, dict(release, draft=True), dict(release, assets=[asset, asset]),
                            dict(release, assets=[dict(asset, digest="bad")])):
                page.route(api+"**", lambda r: r.fulfill(json=invalid), times=1)
                page.goto(base+"/download/")
                page.get_by_text("GitHub · 版本信息不可用").wait_for()
                assert not page.locator("#apk").is_visible()
            page.route(api+"**", lambda r: r.fulfill(status=429), times=1)
            page.goto(base+"/download/")
            page.get_by_text("GitHub · 请求已达限额").wait_for()
            assert page.locator("#fallback a").get_attribute("href") == (
                "https://github.com/xingchen7749/solve/releases/latest")
            page.route(api+"**", lambda r: r.abort())
            page.goto(base+"/download/")
            page.get_by_text("正式安装包暂不可用", exact=False).wait_for()
            assert not page.locator("#apk").is_visible() and not errors, errors
            page.close()
            print(f"{width}px OK")
        browser.close()
        server.shutdown()


if __name__ == "__main__":
    check()
