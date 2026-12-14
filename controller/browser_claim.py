"""Guarded, manually initiated browser claim for an authorized store integration.

No API replay, stealth, CAPTCHA handling, alternate hosts, payment or retry.
The live UI contract is deliberately fail-closed until verified.
"""
import argparse
import os
import re
from urllib.parse import urlsplit
from pathlib import Path

from playwright.sync_api import sync_playwright, Error

STORE = "https://store.callofdutymobile.com/en-gb/codm"
HOST = "store.callofdutymobile.com"
PLAYER_LABEL = re.compile(r"^(?:enter (?:your )?)?(?:call of duty(?:: mobile)? )?player id$", re.I)
ACCOUNT_HEADING = re.compile(r"^ENTER YOUR COD:M ACCOUNT$", re.I)
KNOWN_PLAYER = 'input[placeholder="Enter your Player ID" i]'
ACCOUNT_INPUT = 'input:not([type]), input[type="text"], input[type="tel"], input[type="number"], input[type="search"]'
MASKED_ID = re.compile(r"\bPlayer ID\s*:\s*\*{2,}[A-Za-z0-9_-]+", re.I)
PROFILE_LEVEL = re.compile(r"\bLevel\s+\d+\b", re.I)
PROFILE_RANK = re.compile(r"\bMP\s+Rank\s*:", re.I)
REWARD = re.compile(r"\b(?:\d+\s*[x×]\s*)?(Epic|Legendary|Mythic) Secret Cache\b", re.I)
LIMIT = re.compile(r"^Limit:\s*1\s*/\s*day$", re.I)
PRICE = re.compile(r"[£€$]\s*\d|\b(?:buy now|checkout|payment method|cod points|CP)\b", re.I)
VERIFIED = re.compile(r"^(?:player(?: id)?|account) (?:is )?verified$", re.I)
SUCCESS = re.compile(r"^(?:gift successfully claimed|daily gift successfully claimed|reward successfully claimed)$", re.I)
ALREADY = re.compile(r"^(?:already claimed|daily gift already claimed|you have already claimed (?:this|your daily) gift)$", re.I)
BLOCKED = re.compile(r"^(?:access denied|access restricted|verify (?:that )?you are human|captcha required|too many requests|please complete (?:the )?captcha)$", re.I)

class Stop(Exception):
    pass

def visible(loc):
    return [loc.nth(i) for i in range(loc.count()) if loc.nth(i).is_visible()]

def exactly(loc):
    matches = visible(loc)
    if len(matches) != 1:
        raise Stop("unconfirmed")
    return matches[0]

def check(page, restrictions, offline=False):
    if restrictions:
        raise Stop("restricted")
    if not offline and (urlsplit(page.url).scheme != "https" or urlsplit(page.url).hostname != HOST):
        raise Stop("unexpected_destination")
    if visible(page.get_by_text(BLOCKED)):
        raise Stop("restricted")
    if visible(page.locator('iframe[title*="challenge" i], iframe[title*="captcha" i], input[name="captcha"]')):
        raise Stop("restricted")

def daily_card(page):
    label = exactly(page.get_by_text("DAILY GIFT", exact=True))
    card = label
    for _ in range(10):
        card = card.locator("..")
        if visible(card.get_by_text(LIMIT)):
            if len(visible(card.get_by_text("DAILY GIFT", exact=True))) != 1:
                raise Stop("unconfirmed")
            # Never act on a card that includes payment controls or currency prices.
            text = card.inner_text(timeout=2000)
            if PRICE.search(text):
                raise Stop("unconfirmed")
            tiers = REWARD.findall(text)
            if len(tiers) != 1:
                raise Stop("unconfirmed")
            return card, tiers[0].title() + " Secret Cache"
    raise Stop("unconfirmed")

def editable_inputs(scope):
    return [f for f in visible(scope.locator(ACCOUNT_INPUT)) if f.is_editable()]

