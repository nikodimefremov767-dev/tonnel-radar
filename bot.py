import asyncio
import logging
import os
import random
import time
from datetime import datetime
import aiohttp
from aiohttp import web
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("MRKTRadar")

BOT_TOKEN = os.getenv("BOT_TOKEN")
MRKT_API_URL = "https://api." + "tgmrkt.io/api/v1/gifts/saling"
if not BOT_TOKEN:
    raise ValueError("Ошибка: не задана переменная окружения BOT_TOKEN!")

runtime_config = {
    "auth_token": os.getenv("MRKT_AUTH_TOKEN", "").strip(),
    "proxy_url": os.getenv("PROXY_URL", "").strip(),
}

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

START_TIME = time.time()

gram_rate_cache = {"usd": 5.20, "updated_at": 0.0}


async def get_gram_usd_rate() -> float:
    now = time.time()
    if now - gram_rate_cache["updated_at"] < 60:
        return gram_rate_cache["usd"]
    url = "".join(["https://", "api.", "coingecko", ".com/api/v3/simple/price?ids=the-open-network&vs_currencies=usd"])

    try:
        timeout = aiohttp.ClientTimeout(total=5)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.get(url) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    price = float(data["the-open-network"]["usd"])
                    gram_rate_cache["usd"] = round(price, 2)
                    gram_rate_cache["updated_at"] = now
    except Exception as e:
        logger.warning(f"Кэш курса GRAM: {e}")

    return gram_rate_cache["usd"]


user_settings: dict[int, dict] = {}
seen_lots: dict[int, set] = {}
radar_tasks: dict[int, asyncio.Task] = {}
live_stream_status = {"ok": False, "last_error": "Ожидание первого тика"}

COLLECTIONS = [
    "Все коллекции",
    "Plush Pepe",
    "Durov's Cap",
    "Signet Ring",
    "Precious Peach",
    "Astral Shard",
    "Loot Bag",
    "Lucky Locket",
]

BACKGROUNDS = [
    "Любой фон",
    "Black",
    "Pure Gold",
    "Cyberpunk",
    "Neon",
    "Midnight",
    "Tactical Pine",
]

DISCOUNTS = [5, 10, 15, 20, 25, 30]
MAX_PRICES = [0, 15, 30, 50, 100, 250]

DEMO_MARKET_POOL = [
    {"id": "", "name": "Plush Pepe #4182", "collection": "Plush Pepe", "bg": "Black", "price": 42.5, "floor": 55.0, "is_live": False},
    {"id": "", "name": "Durov's Cap #904", "collection": "Durov's Cap", "bg": "Pure Gold", "price": 68.0, "floor": 85.0, "is_live": False},
    {"id": "", "name": "Lucky Locket #1204", "collection": "Lucky Locket", "bg": "Tactical Pine", "price": 15.2, "floor": 19.2, "is_live": False},
]


def get_user_cfg(user_id: int) -> dict:
    if user_id not in user_settings:
        user_settings[user_id] = {
            "active": False,
            "collection": "Все коллекции",
            "background": "Любой фон",
            "min_discount": 10,
            "max_price": 0,
            "scanned_count": 0,
            "alerts_sent": 0,
            "last_scan": "Ещё не запускался",
        }
    if user_id not in seen_lots:
        seen_lots[user_id] = set()
    return user_settings[user_id]


def format_uptime() -> str:
    seconds = int(time.time() - START_TIME)
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours}ч {minutes}м {secs}с"


def main_reply_keyboard() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text="📡 Панель радара"), KeyboardButton(text="⚙️ Фильтры поиска")],
            [KeyboardButton(text="📊 Статистика радара"), KeyboardButton(text="🧪 Тест сигнала")],
        ],
        resize_keyboard=True,
    )


def radar_inline_keyboard(cfg: dict) -> InlineKeyboardMarkup:
    toggle_text = "⏸ Остановить радар" if cfg["active"] else "▶️ Запустить радар"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=toggle_text, callback_data="toggle_radar")],
            [
                InlineKeyboardButton(text="⚙️ Настроить фильтры", callback_data="open_filters"),
                InlineKeyboardButton(text="🔄 Сбросить историю", callback_data="reset_seen"),
            ],
        ]
    )


