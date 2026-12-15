"""Rayno Learn Telegram bot.

Runs via webhook in production (Render) and via long polling for local dev.
Admin commands are strictly gated by Telegram user id + admin role.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    MenuButtonWebApp,
    Message,
    WebAppInfo,
)
from sqlalchemy import func, select

from apps.api.app.config import settings
from apps.api.app.database import session_scope
from apps.api.app.models import (
    Admin,
    Attempt,
    Document,
    ImportJob,
    Question,
    ReviewItem,
    Subject,
    User,
)
from apps.api.app.services import leaderboard as lb
from apps.api.app.services.bulk_ingest import ensure_upload_source
from apps.api.app.services.content import ingest_pdf
from apps.api.app.services.streaks import streak_summary
from apps.api.app.services.telegram_storage import (
    enabled as storage_enabled,
    get_file_bytes,
    upload_document,
)
from apps.api.app.services.users import get_or_create_user

logger = logging.getLogger(__name__)

router = Router()

ADMIN_COMMANDS = {
    "/admin": "admin panel commands",
    "/import_status": "recent PDF imports",
    "/storage_status": "Telegram storage channel status",
    "/review_queue": "questions waiting for review",
    "/question_stats": "question bank counts",
    "/failed_jobs": "failed import jobs",
    "/system_status": "platform health",
}


MARKDOWN_SPECIALS = ("_", "*", "`", "[")


def _md(value: str) -> str:
    """Escape user-provided text for Telegram legacy Markdown."""
    for char in MARKDOWN_SPECIALS:
        value = value.replace(char, f"\\{char}")
    return value


def _logo_url() -> str:
    base = settings.public_base_url.rstrip("/")
    if base:
        return f"{base}/logo.jpg"
    return "https://files.catbox.moe/2njsf4.jpg"


SUBJECT_EMOJI = {"PHY": "🧲", "CHE": "⚗️", "BOT": "🌿", "ZOO": "🧬"}


def _admin_url() -> str:
    base = settings.public_base_url.rstrip("/")
    return f"{base}/admin" if base else "https://rayno-learn.onrender.com/admin"


def _miniapp_url() -> Optional[str]:
    if settings.miniapp_url:
        return settings.miniapp_url
    if settings.public_base_url:
        return f"{settings.public_base_url.rstrip('/')}/app"
    return None


def _app_keyboard() -> Optional[InlineKeyboardMarkup]:
    url = _miniapp_url()
    if not url or not url.startswith("https://"):
        return None
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="Open Rayno Learn", web_app=WebAppInfo(url=url))]]
    )


def _is_admin(telegram_id: int) -> bool:
    if telegram_id in settings.admin_ids:
        return True
    with session_scope() as db:
        admin = db.execute(select(Admin).where(Admin.telegram_id == telegram_id)).scalar_one_or_none()
        return bool(admin and admin.is_active)


@router.message(CommandStart())
async def start(message: Message) -> None:
    tg_user = message.from_user
    if not tg_user:
        return
    with session_scope() as db:
        get_or_create_user(
            db,
            tg_user.id,
            first_name=tg_user.first_name or "Student",
            last_name=tg_user.last_name,
            username=tg_user.username,
        )
    text = (
        f"👋 Welcome to *Rayno Learn*, {_md(tg_user.first_name or 'learner')}!\n\n"
        "Practice NEET MCQs, attempt timed tests and track your weak chapters.\n\n"
        "Tap *Open Rayno Learn* below to start."
    )
    if _is_admin(tg_user.id):
        text += "\n\nYou are an admin. Send /admin to see admin commands."
    keyboard = _app_keyboard()
    try:
        await message.answer_photo(
            photo=_logo_url(),
            caption=text,
            parse_mode=ParseMode.MARKDOWN,
            reply_markup=keyboard,
        )
    except Exception as exc:  # photo URL unreachable -> still greet the student
        logger.warning("logo photo failed: %s", exc)
        await message.answer(text, parse_mode=ParseMode.MARKDOWN, reply_markup=keyboard)


@router.message(Command("help"))
async def help_command(message: Message) -> None:
    await message.answer(
        "Commands:\n"
        "/start — open Rayno Learn\n"
        "/status — rank, streak and accuracy\n"
        "/leaderboard — weekly top 10\n"
        "/streak — daily goal progress\n"
        "/tests — how test series work\n"
        "/practice — how practice works\n"
        "/id — show your Telegram id\n\n"
        "Admins can send a PDF here and pick a subject to extract questions immediately.",
        reply_markup=_app_keyboard(),
    )


@router.message(Command("id"))
async def show_id(message: Message) -> None:
    await message.answer(f"Your Telegram id: `{message.from_user.id}`", parse_mode=ParseMode.MARKDOWN)


@router.message(Command("exam"))
async def exam_info(message: Message) -> None:
    await message.answer(
        "Your dashboard has today's goal, streaks and weak chapters.\n"
        "Start with a 10-question practice set, then attempt a chapter test.",
        reply_markup=_app_keyboard(),
    )


@router.message(Command("admin"))
async def admin_panel(message: Message) -> None:
    if not message.from_user or not _is_admin(message.from_user.id):
        await message.answer("This command is restricted.")
        return
    lines = ["*Admin commands*"]
    lines += [f"`{command}` — {description}" for command, description in ADMIN_COMMANDS.items()]
    lines.append("\nSend a PDF document to queue an import into the storage channel.")
    await message.answer("\n".join(lines), parse_mode=ParseMode.MARKDOWN)


@router.message(Command("import_status"))
async def import_status(message: Message) -> None:
    if not message.from_user or not _is_admin(message.from_user.id):
        return
    with session_scope() as db:
        rows = db.execute(select(ImportJob).order_by(ImportJob.created_at.desc()).limit(5)).scalars().all()
        if not rows:
            await message.answer("No imports yet.")
            return
        lines = ["*Recent imports*"]
        for job in rows:
            stats = job.stats or {}
            lines.append(
                f"• `{job.id[:8]}` {job.status} — drafted {stats.get('drafts', 0)}, "
                f"created {stats.get('created', 0)}, flagged {stats.get('flagged', 0)}"
            )
        await message.answer("\n".join(lines), parse_mode=ParseMode.MARKDOWN)


@router.message(Command("storage_status"))
async def storage_status(message: Message) -> None:
    if not message.from_user or not _is_admin(message.from_user.id):
        return
    if not storage_enabled():
        await message.answer(
            "Telegram storage is not configured. Set `TELEGRAM_STORAGE_CHANNEL_ID` and make the bot "
            "an admin of the private channel.",
            parse_mode=ParseMode.MARKDOWN,
        )
        return
    await message.answer(f"Storage channel: `{settings.telegram_storage_channel_id}`", parse_mode=ParseMode.MARKDOWN)


@router.message(Command("review_queue"))
async def review_queue(message: Message) -> None:
    if not message.from_user or not _is_admin(message.from_user.id):
        return
    with session_scope() as db:
        total = db.execute(
            select(func.count(ReviewItem.id)).where(ReviewItem.status == "pending")
        ).scalar_one()
        rows = db.execute(
            select(ReviewItem, Question)
            .join(Question, Question.id == ReviewItem.question_id)
            .where(ReviewItem.status == "pending")
            .order_by(ReviewItem.created_at)
            .limit(3)
        ).all()
    lines = [f"*Review queue*: {total} pending"]
    for item, question in rows:
        lines.append(f"• `{item.id[:8]}` {item.reason}: {question.stem[:70]}…")
    if not rows:
        lines.append("All clear ✅")
    await message.answer("\n".join(lines), parse_mode=ParseMode.MARKDOWN)


@router.message(Command("question_stats"))
async def question_stats(message: Message) -> None:
    if not message.from_user or not _is_admin(message.from_user.id):
        return
    with session_scope() as db:
        rows = db.execute(select(Question.status, func.count(Question.id)).group_by(Question.status)).all()
    lines = ["*Question bank*"] + [f"• {status}: {count}" for status, count in rows]
    await message.answer("\n".join(lines) or "No questions yet.", parse_mode=ParseMode.MARKDOWN)


@router.message(Command("failed_jobs"))
async def failed_jobs(message: Message) -> None:
    if not message.from_user or not _is_admin(message.from_user.id):
        return
    with session_scope() as db:
        rows = db.execute(
            select(ImportJob).where(ImportJob.status == "failed").order_by(ImportJob.created_at.desc()).limit(5)
        ).scalars().all()
    if not rows:
        await message.answer("No failed jobs ✅")
        return
    await message.answer(
        "\n".join(f"• `{job.id[:8]}` {(job.error_summary or '')[:120]}" for job in rows),
        parse_mode=ParseMode.MARKDOWN,
    )


@router.message(Command("system_status"))
async def system_status(message: Message) -> None:
    if not message.from_user or not _is_admin(message.from_user.id):
        return
    with session_scope() as db:
        users = db.execute(select(func.count(User.id))).scalar_one()
        questions = db.execute(select(func.count(Question.id))).scalar_one()
        approved = db.execute(
            select(func.count(Question.id)).where(Question.status == "approved")
        ).scalar_one()
    await message.answer(
        f"*System status*\nUsers: {users}\nQuestions: {questions} (approved {approved})\n"
        f"Environment: {settings.environment}\nStorage: {'on' if storage_enabled() else 'off'}",
        parse_mode=ParseMode.MARKDOWN,
    )


@router.message(F.document)
async def handle_document(message: Message) -> None:
    if not message.from_user or not _is_admin(message.from_user.id):
        await message.answer("Only administrators can upload source documents.")
        return
    document = message.document
    if not document:
        return
    filename = document.file_name or f"upload-{document.file_unique_id}.pdf"
    if not filename.lower().endswith(".pdf"):
        await message.answer("Please send a PDF file (DOCX/TXT must be converted first).")
        return
    if document.file_size and document.file_size > 25 * 1024 * 1024:
        await message.answer("File is larger than the 25 MB limit.")
        return

    await message.answer("Receiving file…")
    try:
        buffer = await message.bot.download(document)
        data = buffer.read()
    except Exception as exc:
        logger.warning("download failed: %s", exc)
        await message.answer("Could not download the file from Telegram. Please retry.")
        return

    sha256 = hashlib.sha256(data).hexdigest()
    stored = None
    if storage_enabled():
        try:
            stored = await upload_document(
                data, filename, caption=f"Source: {filename} · uploaded by {message.from_user.id}"
            )
        except Exception as exc:
            logger.warning("telegram storage upload failed: %s", exc)
            await message.answer("Stored locally only — Telegram storage upload failed.")

    with session_scope() as db:
        existing = db.execute(select(Document).where(Document.sha256 == sha256)).scalar_one_or_none()
        if existing:
            await message.answer(
                f"This exact file was already received (`{existing.id[:8]}`). "
                "Open the admin portal to import it.",
                parse_mode=ParseMode.MARKDOWN,
            )
            return
        doc = Document(
            filename=filename,
            mime_type="application/pdf",
            size_bytes=len(data),
            sha256=sha256,
            telegram_file_id=document.file_id,
            telegram_message_id=stored.get("message_id") if stored else message.message_id,
            telegram_channel_id=stored.get("channel_id") if stored else str(message.chat.id),
            storage_ref=f"tg:{stored.get('channel_id')}:{stored.get('message_id')}:{document.file_id}"
            if stored
            else f"chat:{message.chat.id}:{message.message_id}",
            status="uploaded",
        )
        db.add(doc)
        db.flush()
        job = ImportJob(
            document_id=doc.id,
            status="queued",
            created_by=f"telegram:{message.from_user.id}",
            stats={"filename": filename, "size_bytes": len(data)},
        )
        db.add(job)
        db.flush()
        job_id = job.id
        doc_id = doc.id
        subjects = [
            (subject.code, subject.name)
            for subject in db.execute(
                select(Subject).where(Subject.is_active.is_(True)).order_by(Subject.order)
            ).scalars().all()
        ]

    buttons = [
        InlineKeyboardButton(
            text=f"{SUBJECT_EMOJI.get(code, '📘')} {name}", callback_data=f"pdf|{job_id}|{code}"
        )
        for code, name in subjects
    ]
    rows = [buttons[index : index + 2] for index in range(0, len(buttons), 2)]
    rows.append([InlineKeyboardButton(text="Open admin portal", url=_admin_url())])

    await message.answer(
        "✅ *Document received*\n"
        f"`{filename}` · {max(1, len(data) // 1024)} KB · job `{job_id[:8]}`\n\n"
        "Pick the subject and I will extract the MCQs right now. "
        "Nothing is published twice: duplicates and unclear parses go to the review queue.",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


def create_bot() -> Bot:
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN is not configured")
    return Bot(
        token=settings.telegram_bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.MARKDOWN),
    )


async def _on_error(event) -> None:
    logger.exception("telegram update failed: %s", event.exception)


def create_dispatcher() -> Dispatcher:
    dispatcher = Dispatcher()
    dispatcher.include_router(router)
    dispatcher.errors.register(_on_error)
    return dispatcher


COMMANDS = [
    {"command": "start", "description": "Open Rayno Learn"},
    {"command": "status", "description": "Your rank, streak and accuracy"},
    {"command": "leaderboard", "description": "Weekly top 10"},
    {"command": "streak", "description": "Daily goal progress"},
    {"command": "practice", "description": "Start practising"},
    {"command": "tests", "description": "Test series and mocks"},
    {"command": "help", "description": "How to use the bot"},
    {"command": "id", "description": "Show your Telegram id"},
]


async def configure_bot(bot: Bot) -> None:
    """Make the bot self-registering, without hammering Telegram on every restart.

    A free Render instance restarts often, so every call here is either a read or
    guarded by a comparison against the current remote state.
    """
    try:
        current = await bot.get_my_commands()
        if [(c.command, c.description) for c in current] != [
            (c["command"], c["description"]) for c in COMMANDS
        ]:
            await bot.set_my_commands(COMMANDS)
            logger.info("telegram commands updated")
    except Exception as exc:
        logger.warning("could not sync telegram commands: %s", exc)

    base = settings.public_base_url.rstrip("/")
    if not (base and settings.telegram_webhook_secret):
        return

    url = f"{base}/api/v1/telegram/webhook/{settings.telegram_webhook_secret}"
    info = await bot.get_webhook_info()
    if info.url != url:
        # Never drop pending updates: a message that wakes a sleeping free instance
        # must still be delivered once the webhook is confirmed.
        await bot.set_webhook(url=url, drop_pending_updates=False)
        logger.info("telegram webhook registered")

    app_url = _miniapp_url()
    if app_url and app_url.startswith("https://"):
        try:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(text="Rayno Learn", web_app=WebAppInfo(url=app_url))
            )
        except Exception as exc:
            logger.warning("could not set menu button: %s", exc)


@router.message(Command("practice"))
async def practice_help(message: Message) -> None:
    await message.answer(
        "Open the app, choose Practice, pick subjects or chapters and set how many questions you want.\n"
        "Answers are saved as you go, so a dropped connection never loses your attempt.",
        reply_markup=_app_keyboard(),
    )


@router.message(Command("tests"))
async def tests_help(message: Message) -> None:
    await message.answer(
        "Timed test series and mocks live under *Tests* in the app.\n"
        "The timer runs on the server, so closing the app does not pause an attempt.",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=_app_keyboard(),
    )


@router.message(Command("streak"))
async def streak_command(message: Message) -> None:
    if not message.from_user:
        return
    tg_user = message.from_user
    with session_scope() as db:
        user = get_or_create_user(
            db,
            tg_user.id,
            first_name=tg_user.first_name or "Student",
            last_name=tg_user.last_name,
            username=tg_user.username,
        )
        summary = streak_summary(db, user)
    await message.answer(
        f"🔥 *{summary['current_streak']}-day streak* (best {summary['longest_streak']})\n"
        f"Today: {summary['today_questions']}/{summary['daily_goal']} questions · "
        f"{summary['today_points']} points\n"
        + ("Goal met — nice work." if summary["today_qualifying"] else "Keep going to keep the streak alive."),
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=_app_keyboard(),
    )


async def _extract_upload(job_id: str, subject_code: str, admin_tg: int) -> Dict[str, Any]:
    """Retrieve the stored PDF and run the extraction pipeline for one job."""
    with session_scope() as db:
        job = db.get(ImportJob, job_id)
        if not job or not job.document_id:
            raise ValueError("Import job not found")
        document = db.get(Document, job.document_id)
        if not document:
            raise ValueError("Document not found")
        if not document.telegram_file_id:
            raise ValueError("No Telegram file reference was stored for this document")
        subject = db.execute(select(Subject).where(Subject.code == subject_code)).scalar_one_or_none()
        if not subject:
            raise ValueError(f"Unknown subject {subject_code}")
        filename = document.filename
        file_id = document.telegram_file_id
        subject_id, subject_name, document_id = subject.id, subject.name, document.id

    data = await get_file_bytes(file_id)

    with session_scope() as db:
        job = db.get(ImportJob, job_id)
        document = db.get(Document, document_id)
        source = ensure_upload_source(db, f"telegram:{admin_tg}")
        job.status = "running"
        job.attempts = (job.attempts or 0) + 1
        db.flush()
        result = ingest_pdf(
            db,
            filename=filename,
            data=data,
            source_id=source.id,
            created_by=f"telegram:{admin_tg}",
            auto_publish=True,
            subject_id=subject_id,
            document=document,
        )
        job.status = "completed"
        job.stats = {
            **(job.stats or {}),
            **result["stats"],
            "subject": subject_name,
            "linked_job": result["job_id"],
        }
        job.completed_at = datetime.now(timezone.utc)
        db.flush()
    return {"stats": result["stats"], "subject": subject_name}


@router.callback_query(F.data.startswith("pdf|"))
async def process_uploaded_pdf(callback: CallbackQuery) -> None:
    if not callback.from_user or not _is_admin(callback.from_user.id):
        await callback.answer("Only administrators can import documents.", show_alert=True)
        return
    parts = (callback.data or "").split("|")
    if len(parts) != 3:
        await callback.answer("Malformed request.", show_alert=True)
        return
    _, job_id, subject_code = parts
    await callback.answer("Extracting…")

    message = callback.message
    if isinstance(message, Message):
        try:
            await message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
    progress = await message.answer("⏳ Reading the PDF and extracting questions…") if isinstance(message, Message) else None

    try:
        outcome = await _extract_upload(job_id, subject_code, callback.from_user.id)
    except Exception as exc:
        logger.exception("telegram pdf extraction failed")
        text = f"❌ Extraction failed: {str(exc)[:400]}"
        if progress:
            await progress.edit_text(text)
        return

    stats = outcome["stats"]
    scanned = stats.get("scanned_pages") or []
    lines = [
        f"✅ *{stats.get('created', 0)} questions added* to {outcome['subject']}",
        f"Parsed: {stats.get('drafts', 0)} · duplicates skipped: {stats.get('duplicates', 0)} · "
        f"needs review: {stats.get('flagged', 0)}",
        f"Pages: {stats.get('page_count', 0)}",
    ]
    if scanned:
        lines.append(
            f"⚠️ {len(scanned)} scanned page(s) had no text layer (needs OCR): "
            + ", ".join(str(page) for page in scanned[:10])
        )
    if not stats.get("created"):
        lines.append("No new questions were created — the file may be image-only or already imported.")
    lines.append("\nCreate a test from these in Admin → Tests, or review them in Admin → Review.")
    text = "\n".join(lines)

    if progress:
        await progress.edit_text(text, parse_mode=ParseMode.MARKDOWN, reply_markup=_app_keyboard())
    else:
        await callback.bot.send_message(callback.from_user.id, text, parse_mode=ParseMode.MARKDOWN)


@router.message(Command("leaderboard"))
async def leaderboard_command(message: Message) -> None:
    if not message.from_user:
        return
    tg_user = message.from_user
    with session_scope() as db:
        user = get_or_create_user(
            db, tg_user.id, first_name=tg_user.first_name or "Student",
            last_name=tg_user.last_name, username=tg_user.username,
        )
        board = lb.leaderboard(db, user, period="weekly", category="overall", limit=10)

    entries = board["entries"]
    me = board["me"]
    medals = {1: "🥇", 2: "🥈", 3: "🥉"}
    if not entries:
        await message.answer(
            "No points on the weekly board yet. Answer a few questions and your rank appears here.",
            reply_markup=_app_keyboard(),
        )
        return

    lines = ["🏆 *Weekly leaderboard*", ""]
    for entry in entries:
        marker = medals.get(entry["rank"], f"{entry['rank']}.")
        lines.append(f"{marker} {_md(entry['name'])} — {entry['points']} pts")
    lines.append("")
    if me.get("rank"):
        lines.append(f"Your rank: *#{me['rank']}* of {me['total_participants']} · {me['points']} pts")
    else:
        lines.append("You are not on the board yet this week.")
    await message.answer("\n".join(lines), parse_mode=ParseMode.MARKDOWN, reply_markup=_app_keyboard())


@router.message(Command("rank"))
@router.message(Command("status"))
async def status_command(message: Message) -> None:
    if not message.from_user:
        return
    tg_user = message.from_user
    with session_scope() as db:
        user = get_or_create_user(
            db, tg_user.id, first_name=tg_user.first_name or "Student",
            last_name=tg_user.last_name, username=tg_user.username,
        )
        me = lb.my_rank(db, user, period="weekly")
        summary = streak_summary(db, user)
        attempt_rows = db.execute(
            select(
                func.count(Attempt.id),
                func.coalesce(func.sum(Attempt.correct_count), 0),
                func.coalesce(func.sum(Attempt.incorrect_count), 0),
            ).where(Attempt.user_id == user.id, Attempt.status == "submitted")
        ).one()
        bank = db.execute(
            select(func.count(Question.id)).where(
                Question.status == "approved", Question.is_demo.is_(False)
            )
        ).scalar_one()

    attempts, correct, incorrect = int(attempt_rows[0]), int(attempt_rows[1]), int(attempt_rows[2])
    answered = correct + incorrect
    accuracy = round(correct / answered * 100) if answered else 0
    rank_line = (
        f"#{me['rank']} of {me['total_participants']} ({me['points']} weekly pts)"
        if me.get("rank")
        else "unranked this week — answer a question to join"
    )
    lines = [
        "📊 *Your status*",
        f"Rank: {rank_line}",
        f"Streak: 🔥 {summary['current_streak']} days (best {summary['longest_streak']})",
        f"Today: {summary['today_questions']}/{summary['daily_goal']} questions",
        f"Attempts: {attempts} · accuracy {accuracy}% ({correct} correct, {incorrect} wrong)",
        f"Question bank: {bank:,} live questions",
    ]
    await message.answer("\n".join(lines), parse_mode=ParseMode.MARKDOWN, reply_markup=_app_keyboard())


@router.message(F.text)
async def fallback_text(message: Message) -> None:
    """Always answer: an unanswered DM reads as a broken bot."""
    await message.answer(
        "I did not catch that. Tap *Open Rayno Learn* to practise, or send /help to see the commands.",
        parse_mode=ParseMode.MARKDOWN,
        reply_markup=_app_keyboard(),
    )


@router.message()
async def fallback_other(message: Message) -> None:
    if message.content_type in {"photo", "video", "audio", "voice", "sticker"}:
        await message.answer(
            "Send a PDF (as an admin) to queue a content import, or open the app to practise.",
            reply_markup=_app_keyboard(),
        )
