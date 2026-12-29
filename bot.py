import asyncio
import logging
from io import BytesIO

from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    BotCommand,
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    Message,
    ReplyKeyboardMarkup,
)

import config
from image_processor import (
    ImageInputError,
    aspect_difference,
    iter_story_documents,
    make_test_image,
    open_image,
    target_size,
)

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("stenkacraft")

if not config.BOT_TOKEN:
    raise RuntimeError("Set BOT_TOKEN in the environment.")

bot = Bot(
    config.BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML),
)
dp = Dispatcher(storage=MemoryStorage())
job_lock = asyncio.Lock()


class Form(StatesGroup):
    choosing_parts = State()
    choosing_layout = State()
    choosing_mode = State()


MAIN_MENU = ReplyKeyboardMarkup(
    keyboard=[
        [KeyboardButton(text="✂️ Создать стенку")],
        [
            KeyboardButton(text="🌟 Для чего это"),
            KeyboardButton(text="📘 Инструкция"),
        ],
        [KeyboardButton(text="❤️ О проекте")],
    ],
    resize_keyboard=True,
    input_field_placeholder="Выбери действие или отправь изображение",
)

WELCOME_TEXT = (
    "Привет! 👋\n\n"
    "<b>StenkaCraft</b> превращает одно изображение в набор плиток для оформления "
    "профиля Telegram сторисами. Загрузи картинку, выбери размер стенки и получи "
    "готовые файлы. Никакой ручной нарезки и шаманства с редакторами. ✨\n\n"
    "Начни с кнопки <b>«✂️ Создать стенку»</b> или открой инструкцию ниже."
)

ABOUT_TEXT = (
    "🌟 <b>Что такое стенка сторис?</b>\n\n"
    "Это несколько историй, которые вместе складываются в одну большую картинку "
    "на странице профиля. Каждая история — отдельная плитка, а все плитки "
    "составляют общий рисунок.\n\n"
    "StenkaCraft делит изображение на 3, 4, 6, 8, 9, 10, 12 или 16 частей. "
    "Можно выбрать сетку в две или три колонки, если она подходит для выбранного количества плиток.\n\n"
    "Идея простая: выбираешь изображение — бот делает техническую работу."
)

INSTRUCTION_TEXT = (
    "📘 <b>Как создать стенку сторис</b>\n\n"
    "<b>1. Подготовь изображение</b>\n"
    "Выбери картинку, которую хочешь видеть на странице профиля. Лучше использовать "
    "изображение с хорошим разрешением и без важных деталей у самых краёв.\n\n"
    "<b>2. Отправь его боту</b>\n"
    "Нажми «✂️ Создать стенку» и отправь изображение. Лучше отправлять его "
    "<b>как файл</b>: Telegram может сжать фотографию, а файл сохранит исходное качество.\n\n"
    "<b>3. Выбери количество плиток</b>\n"
    "Доступно 3, 4, 6, 8, 9, 10, 12 или 16 частей. Для каждой стенки можно выбрать две или три колонки, "
    "если выбранное количество плиток делится на них без остатка. Интерфейсы Telegram отличаются, поэтому выбери вариант, "
    "который соответствует отображению историй в твоём профиле.\n\n"
    "<b>4. Выбери способ размещения</b>\n"
    "• <b>Заполнить (обрезка)</b> — изображение заполнит всю сетку, но края могут обрезаться.\n"
    "• <b>Вписать (с полями)</b> — изображение поместится целиком, а свободное место "
    "будет заполнено размытым фоном.\n\n"
    "<b>5. Получи плитки</b>\n"
    "Бот пришлёт отдельные файлы с нумерацией. Публикуй их <b>строго по порядку: "
    "1/N, 2/N, 3/N и так далее</b>. Не меняй порядок и не пропускай файлы, иначе стенка соберётся неправильно.\n\n"
    "🔢 <b>Как устроена нумерация:</b> бот начинает нарезку с плитки в <b>правом нижнем углу</b>, "
    "затем идёт влево по нижнему ряду и продолжает рядами снизу вверх. Поэтому файл 1/N — "
    "это нижняя правая плитка. Публикуй файлы именно в порядке, в котором бот их прислал.\n\n"
    "💡 <b>Полезно знать</b>\n"
    "• Маленькое изображение при большом количестве частей может выглядеть размытым.\n"
    "• В режиме «Заполнить» часть изображения может не попасть в стенку.\n"
    "• Проверь отображение на своём устройстве: интерфейс Telegram может отличаться между клиентами.\n\n"
    "Команда /cancel отменяет текущий выбор."
)