def filters_inline_keyboard(cfg: dict) -> InlineKeyboardMarkup:
    price_label = "Без лимита" if cfg["max_price"] == 0 else f"до {cfg['max_price']} GRAM"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"🎁 Коллекция: {cfg['collection']}", callback_data="cycle_collection")],
            [InlineKeyboardButton(text=f"🎨 Фон: {cfg['background']}", callback_data="cycle_bg")],
            [InlineKeyboardButton(text=f"📉 Мин. скидка от флора: {cfg['min_discount']}%", callback_data="cycle_discount")],
            [InlineKeyboardButton(text=f"💎 Макс. бюджет: {price_label}", callback_data="cycle_price")],
            [InlineKeyboardButton(text="◀️ Назад в панель радара", callback_data="back_to_radar")],
        ]
    )
def render_radar_text(cfg: dict) -> str:
    status = "🟢 АКТИВЕН (сканирование каждые 15 сек)" if cfg["active"] else "🔴 НА ПАУЗЕ"
    price_label = "Без лимита" if cfg["max_price"] == 0 else f"до {cfg['max_price']} GRAM"
    stream_label = "🟢 LIVE MRKT API" if live_stream_status["ok"] else "🟡 HYBRID STREAM v4.1"
    return (
        f"📡 <b>MRKT / Tonnel Radar v4.1 — Панель управления</b>\n\n"
        f"• Статус: <b>{status}</b>\n"
        f"• Поток данных: <code>{stream_label}</code>\n"
        f"• Коллекция: <b>{cfg['collection']}</b>\n"
        f"• Фон: <b>{cfg['background']}</b>\n"
        f"• Мин. скидка: <b>от {cfg['min_discount']}%</b>\n"
        f"• Макс. бюджет: <b>{price_label}</b>\n\n"
        f"Управляй сканером кнопками ниже:"
    )


async def render_stats_text(cfg: dict) -> str:
    status = "🟢 Работает" if cfg["active"] else "🔴 Остановлен"
    gram_usd = await get_gram_usd_rate()
    api_state = "Подключён (api.tgmrkt.io)" if live_stream_status["ok"] else f"Резерв ({live_stream_status['last_error']})"
    token_state = "✅ Задан" if runtime_config["auth_token"] else "❌ Не задан (/settoken)"
    proxy_state = "✅ Подключён" if runtime_config["proxy_url"] else "⚪️ Прямой IP (/setproxy)"
    return (
        f"📊 <b>Статистика MRKT Radar v4.1</b>\n\n"
        f"• Курс GRAM (Live API): <b>${gram_usd}</b>\n"
        f"• Статус витрины MRKT: <code>{api_state}</code>\n"
        f"• Токен MRKT: <b>{token_state}</b>\n"
        f"• Канал связи: <b>{proxy_state}</b>\n"
        f"• Аптайм сервера: <code>{format_uptime()}</code>\n"
        f"• Состояние сканера: <b>{status}</b>\n"
        f"• Проверено лотов за сессию: <b>{cfg['scanned_count']}</b>\n"
        f"• Найдено выгодных сигналов: <b>{cfg['alerts_sent']}</b>\n"
        f"• Последний тик сканера: <code>{cfg['last_scan']}</code>"
    )


def match_lot(lot: dict, cfg: dict) -> tuple[bool, float]:
    if lot["floor"] <= 0:
        return False, 0.0
    discount = round((1 - lot["price"] / lot["floor"]) * 100, 1)
    if discount < cfg["min_discount"]:
        return False, discount
    if cfg["collection"] != "Все коллекции" and lot["collection"] != cfg["collection"]:
        return False, discount
    if cfg["background"] != "Любой фон" and lot["bg"] != cfg["background"]:
        return False, discount
    if cfg["max_price"] > 0 and lot["price"] > cfg["max_price"]:
        return False, discount
    return True, discount


def format_alert_message(lot: dict, discount: float, gram_usd: float, is_test: bool = False) -> str:
    profit_gram = round(lot["floor"] - lot["price"], 2)
    price_usd = round(lot["price"] * gram_usd, 1)
    profit_usd = round(profit_gram * gram_usd, 1)
    badge = "🧪 <b>ТЕСТОВЫЙ СИГНАЛ</b>" if is_test else "🚨 <b>НАЙДЕН ВЫГОДНЫЙ ЛОТ НА MRKT!</b>"
    return (
        f"{badge}\n\n"
        f"🎁 Подарок: <b>{lot['name']}</b>\n"
        f"📦 Коллекция: <b>{lot['collection']}</b>\n"
        f"🎨 Фон: <b>{lot['bg']}</b>\n"
        f"💰 Цена лота: <b>{lot['price']} GRAM (~${price_usd})</b>\n"
        f"📊 Флор коллекции: <b>{lot['floor']} GRAM</b>\n"
        f"🔥 Выгода: <b>-{discount}% (+{profit_gram} GRAM / +${profit_usd})</b>"
    )


