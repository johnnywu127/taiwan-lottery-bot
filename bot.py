"""Telegram adapter: validation, authorization and bounded background jobs."""
import asyncio
import logging
import os
import re

from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (Application, CommandHandler, CallbackQueryHandler,
                          MessageHandler, filters, ConversationHandler)

from backtester import format_report, run_backtest
from lottery_rules import GAMES, game_spec, parse_ticket
from lottery_scraper import (DataUnavailable, SyncError, database_status, find_matches,
                             init_db, update_latest_draws)
from lottery_statistics import historical_summary
from number_generator import filtered_ticket
from lottery_scraper import load_draws

log = logging.getLogger(__name__)
CHOOSING_CHECK_TYPE, INPUTTING_NUMBERS = range(2)
VERSION = "2.0.0"


def parse_allowed_ids(value):
    if not value.strip():
        return frozenset()
    parts = [part.strip() for part in value.split(",")]
    if any(not re.fullmatch(r"[0-9]+", p) or int(p) <= 0 for p in parts):
        raise ValueError("ALLOWED_USER_IDS 必須為逗號分隔的正整數使用者 ID。")
    return frozenset(int(p) for p in parts)


def main_keyboard():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("大樂透篩選樣本", callback_data="lotto649"),
         InlineKeyboardButton("威力彩篩選樣本", callback_data="super_lotto")],
        [InlineKeyboardButton("今彩539篩選樣本", callback_data="daily_cash")],
        [InlineKeyboardButton("歷史完整組合比對", callback_data="start_check")],
        [InlineKeyboardButton("資料庫狀態", callback_data="status"),
         InlineKeyboardButton("歷史統計", callback_data="stats")],
        [InlineKeyboardButton("歷史回測", callback_data="backtest_menu"),
         InlineKeyboardButton("同步開獎資料", callback_data="sync")],
    ])


def back_markup():
    return InlineKeyboardMarkup([[InlineKeyboardButton("返回主選單", callback_data="back_to_main")]])


def render_status(status):
    lines = ["📊 資料庫狀態"]
    for game, info in status["games"].items():
        lines.append(f"{game_spec(game).label}：{info['count']:,} 筆")
        if info["latest"]:
            lines.append(f"最新已收錄：{info['latest']}（{info['period']}）")
    meta = status["sync"]
    lines += ["", "最後同步成功（UTC）：" + meta.get("last_success", "尚無紀錄"),
              "最後同步狀態：" + {"success": "查詢完成", "error": "失敗"}.get(meta.get("last_status"), "尚無紀錄"),
              "上述日期是已收錄資料，不代表來源已無缺期。"]
    return "\n".join(lines)


def render_stats():
    lines = ["📈 歷史描述統計（非預測）"]
    for game in GAMES:
        try:
            s = historical_summary(game)
        except DataUnavailable:
            lines.append(f"{game_spec(game).label}：資料暫不可用")
            continue
        lines.extend([f"{game_spec(game).label}：{s['count']:,} 期",
                      f"範圍 {s['first']} ～ {s['latest']}",
                      f"完整組合重複出現 {s['repeat_occurrences']} 次",
                      f"近{s['recent_periods']}期涵蓋 {s['recent_coverage']}/{game_spec(game).maximum} 個主號",
                      f"歷史各主號出現次數範圍：{min(s['frequency'].values())}～{max(s['frequency'].values())}"])
    lines.append("過去出現次數不代表未來中獎機率。")
    return "\n".join(lines)


def render_example(game):
    ticket = filtered_ticket(game, load_draws(game))
    if ticket is None:
        return "目前無法產生符合既有篩選條件的樣本。"
    main, extra = ticket
    output = f"{game_spec(game).label}研究樣本：" + " ".join(f"{x:02d}" for x in main)
    if extra is not None:
        output += f"\n第二區：{extra:02d}"
    return output + "\n完整組合在目前收錄紀錄中未找到；不代表更容易中獎。"


def render_matches(game, main, extra):
    matches = find_matches(game, main, extra)
    if not matches:
        return "目前收錄的歷史資料中未找到完整相同的組合；不代表未曾開出或未來更容易中獎。"
    lines = [f"完整組合在目前資料中出現 {len(matches)} 次。"]
    lines.extend(f"{date}｜期別 {period}" for period, date in matches[:10])
    if len(matches) > 10:
        lines.append("僅顯示最近10筆。")
    return "\n".join(lines)


class WorkGate:
    """Reserve before scheduling; at most two manual jobs, one per user."""
    def __init__(self, limit=2):
        self.limit = limit
        self.active = set()

    def reserve(self, user):
        if user in self.active or len(self.active) >= self.limit:
            return False
        self.active.add(user)
        return True

    def release(self, user):
        self.active.discard(user)


