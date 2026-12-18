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
DAILY_TEXT = re.compile(r"^\s*DAILY\s+GIFT\s*$", re.I)
CLAIM_TEXT = re.compile(r"^\s*CLAIM\s+GIFT\s*$", re.I)
CONFIRM_GIFT_TEXT = re.compile(r"^You are about to claim your Gift[.!]?$", re.I)
CLAIMED_TEXT = re.compile(r"^\s*(?:[✓✔✅]\s*)?CLAIMED(?:\s*[✓✔✅])?\s*$", re.I)
REFRESH_TEXT = re.compile(r"^\s*Refreshes:\s*\d+\s*[dhms](?:\s*\d+\s*[dhms])*\s*$", re.I)
LIMIT = re.compile(r"^Limit:\s*1\s*/\s*day$", re.I)
PRICE = re.compile(r"[£€$]\s*\d|\b(?:buy now|checkout|payment method|cod points|CP)\b", re.I)
VERIFIED = re.compile(r"^(?:player(?: id)?|account) (?:is )?verified$", re.I)
SUCCESS = re.compile(r"^(?:gift successfully claimed|daily gift successfully claimed|reward successfully claimed)$", re.I)
ALREADY = re.compile(r"^(?:already claimed|daily gift already claimed|you have already claimed (?:this|your daily) gift)$", re.I)
BLOCKED = re.compile(r"^(?:access denied|access restricted|verify (?:that )?you are human|captcha required|too many requests|please complete (?:the )?captcha)$", re.I)

AGE_QUESTION = re.compile(r"^(?:Are you (?:at least )?18(?: years old)?(?: or older| and above)?|Are you over 18(?: years old)?|Are you 18\+|Have you reached the age of 18|(?:Please )?confirm (?:that )?you are (?:at least )?18(?: years old)?(?: or older)?|Вам (?:уже )?исполнилось 18 лет|Вам есть 18 лет|Вам (?:вже )?виповнилося 18 років)\s*[?.]?$", re.I)
AGE_YES = re.compile(r"^(?:Yes|Yes,? I am|Yes,? I am (?:at least )?18(?: years old)?(?: or older)?|I am (?:at least )?18(?: years old)?(?: or older)?|Да|Так|Да,? мне есть 18 лет|Так,? мені є 18 років)[.!]?$", re.I)
AGE_NO = re.compile(r"^(?:No|No,? I am not|No,? I am under 18|Нет|Ні)[.!]?$", re.I)
AGE_HINT = re.compile(r"(?:age verification|verify your age|confirm your age|are you.{0,35}\b18\b|you must be.{0,25}\b18\b|вам.{0,30}\b18\b)", re.I)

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

def age_prompt_present(page):
    if visible(page.get_by_text(AGE_QUESTION)):
        return True
    for dialog in visible(page.get_by_role("dialog")):
        if AGE_HINT.search(dialog.inner_text(timeout=2000)):
            return True
    return False

def age_public_diagnostic(page, restrictions, offline=False):
    """Inspect the public age dialog before entering any account identifier."""
    import json
    check(page, restrictions, offline)
    candidates = []
    for dialog in visible(page.get_by_role("dialog")):
        if AGE_HINT.search(dialog.inner_text(timeout=2000)) or visible(dialog.get_by_text(AGE_QUESTION)):
            candidates.append(dialog)
    if not candidates:
        questions = visible(page.get_by_text(AGE_QUESTION))
        if len(questions) == 1:
            scope = questions[0]
            for _ in range(7):
                if scope.evaluate("e => ['BODY','HTML'].includes(e.tagName)"):
                    break
                if visible(scope.get_by_role("button")):
                    candidates.append(scope)
                    break
                scope = scope.locator("..")
    print("Age public diagnostic: matching containers=" + str(len(candidates)), flush=True)
    if len(candidates) != 1:
        return
    scope = candidates[0]
    # Only inspect public dialogue text; never read values, attributes, links,
    # account content, cookies, screenshots or arbitrary page text.
    def safe_label(text):
        text = " ".join(text.split())
        text = re.sub(r"https?://\S+|[\w.+-]+@[\w.-]+\.\w+|\b\d{5,}\b", "[redacted]", text)
        return text[:400]
    text = safe_label(scope.inner_text(timeout=2000))
    print("Age public diagnostic: dialog text=" + json.dumps(text, ensure_ascii=True), flush=True)
    for role in ("button", "link", "checkbox", "radio"):
        controls = visible(scope.get_by_role(role))
        print("Age public diagnostic: " + role + " count=" + str(len(controls)), flush=True)
        for control in controls[:6]:
            label = safe_label(control.inner_text(timeout=1000))
            print("Age public diagnostic: " + role + " label=" + json.dumps(label, ensure_ascii=True)
                  + " enabled=" + str(control.is_enabled()), flush=True)
    print("Age public diagnostic: text input count=" + str(len(visible(scope.locator('input:not([type]),input[type="text"],input[type="date"],input[type="number"]')))), flush=True)

def confirm_adult_prompt(page, restrictions, authorized=False, offline=False):
    # A truthful answer through the ordinary visible UI, never a cookie or DOM
    # modification. Only manual runs with an explicit adult attestation opt in.
    check(page, restrictions, offline)
    questions = visible(page.get_by_text(AGE_QUESTION))
    if not age_prompt_present(page):
        print("Age gate: not detected", flush=True)
        return False
    print("Age gate: detected", flush=True)
    # Called only before the account field is populated.
    age_public_diagnostic(page, restrictions, offline)
    if not authorized:
        raise Stop("age_confirmation_required")
    if len(questions) != 1:
        raise Stop("age_prompt_unrecognized")
    scope = questions[0]
    for _ in range(7):
        if scope.evaluate("e => ['BODY','HTML'].includes(e.tagName)"):
            break
        yes = visible(scope.get_by_role("button", name=AGE_YES))
        no = visible(scope.get_by_role("button", name=AGE_NO))
        controls = visible(scope.get_by_role("button"))
        # Observed in live public runs 44–46: the store uses a single
        # affirmative button, not a Yes/No pair. Match the entire known prompt.
        single_affirmative = (
            len(yes) == 1 and len(no) == 0 and len(controls) == 1
            and " ".join(scope.inner_text(timeout=2000).split()).casefold()
                == "are you over 18 years old? we take privacy seriously and need this information to comply with local regulations. yes, i am."
            and " ".join(yes[0].inner_text(timeout=2000).split()).casefold() == "yes, i am."
            and not visible(scope.locator("input, select, textarea"))
            and not visible(scope.get_by_role("link"))
        )
        paired_affirmative = len(yes) == 1 and len(no) == 1 and len(controls) == 2
        if paired_affirmative or single_affirmative:
            if not yes[0].is_enabled() or (paired_affirmative and not no[0].is_enabled()):
                raise Stop("age_prompt_unrecognized")
            check(page, restrictions, offline)
            yes[0].click(timeout=4000)
            for _ in range(12):
                check(page, restrictions, offline)
                if not age_prompt_present(page):
                    print("Age gate: confirmed via visible affirmative button", flush=True)
                    return True
                page.wait_for_timeout(250)
            raise Stop("age_confirmation_unconfirmed")
        if len(controls) > 2:
            break
        scope = scope.locator("..")
    raise Stop("age_prompt_unrecognized")

def daily_card(page):
    label = exactly(page.get_by_text(DAILY_TEXT))
    card = label
    for _ in range(10):
        card = card.locator("..")
        if card.evaluate("e => ['BODY','HTML','MAIN'].includes(e.tagName)"):
            break
        if visible(card.get_by_text(LIMIT)):
            if len(visible(card.get_by_text(DAILY_TEXT))) != 1 or len(visible(card.get_by_text(LIMIT))) != 1:
                raise Stop("unconfirmed")
            # Never act on a card that includes payment controls or currency prices.
            text = card.inner_text(timeout=2000)
            if PRICE.search(text):
                raise Stop("unconfirmed")
            tiers = REWARD.findall(text)
            reward = tiers[0].title() + " Secret Cache" if len(set(t.lower() for t in tiers)) == 1 else "Daily Gift"
            return card, reward
    raise Stop("unconfirmed")

def daily_claimed_state(page, expected_reward=None):
    """Recognize an already-claimed daily gift before any action."""
    if visible(page.get_by_text(CONFIRM_GIFT_TEXT)):
        return False
    titles = visible(page.get_by_text(DAILY_TEXT))
    if len(titles) != 1:
        return False
    scope = titles[0]
    for _ in range(10):
        scope = scope.locator("..")
        if scope.evaluate("e => ['BODY','HTML','MAIN'].includes(e.tagName)"):
            break
        text = scope.inner_text(timeout=2000)
        if (len(visible(scope.get_by_text(DAILY_TEXT))) != 1 or PRICE.search(text)
                or visible(scope.get_by_text(re.compile(r"^(?:SEASONAL GIFT|CHOOSE A PRODUCT|ENTER YOUR COD:M ACCOUNT)$", re.I)))):
            return False
        markers = visible(scope.get_by_text(CLAIMED_TEXT))
        actions = visible(scope.get_by_text(CLAIM_TEXT))
        # One exact CLAIMED label suffices; the timer is optional.
        if markers:
            if any(gift_label_enabled(a) for a in actions):
                return False
            tiers = {x.title() + " Secret Cache" for x in REWARD.findall(text)}
            if len(tiers) > 1 or (expected_reward and expected_reward != "Daily Gift"
                    and expected_reward.endswith(" Secret Cache") and tiers and tiers != {re.sub(r"^\d+×\s*", "", expected_reward)}):
                return False
            return True
    return False