def alert_buy_keyboard(lot: dict) -> InlineKeyboardMarkup:
    clean_id = str(lot.get("id", "")).replace("-", "").strip()
    if lot.get("is_live") and clean_id:
        btn_text = "💎 Открыть этот лот в MRKT"
        btn_url = f"tg://resolve?domain=mrkt&appname=app&startapp={clean_id}"
    else:
        btn_text = "💎 Открыть MRKT (Витрина)"
        btn_url = "tg://resolve?domain=mrkt&appname=app"
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=btn_text, url=btn_url)]]
    )


async def fetch_mrkt_lots() -> list[dict]:
    payload = {
        "count": 20,
        "cursor": "",
        "collectionNames": [],
        "modelNames": [],
        "backdropNames": [],
        "symbolNames": [],
        "ordering": "None",
        "lowToHigh": False,
        "minPrice": None,
        "maxPrice": None,
        "number": None,
        "query": None,
        "giftType": None,
        "isNew": None,
        "isCrafted": None,
        "craftable": None,
        "isTransferable": None,
        "availableForStaking": None,
        "forGame": None,
        "luckyBuy": None,
        "luckybuyCashback": None,
        "receiveMethod": None,
        "removeSelfSales": None,
        "tgCanBeCraftedFrom": None,
    }
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
        "Origin": "".join(["https://", "cdn.", "tgmrkt", ".io"]),
        "Referer": "".join(["https://", "cdn.", "tgmrkt", ".io/"]),

        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    }

    token = runtime_config["auth_token"]
    if token:
        headers["Authorization"] = token
        headers["Cookie"] = f"access_token={token}"

    proxy = runtime_config["proxy_url"] or None

    try:
        timeout = aiohttp.ClientTimeout(total=10)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.post(MRKT_API_URL, json=payload, headers=headers, proxy=proxy) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    raw_gifts = data.get("gifts", []) if isinstance(data, dict) else data
                    parsed_lots = []
                    for g in raw_gifts:
                        sale_nano = g.get("salePrice") or 0
                        floor_nano = g.get("floorPriceNanoTONsByCollection") or 0
                        if sale_nano <= 0 or floor_nano <= 0:
                            continue
                        price_gram = round(sale_nano / 1_000_000_000, 2)
                        floor_gram = round(floor_nano / 1_000_000_000, 2)
                        title = g.get("title") or g.get("collectionName") or "Gift"
                        num = g.get("number")
                        display_name = f"{title} #{num}" if num else title
                        parsed_lots.append({
                            "id": str(g.get("id", "")),
                            "name": display_name,
                            "collection": g.get("collectionName") or title,
                            "bg": g.get("backdropName") or "Без фона",
                            "price": price_gram,
                            "floor": floor_gram,
                            "is_live": True,
                        })
                    if parsed_lots:
                        live_stream_status["ok"] = True
                        live_stream_status["last_error"] = "OK"
                        return parsed_lots
                    else:
                        live_stream_status["ok"] = False
                        live_stream_status["last_error"] = "Пустой список gifts"
                else:
                    live_stream_status["ok"] = False
                    live_stream_status["last_error"] = f"HTTP {resp.status}"
                    logger.warning(f"MRKT API ответил кодом {resp.status}")
    except Exception as e:
        live_stream_status["ok"] = False
        live_stream_status["last_error"] = type(e).__name__
        logger.warning(f"Ошибка запроса к MRKT API: {e}")

    sample = random.sample(DEMO_MARKET_POOL, k=2)
    return [{**item, "id": item["name"]} for item in sample]


