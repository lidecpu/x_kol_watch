import contextlib
import io
import json
import unittest
from unittest.mock import patch

import x_kol_daily as kol


class TranslationDetectionTests(unittest.TestCase):
    def test_partial_translation_cannot_hide_a_copied_english_sentence(self):
        source = "Market update.\nThese wallets have received a total of 100 BTC."
        self.assertFalse(kol.usable_chinese_translation(
            source, "市场动态。\nThese wallets have received a total of 100 枚 BTC。"))
        self.assertTrue(kol.usable_chinese_translation(
            "Wallets received funds from Coinbase Prime.", "钱包从 Coinbase Prime 收到了资金。"))

    def test_received_amounts_keep_source_quantity_and_valuation_together(self):
        text = ("Wallets received another 250 bitcoin:native ($12M) from Coinbase Prime.\n"
                "They received a total of 1,200 BTC ($58M) from Coinbase Prime.")

        def translate(masked, language):
            self.assertNotIn("250", masked)
            self.assertNotIn("1,200", masked)
            self.assertNotIn("Prime", masked)
            return masked.replace("Wallets received an additional transfer of", "钱包又收到").replace(
                "They received transfers totaling", "累计收到")

        with patch.object(kol, "translate_chunk_to_zh", side_effect=translate):
            result = kol.translate_source_to_zh(text, "en")
        self.assertIn("钱包又收到 来自 Coinbase Prime 的 250枚 BTC（原生，价值 $12M）", result)
        self.assertIn("累计收到 来自 Coinbase Prime 的 1,200枚 BTC（价值 $58M）", result)

        with patch.object(kol, "translate_chunk_to_zh", return_value="丢失收款字段"), \
                self.assertRaises(ValueError):
            kol.translate_source_to_zh(text, "en")

    def test_position_headings_are_financial_only_before_amounts(self):
        text = "OPEN POSITIONS\nShorts: a video\nLongs: $48.19M\nShorts: $48.81M"
        with patch.object(kol, "translate_chunk_to_zh", side_effect=lambda s, _: s):
            self.assertEqual(kol.translate_source_to_zh(text, "auto"),
                             "open trading positions\nShorts: a video\n多头： $48.19M\n空头： $48.81M")
            self.assertEqual(kol.translate_source_to_zh("Open positions at Coinbase", "auto"),
                             "Open positions at Coinbase")

    def test_fallback_keeps_only_translation_text_in_telegram(self):
        for payload in ([['语言 en\n市场更新', 'en']], ['语言 en\n市场更新'], [['语言 en\n市场更新', 'fr']]):
            with self.subTest(payload=payload), patch.object(kol, 'TRANSLATION_RETRIES', 0), patch.object(
                kol.urllib.request, 'urlopen', side_effect=[TimeoutError(), io.BytesIO(json.dumps(payload).encode())]
            ):
                translated = kol.translate_source_to_zh('Market news', 'auto')
                self.assertEqual(translated, '语言 en\n市场更新')
                self.assertEqual(kol.tweet_body({'translation_zh': translated}, 0), '语言 en 市场更新')

    def test_fallback_rejects_non_text_instead_of_stringifying_it(self):
        for payload in ([[None, 'en']], [[[], 'en']], [{'language': 'en'}], [['  ', 'en']]):
            with self.subTest(payload=payload), patch.object(kol, 'TRANSLATION_RETRIES', 0), patch.object(
                kol.urllib.request, 'urlopen', side_effect=[TimeoutError(), io.BytesIO(json.dumps(payload).encode())]
            ), self.assertRaises(ValueError):
                kol.translate_chunk_to_zh('Market news', 'auto')

    def test_primary_translation_keeps_all_segments_without_language_code(self):
        payload = [[['市场', 'Market'], ['消息', 'news']], None, 'en']
        with patch.object(kol.urllib.request, 'urlopen', return_value=io.BytesIO(json.dumps(payload).encode())):
            self.assertEqual(kol.translate_chunk_to_zh('Market news', 'auto'), '市场消息')

    def test_confirmed_price_phrase_preserves_each_value_by_id(self):
        source = "Bought 25,002 $ZEC ($31.26M) at an average price of $1,250."
        with patch.object(kol, "translate_chunk_to_zh", side_effect=[
            "以 ZXQ2QXZ 均价买入 ZXQ0QXZ（ZXQ1QXZ）。",
            "按 [[KOL2]] 的均价买入 [[KOL0]]（[[KOL1]]）。",
        ]):
            result = kol.translate_source_to_zh(source, "auto")
        self.assertIn("$1,250", result)
        self.assertIn("买入 25,002枚 ZEC（$31.26M）", result)

    def test_unconfirmed_or_cross_clause_reorder_is_not_accepted(self):
        for source, first in [
            ("Bought 25 $ZEC at $50.", "买入 ZXQ0QXZ。"),
            ("Bought 25 $ZEC, sold at $50.", "买入 ZXQ1QXZ，卖出 ZXQ0QXZ。"),
            ("Bought 25 $ZEC at $50.", "买入 ZXQ1QXZ 和 ZXQ1QXZ。"),
        ]:
            with self.subTest(source=source), patch.object(kol, "translate_chunk_to_zh", side_effect=[
                first, "以 [[KOL1]] 买入 [[KOL0]]。",
            ]), self.assertRaisesRegex(ValueError, "protected values"):
                kol.translate_source_to_zh(source, "auto")

    def test_second_translation_must_restore_an_unrelated_missing_percentage(self):
        source = "Liquidation at 31K on my swing from 62K. Almost 99% use leverage."
        first = "从 ZXQ1QXZ 开仓，ZXQ0QXZ 清算。很多人使用杠杆。"
        second = "从 [[KOL1]] 开仓，[[KOL0]] 清算。接近 [[KOL2]] 的人使用杠杆。"
        with patch.object(kol, "translate_chunk_to_zh", side_effect=[first, second]):
            result = kol.translate_source_to_zh(source, "auto")
        self.assertEqual(result, "从 62K 开仓，31K 清算。接近 99% 的人使用杠杆。")
        with patch.object(kol, "translate_chunk_to_zh", side_effect=[
            first, second.replace("[[KOL2]]", ""), "未取得价格",
        ]), self.assertRaisesRegex(ValueError, "protected values"):
            kol.translate_source_to_zh(source, "auto")

    def test_reordered_values_in_either_marker_format_are_not_accepted(self):
        source = "Bought 700 $BTC and sold 15 $ETH."
        with patch.object(kol, "translate_chunk_to_zh", side_effect=[
            "买入 ZXQ1QXZ，卖出 ZXQ0QXZ。", "买入 [[KOL1]]，卖出 [[KOL0]]。",
        ]), self.assertRaisesRegex(ValueError, "protected values"):
            kol.translate_source_to_zh(source, "auto")

    def test_retry_revalidates_each_sentence_after_both_marker_formats_fail(self):
        source = "A wallet bought 700 $BTC. It also sold 15 $ETH."
        with patch.object(kol, "translate_chunk_to_zh", side_effect=[
            "买入 ZXQ0QXZ，卖出 ZXQ0QXZ。", "买入 [[KOL0]]，卖出。",
            "钱包买入 ZXQ0QXZ。", "还卖出 ZXQ1QXZ。",
        ]):
            self.assertEqual(kol.translate_source_to_zh(source, "auto"),
                             "钱包买入 700枚 BTC。\n还卖出 15枚 ETH。")

    def test_sentence_retry_rejects_swapped_markers(self):
        with patch.object(kol, "translate_chunk_to_zh", side_effect=[
            "金额丢失", "金额丢失", "买入 ZXQ1QXZ。", "卖出 ZXQ0QXZ。",
        ]), self.assertRaisesRegex(ValueError, "protected values"):
            kol.translate_source_to_zh("Bought 700 $BTC.\nSold 15 $ETH.", "auto")

    def test_retry_only_the_chunk_with_changed_protected_values(self):
        first = "A wallet unstaked 246,837.9 $SOL ($13.62M)."
        with patch.object(kol, "translate_chunk_to_zh", side_effect=[
            "该钱包解除 ZXQ0QXZ（ZXQ1QXZ）质押，ZXQ0QXZ 仍在钱包内。",
            "该钱包解除 [[KOL0]]（[[KOL1]]）质押，仍在钱包内。",
        ]) as translate:
            text = kol.translate_source_to_zh(first, "auto")
        self.assertEqual(text, "该钱包解除 246,837.9枚 SOL（$13.62M）质押，仍在钱包内。")
        self.assertEqual(translate.call_count, 2)
        self.assertIn("[[KOL0]]", translate.call_args.args[0])
        self.assertNotIn("246,837", translate.call_args.args[0])

    def test_no_retry_if_translator_returns_an_http_error(self):
        with patch.object(kol, "translate_chunk_to_zh", side_effect=TimeoutError) as translate, \
                self.assertRaises(TimeoutError):
            kol.translate_source_to_zh("A wallet transferred 700 $BTC.", "auto")
        self.assertEqual(translate.call_count, 1)

    def test_quantities_prices_and_tickers_survive_translation(self):
        text = ("Moved 700 $BTC ($32.76M), 7,578 $ETH and 1.17M $SOL, up +2.5%. "
                "Opened a $9.02M $BTC long. In 2026 $BTC rose. Skydive launched.")
        with patch.object(kol, "translate_chunk_to_zh", side_effect=lambda s, _: s.replace("Moved", "转移")):
            out = kol.translate_source_to_zh(text, "auto")
        self.assertIn("700枚 BTC", out)
        self.assertIn("7,578枚 ETH", out)
        self.assertIn("117万枚 SOL", out)
        self.assertIn("$32.76M", out)
        self.assertIn("$9.02M BTC", out)
        self.assertIn("+2.5%", out)
        self.assertNotIn("2026枚", out)
        self.assertIn("Skydive", out)

    def test_missing_or_duplicated_financial_marker_fails_closed(self):
        for translate in (lambda s, _: "丢失金额", lambda s, _: s + s):
            with patch.object(kol, "translate_chunk_to_zh", side_effect=translate), \
                    self.assertRaises(ValueError):
                kol.translate_source_to_zh("Transferred 700 $BTC for $32.76M.", "auto")

    def test_old_unit_translation_is_invalidated(self):
        self.assertTrue(kol.translation_needed({
            "text": "They bought 7,578 $ETH.", "translation_zh": "买了7,578美元 ETH。",
            "translation_version": 2,
        }))

    def test_ad_tail_only_not_news(self):
        news = "以太坊验证器密钥注册。赞助商公布了季度财报。"
        self.assertEqual(kol.clean_report_text(news + "\n\n本条由@bitget_zh赞助，「买美股」"), news)
        self.assertEqual(kol.clean_report_text(news + "\n\nTap in 👇\nhttps://example.org"), news)
        self.assertEqual(kol.clean_report_text(news), news)
        self.assertEqual(kol.clean_report_text("BTC price update.\nThank you to Grayscale for being a sponsor of the CoinDesk Media Network."), "BTC price update.")

    def test_short_english_news_requires_translation(self):
        for text in (
            "JUST IN: ETF approved.",
            "Buy Bitcoin now.",
            "No rate cut.",
            "Approved!",
            "ETF approved.",
        ):
            with self.subTest(text=text):
                self.assertTrue(kol.translation_needed({"text": text}))

    def test_symbols_urls_and_chinese_do_not_require_translation(self):
        for text in (
            "$BTC $ETH",
            "BTC ETH SOL",
            "gm",
            "BTC/USD",
            "@OpenAI @saylor",
            "#Bitcoin",
            "ETH 质押 APR 3.5%",
            "BTC突破70000美元",
            "比特币消息：ETF approved.",
            "今日快訊：The Fed has not announced any changes.",
            "Bitcoin ETF volume increased after the announcement.\n附图",
            "BTC вырос сегодня.",
            "https://example.com/english-news",
        ):
            with self.subTest(text=text):
                self.assertFalse(kol.translation_needed({"text": text}))

    def test_mixed_post_ignores_old_translations_and_bypasses_cache(self):
        text = "快讯：The Block reports that trading has stopped."
        row = {"text": text, "lang": "en"}
        results = [{"tweets": [row]}]
        stale = {"translation_zh": "错误旧译文", "translation_version": kol.TRANSLATION_VERSION}
        with patch.object(kol, "load_json", return_value={"tweets": {kol.tweet_id(row): stale}}):
            kol.apply_store_translations(results)
        self.assertNotIn("translation_zh", row)
        row.update(stale)
        self.assertEqual(kol.tweet_body(row, 0), text)
        report = kol.build_report(results, 24)
        self.assertIn(text, report)
        self.assertNotIn("错误旧译文", report)
        self.assertNotIn("原文：", report)
        with patch.object(kol, "load_json", side_effect=AssertionError), \
                patch.object(kol, "translate_chunk_to_zh", side_effect=AssertionError):
            self.assertEqual(kol.translate_to_zh(text), text)
            self.assertEqual(kol.translate_source_to_zh(text, "auto"), text)

    def test_only_english_consumes_translation_slots(self):
        rows = [{"text": "市场消息：I bought BTC."}, {"text": "El precio sube.", "lang": "es"},
                {"text": "No rate cut.", "lang": "en"}]
        with patch.object(kol, "translate_source_to_zh", return_value="没有降息。") as translate, \
                contextlib.redirect_stderr(io.StringIO()):
            stats = kol.translate_rows(rows, 1, set(), persist=False)
        self.assertEqual((stats["skipped"], stats["translated"]), (2, 1))
        translate.assert_called_once_with("No rate cut.", "en")