def account_scope(page):
    headings = visible(page.get_by_text(ACCOUNT_HEADING))
    if len(headings) != 1:
        return None, None
    section = headings[0]
    for _ in range(6):
        section = section.locator("..")
        if section.evaluate("(e) => ['BODY','HTML'].includes(e.tagName)"):
            break
        fields = editable_inputs(section)
        if len(fields) > 1:
            raise Stop("account_form_unverified")
        if len(fields) == 1:
            return fields[0], section
    return None, None

def player_field(page):
    # Public diagnostics confirmed a stable placeholder but changing id/name.
    known = page.locator(KNOWN_PLAYER)
    if known.count():
        fields = visible(known)
        if len(fields) != 1 or not fields[0].is_editable():
            raise Stop("account_form_unverified")
        if (fields[0].get_attribute("type") or "text").lower() != "text":
            raise Stop("account_form_unverified")
        return fields[0]
    # An old technical identifier with a changed label is not a safe fallback.
    if page.locator('input#userid[name="userid"]').count():
        raise Stop("account_form_unverified")
    field, _ = account_scope(page)
    if field is not None:
        return field
    fields = visible(page.get_by_role("textbox", name=PLAYER_LABEL))
    if not fields:
        fields = visible(page.get_by_placeholder(PLAYER_LABEL))
    if len(fields) != 1 or not fields[0].is_editable():
        raise Stop("account_form_unverified")
    if (fields[0].get_attribute("type") or "").lower() == "password":
        raise Stop("account_form_unverified")
    return fields[0]

def profile_visible(page):
    field, section = account_scope(page)
    if field is None:
        return bool(visible(page.get_by_text(VERIFIED)))
    for _ in range(5):
        if section.evaluate("(e) => ['BODY','HTML'].includes(e.tagName)"):
            break
        if len(editable_inputs(section)) != 1:
            break
        if len(visible(section.get_by_text(ACCOUNT_HEADING))) != 1:
            break
        if visible(section.get_by_text("CHOOSE A PRODUCT", exact=True)):
            break
        text = section.inner_text(timeout=2000)
        if MASKED_ID.search(text) and PROFILE_LEVEL.search(text) and PROFILE_RANK.search(text):
            return True
        section = section.locator("..")
    return False

def account_diagnostic(page, player_id, stage):
    # Only fixed labels, counts and booleans leave the browser. Never print text,
    # input values, profile identifiers, network bodies or account screenshots.
    body = page.locator("body").inner_text(timeout=3000)
    fields = visible(page.locator(KNOWN_PLAYER))
    facts = {
        "player_field_count": len(fields),
        "field_matches_input": len(fields) == 1 and fields[0].input_value() == player_id,
        "field_empty": len(fields) == 1 and not fields[0].input_value(),
        "field_editable": len(fields) == 1 and fields[0].is_editable(),
        "field_invalid": len(fields) == 1 and fields[0].get_attribute("aria-invalid") == "true",
        "account_heading_exact": bool(visible(page.get_by_text(ACCOUNT_HEADING))),
        "masked_id_marker": bool(MASKED_ID.search(body)),
        "player_id_mask_marker": bool(re.search(r"\bPlayer\s*ID\s*:?\s*[*•●]{2,}", body, re.I)),
        "level_marker": bool(PROFILE_LEVEL.search(body)),
        "rank_marker": bool(PROFILE_RANK.search(body)),
        "verified_marker": bool(visible(page.get_by_text(VERIFIED))),
        "invalid_id_message": bool(re.search(r"\b(?:invalid|incorrect|unknown)\s+(?:player\s*id|user\s*id|account)|(?:player\s*id|account|player)\s+(?:is\s+)?(?:invalid|not found|does not exist)\b", body, re.I)),
        "region_error_marker": bool(re.search(r"\b(?:region|country)\s+(?:mismatch|not supported|is not supported)|not available in your (?:region|country)\b", body, re.I)),
        "generic_error_marker": bool(re.search(r"\bsomething went wrong|unable to (?:verify|validate)|please (?:try again|enter a valid)|verification failed\b", body, re.I)),
        "visible_alert_count": len(visible(page.get_by_role("alert"))),
        "visible_dialog_count": len(visible(page.get_by_role("dialog"))),
    }
    for label in ("Confirm", "Verify", "Continue", "Submit", "OK", "Log in", "Sign in", "Change", "Edit"):
        facts["button_" + label.lower().replace(" ", "_")] = len(visible(page.get_by_role("button", name=label, exact=True)))
    for name, value in facts.items():
        print("Account diagnostic " + stage + ": " + name + "=" + str(value), flush=True)

