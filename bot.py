import asyncio
import html
import logging
import os
import uuid
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("clansitebot")

DEFAULT_BOT_TOKEN = "9080894769:AAFQEmTUyDqTRD7LPd2OZltXbWmBx8UUTLQ"
DEFAULT_ADMIN_ID = 5125109958

BOT_TOKEN = (os.getenv("BOT_TOKEN") or DEFAULT_BOT_TOKEN).strip()
ADMIN_ID = int((os.getenv("ADMIN_ID") or str(DEFAULT_ADMIN_ID)).strip())
WEBHOOK_SECRET = (os.getenv("WEBHOOK_SECRET") or "").strip()
PORT = int(os.getenv("PORT", "10000"))

ORDERS: dict[str, dict] = {}
REPORTS: dict[str, dict] = {}
BANNED_USERS: set[str] = set()
dp = Dispatcher()


def order_keyboard(order_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Выдано", callback_data=f"done:{order_id}"),
                InlineKeyboardButton(text="↩️ Возврат WC", callback_data=f"refund:{order_id}"),
            ],
            [InlineKeyboardButton(text="🔨 Бан", callback_data=f"ban:{order_id}")],
        ]
    )


def report_keyboard(report_id: str, target_nick: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🔨 Забанить ник", callback_data=f"repban:{report_id}:{target_nick[:24]}"),
                InlineKeyboardButton(text="✅ Закрыть", callback_data=f"repclose:{report_id}"),
            ]
        ]
    )


def is_admin(user_id: int | None) -> bool:
    return user_id == ADMIN_ID


@dp.message(Command("start"))
async def cmd_start(message: Message) -> None:
    await message.answer("🐺 <b>MyWolfClan Bot</b> активен. Команды: /ping, /orders, /reports, /bans", parse_mode="HTML")


@dp.message(Command("ping"))
async def cmd_ping(message: Message) -> None:
    await message.answer("pong")


@dp.message(Command("orders"))
async def cmd_orders(message: Message) -> None:
    if not message.from_user or not is_admin(message.from_user.id):
        return await message.answer("Нет доступа.")
    if not ORDERS:
        return await message.answer("Заявок пока нет.")
    lines = [
        f"• <code>{oid}</code> | <b>{html.escape(str(d.get('nick')))}</b> | {html.escape(str(d.get('item')))} — <b>{d.get('status')}</b>"
        for oid, d in list(ORDERS.items())[-10:]
    ]
    await message.answer("\n".join(lines), parse_mode="HTML")


@dp.message(Command("reports"))
async def cmd_reports(message: Message) -> None:
    if not message.from_user or not is_admin(message.from_user.id):
        return await message.answer("Нет доступа.")
    if not REPORTS:
        return await message.answer("Жалоб пока нет.")
    lines = [
        f"• <code>{rid}</code> | на <b>{html.escape(str(r.get('target_nick')))}</b> | {html.escape(str(r.get('reason')))} — <b>{r.get('status')}</b>"
        for rid, r in list(REPORTS.items())[-10:]
    ]
    await message.answer("\n".join(lines), parse_mode="HTML")


@dp.message(Command("bans"))
async def cmd_bans(message: Message) -> None:
    if not message.from_user or not is_admin(message.from_user.id):
        return await message.answer("Нет доступа.")
    if not BANNED_USERS:
        return await message.answer("Бан-лист пуст.")
    await message.answer("🚫 Забаненные:\n" + "\n".join(f"• <code>{html.escape(u)}</code>" for u in sorted(BANNED_USERS)), parse_mode="HTML")


@dp.callback_query(F.data.startswith("done:"))
async def cb_done(callback: CallbackQuery) -> None:
    if not callback.from_user or not is_admin(callback.from_user.id):
        return await callback.answer("Только для админа", show_alert=True)
    oid = callback.data.split(":", 1)[1]
    if oid in ORDERS:
        ORDERS[oid]["status"] = "delivered"
    if callback.message:
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.reply_text(f"✅ Заказ <code>{html.escape(oid)}</code> выдан.", parse_mode="HTML")
    await callback.answer("Готово")