def claimed_after_action(page, original_card, reward):
    """Recognize CLAIMED in the gift we actually selected, even if its title disappears."""
    if visible(page.get_by_text(CONFIRM_GIFT_TEXT)):
        return False
    if original_card is not None:
        # Preserve the actual verified wrapper across in-place rendering.
        # Do not treat a CLAIMED label on an unrelated seasonal gift as success.
        found = original_card.evaluate("""root => {
            if (!root.isConnected) return false;
            const elements = [root, ...root.querySelectorAll('*')];
            const visible = e => e.getClientRects().length > 0 &&
                getComputedStyle(e).visibility === 'visible' &&
                getComputedStyle(e).display !== 'none';
            const text = e => (e.innerText || '').replace(/\\s+/g,' ').trim();
            const status = elements.some(e => visible(e) && /^claimed$/i.test(text(e)));
            const active = elements.some(e => visible(e) && /^claim gift$/i.test(text(e)) &&
                !e.closest('[disabled],[aria-disabled="true"],[inert]') &&
                getComputedStyle(e).pointerEvents !== 'none' &&
                (e.closest('button,[role="button"],a,input') || getComputedStyle(e).cursor === 'pointer'));
            return status && !active;
        }""")
        if found:
            return True
    # If the entire wrapper was replaced, match the current daily card instead.
    return daily_claimed_state(page, reward)

def claimed_snapshot(page):
    """Read only visible status labels; never log page contents or account data."""
    counts = {"total": 0, "eligible": 0, "other": 0}
    for marker in visible(page.get_by_text(CLAIMED_TEXT)):
        counts["total"] += 1
        # Inspect the nearest identifiable gift group, not the whole page.
        other = marker.evaluate("""e => {
            const otherGift = /^(?:SEASONAL GIFT|EVENT GIFT|ONE[- ]TIME GIFT|SPECIAL GIFT|PROMOTIONAL GIFT)$/i;
            const daily = /^DAILY GIFT$/i;
            for (let root=e.parentElement, n=0; root && n<8; root=root.parentElement,n++) {
                if (['BODY','HTML','MAIN'].includes(root.tagName)) break;
                const lines=(root.innerText||'').split(/\\n/).map(x=>x.trim()).filter(Boolean);
                const hasOther=lines.some(x=>otherGift.test(x));
                const hasDaily=lines.some(x=>daily.test(x));
                if (hasOther && !hasDaily) return true;
                if (hasDaily) return false;
            }
            return false;
        }""")
        counts["other" if other else "eligible"] += 1
    return counts

def report_claimed_snapshot(stage, counts, modal_open):
    print("Gift result diagnostic: " + stage
          + " visible_claimed=" + str(counts["total"])
          + " eligible_claimed=" + str(counts["eligible"])
          + " other_gift_claimed=" + str(counts["other"])
          + " confirmation_open=" + str(modal_open), flush=True)

def new_claimed_visible(before, after, modal_open):
    # A previously present CLAIMED cannot verify a new collection.
    # Require an increase in both visible labels and non-seasonal candidates.
    return (not modal_open and after["total"] > before["total"]
            and after["eligible"] > before["eligible"])

def gift_overlay_anchor(card):
    # Keep document coordinates of the selected gift in case its DOM is replaced.
    return card.evaluate("""e => {
        const r=e.getBoundingClientRect();
        return {x:r.x+scrollX,y:r.y+scrollY,w:r.width,h:r.height};
    }""")

def inspect_claim_overlay(page, card, anchor):
    """Read the claimed status independent of color, font, size or icon type."""
    return page.evaluate("""({card, anchor}) => {
        const status=/^(?:[✓✔✅]\\s*)?CLAIMED(?:\\s*[✓✔✅])?$/i;
        const normalize=s=>(s||'').replace(/\\s+/g,' ').trim().replace(/^["']|["']$/g,'');
        const visible=e=>{
            const r=e.getBoundingClientRect(), c=getComputedStyle(e);
            return r.width>0 && r.height>0 && c.display!=='none' &&
                c.visibility==='visible' && Number(c.opacity)>0;
        };
        const within=e=>{
            if(card?.isConnected && card.contains(e)) return true;
            if(!anchor || anchor.w<=0 || anchor.h<=0) return false;
            const r=e.getBoundingClientRect(), x=r.x+scrollX+r.width/2, y=r.y+scrollY+r.height/2;
            return x>=anchor.x && x<=anchor.x+anchor.w &&
                y>=anchor.y && y<=anchor.y+anchor.h;
        };
        const result={text:0,checkmark:0,graphic_icon:0,verified:false};
        for(const e of document.querySelectorAll('body *')) {
            if(!visible(e) || !within(e)) continue;
            const pseudo=[getComputedStyle(e,'::before'),getComputedStyle(e,'::after')];
            const values=[normalize(e.innerText),normalize(e.getAttribute('aria-label')),
                ...pseudo.map(p=>normalize(p.content))];
            if(!values.some(v=>status.test(v))) continue;
            // A checkmark or timer without CLAIMED is not a success signal.
            if(e.closest('[role="dialog"],[aria-modal="true"]')) continue;
            let excluded=false, hasCheck=false, hasGraphic=false;
            for(let p=e,n=0;p&&n<7;p=p.parentElement,n++){
                if(['BODY','HTML','MAIN'].includes(p.tagName)) break;
                if(!within(p)) break;
                const lines=(p.innerText||'').split(/\\n/).map(x=>x.trim());
                if(lines.some(t=>/^(?:SEASONAL GIFT|EVENT GIFT|ONE[- ]TIME GIFT|SPECIAL GIFT|PROMOTIONAL GIFT)$/i.test(t)) ||
                    /[£€$]\\s*\\d|\\bBUY NOW\\b/i.test(p.innerText||'')) {excluded=true;break;}
                hasCheck ||= /[✓✔✅]/.test(p.innerText||'') ||
                    [...p.querySelectorAll('svg,svg title,[aria-label],img[alt]')].some(v=>
                        /(?:^|[\\s_-])(?:check(?:mark)?|claimed|success|tick)(?:$|[\\s_-])/i.test(
                            [v.getAttribute('aria-label'),v.getAttribute('alt'),v.getAttribute('class'),v.getAttribute('data-icon'),v.tagName.toLowerCase()==='title'?v.textContent:''].filter(Boolean).join(' ')));
                // A drawn SVG path or image may be the tick. Record the presence
                // as diagnostic evidence, without assuming its shape or requiring it.
                hasGraphic ||= [...p.querySelectorAll('svg,img,canvas')].some(visible);
                if(p===card) break;
            }
            if(excluded) continue;
            result.text++;
            if(hasCheck) result.checkmark++;
            if(hasGraphic) result.graphic_icon++;
            result.verified=true;
        }
        return result;
    }""", {"card": card, "anchor": anchor})

def wait_after_final_click(page, restrictions, offline=False):
    # Observe the page for five seconds before checking the claimed state.
    # Offline fixtures need no real-store delay.
    for _ in range(0 if offline else 20):
        check(page, restrictions, offline)
        if age_prompt_present(page):
            raise Stop("age_confirmation_required")
        page.wait_for_timeout(250)
    check(page, restrictions, offline)

def observe_gift_wrapper(candidate, core):
    """Read only fixed UI signals and bounded DOM structure, never account text."""
    # Restrict output to known UI vocabulary. Unknown text stays redacted.
    # A global match is evidence about rendering, not permission to click.
    data = candidate.evaluate("""(root, core) => {
        const visible = e => !!e && e.getClientRects().length > 0 &&
            getComputedStyle(e).visibility !== 'hidden' && getComputedStyle(e).display !== 'none';
        const norm = t => (t || '').replace(/\\s+/g, ' ').trim();
        const tag = e => ['DIV','SPAN','P','BUTTON','A','INPUT','SECTION','ARTICLE','LABEL','H2','H3','IMG','SVG'].includes(e.tagName) ? e.tagName : 'OTHER';
        const role = e => ['button','link','status','alert','presentation','img'].includes(e.getAttribute('role')) ? e.getAttribute('role') : (e.hasAttribute('role') ? 'other' : 'none');
        const known = [
            ['claim_gift', /^claim gift$/i], ['free', /^free(?: gift)?$/i],
            ['zero_price', /^(?:[$£€]\\s*0(?:[.,]00)?|0(?:[.,]00)?\\s*[$£€])$/i],
            ['already_claimed', /^(?:already claimed|daily gift already claimed|claimed)$/i],
            ['timer', /^(?:\\d{1,2}:){1,2}\\d{2}$/],
            ['reset', /^(?:resets? in|time remaining|next reward|next gift|available in)(?:\\s+.*)?$/i],
            ['unavailable', /^(?:unavailable|not available|sold out|out of stock|expired|coming soon|disabled)$/i],
            ['login', /^(?:log in|login|sign in|enter your cod:m account)$/i],
            ['limit', /^limit:\\s*1\\s*\\/\\s*day$/i],
            ['reward', /^(?:\\d+\\s*[x×]\\s*)?(?:epic|legendary|mythic) secret cache$/i]
        ];
        const classify = t => {
            const found = known.find(([_, re]) => re.test(t));
            return found ? found[0] : 'unknown';
        };
        const fragments = [];
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        let n;
        while ((n = walker.nextNode()) && fragments.length < 24) {
            const e = n.parentElement, t = norm(n.textContent);
            if (!e || core.contains(e) || !t || !visible(e) || ['SCRIPT','STYLE'].includes(e.tagName)) continue;
            fragments.push({kind: classify(t), tag: tag(e), length: Math.min(t.length, 500)});
        }
        const labels = [...root.querySelectorAll('*')].filter(e =>
            visible(e) && /^claim gift$/i.test(norm(e.innerText)) &&
            ![...e.children].some(c => /^claim gift$/i.test(norm(c.innerText))));
        const chains = labels.slice(0, 3).map(e => {
            const chain = [];
            for (let x = e; x && root.contains(x) && chain.length < 6; x = x.parentElement) {
                const style = getComputedStyle(x);
                chain.push({tag:tag(x), role:role(x), disabled: x.matches(':disabled'),
                    aria_disabled:x.getAttribute('aria-disabled') === 'true',
                    inert:Boolean(x.closest('[inert]')), tabindex_present:x.hasAttribute('tabindex'),
                    cursor_pointer:style.cursor === 'pointer', pointer_events_none:style.pointerEvents === 'none',
                    native_control:x.matches('button, a, input[type=button], input[type=submit]'),
                    inside_core:core.contains(x)});
            }
            return chain;
        });
        return {outside_fragments:fragments, label_chains:chains,
            native_control_count:[...root.querySelectorAll('button,a,input,select,textarea')].filter(visible).length,
            account_input_count:[...root.querySelectorAll('input')].filter(visible).length};
    }""", core.element_handle(timeout=2000))
    import json
    print("Gift scope observation: " + json.dumps(data, ensure_ascii=True), flush=True)
    return data