def enter_player_id(page, field, restrictions, player_id, input_mode, offline=False):
    check(page, restrictions, offline)
    if input_mode not in ("fill", "typing"):
        raise Stop("input_mode_invalid")
    if field.input_value():
        raise Stop("account_form_unverified")
    if input_mode == "fill":
        # Paste-like insertion through the standard browser input interface.
        field.fill(player_id)
    else:
        # Ordinary keyboard input, to support forms listening to key events.
        # No stealth, random timing, or retries on access restrictions.
        field.focus()
        for char in player_id:
            check(page, restrictions, offline)
            field.press_sequentially(char)
    check(page, restrictions, offline)
    if field.input_value() != player_id:
        raise Stop("account_form_unverified")

def collect(page, restrictions, player_id, offline=False, account_only=False, input_mode="fill"):
    check(page, restrictions, offline)
    card, reward = daily_card(page)
    # Fresh contexts cannot infer account-specific eligibility from a public card.
    # Wait for the observed account form to finish rendering, not just the gift.
    if not offline:
        try:
            page.locator(KNOWN_PLAYER).wait_for(state="visible", timeout=12000)
        except Error:
            check(page, restrictions, offline)
            raise Stop("account_form_unverified")
    check(page, restrictions, offline)
    field = player_field(page)
    # Fresh browser context must not already display a verified profile.
    if profile_visible(page):
        raise Stop("account_confirmation_unverified")
    if account_only:
        account_diagnostic(page, player_id, "before")
    enter_player_id(page, field, restrictions, player_id, input_mode, offline)
    if not offline:
        print("Stage: input mode=" + input_mode, flush=True)
        print("Stage: account ID entered (value not logged)", flush=True)
    # Submit the observed account field by a normal keyboard interaction once.
    field.press("Enter")
    if not offline:
        print("Stage: Enter pressed to confirm account", flush=True)
    profile_confirmed = False
    for _ in range(24):
        check(page, restrictions, offline)
        try:
            profile_confirmed = profile_visible(page)
        except Stop as e:
            if not account_only or str(e) != "account_form_unverified":
                raise
            profile_confirmed = False
        if profile_confirmed:
            break
        page.wait_for_timeout(500)
    check(page, restrictions, offline)
    if account_only:
        account_diagnostic(page, player_id, "after")
        print("Account diagnostic: existing profile check passed=" + str(profile_confirmed), flush=True)
        print("Account diagnostic complete. No gift requested.", flush=True)
        return "account_diagnostic_complete", ""
    if not profile_confirmed:
        if not offline:
            account_diagnostic(page, player_id, "after")
        raise Stop("account_confirmation_unverified")
    if player_field(page).input_value() != player_id:
        raise Stop("account_confirmation_unverified")
    if not offline:
        print("Stage: account confirmation verified", flush=True)
    card, reward = daily_card(page)
    if visible(card.get_by_text(ALREADY)):
        return "already", ""
    button = exactly(card.get_by_text("CLAIM GIFT", exact=True))
    if not button.is_enabled():
        raise Stop("unconfirmed")
    check(page, restrictions, offline)
    # Exactly one user-facing claim interaction. No second confirmation or retry.
    if not offline:
        print("Stage: requesting one free daily gift", flush=True)
    button.click(timeout=5000)
    for _ in range(30):
        check(page, restrictions, offline)
        if visible(page.get_by_text(ALREADY)):
            return "already", ""
        if visible(page.get_by_text(SUCCESS)):
            return "claimed", reward
        page.wait_for_timeout(500)
    raise Stop("unconfirmed")

