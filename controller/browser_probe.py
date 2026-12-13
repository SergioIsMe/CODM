"""Read-only browser smoke test; no account information, no claim, no payments."""
import argparse
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, Error

STORE = "https://store.callofdutymobile.com/en-gb/codm"

def inspect(page):
    daily = page.get_by_text("DAILY GIFT", exact=True).first.is_visible()
    claim = page.get_by_text("CLAIM GIFT", exact=True).first.is_visible()
    print("Daily gift label visible:", daily)
    print("Claim gift label visible:", claim)
    return daily and claim

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--public-page", action="store_true")
    args = parser.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(service_workers="block")
        page = context.new_page()
        try:
            if not args.public_page:
                page.set_content("<h1>DAILY GIFT</h1><button>CLAIM GIFT</button>")
                assert inspect(page), "Offline browser smoke test failed"
                print("Offline browser smoke test passed. No external website opened.")
                return 0
            # Public page only. Never submit forms or send non-read-only requests.
            context.route("**/*", lambda route: route.continue_() if route.request.method in ("GET", "HEAD") else route.abort())
            restrictions = []
            def on_response(response):
                host = urlsplit(response.url).hostname or ""
                if (host == "store.callofdutymobile.com" or host.endswith(".codashop.com")) and response.status in (401, 403, 429):
                    restrictions.append(response.status)
            page.on("response", on_response)
            response = page.goto(STORE, wait_until="domcontentloaded", timeout=30000)
            print("Public page HTTP status:", response.status if response else "unknown")
            if not response or response.status >= 400 or restrictions:
                print("Public page unavailable or access restricted. Stop; no retry.")
                return 1
            if urlsplit(page.url).hostname != "store.callofdutymobile.com":
                print("Unexpected destination. Stop.")
                return 1
            try:
                page.get_by_text("DAILY GIFT", exact=True).first.wait_for(state="visible", timeout=12000)
            except Error:
                pass
            if restrictions:
                print("Restricted response observed. Stop; no retry.")
                return 1
            if not inspect(page):
                print("Gift interface not verified in read-only mode.")
                return 2
            print("Public gift interface visible. Account eligibility and collection remain untested.")
            return 0
        except Error:
            print("Browser test failed. No claim or account information submitted.")
            return 1
        finally:
            context.close()
            browser.close()

if __name__ == "__main__":
    raise SystemExit(main())
