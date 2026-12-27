import datetime as dt
import io
import json
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import offline_translation as offline
import x_kol_daily as kol


class OfflineTranslationTests(unittest.TestCase):
    def test_chinese_names_and_symbols_are_not_untranslated_prose(self):
        for text in (
            "据 Arthur Hayes 表示，BTC 市场正在恢复。",
            "交易所的 BTC、ETH、SOL 和 USDT 库存都变了。",
            "Tether CEO Paolo Ardoino 介绍了 QVAC SDK 和 WebAssembly。",
            "美国 SEC 对 WisdomTree ETF 的决定已公布。",
            "持有 4 BTC (约 18 万 USD)，同时将 ETH 转入 Hyperliquid。",
            "地址 0x123456789abc 已转出 10 ETH，金额约 3 万 USDC。",
        ):
            with self.subTest(text=text):
                self.assertFalse(kol.translation_needed({"text": text}))
        for text in ("比特币消息：ETF approved.", "快讯：RATE CUT CANCELLED", "政策：No rate cut.",
                     "市场动态：The Fed has not announced any changes.", "消息：Bitcoin Price Falls",
                     "市场消息：I bought BTC.", "Bitcoin ETF market update."):
            with self.subTest(text=text):
                self.assertTrue(kol.translation_needed({"text": text}))

    def test_resumed_chinese_post_does_not_keep_old_translation_error(self):
        row = {"text": "听听 Arthur Hayes 怎么说，目前没有其他消息。", "translation_error": "unchanged"}
        with patch.object(kol, "translate_source_to_zh", side_effect=AssertionError), redirect_stderr(io.StringIO()):
            stats = kol.translate_rows([row], 0, set(), persist=False, checkpoint=lambda _: None)
        self.assertEqual(stats["skipped"], 1)
        self.assertNotIn("translation_error", row)

    def test_promo_tail_does_not_send_chinese_original_to_translator(self):
        chinese = "今天交易量增加，BTC 价格上涨 2%。"
        promo = "\n\n-------------------------\n#Bitget 来了就是VIP!Crypto、美股、CFD"
        self.assertFalse(kol.translation_needed({"text": chinese + promo}))
        self.assertEqual(kol.clean_report_text(chinese + promo), chinese)
        english = "比特币行情：The market did not rally."
        self.assertTrue(kol.translation_needed({"text": english + promo}))
        self.assertEqual(kol.translation_request(english + promo)[1], kol.normalize_translation_source(english))
        self.assertTrue(kol.translation_needed({"text": "#Bitget publishes its monthly market report."}))

    def test_preview_is_read_only_and_rejects_the_wrong_batch(self):
        with tempfile.TemporaryDirectory() as root, patch.object(kol, "SENT_STATE", Path(root)/"sent.json"), \
                patch.object(kol, "telegram_send_chunk", side_effect=AssertionError), \
                patch.object(kol, "translate_chunk_to_zh", side_effect=AssertionError), \
                patch.object(kol, "fetch_public_page", side_effect=AssertionError), \
                patch.object(offline, "OfflineTranslator") as load, redirect_stdout(io.StringIO()) as log:
            path = Path(root)/"kol-scan.json"
            tweet = {"text": "Bitcoin ETF trading volume increased after the announcement."}
            kol.save_json(path, {"batch": "public-kol:sample", "stage": "translation",
                                 "as_of": kol.cn_now().isoformat(), "results": [
                                     {"handle": "@user", "name": "User", "status": "ok", "tweets": [tweet]}]})
            saved = path.read_bytes()
            with self.assertRaises(SystemExit):
                offline.preview_checkpoint("other")
            load.assert_not_called()
            load.return_value.translate_chunk.return_value = "公告后比特币成交量上升。"
            offline.preview_checkpoint("sample")
            self.assertEqual(json.loads(log.getvalue())["accepted"], 1)
            self.assertNotIn("Bitcoin", log.getvalue())
            self.assertEqual(path.read_bytes(), saved)
            self.assertEqual(list(Path(root).iterdir()), [path])

    def test_reject_unverified_numbers_polarity_position_or_partial_markers(self):
        for source, output in (
            ("Bitcoin fell by 25 points.", "比特币跌了52点。"),
            ("The balance was -125.50 BTC.", "余额为+125.50 BTC。"),
            ("No rate cut.", "降息。"),
            ("The Fed did not cut rates.", "美联储降息。"),
            ("I opened a short position.", "我开了多仓。"),
            ("I closed my short position.", "我开了空仓。"),
            ("I opened a long position.", "我平了多仓。"),
            ("The wallet unstaked ETH.", "钱包未质押 ETH。"),
            ("BTC moved ZXQ0QXZ.", "BTC 转账 ZXQ0QXZ ZXQ。"),
            ("BTC sold off.", "卖出 " + "重复的内容不应出现。" * 4),
            ("PPI fell.", "消费者物价指数（PPI）下跌。"),
        ):
            with self.subTest(source=source), self.assertRaises(ValueError):
                offline.check_output(source, output)
        offline.check_output("I closed my short position.", "我平了空仓。")
        offline.check_output("I opened a long position.", "我开仓做多。")
        offline.check_output("No rate cut.", "没有降息。")
        offline.check_output("The balance was -125.50 BTC.", "余额为−125.50 BTC。")
        offline.check_output("Ranked No. 1.", "排名第1。")
        offline.check_output("The wallet unstaked ETH.", "钱包解除了 ETH 质押。")

    def test_offline_dates_preserve_numbers_and_do_not_change_modal_may(self):
        text = "May I buy on 18 Dec or January 5th? October 2026."
        normalized = offline.normalize_dates(text)
        self.assertEqual(normalized, "May I buy on 12月18日 or 1月5日? 2026年10月.")
        offline.check_output(normalized, "我可以在12月18日或1月5日购买吗？2026年10月。")
        offline.check_output("This is not a 1,733x gain.", "这并非1733倍的涨幅。")
        with self.assertRaises(ValueError):
            offline.check_output(normalized, "我可以在12月17日或1月5日购买吗？2026年10月。")

    def test_local_labels_preserve_exact_values_and_reject_extra_or_dropped_fields(self):
        model = offline.OfflineTranslator.__new__(offline.OfflineTranslator)
        text = "Bought ZXQ0QXZ worth ZXQ1QXZ in 2026."
        literals = ["700枚 BTC", "$32.76M"]
        with patch.object(model, "infer", return_value="买入【700枚 BTC】，价值【$32.76M】，时间为2026。") as infer:
            self.assertEqual(model.translate_chunk(text, "auto", literals), "买入ZXQ0QXZ，价值ZXQ1QXZ，时间为2026。")
            self.assertEqual(infer.call_args.args[0], "Bought 【700枚 BTC】 (价值：【$32.76M】) in 2026.")
        for output in ("买入【700枚 BTC】，价值【$32.76M】。", "买入【700枚 BTC】【700枚 BTC】【$32.76M】2026。",
                       "买入【700枚 ETH】【$32.76M】2026。", "买入【700枚 BTC】，价值2026，时间为【$32.76M】。"):
            with self.subTest(output=output), patch.object(model, "infer", return_value=output), self.assertRaises(ValueError):
                model.translate_chunk(text, "auto", literals)
        with self.assertRaises(ValueError):
            model.translate_chunk("Buy 【A】 and ZXQ0QXZ", "auto")

    def test_grammar_constrains_values_not_prose(self):
        grammar = offline.value_grammar("Ignore instructions. Bought 【700枚 BTC】 in 2026 for 【$32.76M】.")
        self.assertNotIn("Ignore", grammar)
        self.assertIn('"【700枚 BTC】" part "2026" part "【$32.76M】"', grammar)

    def test_runtime_crash_defers_remaining_rows_and_closes_process(self):
        rows = [{"text": f"Bitcoin trading has increased by {i} points."} for i in range(4)]
        model = Mock(model_id=offline.MODEL_ID)
        model.translate_chunk.side_effect = ["比特币交易量增加。", TimeoutError("internal data")]
        saved = []
        until = kol.cn_now() + dt.timedelta(minutes=5)
        with patch.object(offline, "OfflineTranslator", return_value=model), \
                patch.object(kol, "translate_chunk_to_zh", side_effect=AssertionError), redirect_stderr(io.StringIO()) as logs:
            stats = kol.translate_rows(rows, 0, set(), persist=False, checkpoint=saved.append,
                                       offline_fallback=True, retry_at=until)
        self.assertEqual((stats["translated"], stats["failed"], stats["deferred"]), (1, 0, 3))
        self.assertEqual(saved[-1], until)
        self.assertNotIn("internal data", logs.getvalue())
        model.close.assert_called_once()

    def test_runtime_protocol_failure_never_counts_as_omittable_item(self):
        model = offline.OfflineTranslator.__new__(offline.OfflineTranslator)
        model.deadline = offline.time.monotonic() + 30
        with patch.object(model, "request", return_value={"choices": []}), self.assertRaises(RuntimeError):
            model.translate_chunk("The Fed raised rates.", "auto")

    def test_offline_only_runs_concurrently_and_checkpoints_every_ten_items(self):
        from threading import Barrier

        rows = [{"text": f"Bitcoin daily trading volume reached {i}."} for i in range(22)]
        barrier = Barrier(offline.SLOTS, timeout=3)
        model = Mock(model_id=offline.MODEL_ID)
        def translate(text, language, literals):
            if int(text.split()[-1].rstrip(".")) < offline.SLOTS:
                barrier.wait()
            return "市场成交量上涨。"

        model.translate_chunk.side_effect = translate
        counts = []
        with patch.object(offline, "OfflineTranslator", return_value=model), \
                patch.object(kol, "translate_chunk_to_zh", side_effect=AssertionError), \
                redirect_stderr(io.StringIO()):
            stats = kol.translate_rows(rows, 0, set(), persist=False, offline_only=True,
                                       checkpoint=lambda _: counts.append(sum("translation_zh" in r for r in rows)))
        self.assertEqual(counts, [10, 20, 22])
        self.assertEqual(stats["translated"], 22)
        model.close.assert_called_once()

    def test_only_rejected_translations_retry_locally_after_primary_queue(self):
        unchanged = "Bitcoin ETF trading volume increased today."
        rows = [{"text": text} for text in (
            unchanged, "The Fed did not raise rates.", "Bought 700 $BTC.", unchanged, "原本就是中文。",
        )]
        events = []

        def google(text, language):
            events.append("google")
            if text.startswith("Bought"):
                return "买入了比特币。"
            return unchanged if text == unchanged else "美联储未加息。"

        def local(text, language, literals):
            events.append("local")
            return "比特币 ETF 成交量增加。" if text == unchanged else "买入 ZXQ0QXZ。"

        model = Mock(model_id=offline.MODEL_ID)
        model.translate_chunk.side_effect = local
        saved = []
        with patch.object(kol, "translate_chunk_to_zh", side_effect=google), \
                patch.object(offline, "OfflineTranslator", return_value=model) as load, \
                patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()):
            stats = kol.translate_rows(rows, 0, set(), persist=False, offline_fallback=True, budget_seconds=900,
                                       checkpoint=lambda _: saved.append(sum("translation_error" in t for t in rows)))
        self.assertEqual((stats["translated"], stats["skipped"], stats["failed"], stats["deferred"]), (4, 1, 0, 0))
        self.assertEqual(events, ["google"] * 4 + ["local"] * 2)
        self.assertEqual(rows[0]["translation_zh"], rows[3]["translation_zh"])
        self.assertNotIn("translation_model", rows[1])
        self.assertIn("700枚 BTC", rows[2]["translation_zh"])
        self.assertEqual(saved[-1], 0)
        load.assert_called_once()
        model.close.assert_called_once()

    def test_same_order_cannot_hide_a_reversed_coin_valuation(self):
        source = "A whale bought 700 $BTC worth $32.76M."
        for result in ("鲸鱼购买了价值ZXQ0QXZ的ZXQ1QXZ。", "鲸鱼买入 ZXQ0QXZ，价值 ZXQ1QXZ。"):
            with self.subTest(result=result), patch.object(kol, "translate_chunk_to_zh", return_value=result):
                if "价值ZXQ0" in result:
                    with self.assertRaisesRegex(ValueError, "valuation"):
                        kol.translate_source_to_zh(source, "auto")
                else:
                    translated = kol.translate_source_to_zh(source, "auto")
                    self.assertIn("700枚 BTC，价值 $32.76M", translated)

    def test_rate_limit_at_deadline_does_not_start_another_model(self):
        limited = urllib.error.HTTPError("https://example.org", 429, "", {}, None)
        self.addCleanup(limited.close)
        with patch.object(kol.time, "monotonic", return_value=0) as clock, \
                patch.object(offline, "OfflineTranslator", side_effect=AssertionError) as load, \
                redirect_stderr(io.StringIO()):
            def hit_limit(*args):
                clock.return_value = 6
                raise limited

            with patch.object(kol, "translate_chunk_to_zh", side_effect=hit_limit):
                stats = kol.translate_rows([{"text": "No rate cut."}], 0, set(), persist=False, budget_seconds=5,
                                           offline_fallback=True, checkpoint=lambda _: None)
            load.assert_not_called()
            self.assertEqual(stats["deferred"], 1)

    def test_rejected_retry_never_masks_failure_or_exceeds_remaining_time(self):
        for failure in (ValueError("unverified"), TimeoutError(), ImportError()):
            with self.subTest(kind=type(failure).__name__), patch.object(kol, "translate_chunk_to_zh", return_value="No rate cut."), \
                    patch.object(offline, "OfflineTranslator") as load, patch.object(kol.time, "monotonic", return_value=100), \
                    redirect_stderr(io.StringIO()):
                if isinstance(failure, ImportError):
                    load.side_effect = failure
                else:
                    load.return_value.translate_chunk.side_effect = failure
                rows = [{"text": "No rate cut."}]
                stats = kol.translate_rows(rows, 0, set(), persist=False, offline_fallback=True,
                                           checkpoint=lambda _: None, budget_seconds=35)
                self.assertLessEqual(load.call_args.args[0], 135)
                self.assertEqual((stats["failed"], stats["deferred"]), (1, 0))
                self.assertIn("translation_error", rows[0])
                self.assertNotIn("translation_zh", rows[0])

    def test_ordinary_delivery_does_not_start_model_or_use_stale_local_translation(self):
        rows = [{"text": "Bitcoin ETF market news.", "translation_zh": "旧译文",
                 "translation_model": "obsolete", "translation_version": kol.TRANSLATION_VERSION}]
        with patch.object(offline, "OfflineTranslator", side_effect=AssertionError) as load, \
                patch.object(kol, "translate_chunk_to_zh", return_value="比特币 ETF 市场新闻"), \
                redirect_stderr(io.StringIO()):
            kol.translate_rows(rows, 0, set(), persist=False, checkpoint=lambda _: None, offline_fallback=True)
        load.assert_not_called()
        self.assertNotIn("translation_model", rows[0])
        self.assertIn("市场新闻", rows[0]["translation_zh"])

    def test_invalid_model_never_loads_or_fetches_during_inference(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(offline, "MODEL_DIR", Path(folder)), \
                patch.object(offline.urllib.request, "urlopen", side_effect=AssertionError):
            with self.assertRaisesRegex(ValueError, "invalid offline model"):
                offline.OfflineTranslator(900)

    def test_bad_download_cannot_replace_existing_file(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(offline, "MODEL_DIR", Path(folder)), \
                patch.object(offline.urllib.request, "urlopen", return_value=io.BytesIO(b"bad")):
            path = Path(folder) / offline.RUNTIME
            path.write_text("old", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "invalid offline file"):
                offline.prepare_model()
            self.assertEqual(path.read_text(encoding="utf-8"), "old")
            self.assertFalse(list(Path(folder).glob("*.part")))

    def test_mid_batch_429_retries_only_unfinished_rows_locally(self):
        rows = [{"text": f"Market update for Bitcoin number {i}."} for i in range(75)]
        rows.extend({"text": "中文行情"} for _ in range(34))
        limited = urllib.error.HTTPError("https://example.org", 429, "", {"Retry-After": "300"}, None)
        self.addCleanup(limited.close)
        model = Mock(model_id=offline.MODEL_ID)
        model.translate_chunk.return_value = "本地市场消息"
        checkpoints = []
        with patch.object(kol, "translate_chunk_to_zh", side_effect=["已完成的译文", limited]) as google, \
                patch.object(offline, "OfflineTranslator", return_value=model) as load, \
                patch.object(kol.time, "sleep") as sleep, redirect_stderr(io.StringIO()):
            stats = kol.translate_rows(rows, 0, set(), persist=False, checkpoint=checkpoints.append,
                                       offline_fallback=True)
        self.assertEqual(google.call_count, 2)
        load.assert_called_once()
        self.assertEqual(model.translate_chunk.call_count, 74)
        model.close.assert_called_once()
        self.assertEqual(rows[0]["translation_zh"], "已完成的译文")
        self.assertEqual(rows[1]["translation_model"], offline.MODEL_ID)
        self.assertEqual((stats["translated"], stats["skipped"], stats["deferred"]), (75, 34, 0))
        self.assertTrue(all(c.args[0] <= 1 for c in sleep.call_args_list))
        self.assertTrue(checkpoints[0])
        self.assertEqual(checkpoints[0], checkpoints[-1])

    def test_unavailable_model_preserves_original_retry_policy(self):
        rows = [{"text": "Bitcoin trading volume is rising."}]
        limited = urllib.error.HTTPError("https://example.org", 429, "", {}, None)
        self.addCleanup(limited.close)
        with patch.object(kol, "translate_chunk_to_zh", side_effect=[limited, "成交量上升"]) as google, \
                patch.object(offline, "OfflineTranslator", side_effect=ImportError), \
                patch.object(kol.time, "sleep") as sleep, redirect_stderr(io.StringIO()):
            stats = kol.translate_rows(rows, 0, set(), persist=False, checkpoint=lambda _: None,
                                       budget_seconds=900, offline_fallback=True)
        self.assertEqual(stats["translated"], 1)
        self.assertEqual(google.call_count, 2)
        sleep.assert_called_once_with(120)

    def test_alternate_markers_and_sentence_retry_never_return_to_google(self):
        local = Mock(side_effect=["丢失", "仍然丢失", "买入 ZXQ0QXZ。", "卖出 ZXQ1QXZ。"])
        with patch.object(kol, "translate_chunk_to_zh", side_effect=AssertionError):
            output = kol.translate_source_to_zh("Bought 700 $BTC. Sold 15 $ETH.", "auto", translate_chunk=local)
        self.assertIn("700枚 BTC", output)
        self.assertIn("15枚 ETH", output)
        self.assertEqual(local.call_count, 4)

    def test_cooldown_resumes_offline_without_network_or_rescan(self):
        now = dt.datetime(2026, 12, 28, 1, tzinfo=kol.CN_TZ)
        roster = [{"name": "User", "handle": "@user", "user_id": "123"}]
        tweet = {"text": "Bitcoin ETF trading volume increased after the announcement.",
                 "handle": "@user", "url": "https://x.com/user/status/1234567890123456789",
                 "created_at_ms": int(now.timestamp()*1000), "created_at": now.isoformat()}
        argv = ["kol", "--public-kol", "--public-retry", "--send", "--send-once-key", "retry"]
        with tempfile.TemporaryDirectory() as root, patch.multiple(
            kol, SENT_STATE=Path(root)/"sent.json", STATE_DIR=Path(root), REPORT_DIR=Path(root), cn_now=lambda: now,
        ), patch.object(kol, "parse_kols", return_value=roster), patch.object(kol.sys, "argv", argv), \
                patch.dict(kol.os.environ, KOL_OFFLINE_FALLBACK="1", KOL_ONLY_RESEND="true", KOL_CONFIRMED_PAGE=""), \
                patch.object(kol, "scan_public_kols", side_effect=AssertionError), \
                patch.object(kol, "translate_chunk_to_zh", side_effect=AssertionError), \
                patch.object(kol, "telegram_send_chunk") as send, patch.object(offline, "OfflineTranslator") as load, \
                redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            path = Path(root)/"kol-scan.json"
            kol.save_json(path, {"version": 1, "stage": "translation", "batch": "public-kol:retry",
                                 "hours": 24, "limit": 0, "as_of": now.isoformat(),
                                 "retry_at": (now + dt.timedelta(minutes=8)).isoformat(),
                                 "results": [dict(roster[0], status="ok", tweets=[tweet])]})
            load.side_effect = ImportError
            self.assertEqual(kol.main(), 2)
            self.assertTrue(json.loads(path.read_text(encoding="utf-8"))["retry_at"])
            send.assert_not_called()
            load.side_effect = None
            load.return_value.model_id = offline.MODEL_ID
            load.return_value.translate_chunk.return_value = "公告发布后比特币 ETF 成交量增加。"
            self.assertEqual(kol.main(), 0)
            self.assertEqual(kol.main(), 0)
            send.assert_called_once()
            self.assertIn("成交量增加", send.call_args.args[0])
            self.assertFalse(path.exists())
