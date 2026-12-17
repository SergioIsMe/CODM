"""Send owner-only reward reports and preview the CODMCaches emoji pack."""
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

PACK = "CODMCaches"
TIERS = {
    "Epic": ("🟣", {"🟣", "🟪", "💜"}),
    "Legendary": ("🟠", {"🟠", "🟡", "🟨", "🟧", "🧡", "💛", "🏆"}),
    "Mythic": ("🔴", {"🔴", "🟥", "❤", "❤️"}),
}

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def api(token, method, payload):
    req = urllib.request.Request(
        "https://api.telegram.org/bot" + token + "/" + method,
        data=json.dumps(payload, ensure_ascii=False).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=12) as response:
        result = json.load(response)
        if result.get("ok") is not True:
            raise ValueError("Telegram rejected request")
        return result.get("result")

def get_pack(token):
    try:
        result = api(token, "getStickerSet", {"name": PACK})
        if result.get("sticker_type") != "custom_emoji":
            return []
        return [x for x in result.get("stickers", [])
                if isinstance(x, dict) and re.fullmatch(r"[0-9]+", str(x.get("custom_emoji_id", "")))]
    except Exception:
        return []

def resolve_ids(stickers, order=""):
    # Explicit order is accepted only for a complete three-tier pack.
    names = [x.strip().title() for x in order.split(",") if x.strip()]
    if len(stickers) == 3 and len(names) == 3 and set(names) == set(TIERS):
        return {tier: str(sticker["custom_emoji_id"]) for tier, sticker in zip(names, stickers)}
    # Infer only when each associated color uniquely identifies one item.
    out = {}
    for tier, (_, aliases) in TIERS.items():
        matches = [str(x["custom_emoji_id"]) for x in stickers if x.get("emoji") in aliases]
        if len(matches) == 1:
            out[tier] = matches[0]
    return out

def utf16len(text):
    return len(text.encode("utf-16-le")) // 2

def add_icon(text, entities, icon, emoji_id=None):
    if emoji_id:
        entities.append({"type": "custom_emoji", "offset": utf16len(text),
                         "length": utf16len(icon), "custom_emoji_id": emoji_id})
    return text + icon

def report(env, stickers):
    test = env.get("TEST_ONLY", "").lower() == "true"
    ids = resolve_ids(stickers, env.get("CODM_EMOJI_ORDER", ""))
    text = "AUTO-COLLECT\nCOD Mobile Global\n\n"
    entities = []
    if env.get("TEST_RESULT") != "success":
        text += "❌ Технические тесты не пройдены.\nПолучение награды не подтверждено."
    elif test:
        text += "✅ Тест Telegram успешен. Запросов к магазину не было.\n\nНабор CODMCaches:"
        if not stickers:
            text += "\nНе удалось получить набор. Проверь доступность ссылки."
        for i, sticker in enumerate(stickers[:12], 1):
            sid = str(sticker["custom_emoji_id"])
            tier = next((k for k, v in ids.items() if v == sid), None)
            icon = TIERS[tier][0] if tier else "🎁"
            text += "\n" + str(i) + ". "
            text = add_icon(text, entities, icon, sid)
            text += " " + (tier or "Редкость не определена")
        if stickers and len(ids) != 3:
            text += "\n\nНужно сопоставить ящики по порядку в наборе."
    elif env.get("REMINDER_ONLY", "").lower() == "true":
        text += "🎁 Ежедневный подарок\n\nАвтоматическое получение приостановлено: магазин ограничил доступ.\nОткрой официальный магазин и забери подарок вручную.\nПолучение награды ботом не подтверждено."
    elif env.get("CLAIM_RESULT") != "success":
        text += "❌ Сбор не подтверждён.\nНаграда не подтверждена. При необходимости останови автосбор."
    elif env.get("REWARD_STATUS") == "claimed":
        text += "✅ Получение награды подтверждено магазином\n\n"
        reward = env.get("REWARD_NAME", "")
        base_reward = re.sub(r"^\d{1,3}\s*[x×]\s*", "", reward, flags=re.I)
        tier = next((k for k in TIERS if base_reward == k + " Secret Cache"), None)
        icon = TIERS[tier][0] if tier else "🎁"
        text = add_icon(text, entities, icon, ids.get(tier))
        # The browser reports the item read from the daily gift confirmation.
        # Accept only a short single-line product label, not arbitrary output.
        safe_reward = " ".join(reward.split())
        if safe_reward == "Daily Gift" or not re.fullmatch(r"[\w .×+()'’&-]{1,80}", safe_reward) or re.search(r"\d{5,}", safe_reward):
            safe_reward = "Daily Gift (название не определено)"
        text += " " + safe_reward
        text += "\nПодтверждено получений: 1\nДоставка: проверь игровую почту."
    elif env.get("REWARD_STATUS") == "already":
        text += "ℹ️ Награда уже получена."
    elif env.get("REWARD_STATUS") == "unavailable":
        text += "ℹ️ Доступная ежедневная награда не найдена."
    else:
        text += "⚠️ Результат не подтверждён."
    return text, entities

def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat = os.environ.get("TELEGRAM_CHAT_ID", "")
    test = os.environ.get("TEST_ONLY", "").lower() == "true"
    if not token or not chat:
        print("::warning::Telegram credentials are not configured.")
        return 1 if test else 0
    if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token) or not re.fullmatch(r"[1-9][0-9]*", chat):
        print("::error::Invalid Telegram credentials format.")
        return 1
    needs_pack = os.environ.get("TEST_RESULT") == "success" and (
        test or (os.environ.get("CLAIM_RESULT") == "success" and os.environ.get("REWARD_STATUS") == "claimed"))
    stickers = get_pack(token) if needs_pack else []
    text, entities = report(os.environ, stickers)
    stamp = datetime.now(ZoneInfo("Europe/Kyiv")).strftime("%d.%m.%Y %H:%M")
    text += "\n\n🕒 " + stamp + " (Киев)"
    payload = {"chat_id": chat, "text": text, "link_preview_options": {"is_disabled": True}}
    if os.environ.get("REMINDER_ONLY", "").lower() == "true" and not test and os.environ.get("TEST_RESULT") == "success":
        payload["reply_markup"] = {"inline_keyboard": [[{"text": "🎁 Открыть магазин CODM", "url": "https://store.callofdutymobile.com/en-gb/codm"}]]}
    if entities:
        payload["entities"] = entities
    try:
        try:
            api(token, "sendMessage", payload)
        except urllib.error.HTTPError as err:
            # A definite rejection allows a plain-emoji fallback; do not retry ambiguous network errors.
            if err.code != 400 or not entities:
                raise
            payload.pop("entities")
            payload["text"] += "\n\nФирменные эмодзи не приняты Telegram; использованы обычные."
            api(token, "sendMessage", payload)
    except Exception:
        print("::error::Telegram delivery failed. Check credentials and bot access.")
        return 1
    print("Telegram accepted the notification.")
    return 0

if __name__ == "__main__":
    sys.exit(main())
