"""Offline browser claim scenario. No connection to the store or use of account secrets.

A production adapter requires operator authorization and a verified UI contract.
"""
import html
from dataclasses import dataclass
from playwright.sync_api import sync_playwright

@dataclass(frozen=True)
class Result:
    status: str
    reward: str = ""

TIERS = ("Epic Secret Cache", "Legendary Secret Cache", "Mythic Secret Cache")

def collect_fixture(page):
    # Only the isolated fixture is supported. No live store URL is accepted.
    if page.url != "about:blank":
        raise RuntimeError("Only an offline test page is supported")
    if page.get_by_role("alert").count():
        return Result("restricted")
    daily = page.get_by_role("region", name="DAILY GIFT", exact=True)
    if daily.count() != 1:
        return Result("unconfirmed")
    if daily.get_by_text("Already claimed", exact=True).is_visible():
        return Result("already")
    if not daily.get_by_text("Limit: 1 /day", exact=True).is_visible():
        return Result("unconfirmed")
    if not daily.get_by_text("Free", exact=True).is_visible():
        return Result("unconfirmed")
    reward = daily.get_by_test_id("reward").inner_text()
    if reward not in TIERS:
        return Result("unconfirmed")
    button = daily.get_by_role("button", name="CLAIM GIFT", exact=True)
    if button.count() != 1 or not button.is_enabled():
        return Result("unconfirmed")
    button.click()
    if page.get_by_role("alert").count():
        return Result("restricted")
    if daily.get_by_text("Gift successfully claimed", exact=True).is_visible():
        return Result("claimed", reward)
    if daily.get_by_text("Already claimed", exact=True).is_visible():
        return Result("already")
    return Result("unconfirmed")

def fixture(page, *, reward="Epic Secret Cache", outcome="success", free=True, duplicate=False):
    price = "Free" if free else "£0.99"
    message = {"success":"Gift successfully claimed", "already":"Already claimed",
               "uncertain":"Please wait", "restricted":"Access restricted"}[outcome]
    script = (
        "this.closest('section').querySelector('output').textContent="
        + repr(message) + "; this.disabled=true;"
    )
    if outcome == "restricted":
        script += "this.closest('section').querySelector('output').setAttribute('role','alert');"
    card = (
        '<section aria-label="DAILY GIFT"><h2>DAILY GIFT</h2>'
        '<p>Limit: 1 /day</p><p>'+price+'</p>'
        '<p data-testid="reward">'+html.escape(reward)+'</p>'
        '<button onclick="'+html.escape(script,quote=True)+'">CLAIM GIFT</button>'
        '<output></output></section>'
    )
    page.set_content(card + (card if duplicate else "") +
        '<section aria-label="SEASONAL GIFT"><button onclick="window.otherClicked=true">CLAIM GIFT</button></section>')

def main():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(service_workers="block")
        context.route("**/*", lambda route: route.abort())
        page = context.new_page()
        try:
            for tier in TIERS:
                fixture(page,reward=tier)
                assert collect_fixture(page) == Result("claimed",tier)
                assert collect_fixture(page).status == "unconfirmed"
                assert page.evaluate("Boolean(window.otherClicked)") is False
            for outcome, expected in (("already","already"),("uncertain","unconfirmed"),("restricted","restricted")):
                fixture(page,outcome=outcome)
                assert collect_fixture(page).status == expected
            for config in ({"free":False},{"duplicate":True},{"reward":"Unknown"}):
                fixture(page,**config)
                assert collect_fixture(page).status == "unconfirmed"
                assert page.get_by_role("button",name="CLAIM GIFT").first.is_enabled()
            fixture(page)
            page.get_by_role("region",name="DAILY GIFT",exact=True).locator("output").evaluate("(e)=>e.textContent='Already claimed'")
            assert collect_fixture(page).status == "already"
            assert page.get_by_role("region",name="DAILY GIFT",exact=True).get_by_role("button").is_enabled()
            fixture(page)
            page.set_content('<div role="alert">Access restricted</div>')
            assert collect_fixture(page).status == "restricted"
            print("Offline claim scenarios passed: all tiers, already claimed, ambiguous result, restriction, duplicate target, non-free and unknown reward. No store requests.")
        finally:
            context.close()
            browser.close()

if __name__ == "__main__":
    main()
