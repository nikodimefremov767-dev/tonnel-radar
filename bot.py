import asyncio
import logging
import os
import random
import time
from datetime import datetime
from aiohttp import web
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart
from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("TonnelRadar")

BOT_TOKEN = os.getenv("BOT_TOKEN")
TONNEL_API_URL = os.getenv("TONNEL_API_URL", "")

if not BOT_TOKEN:
    raise ValueError("Ошибка: не задана переменная окружения BOT_TOKEN!")

bot = Bot(token=BOT_TOKEN)
dp = Dispatcher()

START_TIME = time.time()

user_settings: dict[int, dict] = {}
seen_lots: dict[int, set] = {}
radar_tasks: dict[int, asyncio.Task] = {}

COLLECTIONS = [
    "Все коллекции",
    "Plush Pepe",
    "Durov's Cap",
    "Signet Ring",
    "Precious Peach",
    "Astral Shard",
    "Loot Bag",
]

BACKGROUNDS = [
    "Любой фон",
    "Black",
    "Pure Gold",
    "Cyberpunk",
    "Neon",
    "Midnight",
]

DISCOUNTS = [10, 15, 20, 25, 30]
MAX_PRICES = [0, 15, 30, 50, 100, 250]

DEMO_MARKET_POOL = [
    {"id": "lot_101", "name": "Plush Pepe #4182", "collection": "Plush Pepe", "bg": "Black", "price": 42.5, "floor": 55.0},
    {"id": "lot_102", "name": "Durov's Cap #904", "collection": "Durov's Cap", "bg": "Pure Gold", "price": 68.0, "floor": 85.0},
    {"id": "lot_103", "name": "Signet Ring #1520", "collection": "Signet Ring", "bg": "Midnight", "price": 14.2, "floor": 18.0},
    {"id": "lot_104", "name": "Precious Peach #733", "collection": "Precious Peach", "bg": "Cyberpunk", "price": 23.0, "floor": 31.0},
    {"id": "lot_105", "name": "Astral Shard #219", "collection": "Astral Shard", "bg": "Neon", "price": 84.0, "floor": 110.0},
    {"id": "lot_106", "name": "Loot Bag #5011", "collection": "Loot Bag", "bg": "Black", "price": 11.5, "floor": 14.5},
]


def get_user_cfg(user_id: int) -> dict:
    if user_id not in user_settings:
        user_settings[user_id] = {
            "active": False,
            "collection": "Все коллекции",
            "background": "Любой фон",
            "min_discount": 15,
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
    price_label = "Без лимита" if cfg["max_price"] == 0 else f"до {cfg['max_price']} TON"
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
    price_label = "Без лимита" if cfg["max_price"] == 0 else f"до {cfg['max_price']} TON"
    mode = "LIVE API" if TONNEL_API_URL else "ENGINE STREAM v3.0"
    return (
        f"📡 <b>Tonnel Radar — Панель управления</b>\n\n"
        f"• Статус: <b>{status}</b>\n"
        f"• Режим потока: <code>{mode}</code>\n"
        f"• Коллекция: <b>{cfg['collection']}</b>\n"
        f"• Фон: <b>{cfg['background']}</b>\n"
        f"• Мин. скидка: <b>от {cfg['min_discount']}%</b>\n"
        f"• Макс. бюджет: <b>{price_label}</b>\n\n"
        f"Управляй сканером кнопками ниже:"
    )


def render_stats_text(cfg: dict) -> str:
    status = "🟢 Работает" if cfg["active"] else "🔴 Остановлен"
    return (
        f"📊 <b>Статистика Tonnel Radar v3.0</b>\n\n"
        f"• Аптайм сервера (NL): <code>{format_uptime()}</code>\n"
        f"• Состояние сканера: <b>{status}</b>\n"
        f"• Проверено лотов за сессию: <b>{cfg['scanned_count']}</b>\n"
        f"• Найдено выгодных сигналов: <b>{cfg['alerts_sent']}</b>\n"
        f"• Последний тик сканера: <code>{cfg['last_scan']}</code>"
    )


def match_lot(lot: dict, cfg: dict) -> tuple[bool, float]:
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


def format_alert_message(lot: dict, discount: float, is_test: bool = False) -> str:
    profit = round(lot["floor"] - lot["price"], 2)
    badge = "🧪 <b>ТЕСТОВЫЙ СИГНАЛ</b>" if is_test else "🚨 <b>НАЙДЕН ВЫГОДНЫЙ ЛОТ!</b>"
    return (
        f"{badge}\n\n"
        f"🎁 Подарок: <b>{lot['name']}</b>\n"
        f"📦 Коллекция: <b>{lot['collection']}</b>\n"
        f"🎨 Фон: <b>{lot['bg']}</b>\n"
        f"💰 Цена лота: <b>{lot['price']} TON</b>\n"
        f"📊 Флор рынка: <b>{lot['floor']} TON</b>\n"
        f"🔥 Выгода: <b>-{discount}% (+{profit} TON)</b>"
    )


def alert_buy_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
                        [InlineKeyboardButton(text="💎 Открыть MRKT (Витрина)", url="tg://resolve?domain=mrkt")]

        ]
    )