PROJECT_TEXT = (
    "❤️ <b>StenkaCraft — бесплатный Open Source-проект STRIENEON Software.</b>\n\n"
    "Бот создан, чтобы нарезка сторис была доступна без платных подписок и лишних "
    "сложностей. Мы стремимся не собирать лишние данные: изображения обрабатываются "
    "во время работы и не добавляются в постоянную пользовательскую галерею.\n\n"
    "При этом Telegram и хостинг могут обрабатывать технические данные по своим правилам. "
    "Не отправляй боту конфиденциальные изображения.\n\n"
    "Исходный код проекта открыт: https://github.com/striemvn/StenkaCraft"
)


def cancel_button():
    return [InlineKeyboardButton(text="✖️ Отмена", callback_data="flow:cancel")]


def parts_word(count: int) -> str:
    return "плитки" if count in (3, 4) else "плиток"


def next_story_document(iterator):
    try:
        return next(iterator)
    except StopIteration:
        return None


def parts_keyboard():
    buttons = [
        InlineKeyboardButton(text=f"{n} {parts_word(n)}", callback_data=f"parts:{n}")
        for n in config.ALLOWED_PARTS
    ]
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    rows.append(cancel_button())
    return InlineKeyboardMarkup(inline_keyboard=rows)


def mode_keyboard():
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✂️ Заполнить экран", callback_data="mode:cover"),
                InlineKeyboardButton(text="🖼 Показать целиком", callback_data="mode:contain"),
            ],
            cancel_button(),
        ]
    )


def parse_callback_int(data: str | None, prefix: str) -> int | None:
    if not data or not data.startswith(prefix):
        return None
    value = data[len(prefix):]
    if not value.isdigit():
        return None
    return int(value)


async def ask_for_image(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "✂️ <b>Создаём стенку!</b>\n\n"
        "Отправь изображение фотографией или, лучше, <b>как файл</b>, "
        "чтобы сохранить исходное качество. После загрузки выберешь количество плиток.\n\n"
        "Лимит файла: <b>{} МБ</b>.".format(config.MAX_UPLOAD_MB),
        reply_markup=MAIN_MENU,
    )


async def accept_image(message: Message, state: FSMContext, file_id: str, file_size: int | None):
    if file_size is not None and file_size > config.MAX_UPLOAD_MB * 1024 * 1024:
        await message.answer(
            f"Файл больше лимита {config.MAX_UPLOAD_MB} МБ. Отправь изображение поменьше.",
            reply_markup=MAIN_MENU,
        )
        return

    await state.clear()
    await state.update_data(file_id=file_id, test_mode=False)
    await state.set_state(Form.choosing_parts)
    await message.answer(
        "📸 <b>Изображение получено!</b>\n\n"
        "Теперь выбери, на сколько частей нарезать стенку.\n"
        "Лучшее качество обычно получается при отправке картинки как файла.",
        reply_markup=parts_keyboard(),
    )


@dp.message(CommandStart())
async def start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(WELCOME_TEXT, reply_markup=MAIN_MENU)


@dp.message(Command("help"))
async def help_command(message: Message):
    await message.answer(INSTRUCTION_TEXT, reply_markup=MAIN_MENU)


@dp.message(Command("about"))
async def about_command(message: Message):
    await message.answer(PROJECT_TEXT, reply_markup=MAIN_MENU, disable_web_page_preview=True)


@dp.message(Command("test"))
async def test(message: Message, state: FSMContext):
    await state.clear()
    await state.update_data(test_mode=True)
    await state.set_state(Form.choosing_parts)
    await message.answer(
        "🧪 <b>Тестовая сетка</b>\n\n"
        "Помогает проверить порядок плиток и расположение стыков. "
        "Выбери количество частей:",
        reply_markup=parts_keyboard(),
    )


