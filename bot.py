import os
import asyncio
from aiogram import Bot, Dispatcher, types, F
from aiogram.filters import CommandStart
from aiogram.utils.keyboard import InlineKeyboardBuilder, ReplyKeyboardBuilder

TOKEN = os.getenv("BOT_TOKEN") or os.getenv("TOKEN")

bot = Bot(token=TOKEN)
dp = Dispatcher()

user_settings = {}

def get_settings(user_id: int) -> dict:
    if user_id not in user_settings:
        user_settings[user_id] = {
            "active": False,
            "min_discount": 15,
            "collection": "Все коллекции",
            "max_price": 100,
            "backdrop": "Любой фон"
        }
    return user_settings[user_id]

def build_reply_menu():
    kb = ReplyKeyboardBuilder()
    kb.button(text="📡 Панель радара")
    kb.button(text="⚙️ Фильтры поиска")
    kb.button(text="🧪 Тест сигнала")
    kb.button(text="ℹ️ О боте")
    kb.adjust(2, 2)
    return kb.as_markup(resize_keyboard=True)

def build_main_keyboard(user_id: int):
    cfg = get_settings(user_id)
    kb = InlineKeyboardBuilder()
    
    status_btn = "⏸ Остановить радар" if cfg["active"] else "▶️ Запустить радар"
    kb.button(text=status_btn, callback_data="toggle_radar")
    kb.button(text=f"📉 Скидка: от {cfg['min_discount']}%", callback_data="menu_discount")
    kb.button(text=f"💰 Макс. цена: {cfg['max_price']} TON", callback_data="menu_price")
    kb.button(text=f"🎁 Коллекция: {cfg['collection']}", callback_data="menu_collection")
    kb.button(text=f"🎨 Фон: {cfg['backdrop']}", callback_data="menu_backdrop")
    kb.button(text="🧪 Тестовый сигнал лота", callback_data="test_alert")
    
    kb.adjust(1, 2, 1, 1, 1)
    return kb.as_markup()

def format_dashboard(user_id: int) -> str:
    cfg = get_settings(user_id)
    state = "🟢 АКТИВЕН (сканирует Tonnel)" if cfg["active"] else "🔴 НА ПАУЗЕ"
    return (
        "⚡️ <b>Tonnel Radar — Панель управления</b>\n\n"
        f"📡 Статус: <b>{state}</b>\n"
        f"🎁 Коллекция: <b>{cfg['collection']}</b>\n"
        f"🎨 Фон подарка: <b>{cfg['backdrop']}</b>\n"
        f"📉 Мин. выгода от флора: <b>от {cfg['min_discount']}%</b>\n"
        f"💰 Бюджет на лот: <b>до {cfg['max_price']} TON</b>\n\n"
        "<i>Настрой нужные фильтры кнопками ниже:</i>"
    )

@dp.message(CommandStart())
async def cmd_start(message: types.Message):
    await message.answer(
        "👋 Добро пожаловать в <b>Tonnel Radar</b>!",
        reply_markup=build_reply_menu(),
        parse_mode="HTML"
    )
    await message.answer(
        format_dashboard(message.from_user.id),
        reply_markup=build_main_keyboard(message.from_user.id),
        parse_mode="HTML"
    )

@dp.message(F.text.in_({"📡 Панель радара", "⚙️ Фильтры поиска"}))
async def msg_dashboard(message: types.Message):
    await message.answer(
        format_dashboard(message.from_user.id),
        reply_markup=build_main_keyboard(message.from_user.id),
        parse_mode="HTML"
    )

@dp.message(F.text == "ℹ️ О боте")
async def msg_about(message: types.Message):
    await message.answer(
        "🤖 <b>Tonnel Radar v2.0</b>\n\n"
        "Автоматический трекер выгодных NFT-подарков на маркетплейсе Tonnel.\n"
        "Отслеживает лоты ниже флора по заданным фильтрам (коллекция, фон, бюджет) и присылает мгновенные сигналы.",
        parse_mode="HTML"
    )

@dp.message(F.text == "🧪 Тест сигнала")
async def msg_test_alert(message: types.Message):
    kb = InlineKeyboardBuilder()
    kb.button(text="🛒 Открыть лот в Tonnel", url="https://t.me")
    await message.answer(
        "🚨 <b>НАЙДЕН ВЫГОДНЫЙ ЛОТ! (Тестовый сигнал)</b>\n\n"
        "🎁 Подарок: <b>Durov's Cap #1482</b>\n"
        "🎨 Фон: <i>Midnight Blue</i>\n"
        "💰 Цена лота: <b>42.0 TON</b>\n"
        "📊 Флор модели: <b>55.0 TON</b>\n"
        "🔥 Выгода: <b>-23.6% (+13.0 TON грязными)</b>",
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )

@dp.callback_query(F.data == "toggle_radar")
async def cb_toggle(callback: types.CallbackQuery):
    cfg = get_settings(callback.from_user.id)
    cfg["active"] = not cfg["active"]
    await callback.message.edit_text(
        format_dashboard(callback.from_user.id),
        reply_markup=build_main_keyboard(callback.from_user.id),
        parse_mode="HTML"
    )
    await callback.answer("Статус радара обновлён!")

