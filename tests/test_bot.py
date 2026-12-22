import os
import unittest
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace

from telegram.ext import CommandHandler
from bot import make_application, main, parse_allowed_ids, render_status, WorkGate


class BotTests(unittest.TestCase):
    def test_invalid_whitelist_fails_closed(self):
        self.assertEqual(parse_allowed_ids("12, 34"), {12,34})
        self.assertEqual(parse_allowed_ids(""), set())
        for value in ("abc","12,abc","1,,2","-1","0"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_allowed_ids(value)

    def test_work_gate_limits_resources(self):
        gate = WorkGate(2)
        self.assertTrue(gate.reserve(1))
        self.assertFalse(gate.reserve(1))
        self.assertTrue(gate.reserve(2))
        self.assertFalse(gate.reserve(3))
        gate.release(1)
        self.assertTrue(gate.reserve(3))

    def test_no_token_exits_before_database(self):
        with patch("bot.load_dotenv"), patch.dict(os.environ, {"TELEGRAM_BOT_TOKEN":""}, clear=True), patch("bot.init_db") as init:
            with self.assertRaises(SystemExit):
                main()
        init.assert_not_called()

    def test_render_status_does_not_claim_freshness(self):
        out=render_status({"games":{"daily_cash":{"count":1,"latest":"2026-01-01","period":"1"}},"sync":{}})
        self.assertIn("最新已收錄",out)
        self.assertIn("尚無紀錄",out)


class OfflineBotTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Build PTB with a placeholder token only; no initialize/poll/network.
        env={key:"" for key in ("ALL_PROXY","all_proxy","HTTPS_PROXY","https_proxy","HTTP_PROXY","http_proxy")}
        with patch.dict(os.environ,env):
            self.app=make_application("123456:offline-placeholder",{1})
        self.commands={name:h.callback for h in self.app.handlers[0]
                       if isinstance(h,CommandHandler) for name in h.commands}

    def update(self,user):
        return SimpleNamespace(effective_user=SimpleNamespace(id=user),
                               effective_message=SimpleNamespace(reply_text=AsyncMock()),
                               callback_query=None)

    async def test_registered_commands_and_sync_job(self):
        self.assertTrue({"start","myid","sync","status","stats","backtest"} <= self.commands.keys())
        self.assertEqual(len(self.app.job_queue.jobs()),1)

    async def test_denied_command_does_not_start_background_job(self):
        update=self.update(2)
        context=SimpleNamespace(application=SimpleNamespace(create_task=AsyncMock()))
        await self.commands["sync"](update, context)
        context.application.create_task.assert_not_called()
        self.assertIn("白名單",update.effective_message.reply_text.call_args.args[0])

    async def test_myid_available_outside_whitelist(self):
        update=self.update(2)
        await self.commands["myid"](update, SimpleNamespace())
        self.assertIn("2", update.effective_message.reply_text.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