@dp.callback_query(F.data.startswith("refund:"))
async def cb_refund(callback: CallbackQuery) -> None:
    if not callback.from_user or not is_admin(callback.from_user.id):
        return await callback.answer("Только для админа", show_alert=True)
    oid = callback.data.split(":", 1)[1]
    if oid in ORDERS:
        ORDERS[oid]["status"] = "refunded"
    if callback.message:
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.reply_text(f"↩️ Возврат WC по <code>{html.escape(oid)}</code>.", parse_mode="HTML")
    await callback.answer("Возврат")


@dp.callback_query(F.data.startswith("ban:"))
async def cb_ban(callback: CallbackQuery) -> None:
    if not callback.from_user or not is_admin(callback.from_user.id):
        return await callback.answer("Только для админа", show_alert=True)
    oid = callback.data.split(":", 1)[1]
    target = str((ORDERS.get(oid) or {}).get("nick") or "unknown").lower()
    BANNED_USERS.add(target)
    if oid in ORDERS:
        ORDERS[oid]["status"] = "banned"
    if callback.message:
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.reply_text(f"🔨 Забанен: <code>{html.escape(target)}</code>", parse_mode="HTML")
    await callback.answer("Забанен")


@dp.callback_query(F.data.startswith("repban:"))
async def cb_repban(callback: CallbackQuery) -> None:
    if not callback.from_user or not is_admin(callback.from_user.id):
        return await callback.answer("Только для админа", show_alert=True)
    parts = callback.data.split(":", 2)
    rid = parts[1] if len(parts) > 1 else ""
    nick = (parts[2] if len(parts) > 2 else (REPORTS.get(rid) or {}).get("target_nick") or "unknown").lower()
    BANNED_USERS.add(nick)
    if rid in REPORTS:
        REPORTS[rid]["status"] = "banned"
    if callback.message:
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.reply_text(f"🔨 По жалобе <code>{html.escape(rid)}</code> забанен <b>{html.escape(nick)}</b>.", parse_mode="HTML")
    await callback.answer("Забанен")


@dp.callback_query(F.data.startswith("repclose:"))
async def cb_repclose(callback: CallbackQuery) -> None:
    if not callback.from_user or not is_admin(callback.from_user.id):
        return await callback.answer("Только для админа", show_alert=True)
    rid = callback.data.split(":", 1)[1]
    if rid in REPORTS:
        REPORTS[rid]["status"] = "closed"
    if callback.message:
        await callback.message.edit_reply_markup(reply_markup=None)
        await callback.message.reply_text(f"✅ Жалоба <code>{html.escape(rid)}</code> закрыта.", parse_mode="HTML")
    await callback.answer("Закрыто")


async def handle_health(request: web.Request) -> web.Response:
    return web.json_response({"ok": True, "orders": len(ORDERS), "reports": len(REPORTS)})


async def handle_donate_notify(request: web.Request) -> web.Response:
    if WEBHOOK_SECRET and request.headers.get("X-Webhook-Secret", "") != WEBHOOK_SECRET:
        return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)
    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "Invalid JSON"}, status=400)

    oid = str(payload.get("order_id") or f"ord_{uuid.uuid4().hex[:10]}")
    account = str(payload.get("account") or "unknown")
    nick = str(payload.get("nick") or account)
    item = str(payload.get("item") or "unknown")
    price = int(payload.get("price") or 0)
    replace = bool(payload.get("replace", False))

    ORDERS[oid] = {"order_id": oid, "account": account, "nick": nick, "item": item, "price": price, "status": "pending"}

    bot: Bot | None = request.app.get("bot")
    if bot is None:
        return web.json_response({"ok": True, "order_id": oid, "tg_sent": False})

    text = (
        "💎 <b>Новая заявка с сайта MyWolfClan</b>\n"
        f"• Заказ: <code>{html.escape(oid)}</code>\n"
        f"• Аккаунт: <code>{html.escape(account)}</code>\n"
        f"• Ник MC: <code>{html.escape(nick)}</code>\n"
        f"• Товар: <b>{html.escape(item)}</b>\n"
        f"• Цена: <b>{price} WC</b>\n"
        f"• Замена: <b>{'да' if replace else 'нет'}</b>"
    )
    try:
        await bot.send_message(chat_id=ADMIN_ID, text=text, parse_mode="HTML", reply_markup=order_keyboard(oid))
    except Exception as exc:
        log.exception("Telegram send failed: %s", exc)
        return web.json_response({"ok": False, "error": "Telegram send failed"}, status=502)

    return web.json_response({"ok": True, "order_id": oid, "tg_sent": True})