def live(probe=False, account_only=False, input_mode="fill"):
    if os.environ.get("CODM_BROWSER_CLAIM_ALLOWED") != "true" or (not probe and os.environ.get("MANUAL_CLAIM") != "true"):
        raise Stop("authorization_required")
    player_id = os.environ.get("CODM_USERNAME", "").strip()
    if not probe and not re.fullmatch(r"[A-Za-z0-9_-]{4,100}", player_id):
        raise Stop("account_configuration_invalid")
    if not probe and os.environ.get("CODM_COUNTRY") != "GB":
        raise Stop("country_configuration_invalid")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width":1280,"height":900})
        page = context.new_page()
        restrictions = []
        def observe(response):
            host = urlsplit(response.url).hostname or ""
            if (host == HOST or host.endswith(".codashop.com")) and response.status in (401,403,429):
                restrictions.append(response.status)
        page.on("response", observe)
        try:
            response = page.goto(STORE, wait_until="domcontentloaded", timeout=30000)
            if not response or response.status >= 400:
                raise Stop("restricted" if response and response.status in (401,403,429) else "unconfirmed")
            page.get_by_text("DAILY GIFT",exact=True).first.wait_for(state="visible",timeout=12000)
            check(page, restrictions)
            print("Stage: public store loaded", flush=True)
            page.wait_for_timeout(2500)
            check(page, restrictions)
            print("Stage: UK label visible:", bool(visible(page.get_by_text("United Kingdom", exact=True))), flush=True)
            if not visible(page.get_by_text("United Kingdom", exact=True)):
                raise Stop("region_unconfirmed")
            known = page.locator(KNOWN_PLAYER)
            try:
                known.wait_for(state="visible", timeout=12000)
            except Error:
                check(page, restrictions)
                print("Stage: account input wait failed; placeholder matches:", page.locator(KNOWN_PLAYER).count(), flush=True)
                raise Stop("account_form_unverified")
            check(page, restrictions)
            print("Stage: observed input matches:", known.count(), flush=True)
            if known.count() == 1:
                print("Stage: explicit type attribute present:", known.get_attribute("type") is not None, flush=True)
                print("Stage: expected placeholder:", (known.get_attribute("placeholder") or "").strip().lower() == "enter your player id", flush=True)
                print("Stage: field editable:", known.is_editable(), flush=True)
            player_field(page)
            print("Stage: account field verified", flush=True)
            daily_card(page)
            print("Stage: free gift card verified", flush=True)
            if probe:
                print("Public probe complete. No account data entered and no gift requested.", flush=True)
                return "probe_ok", ""
            return collect(page, restrictions, player_id, account_only=account_only, input_mode=input_mode)
        finally:
            # Only the public probe runs without any account data. Never publish
            # a screenshot from a real account session or a restricted page.
            if probe and not restrictions:
                try:
                    check(page, restrictions)
                    print("Public diagnostic: frames:", len(page.frames), flush=True)
                    for label in ("ENTER YOUR COD:M ACCOUNT", "Player ID", "United Kingdom", "Log in", "Sign in", "DAILY GIFT", "Accept all", "Accept cookies", "Select your region"):
                        print("Public label:", label, len(visible(page.get_by_text(label, exact=True))), flush=True)
                    for i, field in enumerate(visible(page.locator("input, textarea, [contenteditable=true]"))[:20]):
                        print("Public field:", i, "userid id:", field.get_attribute("id") == "userid", "userid name:", field.get_attribute("name") == "userid", "expected placeholder:", (field.get_attribute("placeholder") or "").strip().lower() == "enter your player id", "editable:", field.is_editable(), flush=True)
                    Path("store-ui").mkdir(exist_ok=True)
                    page.screenshot(path="store-ui/same-browser.png", full_page=True, mask=[page.locator("input, textarea, [contenteditable=true], iframe")], timeout=15000)
                    print("Public diagnostic screenshot saved.", flush=True)
                except (Error, Stop):
                    print("Screenshot unavailable; no retry.", flush=True)
            context.close()
            browser.close()