def gift_action_scope(page, core):
    """Use the nearest shared wrapper with the daily gift and its visible action."""
    candidate = core
    for depth in range(10):
        if candidate.evaluate("e => ['BODY','HTML','MAIN'].includes(e.tagName)"):
            break
        text = " ".join(candidate.inner_text(timeout=2000).split())
        claims = visible(candidate.get_by_text(CLAIM_TEXT))
        already = visible(candidate.get_by_text(ALREADY))
        safe = (len(visible(candidate.get_by_text(DAILY_TEXT))) == 1
                and len(visible(candidate.get_by_text(LIMIT))) == 1
                and not PRICE.search(text)
                and not visible(candidate.get_by_text(re.compile(r"^(?:CHOOSE A PRODUCT|SEASONAL GIFT|ENTER YOUR COD:M ACCOUNT)$", re.I))))
        print("Gift scope diagnostic: depth=" + str(depth) + " safe_card=" + str(safe)
              + " claim_labels=" + str(len(claims)) + " already_markers=" + str(len(already)), flush=True)
        if not safe:
            raise Stop("gift_action_scope_unsafe")
        if len(claims) + len(already) > 1:
            raise Stop("gift_action_scope_ambiguous")
        if len(claims) + len(already) == 1:
            # Other prose is not a blocker. Unrelated interactive controls are.
            controls = visible(candidate.locator('button, [role="button"], a, input, select, textarea'))
            if depth > 0 and len(controls) > 1:
                raise Stop("gift_action_scope_ambiguous")
            if claims and controls and not claims[0].evaluate(
                "(e, root) => [...root.querySelectorAll('button,[role=button],a,input,select,textarea')].filter(x=>x.getClientRects().length && getComputedStyle(x).visibility !== 'hidden').every(x=>x.contains(e)||e.contains(x))",
                candidate.element_handle(timeout=2000)):
                raise Stop("gift_action_scope_ambiguous")
            return candidate
        candidate = candidate.locator("..")
    raise Stop("gift_action_scope_missing")

def gift_label_enabled(label):
    # Native and custom controls are supported without force clicks.
    return label.is_enabled() and label.evaluate("""e => {
        if (e.closest('[disabled],[aria-disabled="true"],[inert]')) return false;
        const style = getComputedStyle(e);
        if (style.pointerEvents === 'none') return false;
        return Boolean(e.closest('button,[role="button"],a,input[type="button"],input[type="submit"]'))
            || style.cursor === 'pointer';
    }""")

def gift_confirmation(page, expected_reward):
    """Recognize the ordinary confirmation shown in the supplied store screenshot."""
    prompts = visible(page.get_by_text(CONFIRM_GIFT_TEXT))
    if not prompts:
        return None
    if len(prompts) != 1:
        raise Stop("gift_confirmation_ambiguous")
    scope = prompts[0]
    for _ in range(10):
        if scope.evaluate("e => ['BODY','HTML','MAIN'].includes(e.tagName)"):
            break
        titles = visible(scope.get_by_text(DAILY_TEXT))
        labels = visible(scope.get_by_text(CLAIM_TEXT))
        if titles and labels:
            text = scope.inner_text(timeout=2000)
            if len(titles) != 1 or PRICE.search(text) or len(visible(scope.get_by_text(CONFIRM_GIFT_TEXT))) != 1:
                raise Stop("gift_confirmation_unsafe")
            # CLAIM GIFT is both the modal heading and the action. Distinguish
            # by actual interactive semantics, not by DOM tag or global order.
            actions = [x for x in labels if gift_label_enabled(x)]
            if len(actions) != 1:
                raise Stop("gift_confirmation_action_unverified")
            # Reject additional purchase controls or an unexpected second gift.
            if visible(scope.get_by_text(re.compile(r"^(?:SEASONAL GIFT|CHOOSE A PRODUCT|BUY NOW|CHECKOUT)$", re.I))):
                raise Stop("gift_confirmation_unsafe")
            matches = REWARD.findall(text)
            names = {x.title() + " Secret Cache" for x in matches}
            if len(names) > 1:
                raise Stop("gift_confirmation_reward_mismatch")
            reward = next(iter(names), "Daily Gift")
            if expected_reward != "Daily Gift" and reward != expected_reward:
                raise Stop("gift_confirmation_reward_mismatch")
            # Preserve the visible quantity in the confirmation before the
            # overlay obscures the product. A missing quantity is not guessed.
            if reward != "Daily Gift":
                quantities = {int(q) for q in re.findall(r"\b(\d{1,3})\s*[x×]\s*(?:Epic|Legendary|Mythic) Secret Cache\b", text, flags=re.I)}
                if len(quantities) == 1 and next(iter(quantities)) > 1:
                    reward = str(next(iter(quantities))) + "× " + reward
            # For unfamiliar rewards, read only a short product description
            # immediately adjacent to the unique DAILY GIFT label.
            if reward == "Daily Gift":
                title = titles[0]
                for _ in range(3):
                    parent = title.locator("..")
                    if parent.evaluate("e => ['BODY','HTML','MAIN'].includes(e.tagName)"):
                        break
                    if visible(parent.get_by_text(CONFIRM_GIFT_TEXT)) or visible(parent.get_by_text(CLAIM_TEXT)):
                        break
                    value = " ".join(parent.inner_text(timeout=2000).split())
                    value = re.sub(r"^DAILY\s+GIFT\s*", "", value, flags=re.I).strip()
                    if value and value.casefold() != "daily gift" and len(value) <= 80 and re.fullmatch(r"[\w .×+()'’&-]+", value) and not re.search(r"\d{5,}", value):
                        reward = value
                        break
                    title = parent
            return actions[0], reward
        scope = scope.locator("..")
    raise Stop("gift_confirmation_unrecognized")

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

def account_profile_present(page):
    """Require a single visible profile card. Its masked Player ID is not the UID."""
    field, section = account_scope(page)
    if field is None or section is None:
        return False
    for _ in range(5):
        if section.evaluate("(e) => ['BODY','HTML'].includes(e.tagName)"):
            break
        if len(editable_inputs(section)) != 1:
            break
        if len(visible(section.get_by_text(ACCOUNT_HEADING))) != 1:
            break
        if visible(section.get_by_text("CHOOSE A PRODUCT", exact=True)):
            break
        body = section.inner_text(timeout=2000)
        if PROFILE_LEVEL.search(body) and PROFILE_RANK.search(body):
            masks = re.findall(r"\bPlayer ID\s*:\s*\*{2,}([A-Za-z0-9_-]+)\b", body, re.I)
            if len(masks) == 1:
                return True
            if len(masks) > 1:
                return False
        section = section.locator("..")
    return False

def account_identity_facts(page, player_id):
    fields = visible(page.locator(KNOWN_PLAYER))
    if not fields:
        # Synthetic legacy layout or an account form with an accessible label.
        try:
            fields = [player_field(page)]
        except Stop:
            fields = []
    return {
        "account_profile_present": account_profile_present(page),
        "configured_uid_format_valid": bool(re.fullmatch(r"[0-9]{19,20}", player_id)),
        "configured_uid_length": len(player_id),
        "field_min_length": fields[0].evaluate("e => e.minLength") if len(fields) == 1 else -1,
        "field_max_length": fields[0].evaluate("e => e.maxLength") if len(fields) == 1 else -1,
        "field_aria_invalid": len(fields) == 1 and fields[0].get_attribute("aria-invalid") == "true",
        "field_value_matches": len(fields) == 1 and fields[0].input_value() == player_id,
        "native_field_valid": len(fields) == 1 and fields[0].evaluate("e => e.validity.valid"),
        "native_min_length_present": len(fields) == 1 and fields[0].evaluate("e => e.minLength > 0"),
        "configured_value_meets_min_length": len(fields) == 1 and fields[0].evaluate("(e, length) => e.minLength <= length", len(player_id)),
    }

def require_account_identity(page, player_id, gift_label=None):
    facts = account_identity_facts(page, player_id)
    if not facts["configured_uid_format_valid"] or facts["field_aria_invalid"]:
        raise Stop("account_input_invalid")
    if not facts["account_profile_present"] or not facts["field_value_matches"]:
        raise Stop("account_identity_unconfirmed")
    if facts["native_field_valid"] and facts["configured_value_meets_min_length"]:
        return
    # Run 58: a fresh profile was displayed, the 19-digit UID remained
    # unchanged, and the visible daily-gift action was enabled and outside
    # the UID form. Treat only that observed HTML length discrepancy as a
    # warning for an independent ordinary UI click. Never alter the input,
    # validity, form, button, or any website security/access control.
    if (gift_label is None or facts["field_min_length"] != 21
            or facts["configured_uid_length"] != 19
            or facts["configured_value_meets_min_length"]
            or facts["native_field_valid"] or not gift_label_enabled(gift_label)):
        raise Stop("account_input_invalid")
    field = player_field(page)
    length_only = field.evaluate("""e => {
        const v = e.validity;
        return e.willValidate && v.tooShort && !v.badInput && !v.customError &&
            !v.patternMismatch && !v.rangeOverflow && !v.rangeUnderflow &&
            !v.stepMismatch && !v.tooLong && !v.typeMismatch && !v.valueMissing;
    }""")
    independent = gift_label.evaluate("""e => {
        const control = e.closest('button,[role="button"],a,input,select,textarea');
        return !e.closest('form,a,[disabled],[aria-disabled="true"],[inert]') &&
            !(control && (control.form || control.hasAttribute('form')));
    }""")
    if not length_only or not independent:
        raise Stop("account_input_invalid")
    print("Account identity warning: observed UID minlength mismatch; independent enabled gift control; normal UI only", flush=True)