async def handle_report(request: web.Request) -> web.Response:
    bot: Bot | None = request.app.get("bot")
    if bot is None:
        return web.json_response({"ok": False, "error": "Bot not ready"}, status=503)

    try:
        reader = await request.multipart()
    except Exception:
        return web.json_response({"ok": False, "error": "Expected multipart/form-data"}, status=400)

    report_id = f"rep_{uuid.uuid4().hex[:8]}"
    reporter = "Гость"
    target_nick = "unknown"
    reason = "Другое"
    description = ""
    uploads: list[tuple[str, str, bytes]] = []

    while True:
        part = await reader.next()
        if part is None:
            break
        name = part.name
        if part.filename:
            if len(uploads) >= 5:
                continue
            data = await part.read(decode=False)
            if len(data) <= 48 * 1024 * 1024:
                ctype = part.headers.get("Content-Type", "application/octet-stream")
                uploads.append((part.filename, ctype, data))
        else:
            val = (await part.text()).strip()
            if name == "report_id" and val:
                report_id = val
            elif name == "reporter" and val:
                reporter = val
            elif name == "target_nick" and val:
                target_nick = val
            elif name == "reason" and val:
                reason = val
            elif name == "description":
                description = val

    REPORTS[report_id] = {
        "report_id": report_id,
        "reporter": reporter,
        "target_nick": target_nick,
        "reason": reason,
        "description": description,
        "files": len(uploads),
        "status": "open",
    }

    caption = (
        "🚨 <b>Новая жалоба с сайта MyWolfClan</b>\n"
        f"• ID: <code>{html.escape(report_id)}</code>\n"
        f"• От кого: <code>{html.escape(reporter)}</code>\n"
        f"• На кого (MC): <b>{html.escape(target_nick)}</b>\n"
        f"• Причина: <b>{html.escape(reason)}</b>\n"
        f"• Описание: {html.escape(description or '—')}"
    )

    try:
        await bot.send_message(
            chat_id=ADMIN_ID,
            text=caption,
            parse_mode="HTML",
            reply_markup=report_keyboard(report_id, target_nick),
        )
        files_sent = 0
        for fname, ctype, data in uploads:
            inp = BufferedInputFile(data, filename=fname)
            if ctype.startswith("image/"):
                await bot.send_photo(chat_id=ADMIN_ID, photo=inp, caption=f"📎 {html.escape(fname)}", parse_mode="HTML")
            elif ctype.startswith("video/"):
                await bot.send_video(chat_id=ADMIN_ID, video=inp, caption=f"🎬 {html.escape(fname)}", parse_mode="HTML")
            else:
                await bot.send_document(chat_id=ADMIN_ID, document=inp, caption=f"📄 {html.escape(fname)}", parse_mode="HTML")
            files_sent += 1
    except Exception as exc:
        log.exception("Report send failed: %s", exc)
        return web.json_response({"ok": False, "error": "Telegram report send failed"}, status=502)

    return web.json_response({"ok": True, "report_id": report_id, "files_sent": files_sent})


@web.middleware
async def cors_middleware(request: web.Request, handler):
    if request.method == "OPTIONS":
        return web.Response(
            status=204,
            headers={
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type, X-Webhook-Secret",
            },
        )
    resp = await handler(request)
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Methods"] = "POST, GET, OPTIONS"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Webhook-Secret"
    return resp


async def main() -> None:
    app = web.Application(client_max_size=60 * 1024 * 1024, middlewares=[cors_middleware])
    app.router.add_get("/", handle_health)
    app.router.add_get("/health", handle_health)
    app.router.add_post("/api/donate-notify", handle_donate_notify)
    app.router.add_post("/api/report", handle_report)

    bot = Bot(token=BOT_TOKEN)
    app["bot"] = bot
    try:
        await bot.delete_webhook(drop_pending_updates=False)
    except Exception as exc:
        log.warning("delete_webhook: %s", exc)

    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", PORT).start()

    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await runner.cleanup()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