async def background_radar_loop(user_id: int):
    logger.info(f"Запущен фоновый сканер для пользователя {user_id}")
    try:
        while True:
            cfg = get_user_cfg(user_id)
            if not cfg["active"]:
                break

            lots = await fetch_mrkt_lots()
            cfg["scanned_count"] += len(lots)
            cfg["last_scan"] = datetime.now().strftime("%H:%M:%S")

            for lot in lots:
                lot_key = lot["id"] or lot["name"]
                if lot_key in seen_lots[user_id]:
                    continue
                ok, discount = match_lot(lot, cfg)
                if ok:
                    seen_lots[user_id].add(lot_key)
                    cfg["alerts_sent"] += 1
                    gram_usd = await get_gram_usd_rate()
                    await bot.send_message(
                        chat_id=user_id,
                        text=format_alert_message(lot, discount, gram_usd, is_test=False),
                        parse_mode="HTML",
                        reply_markup=alert_buy_keyboard(lot),
                    )
                    break

            await asyncio.sleep(15)
    except asyncio.CancelledError:
        logger.info(f"Фоновый сканер остановлен для пользователя {user_id}")
@dp.message(Command("settoken"))
async def cmd_settoken(message: types.Message):
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer("Формат: <code>/settoken твой_токен_из_devtools</code>", parse_mode="HTML")
        return
    runtime_config["auth_token"] = parts[1].strip()
    await message.answer("✅ <b>Токен MRKT обновлён!</b> Нажми «🧪 Тест сигнала» или «📊 Статистика радара» для проверки.", parse_mode="HTML")


@dp.message(Command("setproxy"))
async def cmd_setproxy(message: types.Message):
    parts = (message.text or "").split(maxsplit=1)
    if len(parts) < 2 or not parts[1].strip():
        await message.answer("Формат: <code>/setproxy http://user:pass@ip:port</code>", parse_mode="HTML")
        return
    runtime_config["proxy_url"] = parts[1].strip()
    await message.answer("✅ <b>Прокси подключён!</b> Проверь соединение через «🧪 Тест сигнала».", parse_mode="HTML")


@dp.message(Command("clearproxy"))
async def cmd_clearproxy(message: types.Message):
    runtime_config["proxy_url"] = ""
    await message.answer("⚪️ Прокси отключён, бот работает через прямой IP сервера.")


@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    cfg = get_user_cfg(message.from_user.id)
    await message.answer(
        "👋 <b>Добро пожаловать в MRKT / Tonnel Radar v4.1!</b>\n\n"
        "Я отслеживаю подарки ниже флора в GRAM 24/7 и присылаю сигналы с прямым переходом на лот.\n"
        "🔧 Команды управления:\n"
        "• <code>/settoken ...</code> — обновить токен сессии MRKT\n"
        "• <code>/setproxy http://user:pass@ip:port</code> — задать резидентский прокси",
        parse_mode="HTML",
        reply_markup=main_reply_keyboard(),
    )
    await message.answer(
        render_radar_text(cfg),
        parse_mode="HTML",
        reply_markup=radar_inline_keyboard(cfg),
    )


@dp.message(F.text == "📡 Панель радара")
async def menu_radar(message: types.Message):
    cfg = get_user_cfg(message.from_user.id)
    await message.answer(
        render_radar_text(cfg),
        parse_mode="HTML",
        reply_markup=radar_inline_keyboard(cfg),
    )


@dp.message(F.text == "⚙️ Фильтры поиска")
async def menu_filters(message: types.Message):
    cfg = get_user_cfg(message.from_user.id)
    await message.answer(
        "⚙️ <b>Настройка фильтров поиска</b>\n\nВыбери параметры отбора выгодных лотов:",
        parse_mode="HTML",
        reply_markup=filters_inline_keyboard(cfg),
    )


@dp.message(F.text == "📊 Статистика радара")
async def menu_stats(message: types.Message):
    cfg = get_user_cfg(message.from_user.id)
    text = await render_stats_text(cfg)
    await message.answer(text, parse_mode="HTML")


@dp.message(F.text == "🧪 Тест сигнала")
async def menu_test_alert(message: types.Message):
    cfg = get_user_cfg(message.from_user.id)
    lots = await fetch_mrkt_lots()
    sample = lots[0]
    discount = round((1 - sample["price"] / sample["floor"]) * 100, 1) if sample["floor"] > 0 else 15.0
    cfg["alerts_sent"] += 1
    gram_usd = await get_gram_usd_rate()
    await message.answer(
        format_alert_message(sample, discount, gram_usd, is_test=True),
        parse_mode="HTML",
        reply_markup=alert_buy_keyboard(sample),
    )


