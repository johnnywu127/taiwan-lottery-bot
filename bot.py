import os
import logging
import re
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    Application, 
    CommandHandler, 
    CallbackQueryHandler, 
    MessageHandler, 
    filters, 
    ContextTypes, 
    ConversationHandler
)
from number_generator import (
    get_unique_recommendation, 
    get_unique_super_lotto_recommendation, 
    get_unique_daily_cash_recommendation
)
from lottery_scraper import init_db, check_numbers, update_latest_draws

# 載入環境變數
load_dotenv()
TOKEN = os.getenv('TELEGRAM_BOT_TOKEN')
ALLOWED_IDS = [int(i.strip()) for i in os.getenv('ALLOWED_USER_IDS', '').split(',') if i.strip().isdigit()]

# 設定狀態
CHOOSING_CHECK_TYPE, INPUTTING_NUMBERS = range(2)

# 設定日誌
logging.basicConfig(
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    level=logging.INFO
)
logger = logging.getLogger(__name__)

def is_allowed(user_id: int) -> bool:
    """檢查使用者是否在白名單中，若白名單為空則代表不限制"""
    if not ALLOWED_IDS:
        return True
    return user_id in ALLOWED_IDS

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """使用者輸入 /start 時觸發，顯示歡迎訊息與選擇按鈕"""
    user_id = update.effective_user.id
    if not is_allowed(user_id):
        await update.message.reply_text(f"⚠️ 抱歉，你不在授權白名單內。\n你的 ID 是：`{user_id}`\n請聯絡管理員授權。", parse_mode='Markdown')
        return

    keyboard = [
        [
            InlineKeyboardButton("大樂透隨機推薦", callback_data='lotto649'),
            InlineKeyboardButton("威力彩隨機推薦", callback_data='super_lotto'),
        ],
        [
            InlineKeyboardButton("今彩539隨機推薦", callback_data='daily_cash')
        ],
        [
            InlineKeyboardButton("🔍 自選號碼歷史比對", callback_data='start_check')
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await update.message.reply_text(
        "歡迎使用 **台灣樂透助手**！🎰\n\n"
        "我可以幫你產生「未曾開獎過」的號碼，也能幫你檢查你的號碼是否曾經中過獎。\n"
        "請選擇功能：",
        parse_mode='Markdown',
        reply_markup=reply_markup
    )

async def start_check(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """開始自選比對流程"""
    query = update.callback_query
    user_id = update.effective_user.id
    
    if not is_allowed(user_id):
        await query.answer("⚠️ 無權限訪問", show_alert=True)
        return ConversationHandler.END

    await query.answer()
    
    keyboard = [
        [
            InlineKeyboardButton("大樂透", callback_data='check_lotto649'),
            InlineKeyboardButton("威力彩", callback_data='check_super_lotto'),
        ],
        [
            InlineKeyboardButton("今彩539", callback_data='check_daily_cash')
        ],
        [
            InlineKeyboardButton("⬅️ 返回主選單", callback_data='back_to_main')
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(
        "請選擇你要比對的彩券類型：",
        reply_markup=reply_markup
    )
    return CHOOSING_CHECK_TYPE

async def choose_check_type(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """處理類型選擇"""
    query = update.callback_query
    await query.answer()
    
    lotto_type = query.data.replace('check_', '')
    context.user_data['check_type'] = lotto_type
    
    prompt = {
        'lotto649': "請輸入 **6 個大樂透號碼** (1~49)，號碼之間用空白或逗號分開。\n例如：`01 12 23 34 45 46`",
        'super_lotto': "請輸入 **6 個第一區號碼 (1~38) + 1 個第二區號碼 (1~8)**。\n例如：`01 12 23 34 35 36, 08` (最後一個數字為第二區)",
        'daily_cash': "請輸入 **5 個今彩539號碼** (1~39)。\n例如：`01 12 23 34 35`"
    }
    
    await query.edit_message_text(
        f"好的，你選擇了【{get_type_name(lotto_type)}】。\n"
        f"{prompt[lotto_type]}",
        parse_mode='Markdown'
    )
    return INPUTTING_NUMBERS

def get_type_name(t):
    return {"lotto649": "大樂透", "super_lotto": "威力彩", "daily_cash": "今彩539"}.get(t, t)

async def handle_numbers(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """處理使用者輸入的號碼並進行比對"""
    text = update.message.text
    lotto_type = context.user_data.get('check_type')
    
    # 使用正則表達式提取所有數字
    nums = [int(n) for n in re.findall(r'\d+', text)]
    
    # 格式檢查
    if lotto_type == 'lotto649':
        if len(nums) != 6:
            await update.message.reply_text("數量錯誤！大樂透需要 6 個號碼。請重新輸入：")
            return INPUTTING_NUMBERS
        if any(n < 1 or n > 49 for n in nums):
            await update.message.reply_text("範圍錯誤！號碼應在 1~49 之間。請重新輸入：")
            return INPUTTING_NUMBERS
        
        result = check_numbers("lotto649", nums)
        
    elif lotto_type == 'super_lotto':
        if len(nums) != 7:
            await update.message.reply_text("數量錯誤！威力彩需要 6 個第一區號碼 + 1 個第二區號碼。請重新輸入：")
            return INPUTTING_NUMBERS
        if any(n < 1 or n > 38 for n in nums[:6]) or (nums[6] < 1 or nums[6] > 8):
            await update.message.reply_text("範圍錯誤！第一區 1~38，第二區 1~8。請重新輸入：")
            return INPUTTING_NUMBERS
        
        result = check_numbers("super_lotto", nums[:6], extra_num=nums[6])
        
    elif lotto_type == 'daily_cash':
        if len(nums) != 5:
            await update.message.reply_text("數量錯誤！今彩539需要 5 個號碼。請重新輸入：")
            return INPUTTING_NUMBERS
        if any(n < 1 or n > 39 for n in nums):
            await update.message.reply_text("範圍錯誤！號碼應在 1~39 之間。請重新輸入：")
            return INPUTTING_NUMBERS
        
        result = check_numbers("daily_cash", nums)
    
    if result:
        draw_id, date = result
        await update.message.reply_text(
            f"❌ **比對結果：這組號碼曾經開出過！**\n\n"
            f"📅 開獎日期：`{date}`\n"
            f"🔢 開獎期別：`{draw_id}`\n\n"
            "看來這組號碼已經是歷史了，換一組試試看吧！",
            parse_mode='Markdown'
        )
    else:
        await update.message.reply_text(
            f"✅ **比對結果：這組號碼在歷史紀錄中「從未出現過」！**\n\n"
            "這是一組全新的組合，祝你好運！🎰",
            parse_mode='Markdown'
        )
    
    # 回到主選單
    keyboard = [[InlineKeyboardButton("返回主選單", callback_data='back_to_main')]]
    await update.message.reply_text("點擊下方按鈕回到主選單：", reply_markup=InlineKeyboardMarkup(keyboard))
    return ConversationHandler.END

async def back_to_main(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """返回主選單"""
    query = update.callback_query
    await query.answer()
    
    keyboard = [
        [
            InlineKeyboardButton("大樂透隨機推薦", callback_data='lotto649'),
            InlineKeyboardButton("威力彩隨機推薦", callback_data='super_lotto'),
        ],
        [
            InlineKeyboardButton("今彩539隨機推薦", callback_data='daily_cash')
        ],
        [
            InlineKeyboardButton("🔍 自選號碼歷史比對", callback_data='start_check')
        ]
    ]
    reply_markup = InlineKeyboardMarkup(keyboard)
    
    await query.edit_message_text(
        "請選擇功能：",
        reply_markup=reply_markup
    )
    return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE) -> int:
    """取消流程"""
    await update.message.reply_text("已取消比對流程。")
    return ConversationHandler.END

async def button_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """處理隨機推薦的按鈕點擊"""
    query = update.callback_query
    user_id = update.effective_user.id
    
    if not is_allowed(user_id):
        await query.answer("⚠️ 無權限訪問", show_alert=True)
        return

    await query.answer()
    
    choice = query.data
    if choice == 'back_to_main':
        await back_to_main(update, context)
        return

    result_text = ""
    if choice == 'lotto649':
        await query.edit_message_text(text="正在分析歷史紀錄... 🎲")
        nums = get_unique_recommendation()
        if nums:
            num_str = ", ".join([f"{n:02d}" for n in nums])
            result_text = f"🎉 **大樂透推薦：** `{num_str}`\n✅ 歷史從未出現過！"
        else:
            result_text = "⚠️ 無法產生號碼。"
            
    elif choice == 'super_lotto':
        await query.edit_message_text(text="正在分析歷史紀錄... 🎲")
        res = get_unique_super_lotto_recommendation()
        if res:
            z1, z2 = res
            z1_str = ", ".join([f"{n:02d}" for n in z1])
            result_text = f"🎉 **威力彩推薦：**\n區1: `{z1_str}`\n區2: `{z2:02d}`\n✅ 歷史從未出現過！"
        else:
            result_text = "⚠️ 無法產生號碼。"
            
    elif choice == 'daily_cash':
        await query.edit_message_text(text="正在分析歷史紀錄... 🎲")
        nums = get_unique_daily_cash_recommendation()
        if nums:
            num_str = ", ".join([f"{n:02d}" for n in nums])
            result_text = f"🎉 **今彩539推薦：** `{num_str}`\n✅ 歷史從未出現過！"
        else:
            result_text = "⚠️ 無法產生號碼。"

    if result_text:
        keyboard = [[InlineKeyboardButton("返回主選單", callback_data='back_to_main')]]
        await query.edit_message_text(text=result_text, parse_mode='Markdown', reply_markup=InlineKeyboardMarkup(keyboard))

async def get_my_id(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """回傳使用者的 Telegram ID"""
    user_id = update.effective_user.id
    await update.message.reply_text(f"你的 Telegram ID 是：`{user_id}`", parse_mode='Markdown')

async def sync_data(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """手動同步最新開獎結果"""
    user_id = update.effective_user.id
    if not is_allowed(user_id):
        await update.message.reply_text("⚠️ 你沒有權限執行同步功能。")
        return

    message = await update.message.reply_text("🔄 正在與台灣彩券同步最新開獎資料，請稍候...")
    
    try:
        updated_count = update_latest_draws()
        await message.edit_text(f"✅ 同步完成！共更新 {updated_count} 筆新開獎資料。")
    except Exception as e:
        logger.error(f"同步資料失敗: {e}")
        await message.edit_text("❌ 同步資料失敗，請稍後再試或檢查日誌。")

async def auto_sync_job(context: ContextTypes.DEFAULT_TYPE) -> None:
    """定時自動同步資料的背景任務"""
    logger.info("開始執行定時自動同步開獎資料...")
    try:
        updated_count = update_latest_draws()
        if updated_count > 0:
            logger.info(f"定時同步完成，共更新 {updated_count} 筆。")
        else:
            logger.info("資料已是最新，無需更新。")
    except Exception as e:
        logger.error(f"定時同步失敗: {e}")

def main() -> None:
    """啟動機器人"""
    if not TOKEN or TOKEN == "請在此填入你的Telegram_Bot_Token":
        logger.error("請檢查 .env 檔案中的 TOKEN！")
        return

    init_db()

    application = Application.builder().token(TOKEN).build()

    # 自選比對對話處理器
    conv_handler = ConversationHandler(
        entry_points=[CallbackQueryHandler(start_check, pattern='^start_check$')],
        states={
            CHOOSING_CHECK_TYPE: [
                CallbackQueryHandler(choose_check_type, pattern='^check_'),
                CallbackQueryHandler(back_to_main, pattern='^back_to_main$')
            ],
            INPUTTING_NUMBERS: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, handle_numbers)
            ],
        },
        fallbacks=[CommandHandler("cancel", cancel), CallbackQueryHandler(back_to_main, pattern='^back_to_main$')],
    )

    application.add_handler(conv_handler)
    application.add_handler(CommandHandler("start", start))
    application.add_handler(CommandHandler("myid", get_my_id))
    application.add_handler(CommandHandler("sync", sync_data))
    application.add_handler(CallbackQueryHandler(button_callback))

    # 加入每日定時同步 (例如每天一次，這裡簡單設定為每 12 小時執行一次)
    job_queue = application.job_queue
    if job_queue:
        # 參數是秒數: 12 * 60 * 60 = 43200 秒 (半天)
        # 第一次執行在 10 秒後
        job_queue.run_repeating(auto_sync_job, interval=43200, first=10)

    logger.info("機器人已啟動！")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == '__main__':
    main()