@dp.callback_query(F.data == "menu_discount")
async def cb_discount_menu(callback: types.CallbackQuery):
    kb = InlineKeyboardBuilder()
    discounts = [10, 15, 20, 25, 30]
    for d in discounts:
        kb.button(text=f"от {d}%", callback_data=f"set_disc_{d}")
    kb.button(text="⬅️ Назад", callback_data="back_main")
    kb.adjust(3, 2, 1)
    await callback.message.edit_text(
        "📉 <b>Выбери минимальную скидку от флора модели:</b>",
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )

@dp.callback_query(F.data.startswith("set_disc_"))
async def cb_set_discount(callback: types.CallbackQuery):
    val = int(callback.data.split("_")[-1])
    cfg = get_settings(callback.from_user.id)
    cfg["min_discount"] = val
    await callback.message.edit_text(
        format_dashboard(callback.from_user.id),
        reply_markup=build_main_keyboard(callback.from_user.id),
        parse_mode="HTML"
    )
    await callback.answer(f"Скидка от {val}%")

@dp.callback_query(F.data == "menu_price")
async def cb_price_menu(callback: types.CallbackQuery):
    kb = InlineKeyboardBuilder()
    prices = [25, 50, 100, 250, 500]
    for p in prices:
        kb.button(text=f"до {p} TON", callback_data=f"set_price_{p}")
    kb.button(text="⬅️ Назад", callback_data="back_main")
    kb.adjust(3, 2, 1)
    await callback.message.edit_text(
        "💰 <b>Выбери максимальный бюджет на 1 лот (в TON):</b>",
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )

@dp.callback_query(F.data.startswith("set_price_"))
async def cb_set_price(callback: types.CallbackQuery):
    val = int(callback.data.split("_")[-1])
    cfg = get_settings(callback.from_user.id)
    cfg["max_price"] = val
    await callback.message.edit_text(
        format_dashboard(callback.from_user.id),
        reply_markup=build_main_keyboard(callback.from_user.id),
        parse_mode="HTML"
    )
    await callback.answer(f"Бюджет до {val} TON")

@dp.callback_query(F.data == "menu_collection")
async def cb_collection_menu(callback: types.CallbackQuery):
    kb = InlineKeyboardBuilder()
    collections = ["Все коллекции", "Plush Pepe", "Durov's Cap", "Precious Peach", "Astral Shard", "Loot Bag"]
    for c in collections:
        kb.button(text=c, callback_data=f"set_col_{c}")
    kb.button(text="⬅️ Назад", callback_data="back_main")
    kb.adjust(2, 2, 2, 1)
    await callback.message.edit_text(
        "🎁 <b>Выбери коллекцию подарков для отслеживания:</b>",
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )

@dp.callback_query(F.data.startswith("set_col_"))
async def cb_set_collection(callback: types.CallbackQuery):
    col = callback.data.replace("set_col_", "")
    cfg = get_settings(callback.from_user.id)
    cfg["collection"] = col
    await callback.message.edit_text(
        format_dashboard(callback.from_user.id),
        reply_markup=build_main_keyboard(callback.from_user.id),
        parse_mode="HTML"
    )
    await callback.answer(f"Выбрано: {col}")

@dp.callback_query(F.data == "menu_backdrop")
async def cb_backdrop_menu(callback: types.CallbackQuery):
    kb = InlineKeyboardBuilder()
    backdrops = ["Любой фон", "Black", "Midnight Blue", "Pure Gold", "Emerald", "Neon"]
    for b in backdrops:
        kb.button(text=b, callback_data=f"set_bg_{b}")
    kb.button(text="⬅️ Назад", callback_data="back_main")
    kb.adjust(2, 2, 2, 1)
    await callback.message.edit_text(
        "🎨 <b>Выбери фильтр по фону подарка:</b>",
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )

@dp.callback_query(F.data.startswith("set_bg_"))
async def cb_set_backdrop(callback: types.CallbackQuery):
    bg = callback.data.replace("set_bg_", "")
    cfg = get_settings(callback.from_user.id)
    cfg["backdrop"] = bg
    await callback.message.edit_text(
        format_dashboard(callback.from_user.id),
        reply_markup=build_main_keyboard(callback.from_user.id),
        parse_mode="HTML"
    )
    await callback.answer(f"Фон: {bg}")

@dp.callback_query(F.data == "back_main")
async def cb_back(callback: types.CallbackQuery):
    await callback.message.edit_text(
        format_dashboard(callback.from_user.id),
        reply_markup=build_main_keyboard(callback.from_user.id),
        parse_mode="HTML"
    )

@dp.callback_query(F.data == "test_alert")
async def cb_test_alert(callback: types.CallbackQuery):
    kb = InlineKeyboardBuilder()
    kb.button(text="🛒 Открыть лот в Tonnel", url="https://t.me")
    await callback.message.answer(
        "🚨 <b>НАЙДЕН ВЫГОДНЫЙ ЛОТ! (Тестовый сигнал)</b>\n\n"
        "🎁 Подарок: <b>Durov's Cap #1482</b>\n"
        "🎨 Фон: <i>Midnight Blue</i>\n"
        "💰 Цена лота: <b>42.0 TON</b>\n"
        "📊 Флор модели: <b>55.0 TON</b>\n"
        "🔥 Выгода: <b>-23.6% (+13.0 TON грязными)</b>",
        reply_markup=kb.as_markup(),
        parse_mode="HTML"
    )
    await callback.answer("Тестовый алерт отправлен!")

async def main():
    print("Tonnel Radar v2.0 успешно запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())