def json_profile_signals(payload, player_id):
    # Inspect only known schema indicators; never return or log actual values.
    # A profile-shaped object is evidence, not proof of successful validation.
    signals = {"profile_shape": False, "matching_id": False,
               "explicit_success": False, "explicit_failure": False}
    stack = [payload]
    visited = 0
    while stack and visited < 4000:
        item = stack.pop()
        visited += 1
        if isinstance(item, list):
            stack.extend(item[:100])
        elif isinstance(item, dict):
            fields = {re.sub(r"[^a-z0-9]", "", str(k).lower()): v
                      for k, v in list(item.items())[:100]}
            ids = ("playerid", "userid", "uuid", "openid", "uid")
            names = ("nickname", "playername", "username", "displayname", "ign")
            stats = ("level", "playerlevel", "rank", "mprank")
            has_id = any(isinstance(fields.get(k), (str, int)) and
                         not isinstance(fields.get(k), bool) for k in ids)
            has_name = any(isinstance(fields.get(k), str) and bool(fields[k].strip())
                           for k in names)
            has_stat = any(isinstance(fields.get(k), (str, int)) and
                           not isinstance(fields.get(k), bool) for k in stats)
            signals["profile_shape"] |= has_name and (has_id or has_stat)
            signals["matching_id"] |= any(
                isinstance(fields.get(k), (str, int)) and
                not isinstance(fields.get(k), bool) and str(fields[k]) == player_id
                for k in ids)
            for k in ("success", "verified", "valid", "isvalid", "isverified"):
                signals["explicit_success"] |= fields.get(k) is True
                signals["explicit_failure"] |= fields.get(k) is False
            stack.extend(list(fields.values()))
    return signals