def self_test():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(service_workers="block")
        context.route("**/*", lambda route: route.abort())
        page = context.new_page()
        template = """<label>Player ID<input onkeydown="if(event.key==='Enter')document.querySelector('#verified').textContent='Player ID verified'"></label>
        <p id="verified"></p><section><h2>DAILY GIFT</h2><p>2× Legendary Secret Cache</p><p>Limit: 1 /day</p>
        <button onclick="window.claims=(window.claims||0)+1;document.querySelector('#result').textContent='Gift successfully claimed'">CLAIM GIFT</button>
        <p id="result"></p></section><section><h2>SEASONAL GIFT</h2><button onclick="window.wrong=true">CLAIM GIFT</button></section>"""
        try:
            page.set_content(template)
            assert collect(page, [], "TESTPLAYER", True) == ("claimed","Legendary Secret Cache")
            assert page.evaluate("window.claims") == 1
            assert page.evaluate("Boolean(window.wrong)") is False
            page.set_content(template.replace("2× Legendary Secret Cache","2× Legendary Secret Cache £0.99"))
            try:
                collect(page, [], "TESTPLAYER", True)
                raise AssertionError("Paid card accepted")
            except Stop as e:
                assert str(e) == "unconfirmed"
            page.set_content(template)
            try:
                collect(page, [403], "TESTPLAYER", True)
                raise AssertionError("Restricted response accepted")
            except Stop as e:
                assert str(e) == "restricted"
            page.set_content(template.replace("Gift successfully claimed","Already claimed"))
            assert collect(page, [], "TESTPLAYER", True) == ("already","")
            page.set_content(template.replace("Player ID","Unknown field"))
            try:
                collect(page, [], "TESTPLAYER", True)
                raise AssertionError("Unknown account form accepted")
            except Stop as e:
                assert str(e) == "account_form_unverified"
            # Match the actual visible storefront account layout, using only synthetic identifiers.
            actual_layout = template.replace(
                """<label>Player ID<input onkeydown="if(event.key==='Enter')document.querySelector('#verified').textContent='Player ID verified'"></label>
        <p id="verified"></p>""",
                """<section><h2>ENTER YOUR COD:M ACCOUNT</h2><div><input type="text" onkeydown="if(event.key==='Enter')document.querySelector('#profile').hidden=false"></div>
                <div id="profile" hidden>Test Player (Player ID:***ABC)<br>Level 308 MP Rank: Grand Master II</div></section>"""
            )
            page.set_content(actual_layout)
            assert collect(page, [], "TESTPLAYER", True) == ("claimed","Legendary Secret Cache")
            page.set_content(actual_layout.replace('<div><input type="text"', '<div><input><input type="text"'))
            try:
                collect(page, [], "TESTPLAYER", True)
                raise AssertionError("Ambiguous account fields accepted")
            except Stop as e:
                assert str(e) == "account_form_unverified"
            desktop_layout = template.replace(
                '<label>Player ID<input ',
                '<label>Account<input id="userid" name="userid" type="text" placeholder="Enter your Player ID" '
            ).replace('<p id="verified"></p>', '<input type="text" placeholder="Search"><p id="verified"></p>')
            page.set_content(desktop_layout)
            assert collect(page, [], "TESTPLAYER", True) == ("claimed","Legendary Secret Cache")
            page.set_content(desktop_layout.replace('Enter your Player ID', 'Enter payment details'))
            try:
                collect(page, [], "TESTPLAYER", True)
                raise AssertionError("Unexpected account input accepted")
            except Stop as e:
                assert str(e) == "account_form_unverified"
            # HTML input type defaults to text even when the attribute is absent.
            page.set_content(desktop_layout.replace(' type="text" placeholder="Enter your Player ID"', ' placeholder="Enter your Player ID"'))
            assert collect(page, [], "TESTPLAYER", True) == ("claimed","Legendary Secret Cache")
            page.set_content(desktop_layout.replace('type="text" placeholder="Enter your Player ID"', 'type="password" placeholder="Enter your Player ID"'))
            try:
                collect(page, [], "TESTPLAYER", True)
                raise AssertionError("Password field accepted")
            except Stop as e:
                assert str(e) == "account_form_unverified"
            # Actual diagnostic: exact placeholder remains when id/name differ.
            changed_id = desktop_layout.replace('id="userid" name="userid"', 'id="different-id" name="different-name"')
            page.set_content(changed_id)
            assert collect(page, [], "TESTPLAYER", True) == ("claimed","Legendary Secret Cache")
            page.set_content(changed_id.replace('<input type="text" placeholder="Search">', '<input type="text" placeholder="Enter your Player ID">'))
            try:
                collect(page, [], "TESTPLAYER", True)
                raise AssertionError("Ambiguous placeholder accepted")
            except Stop as e:
                assert str(e) == "account_form_unverified"
            # An Enter key with no verification must never trigger a gift.
            page.set_content(desktop_layout.replace("event.key==='Enter'", "event.key==='Escape'"))
            try:
                collect(page, [], "TESTPLAYER", True)
                raise AssertionError("Unverified account accepted")
            except Stop as e:
                assert str(e) == "account_confirmation_unverified"
            assert not page.locator("#result").inner_text()
            # Account-only diagnostic must never click a reward even when verified.
            page.set_content(desktop_layout)
            assert collect(page, [], "TESTPLAYER", True, account_only=True) == ("account_diagnostic_complete","")
            assert not page.locator("#result").inner_text()
            # Both input methods must remain diagnostic-only if selected.
            page.set_content(desktop_layout)
            assert collect(page, [], "TESTPLAYER", True, account_only=True, input_mode="typing") == ("account_diagnostic_complete","")
            assert not page.locator("#result").inner_text()
            # Keyboard event compatibility, tested without any external requests.
            page.set_content('<input placeholder="Enter your Player ID" onkeydown="window.keys=(window.keys||0)+1">')
            enter_player_id(page, player_field(page), [], "TESTPLAYER", "typing", True)
            assert page.evaluate("window.keys") == len("TESTPLAYER")
            page.set_content('<input placeholder="Enter your Player ID" onkeydown="window.keys=(window.keys||0)+1">')
            page.evaluate("window.keys=0")
            enter_player_id(page, player_field(page), [], "TESTPLAYER", "fill", True)
            assert page.evaluate("window.keys") == 0
            print("Offline guarded browser adapter tests passed. No store requests.")
        finally:
            context.close()
            browser.close()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--account-diagnostic", action="store_true")
    parser.add_argument("--input-mode", choices=("fill", "typing"), default="fill")
    args = parser.parse_args()
    if sum((args.live, args.probe, args.account_diagnostic)) > 1:
        parser.error("Select a single mode")
    if not args.live and not args.probe and not args.account_diagnostic:
        self_test()
        return 0
    status, reward = "unconfirmed", ""
    try:
        status, reward = live(probe=args.probe, account_only=args.account_diagnostic, input_mode=args.input_mode)
    except Stop as e:
        status = str(e)
    except Exception:
        # Never log browser error details, page contents, credentials or account IDs.
        status = "unconfirmed"
    print("Browser result: " + status)
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as f:
            f.write("status=" + status + "\nreward_name=" + reward + "\n")
    return 0 if status in ("claimed","already","probe_ok","account_diagnostic_complete") else 1

if __name__ == "__main__":
    raise SystemExit(main())
