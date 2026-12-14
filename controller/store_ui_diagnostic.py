"""Inspect the public store UI in a fresh browser. No account entry or clicks."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, Error

STORE = "https://store.callofdutymobile.com/en-gb/codm"
HOST = "store.callofdutymobile.com"

def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width":1280,"height":900})
        page = context.new_page()
        restricted = []
        def observe(response):
            host = urlsplit(response.url).hostname or ""
            if (host == HOST or host.endswith(".codashop.com")) and response.status in (401,403,429):
                restricted.append(response.status)
        page.on("response", observe)
        try:
            response = page.goto(STORE, wait_until="domcontentloaded",timeout=30000)
            if not response or response.status >= 400 or urlsplit(page.url).hostname != HOST:
                print("Public page unavailable; stopping.")
                return 1
            page.wait_for_timeout(2500)
            if restricted:
                print("Access restriction observed; stopping without retry.")
                return 1
            if page.locator('iframe[title*="captcha" i],iframe[title*="challenge" i]').count():
                print("Challenge present; stopping.")
                return 1
            # Log only a small, fixed vocabulary; never dump HTML, values or URLs.
            print("British URL path:", urlsplit(page.url).path.lower().startswith("/en-gb/"))
            for label in ("ENTER YOUR COD:M ACCOUNT","Player ID","DAILY GIFT","United Kingdom","Great Britain","Select your region","Select your country","Change country"):
                print("Visible label",label+":",sum(x.is_visible() for x in page.get_by_text(label,exact=True).all()))
            for i, field in enumerate(page.locator("input, textarea, [contenteditable=true]").all()[:40]):
                if not field.is_visible():
                    continue
                typ = (field.get_attribute("type") or "text").lower()
                print("Visible input",i,"type:",typ if typ in ("text","tel","number","search","email","password","checkbox","radio") else "other","editable:",field.is_editable())
                for attribute in ("placeholder","aria-label","name","id"):
                    val=(field.get_attribute(attribute) or "").lower()
                    if any(word in val for word in ("player","uuid","account","user","codm","region","country")):
                        print("  "+attribute+":",val if len(val)<80 and all(c.isalnum() or c in " _-:.*()" for c in val) else "matching account-related attribute")
            print("Visible selects:",sum(x.is_visible() for x in page.locator("select").all()))
            Path("store-ui").mkdir(exist_ok=True)
            # Only public UI in an empty session; mask all form values and embedded frames.
            masks=[page.locator("input, textarea, [contenteditable=true], iframe")]
            page.screenshot(path="store-ui/store-public.png",full_page=True,mask=masks,timeout=20000)
            print("Public screenshot captured. No ID entered, no gift requested.")
            return 0
        except Error:
            print("Public interface inspection failed; no claim attempted.")
            return 1
        finally:
            context.close()
            browser.close()

if __name__ == "__main__":
    raise SystemExit(main())