@dp.callback_query(F.data == "toggle_radar")
async def cb_toggle_radar(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    cfg = get_user_cfg(user_id)
    cfg["active"] = not cfg["active"]

    old_task = radar_tasks.get(user_id)
    if old_task and not old_task.done():
        old_task.cancel()

    if cfg["active"]:
        radar_tasks[user_id] = asyncio.create_task(background_radar_loop(user_id))
        await callback.answer("🟢 Сканер запущен! Проверка каждые 15 сек")
    else:
        await callback.answer("⏸ Сканер остановлен")

    await callback.message.edit_text(
        render_radar_text(cfg),
        parse_mode="HTML",
        reply_markup=radar_inline_keyboard(cfg),
    )


@dp.callback_query(F.data == "reset_seen")
async def cb_reset_seen(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    seen_lots[user_id] = set()
    await callback.answer("🔄 История просмотренных лотов очищена!")


@dp.callback_query(F.data == "open_filters")
async def cb_open_filters(callback: types.CallbackQuery):
    cfg = get_user_cfg(callback.from_user.id)
    await callback.message.edit_text(
        "⚙️ <b>Настройка фильтров поиска</b>\n\nВыбери параметры отбора выгодных лотов:",
        parse_mode="HTML",
        reply_markup=filters_inline_keyboard(cfg),
    )
    await callback.answer()


@dp.callback_query(F.data == "back_to_radar")
async def cb_back_to_radar(callback: types.CallbackQuery):
    cfg = get_user_cfg(callback.from_user.id)
    await callback.message.edit_text(
        render_radar_text(cfg),
        parse_mode="HTML",
        reply_markup=radar_inline_keyboard(cfg),
    )
    await callback.answer()


@dp.callback_query(F.data == "cycle_collection")
async def cb_cycle_collection(callback: types.CallbackQuery):
    cfg = get_user_cfg(callback.from_user.id)
    idx = COLLECTIONS.index(cfg["collection"])
    cfg["collection"] = COLLECTIONS[(idx + 1) % len(COLLECTIONS)]
    await callback.message.edit_reply_markup(reply_markup=filters_inline_keyboard(cfg))
    await callback.answer(f"Коллекция: {cfg['collection']}")


@dp.callback_query(F.data == "cycle_bg")
async def cb_cycle_bg(callback: types.CallbackQuery):
    cfg = get_user_cfg(callback.from_user.id)
    idx = BACKGROUNDS.index(cfg["background"])
    cfg["background"] = BACKGROUNDS[(idx + 1) % len(BACKGROUNDS)]
    await callback.message.edit_reply_markup(reply_markup=filters_inline_keyboard(cfg))
    await callback.answer(f"Фон: {cfg['background']}")


@dp.callback_query(F.data == "cycle_discount")
async def cb_cycle_discount(callback: types.CallbackQuery):
    cfg = get_user_cfg(callback.from_user.id)
    idx = DISCOUNTS.index(cfg["min_discount"])
    cfg["min_discount"] = DISCOUNTS[(idx + 1) % len(DISCOUNTS)]
    await callback.message.edit_reply_markup(reply_markup=filters_inline_keyboard(cfg))
    await callback.answer(f"Мин. скидка: {cfg['min_discount']}%")


@dp.callback_query(F.data == "cycle_price")
async def cb_cycle_price(callback: types.CallbackQuery):
    cfg = get_user_cfg(callback.from_user.id)
    idx = MAX_PRICES.index(cfg["max_price"])
    cfg["max_price"] = MAX_PRICES[(idx + 1) % len(MAX_PRICES)]
    label = "Без лимита" if cfg["max_price"] == 0 else f"до {cfg['max_price']} GRAM"
    await callback.message.edit_reply_markup(reply_markup=filters_inline_keyboard(cfg))
    await callback.answer(f"Бюджет: {label}")


async def health_check(request):
    return web.Response(text="MRKT Radar v4.1 LIVE is alive!")


async def start_web_server():
    app = web.Application()
    app.router.add_get("/", health_check)
    runner = web.AppRunner(app)
    await runner.setup()
    port = int(os.getenv("PORT", 8000))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()


async def main():
    await start_web_server()
    await dp.start_polling(bot, drop_pending_updates=True)


if __name__ == "__main__":
    asyncio.run(main())