def make_application(token, allowed_ids=frozenset()):
    application = Application.builder().token(token).build()
    allowed_ids = frozenset(allowed_ids)
    gate = WorkGate()
    sync_lock = asyncio.Lock()

    def authorized(update):
        user = update.effective_user
        return user is not None and (not allowed_ids or user.id in allowed_ids)

    async def allow(update):
        if authorized(update):
            return True
        if update.callback_query:
            await update.callback_query.answer("無權限訪問。", show_alert=True)
        elif update.effective_message:
            await update.effective_message.reply_text("你不在白名單內，可用 /myid 確認使用者 ID。")
        return False

    async def run_background(user, work, progress):
        try:
            result = await work()
            await progress.edit_text(result, reply_markup=back_markup())
        except (DataUnavailable, SyncError, ValueError) as exc:
            await progress.edit_text(f"⚠️ {exc}", reply_markup=back_markup())
        except Exception as exc:
            log.error("背景工作失敗：%s", type(exc).__name__)
            await progress.edit_text("⚠️ 處理失敗，請稍後重試。", reply_markup=back_markup())
        finally:
            gate.release(user)

    async def dispatch(update, context, work):
        user = update.effective_user.id
        if not gate.reserve(user):
            await update.effective_message.reply_text("目前有工作進行中，請稍後重試。")
            return
        try:
            progress = await update.effective_message.reply_text("處理中，請稍候…")
            context.application.create_task(run_background(user, work, progress), update=update)
        except BaseException:
            gate.release(user)
            raise

    async def start(update, context):
        if not await allow(update):
            return
        await update.effective_message.reply_text(
            f"台灣樂透統計助手 V{VERSION}\n"
            "研究樣本、歷史完整組合比對、資料狀態及回測。"
            "\n公平獨立開獎下，篩選不會提高特定組合的中獎機率。",
            reply_markup=main_keyboard())

    async def myid(update, context):
        if update.effective_user:
            await update.effective_message.reply_text(f"你的 Telegram ID：{update.effective_user.id}")

    def check_types(update, context):
        # PTB user_data is shared across that user's chats; scope to chat as well.
        return context.user_data.setdefault("check_types", {}), update.effective_chat.id

    async def start_check(update, context):
        if not await allow(update):
            return ConversationHandler.END
        query = update.callback_query
        await query.answer()
        keys = [[InlineKeyboardButton(spec.label, callback_data="check_" + game)] for game, spec in GAMES.items()]
        keys.append([InlineKeyboardButton("返回", callback_data="back_to_main")])
        await query.edit_message_text("選擇彩券種類：", reply_markup=InlineKeyboardMarkup(keys))
        return CHOOSING_CHECK_TYPE

    async def choose_check(update, context):
        if not await allow(update):
            return ConversationHandler.END
        query = update.callback_query
        game = query.data.removeprefix("check_")
        if game not in GAMES:
            await query.answer("選單已失效。")
            return ConversationHandler.END
        await query.answer()
        mapping, chat_id = check_types(update, context)
        mapping[chat_id] = game
        spec = game_spec(game)
        detail = f"輸入 {spec.count} 個不重複號碼（1～{spec.maximum}）"
        if game == "super_lotto":
            detail += "，最後再輸入第二區號碼（1～8）"
        await query.edit_message_text(detail + "，以空白或逗號分隔。/cancel 可取消。",
                                      reply_markup=back_markup())
        return INPUTTING_NUMBERS

    async def handle_numbers(update, context):
        if not await allow(update):
            return ConversationHandler.END
        mapping, chat_id = check_types(update, context)
        game = mapping.get(chat_id)
        if game not in GAMES:
            await update.effective_message.reply_text("選單已失效，請輸入 /start。")
            return ConversationHandler.END
        try:
            main, extra = parse_ticket(game, update.effective_message.text)
        except ValueError as exc:
            await update.effective_message.reply_text(f"⚠️ {exc} 請重新輸入。")
            return INPUTTING_NUMBERS
        mapping.pop(chat_id, None)
        await dispatch(update, context, lambda: asyncio.to_thread(render_matches, game, main, extra))
        return ConversationHandler.END

    async def back(update, context):
        if not await allow(update):
            return ConversationHandler.END
        mapping, chat_id = check_types(update, context)
        mapping.pop(chat_id, None)
        await update.callback_query.answer()
        await update.callback_query.edit_message_text("請選擇功能：", reply_markup=main_keyboard())
        return ConversationHandler.END

    async def cancel(update, context):
        if not await allow(update):
            return ConversationHandler.END
        mapping, chat_id = check_types(update, context)
        mapping.pop(chat_id, None)
        await update.effective_message.reply_text("已取消比對流程。", reply_markup=main_keyboard())
        return ConversationHandler.END

    async def sync_work():
        if sync_lock.locked():
            return "已有同步工作進行中。"
        async with sync_lock:
            count = await asyncio.to_thread(update_latest_draws)
        return f"同步查詢完成，實際新增 {count} 筆紀錄。完整度請查看 /status。"

    async def auto_sync(context):
        if sync_lock.locked():
            return
        try:
            await sync_work()
        except Exception as exc:
            log.warning("定時同步未完成：%s", type(exc).__name__)

    async def sync_command(update, context):
        if await allow(update):
            await dispatch(update, context, sync_work)

    async def status_command(update, context):
        if await allow(update):
            await dispatch(update, context, lambda: asyncio.to_thread(lambda: render_status(database_status())))

    async def stats_command(update, context):
        if await allow(update):
            await dispatch(update, context, lambda: asyncio.to_thread(render_stats))

    async def run_report(game):
        return await asyncio.to_thread(lambda: format_report(run_backtest(game, limit=300, samples=5)))

    async def backtest_command(update, context):
        if not await allow(update):
            return
        if len(context.args) != 1 or context.args[0] not in GAMES:
            keys = [[InlineKeyboardButton(spec.label, callback_data="report_" + game)] for game, spec in GAMES.items()]
            keys.append([InlineKeyboardButton("返回", callback_data="back_to_main")])
            await update.effective_message.reply_text("選擇歷史回測類型：", reply_markup=InlineKeyboardMarkup(keys))
            return
        await dispatch(update, context, lambda: run_report(context.args[0]))

    async def callback(update, context):
        if not await allow(update):
            return
        query = update.callback_query
        action = query.data or ""
        if action == "back_to_main":
            await back(update, context)
            return
        await query.answer()
        if action in GAMES:
            await dispatch(update, context, lambda: asyncio.to_thread(render_example, action))
        elif action == "status":
            await dispatch(update, context, lambda: asyncio.to_thread(lambda: render_status(database_status())))
        elif action == "stats":
            await dispatch(update, context, lambda: asyncio.to_thread(render_stats))
        elif action == "sync":
            await dispatch(update, context, sync_work)
        elif action == "backtest_menu":
            keys = [[InlineKeyboardButton(spec.label, callback_data="report_" + game)] for game, spec in GAMES.items()]
            keys.append([InlineKeyboardButton("返回", callback_data="back_to_main")])
            await query.edit_message_text("選擇回測彩券（最近300期；固定參數，非預測）：",
                                          reply_markup=InlineKeyboardMarkup(keys))
        elif action.startswith("report_") and action[7:] in GAMES:
            game = action[7:]
            await dispatch(update, context, lambda: run_report(game))
        else:
            await update.effective_message.reply_text("選單已失效，請輸入 /start。")

    conversation = ConversationHandler(
        entry_points=[CallbackQueryHandler(start_check, pattern="^start_check$")],
        states={
            CHOOSING_CHECK_TYPE: [CallbackQueryHandler(choose_check, pattern="^check_(lotto649|super_lotto|daily_cash)$")],
            INPUTTING_NUMBERS: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_numbers)],
        },
        fallbacks=[CommandHandler("cancel", cancel),
                   CallbackQueryHandler(back, pattern="^back_to_main$")],
        per_chat=True, per_user=True, allow_reentry=True,
    )
    application.add_handler(conversation)
    for command, handler in [("start", start), ("help", start), ("myid", myid), ("sync", sync_command),
                             ("status", status_command), ("stats", stats_command), ("backtest", backtest_command)]:
        application.add_handler(CommandHandler(command, handler))
    application.add_handler(CallbackQueryHandler(callback))
    if application.job_queue is None:
        raise RuntimeError("未安裝 JobQueue，請安裝 requirements.txt。")
    application.job_queue.run_repeating(auto_sync, interval=43200, first=10)
    return application


def main():
    load_dotenv()
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token or token == "請在此填入你的Telegram_Bot_Token":
        raise SystemExit("請設定 TELEGRAM_BOT_TOKEN。")
    try:
        allowed = parse_allowed_ids(os.getenv("ALLOWED_USER_IDS", ""))
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    logging.basicConfig(format="%(asctime)s %(levelname)s %(message)s", level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    if not allowed:
        log.warning("ALLOWED_USER_IDS 留空：所有使用者皆可使用。")
    init_db()
    app = make_application(token, allowed)
    log.info("Lottery Bot V%s started", VERSION)
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
