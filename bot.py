import asyncio
import os
import uuid
from aiohttp import web
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()
ADMIN_ID = int(os.getenv("ADMIN_ID", "5125109958"))
WEBHOOK_SECRET = os.getenv("WEBHOOK_SECRET", "").strip()
PORT = int(os.getenv("PORT", "10000"))

if not BOT_TOKEN:
    raise RuntimeError("Не задано змінну оточення BOT_TOKEN")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

ORDERS: dict[str, dict] = {}
BANNED_USERS: set[str] = set()


def order_keyboard(order_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ Выдано", callback_data=f"done:{order_id}"),
                InlineKeyboardButton(text="↩️ Возврат WC", callback_data=f"refund:{order_id}"),
            ],
            [
                InlineKeyboardButton(text="🔨 Бан", callback_data=f"ban:{order_id}"),
            ],
        ]
    )


@dp.message(Command("start"))
async def cmd_start(message: Message) -> None:
    await message.answer(
        "🐺 <b>MyWolfClan Donate Bot</b> активен.\n"
        "Команды:\n"
        "• /ping — проверка статуса\n"
        "• /orders — последние заявки\n"
        "• /bans — список банов\n"
        "• /refund &lt;order_id&gt; — отметить возврат",
        parse_mode="HTML",
    )


@dp.message(Command("ping"))
async def cmd_ping(message: Message) -> None:
    await message.answer("pong")


@dp.message(Command("orders"))
async def cmd_orders(message: Message) -> None:
    if message.from_user and message.from_user.id != ADMIN_ID:
        await message.answer("Недостаточно прав.")
        return

    if not ORDERS:
        await message.answer("Заявок пока нет.")
        return

    lines = []
    for oid, data in list(ORDERS.items())[-10:]:
        lines.append(
            f"• <code>{oid}</code> | <b>{data.get('nick')}</b> | "
            f"{data.get('item')} ({data.get('price')} WC) — <b>{data.get('status')}</b>"
        )
    await message.answer("\n".join(lines), parse_mode="HTML")


@dp.message(Command("bans"))
async def cmd_bans(message: Message) -> None:
    if message.from_user and message.from_user.id != ADMIN_ID:
        await message.answer("Недостаточно прав.")
        return

    if not BANNED_USERS:
        await message.answer("Бан-лист пуст.")
        return

    await message.answer(
        "🚫 Забаненные:\n" + "\n".join(f"• <code>{u}</code>" for u in sorted(BANNED_USERS)),
        parse_mode="HTML",
    )


@dp.message(Command("refund"))
async def cmd_refund(message: Message) -> None:
    if message.from_user and message.from_user.id != ADMIN_ID:
        await message.answer("Недостаточно прав.")
        return

    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2:
        await message.answer("Использование: /refund &lt;order_id&gt;", parse_mode="HTML")
        return

    order_id = parts[1].strip()
    order = ORDERS.get(order_id)
    if not order:
        await message.answer(f"Заказ <code>{order_id}</code> не найден.", parse_mode="HTML")
        return

    order["status"] = "refunded"
    await message.answer(
        f"↩️ Возврат оформлен для <code>{order_id}</code> ({order.get('price')} WC).",
        parse_mode="HTML",
    )


@dp.callback_query(F.data.startswith("done:"))
async def cb_done(callback: CallbackQuery) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Только для админа", show_alert=True)
        return

    order_id = callback.data.split(":", 1)[1]
    order = ORDERS.get(order_id)
    if order:
        order["status"] = "delivered"

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.reply_text(
        f"✅ Заказ <code>{order_id}</code> отмечен как выданный.",
        parse_mode="HTML",
    )
    await callback.answer("Готово")


@dp.callback_query(F.data.startswith("refund:"))
async def cb_refund(callback: CallbackQuery) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Только для админа", show_alert=True)
        return

    order_id = callback.data.split(":", 1)[1]
    order = ORDERS.get(order_id)
    if order:
        order["status"] = "refunded"

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.reply_text(
        f"↩️ Возврат WC по заказу <code>{order_id}</code> подтверждён.",
        parse_mode="HTML",
    )
    await callback.answer("Возврат оформлен")


@dp.callback_query(F.data.startswith("ban:"))
async def cb_ban(callback: CallbackQuery) -> None:
    if callback.from_user.id != ADMIN_ID:
        await callback.answer("Только для админа", show_alert=True)
        return

    order_id = callback.data.split(":", 1)[1]
    order = ORDERS.get(order_id)
    target = (order or {}).get("account") or (order or {}).get("nick") or "unknown"
    BANNED_USERS.add(str(target).lower())
    if order:
        order["status"] = "banned"

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.reply_text(
        f"🔨 Аккаунт <code>{target}</code> забанен по заказу <code>{order_id}</code>.",
        parse_mode="HTML",
    )
    await callback.answer("Забанен")


async def handle_health(request: web.Request) -> web.Response:
    return web.json_response({"ok": True, "service": "clansitebot"})


async def handle_donate_notify(request: web.Request) -> web.Response:
    if WEBHOOK_SECRET:
        secret = request.headers.get("X-Webhook-Secret", "")
        if secret != WEBHOOK_SECRET:
            return web.json_response({"ok": False, "error": "Unauthorized"}, status=401)

    try:
        payload = await request.json()
    except Exception:
        return web.json_response({"ok": False, "error": "Invalid JSON"}, status=400)

    order_id = str(payload.get("order_id") or f"ord_{uuid.uuid4().hex[:10]}")
    account = str(payload.get("account") or "unknown")
    nick = str(payload.get("nick") or account)
    item = str(payload.get("item") or "unknown")
    price = int(payload.get("price") or 0)
    replace = bool(payload.get("replace", False))

    ORDERS[order_id] = {
        "order_id": order_id,
        "account": account,
        "nick": nick,
        "item": item,
        "price": price,
        "replace": replace,
        "status": "pending",
    }

    text = (
        "💎 <b>Новая заявка с сайта MyWolfClan</b>\n"
        f"• Заказ: <code>{order_id}</code>\n"
        f"• Аккаунт: <code>{account}</code>\n"
        f"• Ник MC: <code>{nick}</code>\n"
        f"• Товар: <b>{item}</b>\n"
        f"• Цена: <b>{price} WC</b>\n"
        f"• Замена: <b>{'да' if replace else 'нет'}</b>"
    )

    try:
        await bot.send_message(
            chat_id=ADMIN_ID,
            text=text,
            parse_mode="HTML",
            reply_markup=order_keyboard(order_id),
        )
    except Exception as exc:
        return web.json_response({"ok": False, "error": str(exc)}, status=500)

    return web.json_response({"ok": True, "order_id": order_id})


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
    response = await handler(request)
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "POST, GET, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, X-Webhook-Secret"
    return response


async def main() -> None:
    app = web.Application(middlewares=[cors_middleware])
    app.router.add_get("/", handle_health)
    app.router.add_get("/health", handle_health)
    app.router.add_post("/api/donate-notify", handle_donate_notify)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", PORT)
    await site.start()

    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await runner.cleanup()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