class AccountNetworkDiagnostic:
    """Passive observation of ordinary browser requests; no requests of our own."""
    def __init__(self, page):
        self.started = []
        self.all_request_counts = {"xhr": 0, "fetch": 0, "document": 0, "other": 0}
        self.other_host_requests = 0
        self.finished = []
        self.failed = []
        self.page = page
        page.on("request", self.on_request)
        page.on("requestfinished", self.on_finished)
        page.on("requestfailed", self.on_failed)

    @staticmethod
    def relevant(request):
        host = urlsplit(request.url).hostname or ""
        return (host == HOST or host == "codashop.com" or host.endswith(".codashop.com")) and request.resource_type in ("xhr", "fetch")

    def on_request(self, request):
        kind = request.resource_type
        self.all_request_counts[kind if kind in ("xhr", "fetch", "document") else "other"] += 1
        if kind in ("xhr", "fetch", "document") and not self.relevant(request):
            self.other_host_requests += 1
        if self.relevant(request):
            self.started.append(request)

    def on_finished(self, request):
        if request in self.started:
            self.finished.append(request)

    def on_failed(self, request):
        if request in self.started:
            self.failed.append(request)

    def report(self, player_id, restrictions):
        # No URLs, headers, identifiers, cookies, body text or arbitrary keys
        # are written to the public workflow log. Never inspect restricted bodies.
        if restrictions:
            raise Stop("restricted")
        facts = {"requests": len(self.started), "finished": len(self.finished),
                 "failed": len(self.failed), "http_2xx": 0, "http_3xx": 0,
                 "http_4xx": 0, "http_5xx": 0, "json_inspected": 0,
                 "json_skipped": 0, "profile_shape": False,
                 "matching_id": False, "profile_and_matching_id": False,
                 "explicit_success": False, "explicit_failure": False}
        for request in self.finished[:40]:
            response = request.response()
            if not response:
                continue
            status = response.status
            if status in (401, 403, 429):
                raise Stop("restricted")
            bucket = "http_" + str(status // 100) + "xx"
            if bucket in facts:
                facts[bucket] += 1
            if not (200 <= status < 300):
                continue
            try:
                if "json" not in response.headers.get("content-type", "").lower():
                    continue
                length = response.headers.get("content-length")
                if length and int(length) > 1000000:
                    facts["json_skipped"] += 1
                    continue
                raw = response.body()
                if len(raw) > 1000000:
                    facts["json_skipped"] += 1
                    continue
                import json
                result = json_profile_signals(json.loads(raw), player_id)
                facts["json_inspected"] += 1
                for key, value in result.items():
                    facts[key] |= value
                facts["profile_and_matching_id"] |= result["profile_shape"] and result["matching_id"]
            except Exception:
                facts["json_skipped"] += 1
        for kind, count in self.all_request_counts.items():
            print("Account network diagnostic: all_" + kind + "=" + str(count), flush=True)
        print("Account network diagnostic: outside_filter=" + str(self.other_host_requests), flush=True)
        for name, value in facts.items():
            print("Account network diagnostic: " + name + "=" + str(value), flush=True)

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
    if len(fields) == 1:
        nearby = fields[0].locator("..").locator("..")
        controls = visible(nearby.locator('button, [role="button"], input[type="submit"], input[type="button"]'))
        facts["nearby_controls"] = len(controls)
        facts["nearby_enabled_controls"] = sum(c.is_enabled() for c in controls)
        facts["nearby_unlabelled_controls"] = sum(
            not (c.inner_text(timeout=1500).strip() or c.get_attribute("aria-label") or
                 c.get_attribute("title") or c.get_attribute("value"))
            for c in controls
        )
    if len(fields) == 1:
        facts["native_field_valid"] = fields[0].evaluate("e => e.validity.valid")
        facts["native_pattern_mismatch"] = fields[0].evaluate("e => e.validity.patternMismatch")
        facts["native_value_missing"] = fields[0].evaluate("e => e.validity.valueMissing")
        facts["native_too_short"] = fields[0].evaluate("e => e.validity.tooShort")
        facts["native_too_long"] = fields[0].evaluate("e => e.validity.tooLong")
        facts["field_focused"] = fields[0].evaluate("e => e === document.activeElement")
    for label in ("Confirm", "Verify", "Continue", "Submit", "OK", "Log in", "Sign in", "Change", "Edit"):
        facts["button_" + label.lower().replace(" ", "_")] = len(visible(page.get_by_role("button", name=label, exact=True)))
    for name, value in facts.items():
        print("Account diagnostic " + stage + ": " + name + "=" + str(value), flush=True)

def wait_for_gift_after_profile(page, restrictions, offline=False, max_wait_ms=10000, settle_ms=3000):
    """Allow ordinary asynchronous rendering to finish; no reloads or retries."""
    import time
    started = time.monotonic()
    print("Gift control stage: waiting for post-login rendering", flush=True)
    # Give the page a short initial settling interval, while still honoring stops.
    while (time.monotonic() - started) * 1000 < settle_ms:
        check(page, restrictions, offline)
        if age_prompt_present(page):
            raise Stop("age_confirmation_required")
        page.wait_for_timeout(250)
    ready = False
    while True:
        check(page, restrictions, offline)
        if age_prompt_present(page):
            raise Stop("age_confirmation_required")
        headings = len(visible(page.get_by_text(DAILY_TEXT)))
        claims = len(visible(page.get_by_text(CLAIM_TEXT)))
        already = len(visible(page.get_by_text(ALREADY)))
        if headings == 1 and (claims > 0 or already > 0 or daily_claimed_state(page)):
            ready = True
            break
        if (time.monotonic() - started) * 1000 >= max_wait_ms:
            break
        page.wait_for_timeout(250)
    print("Gift control diagnostic: render_wait_ms=" + str(round((time.monotonic() - started) * 1000)), flush=True)
    print("Gift control diagnostic: render_ready=" + str(ready), flush=True)
    return ready

def gift_control_diagnostic(page, restrictions, offline=False):
    """Inspect the normal free gift control, without submitting or altering anything."""
    check(page, restrictions, offline)
    print("Gift control stage: inspect post-login storefront", flush=True)
    # The public gift card can change after login. Report the reason a strict
    # card check fails, without weakening the rules used to actually claim.
    labels = visible(page.get_by_text(DAILY_TEXT))
    print("Gift control diagnostic: daily_gift_labels=" + str(len(labels)), flush=True)
    print("Gift control diagnostic: global_claim_labels=" + str(len(visible(page.get_by_text(CLAIM_TEXT)))), flush=True)
    print("Gift control diagnostic: global_already_markers=" + str(len(visible(page.get_by_text(ALREADY)))), flush=True)
    if len(labels) != 1:
        raise Stop("gift_diagnostic_missing_heading" if not labels else "gift_diagnostic_ambiguous_heading")
    candidate = labels[0]
    found_limit = False
    for depth in range(1, 11):
        candidate = candidate.locator("..")
        if candidate.evaluate("e => ['BODY','HTML'].includes(e.tagName)"):
            break
        limit_count = len(visible(candidate.get_by_text(LIMIT)))
        if not limit_count:
            continue
        found_limit = True
        text = candidate.inner_text(timeout=2000)
        facts = {
            "card_depth": depth,
            "card_daily_labels": len(visible(candidate.get_by_text(DAILY_TEXT))),
            "card_limit_count": limit_count,
            "card_paid_marker": bool(PRICE.search(text)),
            "card_known_reward_count": len(REWARD.findall(text)),
            "card_claim_labels": len(visible(candidate.get_by_text(CLAIM_TEXT))),
            "card_already_markers": len(visible(candidate.get_by_text(ALREADY))),
        }
        for key, value in facts.items():
            print("Gift control diagnostic: " + key + "=" + str(value), flush=True)
        if facts["card_daily_labels"] != 1:
            raise Stop("gift_diagnostic_ambiguous_card")
        if facts["card_paid_marker"]:
            raise Stop("gift_diagnostic_paid_marker")
        break
    if not found_limit:
        raise Stop("gift_diagnostic_daily_limit_missing")
    try:
        card, _ = daily_card(page)
    except Stop as e:
        if str(e) != "unconfirmed":
            raise
        raise Stop("gift_diagnostic_strict_card_unconfirmed") from None
    print("Gift control stage: strict gift card verified", flush=True)
    card = gift_action_scope(page, card)
    print("Gift control stage: action scope verified", flush=True)
    buttons = visible(card.get_by_text(CLAIM_TEXT))
    facts = {"already_claimed_marker": bool(visible(card.get_by_text(ALREADY))),
             "claim_label_count": len(buttons),
             "button_enabled": False, "button_aria_disabled": False,
             "native_button": False, "native_submit": False,
             "button_has_form": False, "same_form_as_uid": False,
             "form_no_validate": False, "button_form_no_validate": False,
             "uid_will_validate": False, "uid_too_short": False}
    if len(buttons) == 1:
        label = buttons[0]
        # Read the actual control's native/ARIA state; never invoke any handlers.
        print("Gift control stage: inspect button and UID form association", flush=True)
        try:
            field = player_field(page)
        except Stop as e:
            if str(e) != "account_form_unverified":
                raise
            raise Stop("gift_diagnostic_uid_field_unverified") from None
        facts.update(label.evaluate("""(e, uid) => {
            const b = e.closest('button, input[type="submit"], input[type="button"], [role="button"], a') || e;
            return {
                native_button: b instanceof HTMLButtonElement || b instanceof HTMLInputElement,
                native_submit: (b instanceof HTMLButtonElement || b instanceof HTMLInputElement) && b.type === 'submit',
                button_has_form: Boolean(b.form),
                same_form_as_uid: Boolean(b.form && uid.form && b.form === uid.form),
                form_no_validate: Boolean(b.form && b.form.noValidate),
                button_form_no_validate: Boolean(b.formNoValidate),
                button_aria_disabled: Boolean(b.closest('[aria-disabled="true"]')),
                uid_will_validate: Boolean(uid.willValidate),
                uid_too_short: Boolean(uid.validity && uid.validity.tooShort)
            };
        }""", field.element_handle(timeout=2000)))
        facts["button_enabled"] = gift_label_enabled(label)
    check(page, restrictions, offline)
    for name, value in facts.items():
        print("Gift control diagnostic: " + name + "=" + str(value), flush=True)
    return facts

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

def click_account_heading(page, restrictions, offline=False):
    # Only click the known, non-interactive account heading to move focus.
    # Never click an unknown control, purchase card, link or challenge.
    check(page, restrictions, offline)
    heading = exactly(page.get_by_text(ACCOUNT_HEADING))
    if not heading.evaluate("""e => !e.closest('button, a, input, label, [role="button"], [role="link"], [contenteditable="true"]')"""):
        raise Stop("account_heading_not_safe")
    heading.click(timeout=4000)
    check(page, restrictions, offline)

def recheck_daily_gift(page, restrictions, player_id, reward, input_mode="fill", offline=False):
    """After one submitted claim, revisit the normal storefront once, read only."""
    print("Gift verification: reopening storefront once; no second gift request", flush=True)
    check(page, restrictions, offline)
    try:
        response = page.goto(STORE, wait_until="domcontentloaded", timeout=30000)
    except Error:
        check(page, restrictions, offline)
        print("Gift verification: storefront navigation failed", flush=True)
        return False
    if not response or response.status >= 400:
        raise Stop("restricted" if response and response.status in (401, 403, 429)
                   else "gift_confirmation_result_unverified")
    check(page, restrictions, offline)
    if not offline:
        page.wait_for_timeout(1500)
    check(page, restrictions, offline)
    if age_prompt_present(page):
        raise Stop("age_confirmation_required")
    if not visible(page.get_by_text("United Kingdom", exact=True)):
        print("Gift verification: region not confirmed after reopening", flush=True)
        return False
    # A public gift is not proof. Verify the same account again through
    # the normal visible UID field, without any gift or purchase action.
    try:
        if not offline:
            page.locator(KNOWN_PLAYER).wait_for(state="visible", timeout=12000)
        check(page, restrictions, offline)
        if age_prompt_present(page):
            raise Stop("age_confirmation_required")
        field = player_field(page)
        value = field.input_value()
        if value and value != player_id:
            return False
        if not value:
            if profile_visible(page):
                return False
            enter_player_id(page, field, restrictions, player_id, input_mode, offline)
            field.blur(timeout=4000)
        for _ in range(4 if offline else 24):
            check(page, restrictions, offline)
            if age_prompt_present(page):
                raise Stop("age_confirmation_required")
            facts = account_identity_facts(page, player_id)
            if (facts["account_profile_present"] and facts["field_value_matches"]
                    and not facts["field_aria_invalid"]):
                break
            page.wait_for_timeout(100 if offline else 500)
        else:
            print("Gift verification: account not confirmed after reopening", flush=True)
            return False
        print("Gift verification: same account confirmed after reopening", flush=True)
        for _ in range(4 if offline else 24):
            check(page, restrictions, offline)
            if age_prompt_present(page):
                raise Stop("age_confirmation_required")
            if daily_claimed_state(page, reward):
                print("Gift verification: daily CLAIMED confirmed on refreshed storefront", flush=True)
                return True
            # The overlay may be visually above a still-rendered action label.
            # Only inspect the verified daily card, never unrelated gift tiles.
            try:
                card, current_reward = daily_card(page)
                expected = re.sub(r"^\\d+×\\s*", "", reward)
                if current_reward == expected or current_reward == "Daily Gift" or expected == "Daily Gift":
                    handle = card.element_handle(timeout=2000)
                    evidence = inspect_claim_overlay(page, handle, None)
                    if evidence["verified"] and not visible(page.get_by_text(CONFIRM_GIFT_TEXT)):
                        print("Gift verification: daily overlay confirmed on refreshed storefront", flush=True)
                        return True
            except Stop as e:
                if str(e) != "unconfirmed":
                    raise
            page.wait_for_timeout(100 if offline else 500)
        report_claimed_snapshot("after_store_reopen", claimed_snapshot(page),
                                bool(visible(page.get_by_text(CONFIRM_GIFT_TEXT))))
        print("Gift verification: no daily CLAIMED status after reopening", flush=True)
        return False
    except Error:
        check(page, restrictions, offline)
        print("Gift verification: browser could not read refreshed status", flush=True)
        return False

def collect(page, restrictions, player_id, offline=False, account_only=False, input_mode="fill", confirmation_mode="enter"):
    if confirmation_mode not in ("enter", "click_heading", "blur") or (confirmation_mode == "click_heading" and not account_only) or (not offline and not account_only and confirmation_mode != "blur"):
        raise Stop("confirmation_mode_invalid")
    check(page, restrictions, offline)
    if age_prompt_present(page):
        raise Stop("age_confirmation_required")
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
        for key, value in account_identity_facts(page, player_id).items():
            print("Account identity before: " + key + "=" + str(value), flush=True)
    observer = AccountNetworkDiagnostic(page) if account_only and not offline else None
    enter_player_id(page, field, restrictions, player_id, input_mode, offline)
    if not offline:
        print("Stage: input mode=" + input_mode, flush=True)
        print("Stage: account ID entered (value not logged)", flush=True)
    if confirmation_mode == "blur":
        # Standard browser focus change; never force a click or bypass overlays.
        check(page, restrictions, offline)
        print("Stage: account field focused before blur:", field.evaluate("e => e === document.activeElement"), flush=True)
        field.blur(timeout=4000)
        check(page, restrictions, offline)
        print("Stage: account field blur completed", flush=True)
    elif confirmation_mode == "click_heading":
        click_account_heading(page, restrictions, offline)
        if not offline:
            print("Stage: clicked non-interactive account heading to move focus", flush=True)
    else:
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
    if age_prompt_present(page):
        raise Stop("age_confirmation_required")
    if account_only:
        if observer is not None:
            observer.report(player_id, restrictions)
        account_diagnostic(page, player_id, "after")
        for key, value in account_identity_facts(page, player_id).items():
            print("Account identity diagnostic: " + key + "=" + str(value), flush=True)
        print("Account diagnostic: existing profile check passed=" + str(profile_confirmed), flush=True)
        if profile_confirmed:
            try:
                if not offline:
                    wait_for_gift_after_profile(page, restrictions)
                if daily_claimed_state(page):
                    print("Gift stage: daily gift already claimed; no action", flush=True)
                    return "already", ""
                gift_control_diagnostic(page, restrictions, offline)
            except Stop:
                raise
            except Error as e:
                # Never emit exception messages, URLs, selectors with user data,
                # or page text. Keep only the safe exception type.
                print("Gift control diagnostic exception type: " + type(e).__name__, flush=True)
                raise Stop("gift_diagnostic_browser_error") from None
            except Exception as e:
                print("Gift control diagnostic exception type: " + type(e).__name__, flush=True)
                raise Stop("gift_diagnostic_internal_error") from None
        print("Account diagnostic complete. No gift requested.", flush=True)
        return "account_diagnostic_complete", ""
    if not profile_confirmed:
        if not offline:
            account_diagnostic(page, player_id, "after")
        raise Stop("account_confirmation_unverified")
    if player_field(page).input_value() != player_id:
        raise Stop("account_confirmation_unverified")
    if confirmation_mode == "blur":
        facts = account_identity_facts(page, player_id)
        for key, value in facts.items():
            print("Account identity check: " + key + "=" + str(value), flush=True)
    if not offline:
        print("Stage: account profile detected", flush=True)
        wait_for_gift_after_profile(page, restrictions)
    if daily_claimed_state(page):
        print("Gift stage: daily gift already claimed before action", flush=True)
        return "already", ""
    card, reward = daily_card(page)
    card = gift_action_scope(page, card)
    if visible(card.get_by_text(ALREADY)):
        return "already", ""
    original_card = card.element_handle(timeout=2000)
    button = exactly(card.get_by_text(CLAIM_TEXT))
    if not gift_label_enabled(button):
        raise Stop("gift_action_disabled")
    check(page, restrictions, offline)
    if confirmation_mode == "blur":
        require_account_identity(page, player_id, gift_label=button)
    # One gift transaction: open the confirmation, then confirm it once.
    # Never repeat the final action or use an API request to claim.
    if not offline:
        print("Stage: requesting one free daily gift", flush=True)
    if age_prompt_present(page):
        raise Stop("age_confirmation_required")
    if visible(page.get_by_text(CONFIRM_GIFT_TEXT)):
        raise Stop("gift_confirmation_preexisting")
    before_claimed = claimed_snapshot(page)
    anchor = gift_overlay_anchor(original_card)
    before_overlay = inspect_claim_overlay(page, original_card, anchor)
    report_claimed_snapshot("before_initial_click", before_claimed, False)
    print("Gift overlay diagnostic: before=" + str(before_overlay), flush=True)
    button.click(timeout=5000)
    print("Gift stage: initial action clicked", flush=True)
    confirmed = False
    for _ in range(40):
        check(page, restrictions, offline)
        if age_prompt_present(page):
            raise Stop("age_confirmation_required")
        if visible(page.get_by_text(ALREADY)):
            return "already", ""
        if visible(page.get_by_text(SUCCESS)):
            return "claimed", reward
        if not confirmed:
            modal = gift_confirmation(page, reward)
            if modal is not None:
                final_action, reward = modal
                check(page, restrictions, offline)
                if age_prompt_present(page):
                    raise Stop("age_confirmation_required")
                # Final action still must be visible and enabled. No forced click.
                if not gift_label_enabled(final_action):
                    raise Stop("gift_confirmation_action_unverified")
                print("Gift stage: recognized daily gift confirmation", flush=True)
                before_final = claimed_snapshot(page)
                report_claimed_snapshot("before_final_click", before_final, True)
                # The confirmation may scroll the original card. Keep document
                # coordinates from before opening it, and preserve the baseline.
                before_final_overlay = inspect_claim_overlay(page, original_card, anchor)
                overlay_was_present = before_overlay["verified"] or before_final_overlay["verified"]
                # An overlay may temporarily hide an existing claimed label.
                # Use the larger baseline so that its reappearance is not success.
                before_claimed = {k: max(before_claimed[k], before_final[k]) for k in before_claimed}
                final_action.click(timeout=5000)
                confirmed = True
                print("Gift stage: confirmation clicked once", flush=True)
                wait_after_final_click(page, restrictions, offline)
                break
        page.wait_for_timeout(500)
    if confirmed:
        last_observation = None
        for attempt in range(40):
            check(page, restrictions, offline)
            if age_prompt_present(page):
                raise Stop("age_confirmation_required")
            modal_open = bool(visible(page.get_by_text(CONFIRM_GIFT_TEXT)))
            after_claimed = claimed_snapshot(page)
            observation = (after_claimed["total"], after_claimed["eligible"], after_claimed["other"], modal_open)
            if observation != last_observation or attempt == 39:
                report_claimed_snapshot("after_final_click", after_claimed, modal_open)
                last_observation = observation
            overlay = inspect_claim_overlay(page, original_card, anchor)
            if attempt == 0 or attempt == 39 or overlay["verified"]:
                print("Gift overlay diagnostic: after=" + str(overlay), flush=True)
            if not modal_open and not overlay_was_present and overlay["verified"]:
                print("Gift stage: new CLAIMED overlay verified for selected gift", flush=True)
                return "claimed", reward
            if claimed_after_action(page, original_card, reward):
                print("Gift stage: CLAIMED status verified for selected gift", flush=True)
                return "claimed", reward
            if visible(page.get_by_text(ALREADY)):
                return "already", ""
            if visible(page.get_by_text(SUCCESS)):
                return "claimed", reward
            # The store may replace the entire card, so the old DOM handle and
            # DAILY GIFT heading are not required for a newly visible status.
            if new_claimed_visible(before_claimed, after_claimed, modal_open):
                print("Gift stage: newly visible CLAIMED status verified after confirmation", flush=True)
                return "claimed", reward
            page.wait_for_timeout(500)
        report_claimed_snapshot("unverified_final_state", after_claimed, modal_open)
        if not offline and not modal_open and recheck_daily_gift(page, restrictions, player_id, reward, input_mode):
            return "claimed", reward
        raise Stop("gift_confirmation_result_unverified")
    raise Stop("gift_initial_result_unverified")

def live(probe=False, account_only=False, input_mode="fill", confirmation_mode="enter"):
    if os.environ.get("CODM_BROWSER_CLAIM_ALLOWED") != "true" or (not probe and os.environ.get("MANUAL_CLAIM") != "true"):
        raise Stop("authorization_required")
    player_id = os.environ.get("CODM_USERNAME", "").strip()
    if not probe:
        print("Configured UID length: " + str(len(player_id)), flush=True)
        if not re.fullmatch(r"[0-9]{19,20}", player_id):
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
            page.wait_for_timeout(2500)
            check(page, restrictions)
            confirmed_age = confirm_adult_prompt(page, restrictions,
                authorized=not probe and os.environ.get("CODM_ADULT_CONFIRMED") == "true")
            page.get_by_text(DAILY_TEXT).first.wait_for(state="visible",timeout=12000)
            check(page, restrictions)
            print("Stage: public store loaded", flush=True)
            if age_prompt_present(page):
                if confirmed_age:
                    raise Stop("age_confirmation_unconfirmed")
                confirm_adult_prompt(page, restrictions,
                    authorized=not probe and os.environ.get("CODM_ADULT_CONFIRMED") == "true")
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
            return collect(page, restrictions, player_id, account_only=account_only, input_mode=input_mode, confirmation_mode=confirmation_mode)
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
            assert json_profile_signals({"data": {"playerId": "TESTPLAYER", "nickname": "Test", "level": 1}, "success": True}, "TESTPLAYER") == {"profile_shape": True, "matching_id": True, "explicit_success": True, "explicit_failure": False}
            assert json_profile_signals({"success": False, "error": "invalid"}, "TESTPLAYER") == {"profile_shape": False, "matching_id": False, "explicit_success": False, "explicit_failure": True}
            assert not json_profile_signals({"playerId": "TESTPLAYER"}, "TESTPLAYER")["profile_shape"]
            # Click on a non-interactive heading triggers normal blur without claiming.
            blur_layout = actual_layout.replace("onkeydown=\"if(event.key==='Enter')document.querySelector('#profile').hidden=false\"", "onblur=\"document.querySelector('#profile').hidden=false\"")
            page.set_content(blur_layout)
            assert collect(page, [], "TESTPLAYER", True, account_only=True, confirmation_mode="click_heading") == ("account_diagnostic_complete","")
            assert page.locator("#profile").is_visible()
            assert not page.locator("#result").inner_text()
            page.set_content(blur_layout.replace("<h2>ENTER YOUR COD:M ACCOUNT</h2>", "<button>ENTER YOUR COD:M ACCOUNT</button>"))
            try:
                click_account_heading(page, [], True)
                raise AssertionError("Interactive heading accepted")
            except Stop as e:
                assert str(e) == "account_heading_not_safe"
            # Native focus change: no mouse target is required and no gift is clicked.
            page.set_content(blur_layout)
            assert collect(page, [], "TESTPLAYER", True, account_only=True, confirmation_mode="blur") == ("account_diagnostic_complete","")
            assert page.locator("#profile").is_visible()
            assert not page.locator("#result").inner_text()
            # The masked Player ID is a different identifier from the numeric UID.
            uid = "1234567890123456789"
            uid_layout = blur_layout.replace("***ABC", "***UQ4")
            page.set_content(uid_layout)
            assert collect(page, [], uid, True, confirmation_mode="blur") == ("claimed","Legendary Secret Cache")
            page.set_content(uid_layout)
            assert collect(page, [], uid, True, account_only=True, confirmation_mode="blur") == ("account_diagnostic_complete","")
            assert not page.locator("#result").inner_text()
            # Missing, stale or invalid profile/input states cannot claim.
            page.set_content(uid_layout.replace("onblur=", "onkeydown="))
            try:
                collect(page, [], uid, True, confirmation_mode="blur")
                raise AssertionError("Pre-existing or unverified profile accepted")
            except Stop as e:
                assert str(e) in ("account_confirmation_unverified", "account_identity_unconfirmed")
            assert not page.locator("#result").inner_text()
            page.set_content(uid_layout.replace(' hidden>Test Player', '>Test Player'))
            try:
                collect(page, [], uid, True, confirmation_mode="blur")
                raise AssertionError("Stale profile accepted")
            except Stop as e:
                assert str(e) == "account_confirmation_unverified"
            assert not page.locator("#result").inner_text()
            invalid_layout = uid_layout.replace('<input type="text" onblur=', '<input type="text" minlength="30" onblur=')
            page.set_content(invalid_layout)
            try:
                collect(page, [], uid, True, confirmation_mode="blur")
                raise AssertionError("Invalid account input accepted")
            except Stop as e:
                assert str(e) == "account_input_invalid"
            assert not page.locator("#result").inner_text()
            page.set_content(uid_layout)
            try:
                collect(page, [], "TESTPLAYER", True, confirmation_mode="blur")
                raise AssertionError("Non-numeric UID accepted")
            except Stop as e:
                assert str(e) == "account_input_invalid"
            assert not page.locator("#result").inner_text()
            # The specific live-store discrepancy is informational only for an
            # independently enabled action. A normal click does not change
            # native field validity or bypass form submission.
            observed_layout = uid_layout.replace('<input type="text" onblur=', '<input type="text" minlength="21" onblur=')
            page.set_content(observed_layout)
            before = page.evaluate("Number(window.claims || 0)")
            assert collect(page, [], uid, True, confirmation_mode="blur") == ("claimed", "Legendary Secret Cache")
            assert page.evaluate("Number(window.claims || 0)") == before + 1
            assert player_field(page).evaluate("e => e.minLength === 21 && e.validity.tooShort")
            for rejected in (
                "<form>" + observed_layout + "</form>",
                observed_layout.replace('minlength="21"', 'minlength="21" pattern="[A-Z]+"'),
                observed_layout.replace('minlength="21"', 'minlength="21" aria-invalid="true"'),
                observed_layout.replace('<button onclick="window.claims=', '<button disabled onclick="window.claims='),
            ):
                page.set_content(rejected)
                before = page.evaluate("Number(window.claims || 0)")
                try:
                    collect(page, [], uid, True, confirmation_mode="blur")
                    raise AssertionError("Invalid or unavailable action accepted")
                except Stop as e:
                    assert str(e) in ("account_input_invalid", "gift_action_disabled")
                assert page.evaluate("Number(window.claims || 0)") == before
            # Read-only gift-control diagnosis must never request a gift, even
            # when a normal button is enabled and the field is too short.
            page.set_content(invalid_layout)
            assert collect(page, [], uid, True, account_only=True, confirmation_mode="blur") == ("account_diagnostic_complete","")
            state = gift_control_diagnostic(page, [], True)
            assert state["claim_label_count"] == 1 and state["button_enabled"]
            assert state["uid_too_short"] and not state["same_form_as_uid"]
            assert not page.locator("#result").inner_text()
            page.set_content(invalid_layout.replace('<button onclick="window.claims=', '<button disabled onclick="window.claims='))
            assert collect(page, [], uid, True, account_only=True, confirmation_mode="blur") == ("account_diagnostic_complete","")
            assert not gift_control_diagnostic(page, [], True)["button_enabled"]
            assert not page.locator("#result").inner_text()
            # Truthful age confirmation is opt-in, exact and never a gift click.
            gate = '<section role="dialog"><h2>Are you 18 or older?</h2><button onclick="this.parentElement.remove()">Yes</button><button>No</button></section>'
            page.set_content(gate + template)
            try:
                confirm_adult_prompt(page, [], authorized=False, offline=True)
                raise AssertionError("Age gate accepted without attestation")
            except Stop as e:
                assert str(e) == "age_confirmation_required"
            assert age_prompt_present(page)
            assert confirm_adult_prompt(page, [], authorized=True, offline=True)
            assert not age_prompt_present(page)
            assert not page.locator("#result").inner_text()
            page.set_content(gate.replace("<button>No</button>", "<button>Buy now</button>"))
            try:
                confirm_adult_prompt(page, [], authorized=True, offline=True)
                raise AssertionError("Ambiguous age gate accepted")
            except Stop as e:
                assert str(e) == "age_prompt_unrecognized"
            page.set_content(gate.replace("Are you 18 or older?", "Age verification: are you aged 18 years or older?").replace(">Yes</button>", ">Continue</button>") + template)
            # set_content preserves window globals from earlier synthetic claims.
            claims_before = page.evaluate("Number(window.claims || 0)")
            try:
                confirm_adult_prompt(page, [], authorized=True, offline=True)
                raise AssertionError("Unrecognized gate accepted")
            except Stop as e:
                assert str(e) == "age_prompt_unrecognized"
            assert age_prompt_present(page)
            assert page.get_by_role("button", name="Continue", exact=True).count() == 1
            assert page.locator("#result").count() == 1
            assert not page.locator("#result").inner_text(timeout=2000)
            assert page.evaluate("Number(window.claims || 0)") == claims_before
            # Reproduce the exact one-button prompt seen in the real store.
            real_gate = '<section role="dialog"><h2>ARE YOU OVER 18 YEARS OLD?</h2><p>We take privacy seriously and need this information to comply with local regulations.</p><button onclick="this.parentElement.remove()">YES, I AM.</button></section>'
            page.set_content(real_gate + template)
            claims_before = page.evaluate("Number(window.claims || 0)")
            try:
                confirm_adult_prompt(page, [], authorized=False, offline=True)
                raise AssertionError("Real age prompt accepted without attestation")
            except Stop as e:
                assert str(e) == "age_confirmation_required"
            assert age_prompt_present(page)
            assert confirm_adult_prompt(page, [], authorized=True, offline=True)
            assert not age_prompt_present(page)
            assert page.evaluate("Number(window.claims || 0)") == claims_before
            assert not page.locator("#result").inner_text(timeout=2000)
            for altered_gate in (
                real_gate.replace("YES, I AM.", "CONTINUE"),
                real_gate.replace("We take privacy seriously", "Buy a product"),
                real_gate.replace("</section>", "<input type='date'></section>"),
            ):
                page.set_content(altered_gate + template)
                try:
                    confirm_adult_prompt(page, [], authorized=True, offline=True)
                    raise AssertionError("Altered age prompt accepted")
                except Stop as e:
                    assert str(e) == "age_prompt_unrecognized"
                assert age_prompt_present(page)
                assert page.evaluate("Number(window.claims || 0)") == claims_before
            page.set_content(template)
            assert not confirm_adult_prompt(page, [], authorized=True, offline=True)
            # Changed gift state after login must produce an actionable code
            # and must never cause a click or relax the strict claim checks.
            for altered, expected in (
                (template.replace("DAILY GIFT", "DAILY REWARD"), "gift_diagnostic_missing_heading"),
                (template.replace("Limit: 1 /day", "Limit: 2 /day"), "gift_diagnostic_daily_limit_missing"),
                (template.replace("2× Legendary Secret Cache", "2× Legendary Secret Cache £0.99"), "gift_diagnostic_paid_marker"),
            ):
                page.set_content(altered)
                claims_before = page.evaluate("Number(window.claims || 0)")
                try:
                    gift_control_diagnostic(page, [], True)
                    raise AssertionError("Unverified gift card accepted")
                except Stop as e:
                    assert str(e) == expected
                assert page.evaluate("Number(window.claims || 0)") == claims_before
            # Real post-login layout: gift details and action are sibling blocks.
            split_card = template.replace('<section><h2>DAILY GIFT', '<section><div><h2>DAILY GIFT').replace('Limit: 1 /day</p>', 'Limit: 1 /day</p></div>')
            page.set_content(split_card)
            claims_before = page.evaluate("Number(window.claims || 0)")
            assert gift_control_diagnostic(page, [], True)["claim_label_count"] == 1
            assert page.evaluate("Number(window.claims || 0)") == claims_before
            assert not page.locator("#result").inner_text()
            for unsafe in (
                split_card.replace('</p></div>\n        <button', '</p></div><h2>SEASONAL GIFT</h2>\n        <button', 1),
                split_card.replace('</p></div>\n        <button', '</p></div><p>£0.99</p>\n        <button', 1),
                split_card.replace('</p></div>\n        <button', '</p></div><button>Other action</button>\n        <button', 1),
            ):
                page.set_content(unsafe)
                core, _ = daily_card(page)
                try:
                    gift_action_scope(page, core)
                    raise AssertionError("Unrelated product/control accepted")
                except Stop as e:
                    assert str(e) in ("gift_action_scope_unsafe", "gift_action_scope_ambiguous")
                assert page.evaluate("Number(window.claims || 0)") == claims_before
            # Arbitrary daily reward names and ordinary informational text are OK.
            custom_card = split_card.replace("2× Legendary Secret Cache", "Mystery Reward").replace("DAILY GIFT", "Daily Gift").replace("CLAIM GIFT", "Claim Gift")
            custom_card = custom_card.replace('</p></div>\n        <button', '</p></div><p>Daily reward information</p>\n        <button', 1)
            page.set_content(custom_card)
            assert daily_card(page)[1] == "Daily Gift"
            assert gift_control_diagnostic(page, [], True)["button_enabled"]
            assert page.evaluate("Number(window.claims || 0)") == claims_before
            custom_card = custom_card.replace('<button onclick="window.claims=', '<div style="cursor:pointer" onclick="window.claims=', 1).replace('">Claim Gift</button>', '"><span>Claim Gift</span></div>', 1)
            page.set_content(custom_card)
            assert gift_control_diagnostic(page, [], True)["button_enabled"]
            assert page.evaluate("Number(window.claims || 0)") == claims_before
            page.set_content(custom_card.replace('style="cursor:pointer"', 'style="cursor:pointer" aria-disabled="true"', 1))
            assert not gift_control_diagnostic(page, [], True)["button_enabled"]
            assert page.evaluate("Number(window.claims || 0)") == claims_before
            # Inspect unexpected sibling text and custom label without clicking.
            observation_layout = split_card.replace('</p></div>\n        <button', '</p></div><p>FREE</p><p>PRIVATE_UNKNOWN_TEXT</p>\n        <button', 1)
            page.set_content(observation_layout)
            core, _ = daily_card(page)
            wrapper = core.locator("..")
            evidence = observe_gift_wrapper(wrapper, core)
            assert any(x["kind"] == "free" for x in evidence["outside_fragments"])
            assert any(x["kind"] == "unknown" for x in evidence["outside_fragments"])
            assert "PRIVATE_UNKNOWN_TEXT" not in str(evidence)
            assert evidence["label_chains"]
            assert page.evaluate("Number(window.claims || 0)") == claims_before
            # Screenshot-inspired two-stage flow: a title and final custom button
            # share the exact CLAIM GIFT text. The background remains separate.
            modal = """<section id="gift-modal" hidden role="dialog"><h2>CLAIM GIFT</h2>
            <p>You are about to claim your Gift</p><div><h3>DAILY GIFT</h3><p>2× Legendary Secret Cache</p></div>
            <button onclick="window.final_claims=(window.final_claims||0)+1;this.parentElement.hidden=true;document.querySelector('#result').textContent='Gift successfully claimed'">CLAIM GIFT</button></section>"""
            opening = template.replace("window.claims=(window.claims||0)+1;document.querySelector('#result').textContent='Gift successfully claimed'", "window.opens=(window.opens||0)+1;document.querySelector('#gift-modal').hidden=false") + modal
            page.set_content(opening)
            before = page.evaluate("Number(window.final_claims || 0)")
            assert collect(page, [], "TESTPLAYER", True) == ("claimed", "2× Legendary Secret Cache")
            assert page.evaluate("Number(window.final_claims || 0)") == before + 1
            for altered_modal in (
                modal.replace("2× Legendary Secret Cache", "Mythic Secret Cache"),
                modal.replace("2× Legendary Secret Cache", "2× Legendary Secret Cache £0.99"),
                modal.replace("<button onclick=", "<button disabled onclick="),
            ):
                page.set_content(opening.replace(modal, altered_modal))
                before = page.evaluate("Number(window.final_claims || 0)")
                try:
                    collect(page, [], "TESTPLAYER", True)
                    raise AssertionError("Unsafe confirmation accepted")
                except Stop as e:
                    assert str(e) in ("gift_confirmation_reward_mismatch", "gift_confirmation_unsafe", "gift_confirmation_action_unverified")
                assert page.evaluate("Number(window.final_claims || 0)") == before
            # Claimed overlay and refresh timer from the supplied screenshot.
            claimed_card = '<section><div><h2>DAILY GIFT</h2><p>2× Legendary Secret Cache</p></div><div>CLAIMED</div><div>Claimed</div><p>Refreshes: 58m</p></section>'
            overlay_modal = modal.replace("document.querySelector('#result').textContent='Gift successfully claimed'", "document.querySelector('#result').parentElement.innerHTML='<h2>DAILY GIFT</h2><p>2× Legendary Secret Cache</p><div>CLAIMED</div><div>Claimed</div><p>Refreshes: 58m</p>'")
            page.set_content(opening.replace(modal, overlay_modal))
            before = page.evaluate("Number(window.final_claims || 0)")
            assert collect(page, [], "TESTPLAYER", True) == ("claimed", "2× Legendary Secret Cache")
            assert page.evaluate("Number(window.final_claims || 0)") == before + 1
            # The original gift wrapper can show only CLAIMED, with neither
            # DAILY GIFT nor the refresh timer left visible.
            simple_overlay = modal.replace("document.querySelector('#result').textContent='Gift successfully claimed'", "document.querySelector('#result').parentElement.innerHTML='<div>CLAIMED</div>'")
            page.set_content(opening.replace(modal, simple_overlay))
            before = page.evaluate("Number(window.final_claims || 0)")
            assert collect(page, [], "TESTPLAYER", True) == ("claimed", "2× Legendary Secret Cache")
            assert page.evaluate("Number(window.final_claims || 0)") == before + 1
            page.set_content(claimed_card)
            assert daily_claimed_state(page, "Legendary Secret Cache")
            assert not daily_claimed_state(page, "Epic Secret Cache")
            page.set_content('<section><h2>DAILY GIFT</h2><p>Epic Secret Cache</p><button>CLAIM GIFT</button></section><section><h2>SEASONAL GIFT</h2><p>CLAIMED</p><p>Refreshes: 58m</p></section>')
            assert not daily_claimed_state(page)
            page.set_content(claimed_card.replace('<p>Refreshes: 58m</p>', '<p>Refreshes: 58m</p><button>CLAIM GIFT</button>'))
            assert not daily_claimed_state(page)
            # The whole daily gift card can be replaced, losing both its
            # original DOM handle and DAILY GIFT label. Existing event status
            # must not count; a new plain claimed label is sufficient.
            replace_card_modal = modal.replace("document.querySelector('#result').textContent='Gift successfully claimed'", "document.querySelector('#result').parentElement.outerHTML='<section><div>✓ CLAIMED</div></section>'")
            prior_event = '<section><h2>EVENT GIFT</h2><div>CLAIMED</div></section>'
            page.set_content(opening.replace(modal, replace_card_modal) + prior_event)
            before = page.evaluate("Number(window.final_claims || 0)")
            assert collect(page, [], "TESTPLAYER", True) == ("claimed", "2× Legendary Secret Cache")
            assert page.evaluate("Number(window.final_claims || 0)") == before + 1
            page.set_content('<section><h2>SEASONAL GIFT</h2><div>CLAIMED</div></section>')
            baseline = claimed_snapshot(page)
            assert baseline == {"total": 1, "eligible": 0, "other": 1}
            assert not new_claimed_visible(baseline, baseline, False)
            page.set_content('<section><h2>SEASONAL GIFT</h2><div>CLAIMED</div></section><section><h2>EVENT GIFT</h2><div>CLAIMED</div></section>')
            assert not new_claimed_visible(baseline, claimed_snapshot(page), False)
            page.set_content('<section><h2>SEASONAL GIFT</h2><div>CLAIMED</div></section><section><div>CLAIMED</div></section>')
            assert new_claimed_visible(baseline, claimed_snapshot(page), False)
            assert not new_claimed_visible(baseline, claimed_snapshot(page), True)
            # The overlay may have any colors, font or dimensions, and
            # may show a drawn, text-based or absent checkmark.
            page.set_content('<section style="position:relative;width:220px;height:220px"><h2>DAILY GIFT</h2><button>CLAIM GIFT</button></section>')
            fixture_card = page.locator("section").element_handle()
            fixture_anchor = gift_overlay_anchor(fixture_card)
            assert not inspect_claim_overlay(page, fixture_card, fixture_anchor)["verified"]
            page.locator("section").evaluate("""e => e.insertAdjacentHTML('beforeend','<div style="position:absolute;inset:0;background:rgba(12,65,15,.65);color:rgb(100,230,80)"><span>✓</span><strong>CLAIMED</strong></div>')""")
            assert inspect_claim_overlay(page, fixture_card, fixture_anchor)["verified"]
            page.locator("strong").evaluate("e => {e.style.color='black';e.style.fontSize='8px';e.style.fontFamily='serif';e.parentElement.style.background='transparent';e.parentElement.querySelector('span').remove()}")
            assert inspect_claim_overlay(page, fixture_card, fixture_anchor)["verified"]
            page.locator("strong").evaluate("""e => e.insertAdjacentHTML('beforebegin','<svg width="24" height="24" viewBox="0 0 24 24"><path d="M3 12 L9 18 L21 5" fill="none" stroke="currentColor"/></svg>')""")
            assert inspect_claim_overlay(page, fixture_card, fixture_anchor)["graphic_icon"] > 0
            assert inspect_claim_overlay(page, fixture_card, fixture_anchor)["verified"]
            page.locator("strong").evaluate("e => e.textContent='Refreshes: 58m'")
            assert not inspect_claim_overlay(page, fixture_card, fixture_anchor)["verified"]
            # A delayed storefront render is observed, not triggered by a claim.
            page.set_content(template.replace("<h2>DAILY GIFT</h2>", '<h2 id="delayed-gift" hidden>DAILY GIFT</h2>') + '<script>setTimeout(()=>document.querySelector("#delayed-gift").hidden=false,400)</script>')
            claims_before = page.evaluate("Number(window.claims || 0)")
            assert wait_for_gift_after_profile(page, [], True, max_wait_ms=1500, settle_ms=0)
            assert page.evaluate("Number(window.claims || 0)") == claims_before
            page.set_content(template.replace("DAILY GIFT", "DAILY REWARD"))
            assert not wait_for_gift_after_profile(page, [], True, max_wait_ms=300, settle_ms=0)
            assert page.evaluate("Number(window.claims || 0)") == claims_before
            try:
                wait_for_gift_after_profile(page, [403], True, max_wait_ms=300, settle_ms=0)
                raise AssertionError("Restricted response ignored during render wait")
            except Stop as e:
                assert str(e) == "restricted"
            # A client can close the modal without changing its gift tile until
            # a fresh storefront navigation. Revalidate the same account and
            # inspect the claimed daily card, without another gift click.
            refreshed = uid_layout.replace(
                '<button onclick="window.claims=(window.claims||0)+1;document.querySelector(\'#result\').textContent=\'Gift successfully claimed\'">CLAIM GIFT</button>',
                '<div>CLAIMED</div><p>Refreshes: 58m</p>'
            ) + '<p>United Kingdom</p>'
            page.route(STORE, lambda route: route.fulfill(status=200, content_type="text/html", body=refreshed))
            assert recheck_daily_gift(page, [], uid, "2× Legendary Secret Cache", offline=True)
            assert not page.evaluate("Boolean(window.claims || window.wrong)")
            page.unroute(STORE)
            # Do not treat a claimed seasonal gift as proof of daily collection.
            not_collected = uid_layout.replace('<h2>SEASONAL GIFT</h2><button onclick="window.wrong=true">CLAIM GIFT</button>', '<h2>SEASONAL GIFT</h2><div>CLAIMED</div>') + '<p>United Kingdom</p>'
            page.route(STORE, lambda route: route.fulfill(status=200, content_type="text/html", body=not_collected))
            assert not recheck_daily_gift(page, [], uid, "2× Legendary Secret Cache", offline=True)
            assert not page.evaluate("Boolean(window.claims || window.wrong)")
            page.unroute(STORE)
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
    parser.add_argument("--confirmation-mode", choices=("enter", "click_heading", "blur"), default="enter")
    args = parser.parse_args()
    if sum((args.live, args.probe, args.account_diagnostic)) > 1:
        parser.error("Select a single mode")
    if not args.live and not args.probe and not args.account_diagnostic:
        self_test()
        return 0
    status, reward = "unconfirmed", ""
    try:
        status, reward = live(probe=args.probe, account_only=args.account_diagnostic, input_mode=args.input_mode, confirmation_mode=args.confirmation_mode)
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