@dp.message(Command("cancel"))
async def cancel(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Выбор отменён. Можно начать заново.", reply_markup=MAIN_MENU)


@dp.message(F.text == "✂️ Создать стенку")
async def create_wall(message: Message, state: FSMContext):
    await ask_for_image(message, state)


@dp.message(F.text == "🌟 Для чего это")
async def about(message: Message):
    await message.answer(ABOUT_TEXT, reply_markup=MAIN_MENU)


@dp.message(F.text == "📘 Инструкция")
async def instruction(message: Message):
    await message.answer(INSTRUCTION_TEXT, reply_markup=MAIN_MENU)


@dp.message(F.text == "❤️ О проекте")
async def project(message: Message):
    await message.answer(PROJECT_TEXT, reply_markup=MAIN_MENU, disable_web_page_preview=True)


@dp.message(F.photo)
async def photo(message: Message, state: FSMContext):
    photo_file = message.photo[-1]
    await accept_image(message, state, photo_file.file_id, photo_file.file_size)


@dp.message(F.document)
async def document(message: Message, state: FSMContext):
    doc = message.document
    if not doc.mime_type or not doc.mime_type.startswith("image/"):
        await message.answer("Это не похоже на изображение. Отправь файл картинки.")
        return
    await accept_image(message, state, doc.file_id, doc.file_size)


@dp.callback_query(F.data == "flow:cancel")
async def cancel_flow(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.answer("Выбор отменён.")
    try:
        await callback.message.edit_text("Операция отменена. Можно начать заново.")
    except Exception:
        await callback.message.answer("Операция отменена.", reply_markup=MAIN_MENU)


@dp.callback_query(F.data.startswith("parts:"))
async def parts(callback: CallbackQuery, state: FSMContext):
    count = parse_callback_int(callback.data, "parts:")
    if count not in config.ALLOWED_PARTS:
        await callback.answer("Недопустимое количество плиток.", show_alert=True)
        return

    current_state = await state.get_state()
    if current_state != Form.choosing_parts.state:
        await callback.answer("Этот выбор уже неактуален. Начни заново.", show_alert=True)
        return

    data = await state.get_data()
    if not data.get("test_mode") and not data.get("file_id"):
        await callback.answer("Сначала отправь изображение.", show_alert=True)
        return

    columns = [cols for cols in config.SUPPORTED_COLUMNS if count % cols == 0]
    if not columns:
        await callback.answer("Для этого количества нет подходящей сетки.", show_alert=True)
        return

    await state.update_data(parts=count)
    if len(columns) > 1:
        await state.set_state(Form.choosing_layout)
        layout_buttons = [[
            InlineKeyboardButton(text=f"{cols} колонки", callback_data=f"layout:{cols}")
            for cols in columns
        ], cancel_button()]
        await callback.message.edit_text(
            f"🔢 <b>Выбрано: {count} {parts_word(count)}</b>\n\n"
            "Выбери расположение сетки. Оно должно совпадать с тем, "
            "как истории отображаются в твоём Telegram:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=layout_buttons),
        )
    else:
        await state.update_data(cols=columns[0])
        await ask_for_mode(callback.message, state, count, columns[0])
    await callback.answer()


async def ask_for_mode(message: Message, state: FSMContext, count: int, cols: int):
    await state.set_state(Form.choosing_mode)
    await message.edit_text(
        f"🔢 <b>Выбрано: {count} {parts_word(count)} · {cols} колонки</b>\n\n"
        "Как разместить изображение?\n\n"
        "✂️ <b>Заполнить экран</b> — картинка заполнит сетку, края могут немного обрезаться.\n"
        "🖼 <b>Показать целиком</b> — всё изображение останется на месте, свободное место заполнится размытым фоном.",
        reply_markup=mode_keyboard(),
    )


@dp.callback_query(F.data.startswith("layout:"))
async def layout(callback: CallbackQuery, state: FSMContext):
    cols = parse_callback_int(callback.data, "layout:")
    data = await state.get_data()
    count = data.get("parts")
    if (
        await state.get_state() != Form.choosing_layout.state
        or cols not in config.SUPPORTED_COLUMNS
        or not isinstance(count, int)
        or count % cols
    ):
        await callback.answer("Такое расположение недоступно. Начни заново.", show_alert=True)
        return

    await state.update_data(cols=cols)
    await ask_for_mode(callback.message, state, count, cols)
    await callback.answer()


@dp.callback_query(F.data.startswith("mode:"))
async def mode(callback: CallbackQuery, state: FSMContext):
    fit = callback.data.split(":", 1)[1]
    if fit not in ("cover", "contain"):
        await callback.answer("Неизвестный режим.", show_alert=True)
        return
    if await state.get_state() != Form.choosing_mode.state:
        await callback.answer("Этот выбор уже неактуален. Начни заново.", show_alert=True)
        return

    data = await state.get_data()
    if not data.get("test_mode") and not data.get("file_id"):
        await callback.answer("Изображение не найдено. Отправь его заново.", show_alert=True)
        await state.clear()
        return
    source = None
    download_buffer = None
    documents = None
    status = None
    sent = 0
    total = data["parts"]
    lock_acquired = False

    try:
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except Exception:
            log.debug("Could not remove the completed selection keyboard")

        await callback.answer()
        await state.clear()
        status = await callback.message.answer(
            "⏳ <b>Запрос добавлен в очередь.</b>\n"
            "Начну обработку, когда освободится очередь."
        )
        await job_lock.acquire()
        lock_acquired = True
        await status.edit_text("⏳ <b>Готовлю стенку…</b>\nСейчас нарежу изображение на плитки.")
        cols = data["cols"]
        rows = total // cols

        if data.get("test_mode"):
            source = await asyncio.to_thread(make_test_image, rows, cols)
        else:
            remote = await bot.get_file(data["file_id"])
            max_bytes = config.MAX_UPLOAD_MB * 1024 * 1024
            if remote.file_size is not None and remote.file_size > max_bytes:
                raise ImageInputError(f"Файл превышает лимит {config.MAX_UPLOAD_MB} МБ.")

            download_buffer = BytesIO()
            await bot.download_file(remote.file_path, destination=download_buffer)
            if download_buffer.tell() > max_bytes:
                raise ImageInputError(f"Файл превышает лимит {config.MAX_UPLOAD_MB} МБ.")

            download_buffer.seek(0)
            source = await asyncio.to_thread(open_image, download_buffer)
            download_buffer.close()
            download_buffer = None
            if aspect_difference(source.size, target_size(rows, cols)) > 0.25:
                await callback.message.answer(
                    "⚠️ Пропорции исходника заметно отличаются от выбранной сетки. "
                    "В режиме «Заполнить экран» края могут потеряться."
                )

        documents = iter_story_documents(source, rows, fit, cols)
        while True:
            item = await asyncio.to_thread(next_story_document, documents)
            if item is None:
                break
            caption, payload = item
            await callback.message.answer_document(
                BufferedInputFile(payload, filename=f"stenkacraft_{caption.replace('/', '-')}.jpg"),
                caption=f"🧩 {caption}",
            )
            sent += 1
            if sent < total:
                await status.edit_text(f"⏳ <b>Готово: {sent} из {total}</b>\nОтправляю следующие плитки…")

        await status.edit_text(
            f"🎉 <b>Стенка готова!</b> Отправлено плиток: <b>{sent}/{total}</b>.\n\n"
            "Публикуй файлы строго по порядку номеров: 1/N, 2/N, 3/N и далее. "
            "Файл 1/N — нижняя правая плитка; дальше бот идёт влево по нижнему ряду, затем вверх.\n\n"
            "Не переставляй файлы местами. Приятного оформления профиля! ✨",
        )

    except ImageInputError as exc:
        if status:
            await status.edit_text(f"⚠️ {exc}\n\nОтправь другое изображение или начни заново.")
        else:
            await callback.message.answer(str(exc), reply_markup=MAIN_MENU)
    except Exception as exc:
        log.warning("Processing failed: %s", type(exc).__name__)
        error_text = (
            f"Не удалось завершить отправку: получено {sent} из {total} плиток. "
            "Попробуй ещё раз. Если ошибка повторяется, отправь изображение меньшего размера."
        )
        if status:
            await status.edit_text(f"⚠️ <b>Не получилось завершить обработку.</b>\n{error_text}")
        else:
            await callback.message.answer(error_text, reply_markup=MAIN_MENU)
    finally:
        if source is not None:
            source.close()
        if documents is not None:
            await asyncio.to_thread(documents.close)
        if download_buffer is not None:
            download_buffer.close()
        if lock_acquired:
            job_lock.release()


async def main():
    log.info(
        "Starting StenkaCraft: tile_counts=%s, supported_columns=%s, max_upload_mb=%s",
        config.ALLOWED_PARTS,
        config.SUPPORTED_COLUMNS,
        config.MAX_UPLOAD_MB,
    )
    try:
        await bot.set_my_commands([
            BotCommand(command="start", description="Открыть главное меню"),
            BotCommand(command="help", description="Инструкция по созданию стенки"),
            BotCommand(command="about", description="О проекте StenkaCraft"),
            BotCommand(command="test", description="Создать тестовую сетку"),
            BotCommand(command="cancel", description="Отменить текущий выбор"),
        ])
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