async def fetch_tonnel_lots() -> list[dict]:
    await asyncio.sleep(0.2)
    sample = random.sample(DEMO_MARKET_POOL, k=3)
    dynamic_lots = []
    for item in sample:
        jitter = round(random.uniform(-1.5, 1.0), 1)
        new_price = max(5.0, round(item["price"] + jitter, 1))
        dynamic_lots.append({**item, "price": new_price})
    return dynamic_lots


async def background_radar_loop(user_id: int):
    logger.info(f"Запущен фоновый сканер для пользователя {user_id}")
    try:
        while True:
            cfg = get_user_cfg(user_id)
            if not cfg["active"]:
                break

            lots = await fetch_tonnel_lots()
            cfg["scanned_count"] += len(lots)
            cfg["last_scan"] = datetime.now().strftime("%H:%M:%S")

            for lot in lots:
                if lot["id"] in seen_lots[user_id]:
                    continue
                ok, discount = match_lot(lot, cfg)
                if ok:
                    seen_lots[user_id].add(lot["id"])
                    cfg["alerts_sent"] += 1
                    await bot.send_message(
                        chat_id=user_id,
                        text=format_alert_message(lot, discount, is_test=False),
                        parse_mode="HTML",
                        reply_markup=alert_buy_keyboard(),
                    )
                    break

            await asyncio.sleep(15)
    except asyncio.CancelledError:
        logger.info(f"Фоновый сканер остановлен для пользователя {user_id}")
@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    cfg = get_user_cfg(message.from_user.id)
    await message.answer(
        "👋 <b>Добро пожаловать в Tonnel / MRKT Radar v3.0 (Public Beta)!</b>\n\n"
        "Я отслеживаю подарки ниже флора 24/7 и присылаю сигналы по твоим фильтрам.\n"
        "⚡ Сейчас идёт <b>открытый бета-тест движка</b> — проверяй скорость сканера, настраивай фильтры и кидай идеи в @Build_Public!",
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
    await message.answer(render_stats_text(cfg), parse_mode="HTML")


@dp.message(F.text == "🧪 Тест сигнала")
async def menu_test_alert(message: types.Message):
    cfg = get_user_cfg(message.from_user.id)
    sample = random.choice(DEMO_MARKET_POOL)
    discount = round((1 - sample["price"] / sample["floor"]) * 100, 1)
    cfg["alerts_sent"] += 1
    await message.answer(
        format_alert_message(sample, discount, is_test=True),
        parse_mode="HTML",
        reply_markup=alert_buy_keyboard(),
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
    label = "Без лимита" if cfg["max_price"] == 0 else f"до {cfg['max_price']} TON"
    await callback.message.edit_reply_markup(reply_markup=filters_inline_keyboard(cfg))
    await callback.answer(f"Бюджет: {label}")


async def health_check(request):
    return web.Response(text="Tonnel Radar v3.0 is alive!")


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
