import os
import re
import uuid
import aiohttp
from aiohttp import web

BOT_TOKEN = os.environ["BOT_TOKEN"].strip()
ADMIN_CHAT_ID = str(os.environ["ADMIN_CHAT_ID"]).strip()
PORT = int(os.environ.get("PORT", "10000"))

TG_API = f"https://api.telegram.org/bot{BOT_TOKEN}"
NICK_RE = re.compile(r"^[A-Za-z0-9_]{3,16}$")

ITEM_LABELS = {
    "vip": "VIP",
    "premium": "Premium",
    "rozban": "Разбан",
}


def build_command(item: str, nick: str) -> str:
    key = item.lower().strip()
    if key == "vip":
        return f"team join vip {nick}"
    if key == "premium":
        return f"team join premium {nick}"
    if key == "rozban":
        return f"pardon {nick}"
    return f"give {nick} {key}"


async def tg_post(session: aiohttp.ClientSession, method: str, payload: dict):
    async with session.post(f"{TG_API}/{method}", json=payload) as resp:
        return resp.status, await resp.json()


@web.middleware
async def cors_middleware(request: web.Request, handler):
    if request.method == "OPTIONS":
        resp = web.Response(status=204)
    else:
        resp = await handler(request)

    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "POST, GET, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    return resp


async def health(request: web.Request):
    return web.json_response({"ok": True})


async def donate_notify(request: web.Request):
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "Invalid JSON"}, status=400)

    order_id = str(data.get("order_id") or uuid.uuid4().hex[:10]).strip()[:24]
    nick = str(data.get("nick", "")).strip()
    account = str(data.get("account", nick)).strip()
    item = str(data.get("item", "")).strip().lower()
    replace = bool(data.get("replace", False))

    try:
        price = int(data.get("price", 0))
    except (TypeError, ValueError):
        price = 0

    if not NICK_RE.match(nick):
        return web.json_response({"ok": False, "error": "Invalid Minecraft nick"}, status=400)

    if not item:
        return web.json_response({"ok": False, "error": "Missing item"}, status=400)

    item_name = ITEM_LABELS.get(item, item.upper())
    cmd = build_command(item, nick)
    replace_line = "\n⚠️ <b>Замена текущей привилегии</b>" if replace else ""

    text = (
        "🛒 <b>Новая покупка на сайте MyWolfClan</b>\n"
        f"🧾 Заказ: <code>{order_id}</code>\n"
        f"👤 Игровой ник: <code>{nick}</code>\n"
        f"🪪 Аккаунт сайта: <code>{account}</code>\n"
        f"📦 Товар: <b>{item_name}</b> ({price} WC)\n"
        f"⌨️ Команда: <code>{cmd}</code>"
        f"{replace_line}"
    )

    keyboard = {
        "inline_keyboard": [[
            {"text": "✅ Выдал", "callback_data": f"done|{order_id}|{nick}|{item}"},
            {"text": "❌ Повернути WC", "callback_data": f"refund|{order_id}|{account}|{price}"},
        ]]
    }

    async with aiohttp.ClientSession() as session:
        status, tg_res = await tg_post(
            session,
            "sendMessage",
            {
                "chat_id": ADMIN_CHAT_ID,
                "text": text,
                "parse_mode": "HTML",
                "reply_markup": keyboard,
            },
        )
        if status != 200 or not tg_res.get("ok"):
            return web.json_response({"ok": False, "error": "Telegram send failed"}, status=502)

    return web.json_response({"ok": True, "order_id": order_id})


async def tg_webhook(request: web.Request):
    try:
        update = await request.json()
    except Exception:
        return web.json_response({"ok": True})

    cq = update.get("callback_query")
    if not cq:
        return web.json_response({"ok": True})

    cq_id = cq.get("id")
    data = cq.get("data", "")
    msg = cq.get("message", {})
    chat_id = msg.get("chat", {}).get("id")
    message_id = msg.get("message_id")
    old_text = msg.get("text", "")

    parts = data.split("|")
    async with aiohttp.ClientSession() as session:
        if parts[0] == "done" and len(parts) == 4:
            _, order_id, nick, item = parts
            item_name = ITEM_LABELS.get(item, item.upper())
            new_text = f"{old_text}\n\n✅ <b>ВЫДАНО</b> заказ <code>{order_id}</code> для <code>{nick}</code> ({item_name})"
            await tg_post(
                session,
                "editMessageText",
                {
                    "chat_id": chat_id,
                    "message_id": message_id,
                    "text": new_text,
                    "parse_mode": "HTML",
                    "reply_markup": {"inline_keyboard": []},
                },
            )
            await tg_post(
                session,
                "answerCallbackQuery",
                {"callback_query_id": cq_id, "text": "Отмечено как выдано"},
            )
        elif parts[0] == "refund" and len(parts) == 4:
            _, order_id, account, price = parts
            new_text = f"{old_text}\n\n❌ <b>ВОЗВРАТ {price} WC</b> заказ <code>{order_id}</code> для <code>{account}</code>"
            await tg_post(
                session,
                "editMessageText",
                {
                    "chat_id": chat_id,
                    "message_id": message_id,
                    "text": new_text,
                    "parse_mode": "HTML",
                    "reply_markup": {"inline_keyboard": []},
                },
            )
            await tg_post(
                session,
                "answerCallbackQuery",
                {"callback_query_id": cq_id, "text": "Возврат оформлен только по этому заказу"},
            )
        else:
            await tg_post(
                session,
                "answerCallbackQuery",
                {"callback_query_id": cq_id, "text": "Неизвестное действие"},
            )

    return web.json_response({"ok": True})


app = web.Application(middlewares=[cors_middleware])
app.router.add_get("/health", health)
app.router.add_post("/api/donate-notify", donate_notify)
app.router.add_post("/tg/webhook", tg_webhook)

if __name__ == "__main__":
    web.run_app(app, host="0.0.0.0", port=PORT)
