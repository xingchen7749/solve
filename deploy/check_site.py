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
        cache = base + "/versions.json"
        asset = dict(name="Solve-0.6.1-10.apk", state="uploaded", digest="sha256:"+"a"*64,
                     size=55*1024**2, browser_download_url="https://untrusted.invalid/other.apk")
        release = dict(tag_name="android-v0.6.1-10", draft=False, prerelease=False, assets=[asset],
                       body="## 新功能\n- 首次发布 <b>测试</b>\n## 错误修复\n- 修复同步", published_at="2026-12-29T16:30:00Z")
        preview = dict(release, tag_name="site-2-1", prerelease=True)
        snapshot = dict(syncedAt="2026-12-30T00:05:00Z", latest=release["tag_name"], releases=[release])
        for width in (1440, 768, 390, 360, 320):
            page = browser.new_page(viewport={"width": width, "height": 900}, reduced_motion="reduce")
            page.set_default_timeout(4000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("request", lambda req: errors.append(req.url) if req.url.startswith("https://api.github.com/") else None)
            page.route(cache, lambda r: r.fulfill(json=snapshot))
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
            assert page.locator("#github").text_content() == "上次同步 2026-12-30 08:05（北京时间）"
            assert page.locator("#verify code").text_content() == "a"*64
            assert "2026-12-30" in page.locator("#status").text_content()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.get_by_text("查看更新日志", exact=False).click()
            page.wait_for_selector("article")
            assert page.locator("article p").first.text_content() == "- 首次发布 <b>测试</b>"
            assert page.locator("article b").count() == 0
            headings = page.locator("article h3")
            assert headings.count() == 2
            assert headings.nth(0).text_content() == "新功能" and headings.nth(1).text_content() == "错误修复"
            assert page.locator("article").count() == 1
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.unroute(cache)
            for invalid in (preview, dict(release, draft=True), dict(release, assets=[asset, asset]),
                            dict(release, assets=[dict(asset, digest="bad")])):
                broken = dict(snapshot, latest=invalid["tag_name"], releases=[invalid])
                page.route(cache, lambda r: r.fulfill(json=broken), times=1)
                page.goto(base+"/download/")
                page.get_by_text("版本信息暂不可用").wait_for()
                assert not page.locator("#apk").is_visible()
            for path, code in (("/", 404), ("/changelog/", 404), ("/download/", 429)):
                page.route(cache, lambda r: r.fulfill(status=code), times=1)
                page.goto(base + path)
                page.get_by_text("版本信息暂不可用").wait_for()
                page.wait_for_selector("#fallback a")
                assert not page.locator("#apk").is_visible()
            assert page.locator("#fallback a").get_attribute("href") == (
                "https://github.com/xingchen7749/solve/releases/latest")
            page.route(cache, lambda r: r.abort(), times=1)
            page.goto(base+"/download/")
            page.get_by_text("暂时无法获取版本", exact=False).wait_for()
            assert not page.locator("#apk").is_visible() and not errors, errors
            page.route(cache, lambda r: r.fulfill(json=snapshot))
            page.reload()
            page.wait_for_selector("#apk")
            page.close()
            print(f"{width}px OK")
        browser.close()
        server.shutdown()


if __name__ == "__main__":
    check()
