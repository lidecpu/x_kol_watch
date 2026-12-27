import datetime as dt
import io
import json
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout, redirect_stderr
from pathlib import Path
from unittest.mock import patch

import x_kol_daily as kol


NOW = dt.datetime(2026, 12, 15, 2, tzinfo=kol.CN_TZ)
KOLS = [{"name": name, "handle": "@" + name} for name in ("Alice", "Bob", "Carol", "Dave")]


def post(age=10, author="alice", **extra):
    stamp = int(NOW.timestamp()) - age
    tid = str((stamp * 1000 - 1288834974657) << 22)
    return {
        "id": tid, "type": "status", "text": "Bitcoin ETF market update.",
        "author": {"screen_name": author}, "created_timestamp": stamp,
        **extra,
    }


def page(*rows, cursor=None):
    return {"code": 200, "results": list(rows), "cursor": {"bottom": cursor}}


def error(code):
    return urllib.error.HTTPError("https://example.org", code, "error", {}, None)


class PublicKolTests(unittest.TestCase):
    def test_interrupted_report_resumes_exact_pages_without_rescanning(self):
        pages = [f"KOL推文 24H | 第{i}/9页 | 本页 1\n\n作者\n12-19 10:00  正文{i}" for i in range(1, 10)]
        argv = ["kol", "--public-kol", "--send", "--send-once-key", "resume"]
        key = "public-kol:resume"
        args = kol.argparse.Namespace(public_kol=True, send_once_key=key, with_market=False)
        for done, received in ((0, 0), (3, 3), (6, 6), (6, 7), (8, 9)):
            with self.subTest(received=received), tempfile.TemporaryDirectory() as root, patch.multiple(
                kol, SENT_STATE=Path(root)/"sent.json", REPORT_DIR=Path(root), STATE_DIR=Path(root),
            ), patch.object(kol.time, "sleep"), patch.object(kol.sys, "argv", argv), \
                    patch.object(kol, "parse_kols", return_value=[KOLS[0] | {"user_id": "123"}]), \
                    patch.object(kol, "scan_public_kols", side_effect=AssertionError), \
                    patch.dict(kol.os.environ, KOL_ONLY_RESEND="true", KOL_CONFIRMED_PAGE=""), \
                    redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                cache = Path(root)/"kol-scan.json"
                batch = key if done != 6 else "public-kol:other"
                kol.save_json(cache, {"batch": batch, "stage": "translation"})
                with patch.object(kol, "telegram_send_chunk", side_effect=[None]*done + [ConnectionResetError()]):
                    with self.assertRaises(ConnectionResetError):
                        kol.telegram_send_reports_once(pages, args)
                with patch.object(kol, "telegram_send_chunk") as send:
                    for bad in ("", str(done - 1), str(done + 2), "-1", "abc"):
                        kol.os.environ["KOL_CONFIRMED_PAGE"] = bad
                        with self.assertRaises(RuntimeError):
                            kol.main()
                    send.assert_not_called()
                    kol.os.environ["KOL_CONFIRMED_PAGE"] = str(received)
                    with patch.dict(kol.os.environ, TELEGRAM_CHAT_ID="different-destination"), self.assertRaises(RuntimeError):
                        kol.main()
                    path = kol.pending_kol_path(key)
                    kol.save_json(path, pages[:-1] + ["modified page"])
                    with self.assertRaises(RuntimeError):
                        kol.main()
                    path.unlink()
                    with self.assertRaises(RuntimeError):
                        kol.main()
                    send.assert_not_called()
                    self.assertTrue(cache.exists())
                    kol.save_json(path, pages)
                    self.assertEqual(kol.main(), 0)
                    self.assertEqual(cache.exists(), batch != key)
                    self.assertEqual(kol.main(), 0)
                    self.assertEqual([c.args[0] for c in send.call_args_list], pages[received:])
                    record = kol.load_json(kol.SENT_STATE, {})["sent"][key]
                    self.assertTrue(record["completed"])
                    self.assertEqual((record["rows"], record["completed_chunks"]), (9, 9))
                    self.assertFalse(list(Path(root).glob("kol-pending-*.json")))

    def test_confirmed_page_without_snapshot_cannot_start_fresh_delivery(self):
        argv = ["kol", "--public-kol", "--send", "--send-once-key", "missing"]
        with tempfile.TemporaryDirectory() as root, patch.object(kol, "SENT_STATE", Path(root)/"sent.json"), \
                patch.object(kol.sys, "argv", argv), patch.object(kol, "parse_kols", return_value=[KOLS[0] | {"user_id": "123"}]), \
                patch.dict(kol.os.environ, KOL_ONLY_RESEND="true", KOL_CONFIRMED_PAGE="6"), \
                patch.object(kol, "scan_public_kols", side_effect=AssertionError), self.assertRaises(RuntimeError):
            kol.main()

    def test_cloud_kol_only_requires_original_batch_evidence_before_scanning(self):
        key = "20261215:24h:full"
        argv = ["kol", "--public-kol", "--public-retry", "--send", "--send-once-key", key]
        with tempfile.TemporaryDirectory() as root, patch.multiple(
            kol, SENT_STATE=Path(root)/"sent.json", REPORT_DIR=Path(root), STATE_DIR=Path(root), cn_now=lambda: NOW,
        ), patch.dict(kol.os.environ, KOL_ONLY_RESEND="true", KOL_CONFIRMED_PAGE=""), \
                patch.object(kol.sys, "argv", argv), patch.object(kol, "parse_kols", return_value=[KOLS[0] | {"user_id": "123"}]), \
                patch.object(kol, "fetch_public_page", side_effect=AssertionError), \
                patch.object(kol, "telegram_send_chunk", side_effect=AssertionError), redirect_stderr(io.StringIO()):
            path = Path(root)/"kol-scan.json"
            for record in ({}, {"completed": False, "sent_at": NOW.isoformat()},
                           {"completed": True, "sent_at": (NOW-dt.timedelta(hours=7)).isoformat()}):
                kol.save_json(kol.SENT_STATE, {"sent": {key: record}})
                with self.assertRaisesRegex(RuntimeError, "original batch"):
                    kol.main()
            kol.save_json(kol.SENT_STATE, {"sent": {key: {"completed": True, "sent_at": NOW.isoformat()}}})
            for batch in ("public-kol:other", "public-kol:" + key):
                saved = {"batch": batch, "as_of": NOW.isoformat(), "stage": "translation", "results": []}
                kol.save_json(path, saved)
                with self.assertRaisesRegex(RuntimeError, "checkpoint"):
                    kol.main()
                self.assertEqual(kol.load_json(path, {}), saved)

    def test_cloud_kol_only_allows_recent_market_receipt(self):
        for key, market in (("20261215:24h:full", "20261215:24h:full"), ("manual", "public-market:manual")):
            argv = ["kol", "--public-kol", "--public-retry", "--send", "--send-once-key", key]
            data = page(post(10, text="比特币 ETF 今日市场行情更新") | {"author": {"id": "123", "screen_name": "Alice"}})
            with self.subTest(key=key), tempfile.TemporaryDirectory() as root, patch.multiple(
                kol, SENT_STATE=Path(root)/"sent.json", REPORT_DIR=Path(root), STATE_DIR=Path(root), cn_now=lambda: NOW,
            ), patch.dict(kol.os.environ, KOL_ONLY_RESEND="true", KOL_CONFIRMED_PAGE=""), \
                    patch.object(kol.sys, "argv", argv), patch.object(kol, "parse_kols", return_value=[KOLS[0] | {"user_id": "123"}]), \
                    patch.object(kol, "fetch_public_page", return_value=data) as fetch, patch.object(kol.time, "sleep"), \
                    patch.object(kol, "telegram_send_chunk") as send, redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
                kol.save_json(kol.SENT_STATE, {"sent": {market: {"completed": True, "sent_at": NOW.isoformat()}}})
                self.assertEqual(kol.main(), 0)
                self.assertEqual(kol.main(), 0)
                fetch.assert_called_once()
                send.assert_called_once()

    def test_known_account_uses_verified_id_for_all_pages_and_retry(self):
        user = {"screen_name": "alice", "id": "123", "protected": False}
        first = page(post(10) | {"author": user}, cursor="part2")
        last = page(post(30) | {"author": user})
        with patch.object(kol, "fetch_public_page", side_effect=[first, error(404), last]) as fetch, \
                patch.object(kol, "fetch_public_profile", side_effect=AssertionError), \
                patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()):
            rows = kol.scan_public_kols([KOLS[0] | {"user_id": "123"}], NOW, 24, 0, retry=True)
        self.assertEqual([c.args for c in fetch.call_args_list], [
            ("@id:123", ""), ("@id:123", "part2"), ("@id:123", "part2"),
        ])
        self.assertEqual(rows[0]["status"], "ok")
        self.assertEqual(len(rows[0]["tweets"]), 2)

    def test_known_identity_cannot_silently_change_or_become_private(self):
        user = {"screen_name": "alice", "id": "123", "protected": False}
        for changes, expected in (({"screen_name": "newname"}, "identity_mismatch"),
                                  ({"id": "456"}, "identity_mismatch"),
                                  ({"protected": True}, "protected")):
            with self.subTest(changes=changes), patch.object(kol.time, "sleep"), \
                    patch.object(kol, "fetch_public_page", return_value=page(
                        post(10) | {"author": user | changes}, cursor="more")) as fetch, \
                    patch.object(kol, "fetch_public_profile", side_effect=AssertionError), \
                    redirect_stderr(io.StringIO()):
                result = kol.scan_public_kols([KOLS[0] | {"user_id": "123"}], NOW, 24, 0, retry=True)[0]
            self.assertEqual(result["error"], expected)
            self.assertFalse(result["tweets"])
            self.assertEqual(fetch.call_count, 1)

    def test_known_account_ignores_other_authors_and_stops_on_restriction(self):
        with patch.object(kol.time, "sleep"), patch.object(kol, "fetch_public_page", side_effect=[
            page(post(10, "Bob") | {"author": {"screen_name": "Bob", "id": "234"}},
                 post() | {"author": {"screen_name": "Alice", "id": "123", "protected": False}}),
            error(429),
        ]) as fetch, redirect_stderr(io.StringIO()):
            results = kol.scan_public_kols([KOLS[0] | {"user_id": "123"}, *KOLS[1:]], NOW, 24, 0, retry=True)
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(len(results[0]["tweets"]), 1)
        self.assertEqual([r["status"] for r in results], ["ok", "error", "unvisited", "unvisited"])

    def test_id_map_is_case_insensitive_and_rejects_ambiguous_ids(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "ids.json"
            path.write_text('{"@alice": "123"}', encoding="utf-8")
            rows = kol.public_roster(KOLS, path)
            self.assertEqual(rows[0]["user_id"], "123")
            self.assertNotIn("user_id", rows[1])
            for data in ({"@alice": "123", "@bob": "123"}, {"@alice": "0"},
                         {"@Alice": "123", "@alice": "456"}, {"@alice": "bad"}):
                path.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaises(ValueError):
                    kol.public_roster(KOLS, path)

    def test_changed_identity_cannot_mix_previous_posts_with_new_account(self):
        previous = [dict(KOLS[0], user_id="123", status="ok", tweets=[post()])]
        with patch.object(kol, "fetch_public_page", side_effect=AssertionError), \
                self.assertRaisesRegex(ValueError, "ID changed"):
            kol.scan_public_kols([KOLS[0] | {"user_id": "456"}], NOW, 24, 0, previous=previous)

    def test_empty_window_recheck_can_follow_a_valid_second_page(self):
        author = {"screen_name": "alice", "id": "123", "protected": False}
        old = post(90000) | {"author": author}
        fresh = post(60) | {"author": author}
        with patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()), \
                patch.object(kol, "fetch_public_page", side_effect=[
                    error(404), page(old), page(old, cursor="more"), page(fresh),
                ]) as fetch, patch.object(kol, "fetch_public_profile", side_effect=AssertionError):
            result = kol.scan_public_kols([KOLS[0] | {"user_id": "123"}], NOW, 24, 0, retry=True)[0]
        self.assertEqual(result["status"], "ok")
        self.assertEqual(fetch.call_args.args, ("@id:123", "more"))
        self.assertEqual([kol.tweet_id(t) for t in result["tweets"]], [fresh["id"]])

    def scan(self, responses, count=1, limit=0):
        with patch.object(kol, "fetch_public_page", side_effect=responses) as fetch, \
                patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()):
            results = kol.scan_public_kols(KOLS[:count], NOW, 24, limit)
        return results, fetch

    def test_own_originals_only_dedup_timestamp_and_pagination(self):
        first = page(post(), post(), post(20, "Bob"), post(30, replying_to={"id": "1"}),
                     post(40, reposted_by={"screen_name": "alice"}), post(-20),
                     post(100, created_timestamp=NOW.timestamp()), cursor="next")
        second = page(post(15), post(90000))
        results, fetch = self.scan([first, second])
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(results[0]["error"], "invalid_post")
        self.assertEqual([kol.tweet_id(t) for t in results[0]["tweets"]], [post()["id"], post(15)["id"]])

    def test_partial_fetch_keeps_first_page_and_continues(self):
        results, fetch = self.scan([page(post(), cursor="x"), error(500), error(404),
                                    page(post(90000, "Carol"))], 3)
        self.assertEqual(fetch.call_count, 4)
        self.assertEqual([r["status"] for r in results], ["error", "error", "ok"])
        self.assertEqual(len(results[0]["tweets"]), 1)
        self.assertEqual(results[1]["error"], "http_404")
        self.assertFalse(results[2]["tweets"])

    def test_ambiguous_empty_invalid_and_repeated_page_never_mean_no_posts(self):
        for response in (page(), page(post(author="other")), page(post(id="oops")),
                         {"code": 200, "results": None}, page(post(), cursor="loop")):
            with self.subTest(response=response):
                rows, _ = self.scan([response, response])
                self.assertEqual(rows[0]["status"], "error")

    def test_restriction_stops_and_accounts_remain_unvisited(self):
        for code in (401, 403, 429):
            rows, fetch = self.scan([page(post()), error(code)], 4)
            self.assertEqual(fetch.call_count, 2)
            self.assertEqual([r["status"] for r in rows], ["ok", "error", "unvisited", "unvisited"])

    def test_individual_404s_do_not_stop_the_roster_but_outage_does(self):
        for code, expected in ((404, 4), (500, 3)):
            rows, fetch = self.scan([error(code) for _ in range(expected)], 4)
            self.assertEqual(fetch.call_count, expected)
            self.assertEqual(len(rows), 4)

    def test_retry_preserves_progress_and_only_rechecks_failed_public_profiles(self):
        profile = {"code": 200, "user": {"id": "123", "screen_name": "Bob", "protected": False}}
        original = post(10, "Bob") | {"author": {"screen_name": "Bob", "id": "123"}}
        older = post(20, "Bob") | {"author": {"screen_name": "Bob", "id": "123"}}
        with patch.object(kol, "fetch_public_page", side_effect=[
            page(post()), page(original, cursor="second"), error(404), page(older),
        ]) as fetch, patch.object(kol, "fetch_public_profile", return_value=profile) as lookup, \
                patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()):
            rows = kol.scan_public_kols(KOLS[:2], NOW, 24, 0, retry=True)
        lookup.assert_called_once_with("@Bob")
        self.assertEqual([c.args for c in fetch.call_args_list], [
            ("@Alice", ""), ("@Bob", ""), ("@Bob", "second"), ("@id:123", "second"),
        ])
        self.assertEqual(rows[1]["status"], "ok")
        self.assertEqual(len(rows[1]["tweets"]), 2)
        self.assertTrue(all(t["url"].startswith("https://x.com/Bob/status/") for t in rows[1]["tweets"]))

    def test_retry_rejects_protected_or_wrong_user_and_never_fakes_success(self):
        base = {"id": "123", "screen_name": "Alice", "protected": False}
        for profile, reason in ((base | {"protected": True}, "protected"),
                                (base | {"screen_name": "Other"}, "profile_mismatch"),
                                (base | {"statuses": 0}, "no_public_posts")):
            with self.subTest(reason=reason), patch.object(kol, "fetch_public_page", side_effect=error(404)) as fetch, \
                    patch.object(kol, "fetch_public_profile", return_value={"code": 200, "user": profile}), \
                    patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()):
                rows = kol.scan_public_kols(KOLS[:1], NOW, 24, 0, retry=True)
                self.assertEqual(fetch.call_count, 1)
                self.assertEqual(rows[0]["error"], reason)

    def test_auto_retry_never_restarts_after_restriction(self):
        for codes in ([404, 403], [401], [429], [500, 500, 403]):
            with self.subTest(codes=codes), patch.object(kol, "fetch_public_page", side_effect=map(error, codes)), \
                    patch.object(kol, "fetch_public_profile", side_effect=AssertionError), \
                    patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()):
                rows = kol.scan_public_kols(KOLS, NOW, 24, 0, retry=True)
                self.assertEqual(rows[-1]["status"], "unvisited")

    def test_daily_500_sequence_resumes_unvisited_then_rechecks_failures(self):
        for failed, waits in [
            ({30, 38, 41, 42, 44, 49, 50, 52, 53, 54}, [90]),
            ({1, 4, 7, 8, 9, 10, 11, 12}, [90, 180]),
            ({63, 64, 65}, []),
        ]:
            with self.subTest(failed=failed):
                self.check_daily_recovery(failed, waits)

    def test_mixed_500_outage_does_not_exhaust_cooldowns_before_rechecks(self):
        failed = {1, 2, 4, 5, 7, 8, 9, 10, 11, 12, 23, 24, 26, 27, 32, 33, 34,
                  35, 36, 38, 39, 41, 42, 43, 44, 45, 47, 48, 49, 50, 51, 52,
                  53, 62, 63, 64, 65}
        self.check_daily_recovery(failed, [90, 180, 360], short=4)

    def test_short_cooldown_never_overrides_restrictions(self):
        replies = [error(500) for _ in range(6)]
        replies.append(page(post() | {"author": {"screen_name": "user7", "id": "7"}}))
        replies.extend([error(500), error(500), error(500), error(429)])
        roster = [dict(name=f"User{i}", handle=f"@user{i}", user_id=str(i)) for i in range(1, 13)]
        with patch.object(kol, "fetch_public_page", side_effect=replies) as fetch, \
                patch.object(kol.time, "sleep") as sleep, redirect_stderr(io.StringIO()):
            rows = kol.scan_public_kols(roster, NOW, 24, 0, retry=True)
        self.assertEqual([c.args[0] for c in sleep.call_args_list if c.args[0] > 1], [90, 180, 20])
        self.assertEqual(fetch.call_count, 11)
        self.assertEqual(rows[10]["error"], "http_429")
        self.assertEqual(rows[11]["status"], "unvisited")

    def test_final_recheck_uses_short_wait_after_verified_progress(self):
        roster = [dict(name=f"User{i}", handle=f"@user{i}", user_id=str(i)) for i in range(1, 9)]

        def success(i):
            return page(post() | {"author": {"screen_name": f"user{i}", "id": str(i)}})

        replies = [error(500) for _ in range(6)] + [success(7), error(500)]
        replies += [error(500), error(500), success(3), error(500), error(500), success(6), error(500)]
        replies += [success(1), error(500), error(500), error(500), success(8)]
        with patch.object(kol, "fetch_public_page", side_effect=replies), \
                patch.object(kol.time, "sleep") as sleep, redirect_stderr(io.StringIO()):
            rows = kol.scan_public_kols(roster, NOW, 24, 0, retry=True)
        self.assertEqual([c.args[0] for c in sleep.call_args_list if c.args[0] > 1], [90, 180, 30, 60, 20])
        self.assertEqual(rows[-1]["status"], "ok")

    def check_daily_recovery(self, failed, waits, short=0):
        roster = [dict(name=f"User{i}", handle=f"@user{i}", user_id=str(i)) for i in range(1, 66)]
        calls = []

        def fetch(handle, cursor):
            i = int(handle.split(":")[1])
            first = i not in calls
            calls.append(i)
            if i in failed and first:
                raise error(500)
            return page(post(i) | {"author": {"screen_name": f"user{i}", "id": str(i)}})

        with patch.object(kol, "fetch_public_page", side_effect=fetch), \
                patch.object(kol.time, "sleep") as sleep, redirect_stderr(io.StringIO()):
            rows = kol.scan_public_kols(roster, NOW, 24, 0, retry=True)
        self.assertEqual(calls, list(range(1, 66)) + sorted(failed))
        self.assertEqual([c.args[0] for c in sleep.call_args_list if c.args[0] >= 90], waits)
        self.assertEqual(sum(c.args[0] == 20 for c in sleep.call_args_list), short)
        self.assertTrue(all(r["status"] == "ok" and len(r["tweets"]) == 1 for r in rows))
        self.assertFalse(any(r.get("halted") for r in rows))

    def test_transient_final_check_resumes_only_unfinished_timelines(self):
        roster = [item | {"user_id": str(i)} for i, item in enumerate(KOLS[:3], 1)]

        def entry(i, age=10):
            return post(age) | {"author": {"screen_name": roster[i - 1]["name"], "id": str(i)}}

        with patch.object(kol, "fetch_public_page", side_effect=[
            page(entry(1), cursor="more"), error(500), page(entry(2)), error(500),
            error(500), error(500), page(entry(1, 20)), page(entry(3)),
        ]) as fetch, patch.object(kol.time, "sleep") as sleep, redirect_stderr(io.StringIO()):
            rows = kol.scan_public_kols(roster, NOW, 24, 0, retry=True)
        self.assertEqual([r["status"] for r in rows], ["ok"] * 3)
        self.assertEqual([len(r["tweets"]) for r in rows], [2, 1, 1])
        self.assertEqual([c.args for c in fetch.call_args_list[-2:]], [("@id:1", "more"), ("@id:3", "")])
        self.assertIn(60, [c.args[0] for c in sleep.call_args_list])

    def test_transient_final_check_stops_after_one_attempt_and_respects_denial(self):
        roster = [KOLS[0] | {"user_id": "1"}]
        for codes in ((500, 500, 500), (500, 429)):
            with self.subTest(codes=codes), patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()), \
                    patch.object(kol, "fetch_public_page", side_effect=[error(c) for c in codes]) as fetch:
                row = kol.scan_public_kols(roster, NOW, 24, 0, retry=True)[0]
            self.assertEqual(fetch.call_count, len(codes))
            self.assertEqual(row["error"], f"http_{codes[-1]}")

    def test_cooldowns_are_shared_with_rechecks_and_restrictions_stop_immediately(self):
        roster = [dict(name=f"User{i}", handle=f"@user{i}", user_id=str(i)) for i in range(1, 8)]
        replies = [error(500) for _ in range(6)]
        replies.append(page(post() | {"author": {"screen_name": "user7", "id": "7"}}))
        replies.extend(error(code) for code in (502, 503, 504, 429))
        with patch.object(kol, "fetch_public_page", side_effect=replies) as fetch, \
                patch.object(kol.time, "sleep") as sleep, redirect_stderr(io.StringIO()):
            rows = kol.scan_public_kols(roster, NOW, 24, 0, retry=True)
        self.assertEqual(fetch.call_count, len(replies))
        self.assertEqual([c.args[0] for c in sleep.call_args_list if c.args[0] >= 90], [90, 180, 360])
        self.assertTrue(rows[3]["halted"])
        self.assertEqual(rows[3]["error"], "http_429")
        self.assertEqual(rows[6]["status"], "ok")

    def test_persistent_outage_is_bounded_and_leaves_unsent_accounts(self):
        roster = [dict(name=f"User{i}", handle=f"@user{i}", user_id=str(i)) for i in range(1, 16)]
        with patch.object(kol, "fetch_public_page", side_effect=TimeoutError) as fetch, \
                patch.object(kol.time, "sleep") as sleep, redirect_stderr(io.StringIO()):
            rows = kol.scan_public_kols(roster, NOW, 24, 0, retry=True)
        self.assertEqual(fetch.call_count, 12)
        self.assertEqual([c.args[0] for c in sleep.call_args_list if c.args[0] >= 90], [90, 180, 360])
        self.assertTrue(rows[11]["halted"])
        self.assertEqual(rows[12]["status"], "unvisited")

    def test_no_idle_cooldown_after_last_target_in_final_recheck(self):
        roster = [dict(name=f"User{i}", handle=f"@user{i}", user_id=str(i)) for i in range(1, 5)]
        replies = [error(500) for _ in range(3)]
        replies.append(page(post() | {"author": {"screen_name": "user4", "id": "4"}}))
        replies.extend(error(500) for _ in range(6))
        with patch.object(kol, "fetch_public_page", side_effect=replies) as fetch, \
                patch.object(kol.time, "sleep") as sleep, redirect_stderr(io.StringIO()):
            rows = kol.scan_public_kols(roster, NOW, 24, 0, retry=True)
        self.assertEqual(fetch.call_count, len(replies))
        self.assertEqual(sleep.call_args.args, (1,))
        self.assertEqual([r.get("error") for r in rows], ["http_500"] * 3 + [None])

    def test_access_denied_after_cooldown_prevents_all_retries(self):
        with patch.object(kol, "fetch_public_page", side_effect=[error(500), error(502), error(503), error(429)]) as fetch, \
                patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()):
            rows = kol.scan_public_kols(KOLS, NOW, 24, 0, retry=True)
        self.assertEqual(fetch.call_count, 4)
        self.assertTrue(rows[-1]["halted"])
        self.assertEqual(rows[-1]["error"], "http_429")

    def test_retry_is_bounded_and_checks_author_id(self):
        profile = {"code": 200, "user": {"id": "123", "screen_name": "Alice", "protected": False}}
        wrong = post() | {"author": {"screen_name": "Alice", "id": "456"}}
        for answer in (page(wrong), error(404)):
            with patch.object(kol, "fetch_public_page", side_effect=[error(404), answer]) as fetch, \
                    patch.object(kol, "fetch_public_profile", return_value=profile), \
                    patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()):
                rows = kol.scan_public_kols(KOLS[:1], NOW, 24, 0, retry=True)
                self.assertEqual(fetch.call_count, 2)
                self.assertEqual(rows[0]["status"], "error")
                self.assertFalse(rows[0]["tweets"])

    def test_profile_restriction_stops_remaining_rechecks(self):
        for code in (401, 403, 429):
            with self.subTest(code=code), patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()), \
                    patch.object(kol, "fetch_public_page", side_effect=[error(404), error(404)]) as fetch, \
                    patch.object(kol, "fetch_public_profile", side_effect=error(code)) as lookup:
                results = kol.scan_public_kols(KOLS[:2], NOW, 24, 0, retry=True)
                lookup.assert_called_once_with("@Alice")
                self.assertEqual(fetch.call_count, 2)
                self.assertEqual([r["error"] for r in results], [f"http_{code}", "http_404"])

    def test_page_budget_is_not_mistaken_for_complete_history(self):
        rows, fetch = self.scan([page(post(i), cursor=str(i)) for i in (10, 20, 30, 40, 50)])
        self.assertEqual(fetch.call_count, 5)
        self.assertEqual(rows[0]["error"], "page_limit")
        self.assertEqual(len(rows[0]["tweets"]), 5)
        with patch.object(kol, "fetch_public_page", return_value=page(post(60))) as fetch, \
                redirect_stderr(io.StringIO()):
            resumed = kol.scan_public_kols(KOLS[:1], NOW, 24, 0, previous=rows)
        fetch.assert_called_once_with("@Alice", "50")
        self.assertEqual(len(resumed[0]["tweets"]), 6)
        self.assertNotIn("next_page", resumed[0])

    def test_verified_reply_times_mark_boundary_but_do_not_enter_report(self):
        replies = [post(i, replying_to={"id": "99"}) for i in (90000, 90010, 90020)]
        rows, fetch = self.scan([page(post(10), *replies, cursor="more")])
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(rows[0]["status"], "ok")
        self.assertEqual([kol.tweet_id(t) for t in rows[0]["tweets"]], [post(10)["id"]])

    def test_old_tail_with_reordered_replies_does_not_waste_pages(self):
        tail = [post(i, replying_to={"id": "99"}) for i in (183000, 186000, 185900)]
        rows, fetch = self.scan([page(post(), *tail, cursor="more")])
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(rows[0]["status"], "ok")
        self.assertEqual(len(rows[0]["tweets"]), 1)

    def test_distinct_old_tail_takes_precedence_over_repeated_cursor(self):
        rows, fetch = self.scan([page(post(), cursor="same"),
                                 page(post(91000), post(90000), post(93000), cursor="same")])
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(rows[0]["status"], "ok")

    def test_repeated_stale_items_never_look_like_a_window_boundary(self):
        old = post(91000)
        rows, fetch = self.scan([page(post(), old, old, old, cursor="a"),
                                 page(post(30), post(91001), post(91002), old, cursor="b"),
                                 page(post(60))])
        self.assertEqual(fetch.call_count, 3)
        self.assertEqual(len(rows[0]["tweets"]), 3)

    def test_loop_gets_one_delayed_recheck_without_reusing_stuck_cursor(self):
        with patch.object(kol, "fetch_public_page", side_effect=[
            page(post(), cursor="same"), page(post(), cursor="same"),
            page(post(20), cursor="different"), page(post(30)),
        ]) as fetch, patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()):
            result = kol.scan_public_kols(KOLS[:1], NOW, 24, 0, retry=True)[0]
        self.assertEqual([c.args[1] for c in fetch.call_args_list], ["", "same", "", "different"])
        self.assertEqual(result["status"], "ok")
        self.assertEqual(len(result["tweets"]), 3)

    def test_different_cursors_without_new_records_do_not_spin(self):
        rows, fetch = self.scan([page(post(), cursor=c) for c in ("a", "b", "c")])
        self.assertEqual(fetch.call_count, 3)
        self.assertEqual(rows[0]["error"], "no_progress")
        self.assertNotIn("next_page", rows[0])

    def test_profile_404_recheck_is_delayed_bounded_and_only_for_that_stage(self):
        profile = {"code": 200, "user": {"id": "123", "screen_name": "Alice", "protected": False}}
        original = post() | {"author": {"screen_name": "Alice", "id": "123"}}
        for answer, outcome in ((profile, "ok"), (error(404), "error"), (error(429), "error")):
            with self.subTest(outcome=outcome), patch.object(kol.time, "sleep") as sleep, \
                    patch.object(kol, "fetch_public_profile", side_effect=[error(404), answer]) as lookup, \
                    patch.object(kol, "fetch_public_page", side_effect=[error(404), page(original)]) as fetch, \
                    redirect_stderr(io.StringIO()):
                result = kol.scan_public_kols(KOLS[:1], NOW, 24, 0, retry=True)[0]
            self.assertEqual(result["status"], outcome)
            self.assertEqual(lookup.call_count, 2)
            self.assertEqual(fetch.call_count, 2 if outcome == "ok" else 1)
            self.assertGreaterEqual(sum(c.args[0] for c in sleep.call_args_list), 60)
            if outcome == "error":
                self.assertEqual(result["error_stage"], "profile")

    def test_profile_recheck_stops_on_access_denial(self):
        with patch.object(kol, "fetch_public_page", side_effect=[error(404), error(404)]), \
                patch.object(kol, "fetch_public_profile", side_effect=[error(404), error(403)]) as lookup, \
                patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()):
            rows = kol.scan_public_kols(KOLS[:2], NOW, 24, 0, retry=True)
        self.assertEqual(lookup.call_count, 2)
        self.assertEqual([r["error"] for r in rows], ["http_404", "http_403"])

    def test_empty_recovery_checks_first_page_once_without_rescanning_normal_inactive(self):
        profile = {"code": 200, "user": {"id": "123", "screen_name": "Alice", "protected": False}}
        author = {"screen_name": "Alice", "id": "123"}
        older = post(90000) | {"author": author}
        recent = post(60) | {"author": author}
        with patch.object(kol, "fetch_public_page", side_effect=[
            error(404), page(post(90000, "Bob")), page(older), page(recent, older),
        ]) as fetch, patch.object(kol, "fetch_public_profile", return_value=profile), \
                patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()):
            results = kol.scan_public_kols(KOLS[:2], NOW, 24, 0, retry=True)
        self.assertEqual([c.args[0] for c in fetch.call_args_list], ["@Alice", "@Bob", "@id:123", "@id:123"])
        self.assertEqual(len(results[0]["tweets"]), 1)
        self.assertEqual(results[0]["status"], "ok")
        self.assertEqual(results[1]["tweets"], [])

    def test_empty_recovery_stays_uncertain_when_recheck_fails(self):
        profile = {"code": 200, "user": {"id": "123", "screen_name": "Alice", "protected": False}}
        older = post(90000) | {"author": {"screen_name": "Alice", "id": "123"}}
        with patch.object(kol, "fetch_public_page", side_effect=[error(404), page(older), error(404)]) as fetch, \
                patch.object(kol, "fetch_public_profile", return_value=profile), \
                patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()):
            result = kol.scan_public_kols(KOLS[:1], NOW, 24, 0, retry=True)[0]
        self.assertEqual(fetch.call_count, 3)
        self.assertEqual(result["status"], "error")
        self.assertEqual(result["error_stage"], "confirm_empty")

    def test_wrong_author_or_invalid_reply_dates_cannot_end_pagination(self):
        replies = [post(90000, replying_to={"id": "99"}), post(90010, replying_to={"id": "99"}),
                   post(90020, "Other", replying_to={"id": "99"}),
                   post(90030, replying_to={"id": "99"}, created_timestamp=0)]
        rows, fetch = self.scan([page(post(10), *replies, cursor="more"), page(post(20))])
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(len(rows[0]["tweets"]), 2)

    def test_first_page_404_does_not_consume_five_pages_of_budget(self):
        profile = {"code": 200, "user": {"id": "123", "screen_name": "Alice", "protected": False}}
        pages = [page(post(i) | {"author": {"screen_name": "Alice", "id": "123"}},
                      cursor=str(i) if i < 6 else None) for i in range(1, 7)]
        with patch.object(kol, "fetch_public_page", side_effect=[error(404), *pages]) as fetch, \
                patch.object(kol, "fetch_public_profile", return_value=profile), \
                patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()):
            rows = kol.scan_public_kols(KOLS[:1], NOW, 24, 0, retry=True)
        self.assertEqual(fetch.call_count, 7)
        self.assertEqual(rows[0]["status"], "ok")
        self.assertEqual(len(rows[0]["tweets"]), 6)

    def test_two_old_posts_cannot_hide_next_page_and_no_default_eight_post_cap(self):
        rows, fetch = self.scan([page(post(90000), post(100000), cursor="next"),
                                 page(*(post(i) for i in range(1, 13)))])
        self.assertEqual(fetch.call_count, 2)
        self.assertEqual(len(rows[0]["tweets"]), 12)
        self.assertEqual(rows[0]["status"], "ok")

    def test_broken_timestamps_or_cursor_cannot_prove_inactivity(self):
        for data in (page(post(90000), post(10, created_timestamp=None)),
                     page(post(90000)) | {"cursor": "bad"},
                     page(post(90000)) | {"cursor": {"bottom": 0}}):
            rows, _ = self.scan([data])
            self.assertEqual(rows[0]["status"], "error")

    def test_translation_cap_counts_all_remaining_rows(self):
        rows = [post(i, text=f"Bitcoin ETF daily market update number {i}") for i in range(1, 5)]
        with patch.object(kol, "translate_source_to_zh", return_value="市场更新"), redirect_stderr(io.StringIO()):
            stats = kol.translate_rows(rows, 1, set(), persist=False)
        self.assertEqual(stats["translated"], 1)
        self.assertEqual(stats["deferred"], 3)

    def test_unknown_requested_handle_fails_even_with_valid_match(self):
        with patch.object(kol.sys, "argv", ["kol", "--public-kol", "--dry-run", "--handles", "Alice,Unknown"]), \
                patch.object(kol, "parse_kols", return_value=KOLS), redirect_stderr(io.StringIO()), \
                self.assertRaises(SystemExit):
            kol.main()

    def test_limit_keeps_newest_originals_instead_of_pinned_order(self):
        rows, fetch = self.scan([page(post(600), post(30), post(10), cursor="more")], limit=2)
        self.assertEqual(fetch.call_count, 1)
        self.assertEqual(rows[0]["error"], "post_limit")
        self.assertEqual([kol.tweet_id(t) for t in rows[0]["tweets"]], [post(10)["id"], post(30)["id"]])

    def test_public_request_contains_no_credentials_or_account_notes(self):
        response = io.BytesIO(json.dumps(page(post())).encode())
        with patch.object(kol.urllib.request, "urlopen", return_value=response) as opened:
            kol.fetch_public_page("@Alice", "a&b")
        request = opened.call_args.args[0]
        self.assertEqual(request.full_url,
                         "https://api.fxtwitter.com/2/profile/Alice/statuses?with_replies=1&cursor=a%26b")
        self.assertEqual({k.lower() for k in request.headers}, {"user-agent", "accept"})

    def test_telegram_hides_source_and_citations_without_losing_post_id(self):
        source = post(text="Bitcoin ETF update https://x.com/other/status/123 https://[bad")
        tweet = kol.public_post(source, "@Alice", NOW)
        tweet["external_urls"].append("https://arkm.com/explorer/address/0x1234")
        row = {"name": "Alice", "handle": "@Alice", "tweet": tweet}
        for style in ("list", "digest"):
            section = kol.telegram_kol_blocks([row], 0, style)[0]["sections"][0]
            self.assertIn("Bitcoin ETF update", section)
            self.assertNotRegex(section, r"https?://|原帖：|引用链接：|链接：")
        self.assertEqual(kol.tweet_id(tweet), source["id"])

    def test_cli_preview_preserves_cache_and_never_uses_login(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "kols.txt"
            path.write_text("# @handle\nAlice | @Alice | news\nBob | @Bob | news\n", encoding="utf-8")
            output = io.StringIO()
            with patch.multiple(kol, REPORT_DIR=Path(root), STATE_DIR=Path(root), KOLS_FILE=path, cn_now=lambda: NOW), \
                    patch.object(kol.sys, "argv", ["kol", "--public-kol", "--telegram-preview"]), \
                    patch.object(kol, "load_dotenv", side_effect=AssertionError), \
                    patch.object(kol, "scrape_all", side_effect=AssertionError), \
                    patch.object(kol, "update_tweet_store", side_effect=AssertionError), \
                    patch.object(kol, "update_kol_status", side_effect=AssertionError), \
                    patch.object(kol, "telegram_send_chunk", side_effect=AssertionError), \
                    patch.object(kol, "translate_source_to_zh", return_value="比特币 ETF 市场最新动态。"), \
                    patch.object(kol, "fetch_public_page", side_effect=[page(post()), error(404)]), \
                    patch.object(kol.time, "sleep"), redirect_stdout(output), redirect_stderr(io.StringIO()):
                self.assertEqual(kol.main(), 2)
            text = output.getvalue()
            self.assertIn("比特币 ETF", text)
            self.assertIn("@Bob", text)
            self.assertNotIn("市场全景", text)
            report = next(Path(root).glob("public-kol-*.md")).read_text(encoding="utf-8")
            self.assertIn("部分", report)
            self.assertNotRegex(report, r"https?://|原帖：|引用链接：")
            self.assertIn("完整版展示 1 条", report)
            self.assertEqual(len(list(Path(root).glob("public-kol-*.json"))), 1)

    def test_interrupted_run_resumes_only_incomplete_handles_in_original_window(self):
        with tempfile.TemporaryDirectory() as root, \
                patch.multiple(kol, STATE_DIR=Path(root), REPORT_DIR=Path(root)), \
                patch.object(kol, "parse_kols", return_value=KOLS[:3]), \
                patch.object(kol, "cn_now", return_value=NOW) as clock, \
                patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            argv = ["kol", "--public-kol", "--no-translate"]
            with patch.object(kol.sys, "argv", argv), patch.object(kol, "fetch_public_page", side_effect=[
                page(post()), page(post(15, "Bob"), cursor="x"), error(500), KeyboardInterrupt(),
            ]), self.assertRaises(KeyboardInterrupt):
                kol.main()
            checkpoint = next(Path(root).glob("public-kol-*.json"))
            clock.return_value = NOW + dt.timedelta(minutes=10)
            with patch.object(kol.sys, "argv", argv + ["--resume-public", checkpoint.stem]), \
                    patch.object(kol, "fetch_public_page", side_effect=[
                        page(post(30, "Bob"), post(-60, "Bob")), page(post(7, "Carol")),
                    ]) as fetch:
                self.assertEqual(kol.main(), 0)
            self.assertEqual([c.args[0] for c in fetch.call_args_list], ["@Bob", "@Carol"])
            data = json.loads(checkpoint.read_text(encoding="utf-8"))
            self.assertEqual([len(r["tweets"]) for r in data["results"]], [1, 2, 1])
            self.assertNotIn(post(-60)["id"], str(data))

    def test_default_public_digest_caps_display_without_limiting_collection(self):
        data = page(*(post(i, text=f"Bitcoin ETF update {i} " + "news " * 40) for i in range(1, 11)))
        for flags, expected in (([], 8), (["--telegram-mode", "focus"], 1),
                                (["--telegram-mode", "focus", "--telegram-focus-per-kol", "2"], 2),
                                (["--telegram-per-kol", "0"], 10)):
            with self.subTest(flags=flags), tempfile.TemporaryDirectory() as root, \
                    patch.multiple(kol, STATE_DIR=Path(root), REPORT_DIR=Path(root), cn_now=lambda: NOW), \
                    patch.object(kol, "parse_kols", return_value=KOLS[:1]), \
                    patch.object(kol, "fetch_public_page", return_value=data), \
                    patch.object(kol.sys, "argv", ["kol", "--public-kol", "--no-translate", *flags]), \
                    redirect_stdout(io.StringIO()) as output, redirect_stderr(io.StringIO()):
                self.assertEqual(kol.main(), 0)
                stats = json.loads(output.getvalue())
                self.assertEqual(stats["tweets"], 10)
                self.assertEqual(stats["displayed"], expected)
                text = Path(stats["report"]).read_text(encoding="utf-8")
                self.assertNotIn("https://", text)
                if "focus" in flags:
                    self.assertLessEqual(len(text.splitlines()[-1].split("  ", 1)[1]), 123)
                else:
                    self.assertIn("news " * 39, text)

    def test_preview_splits_by_length_not_only_count(self):
        sections = [{"title": "", "sections": [str(i) + "a" * 1500], "count": 1} for i in range(7)]
        pages = kol.public_report_pages(sections, 24, 20)
        self.assertEqual(len(pages), 4)
        self.assertTrue(all(len(p) <= kol.TELEGRAM_MESSAGE_LIMIT for p in pages))
        self.assertEqual(sum(kol.telegram_report_row_count(p) for p in pages), 7)

    def test_short_market_updates_survive_filter_translation_and_pagination(self):
        chinese = "比特币今天成交量增加。"
        mixed = "现货交易量下降，USD 计价。"
        english = "No rate cut."
        for mode in ("full", "focus"):
            args = kol.argparse.Namespace(telegram_mode=mode, telegram_per_kol=8, include_low_signal=False,
                                          telegram_focus_per_kol=3, telegram_focus_limit=0)
            tweets = [kol.public_post(post(i, text=text), "@Alice", NOW)
                      for i, text in enumerate((chinese, mixed, english), 1)]
            tweets[0]["translation_zh"] = "过期译文"
            rows = kol.public_preview_rows([dict(KOLS[0], tweets=tweets)], args)
            with self.subTest(mode=mode), patch.object(kol, "translate_chunk_to_zh", return_value="没有降息。") as tr:
                self.assertEqual([r["tweet"]["text"] for r in rows], [chinese, mixed, english])
                kol.translate_rows([r["tweet"] for r in rows], 1, set(), persist=False)
                tr.assert_called_once_with(english, "en")
                for style in ("digest", "list"):
                    pages = kol.public_report_pages(kol.telegram_kol_blocks(rows, 0, style), 24, 20)
                    report = "\n".join(pages)
                    for body in (chinese, mixed, "没有降息。"):
                        self.assertEqual(report.count(body), 1)
                    self.assertNotIn("过期译文", report)

    def test_short_news_filter_keeps_rate_decisions_but_not_chatter_or_ads(self):
        for text in ("No rate hikes.", "RATE CUTS DELAYED", "Rates unchanged.", "利率不变。"):
            with self.subTest(text=text):
                self.assertFalse(kol.is_low_signal_row({"tweet": {"text": text}}))
        for text in ("gm", "比特币", "$BTC $ETH", "晚安", "corporate cuts", "成交量抽奖",
                     "Rate cut giveaway! Retweet to enter."):
            with self.subTest(text=text):
                self.assertFalse(kol.telegram_rows([dict(KOLS[0], tweets=[{"text": text}])], 8, False))

    def test_focus_deduplicates_cross_author_copy_and_limits_before_translation(self):
        shared = "Bitcoin ETF market news: institutions announce a new custody arrangement."
        rows = [
            {"name": "Alice", "handle": "@Alice", "tweets": [
                kol.public_post(post(i, text=f"BTC ETF daily report on market activity number {i}."), "@Alice", NOW)
                for i in range(1, 6)
            ]},
            {"name": "Bob", "handle": "@Bob", "tweets": [
                kol.public_post(post(10, "bob", text=shared), "@Bob", NOW),
                kol.public_post(post(11, "bob", text="gm"), "@Bob", NOW),
            ]},
            {"name": "Carol", "handle": "@Carol", "tweets": [
                kol.public_post(post(12, "carol", text=shared), "@Carol", NOW),
            ]},
        ]
        args = kol.argparse.Namespace(telegram_mode="focus", telegram_per_kol=0, include_low_signal=False,
                                      telegram_focus_per_kol=6, telegram_focus_limit=0)
        selected = kol.public_preview_rows(rows, args)
        self.assertEqual(len(selected), 4)
        self.assertEqual(sum(r["handle"] == "@Alice" for r in selected), 3)
        self.assertEqual(sum(r["tweet"]["text"] == shared for r in selected), 1)

    def test_changed_roster_refuses_resume_before_any_requests(self):
        with tempfile.TemporaryDirectory() as root, \
                patch.multiple(kol, STATE_DIR=Path(root), REPORT_DIR=Path(root)), \
                patch.object(kol, "parse_kols", return_value=KOLS[1:]), \
                patch.object(kol, "fetch_public_page", side_effect=AssertionError):
            run_id = "public-kol-20261215-020000-000000"
            kol.save_json(Path(root) / (run_id + ".json"), {
                "version": 1, "as_of": NOW.isoformat(), "hours": 24, "limit": 0, "results": KOLS,
            })
            with patch.object(kol.sys, "argv", ["kol", "--public-kol", "--resume-public", run_id]), \
                    self.assertRaisesRegex(ValueError, "mismatch"):
                kol.main()

    def test_escaped_newlines_in_original_and_translation_do_not_leak_into_digest(self):
        first = kol.public_post(post(text=r"行情\n\n上涨 https://example.org/x\n\n后续消息"), "@Alice", NOW)
        second = kol.public_post(post(60, text="Market news"), "@Alice", NOW)
        second["translation_zh"] = r"比特币\r\n上涨\\n\\n至 $50,000 🚀"
        rows = [dict(name="Alice", handle="@Alice", tweet=t) for t in (first, second)]
        page, = kol.public_report_pages(kol.telegram_kol_blocks(rows, 0, "digest"), 24, 0)
        self.assertIn("行情 上涨 后续消息\n\n12-15 01:59  比特币 上涨 至 $50,000 🚀", page)
        self.assertEqual(kol.telegram_report_row_count(page), 2)

    def test_escaped_newlines_end_links_before_translation(self):
        _, source, _ = kol.translation_request(r"Market update https://example.org/x\n\nBitcoin rose today.")
        self.assertEqual(source.split(), ["Market", "update", "Bitcoin", "rose", "today."])

    def test_newline_cleanup_preserves_windows_paths(self):
        self.assertEqual(kol.tweet_body({"text": r"路径 C:\news\notes"}, 0), r"路径 C:\news\notes")

    def test_single_letter_label_is_not_a_drive_path(self):
        text = r"X:\n\n消息 C:\news\notes\r\n下一段"
        self.assertEqual(kol.tweet_body({"text": text}, 0), r"X: 消息 C:\news\notes 下一段")

    def test_author_only_once_per_page_with_date_and_continuation(self):
        rows = [{"name": "Alice", "handle": "@Alice", "tweet": kol.public_post(
            post(age, text="正文" * 800), "@Alice", NOW)} for age in (30, 60, 8640)]
        pages = kol.public_report_pages(kol.telegram_kol_blocks(rows, 0, "digest"), 24, 0)
        self.assertEqual(len(pages), 2)
        self.assertTrue(all(p.count("@Alice") == 1 for p in pages))
        self.assertIn("① Alice @Alice\n", pages[0])
        self.assertIn("① Alice @Alice（续）\n", pages[1])
        self.assertIn("12-15 01:59", pages[0])
        self.assertIn("12-14 23:36", pages[1])
        self.assertIn("续", pages[1])
        self.assertEqual([kol.telegram_report_row_count(p) for p in pages], [2, 1])

    def test_number_only_displayed_authors_across_market_and_kol_pages(self):
        rows = [
            {"name": name, "handle": handle, "tweet": kol.public_post(
                post(i + 1, handle[1:], text=text), handle, NOW)}
            for i, (name, handle, text) in enumerate([
                ("零下二度", "@jackli727", "第一条市场消息"),
                ("零下二度", "@jackli727", "另一条市场消息"),
                ("不展示", "@empty", "https://example.org"),
                ("OpenAI", "@OpenAI", "第二位作者的消息"),
            ])
        ]
        blocks = kol.telegram_kol_blocks(rows, 0, "digest")
        pages = kol.public_report_pages(blocks, 24, 2, offset=1)
        self.assertEqual(len(pages), 2)
        self.assertIn("第2/3页", pages[0])
        self.assertEqual(pages[0].count("① 零下二度 @jackli727"), 1)
        self.assertIn("② OpenAI @OpenAI", pages[1])
        self.assertNotIn("@empty", "".join(pages))

    def test_circled_numbers_cover_entire_roster(self):
        blocks = [{"title": f"KOL{i}", "sections": ["正文"], "count": 1} for i in range(1, 66)]
        pages = kol.public_report_pages(blocks, 24, 20)
        for n, label in ((1, "①"), (20, "⑳"), (21, "㉑"), (35, "㉟"),
                         (36, "㊱"), (50, "㊿"), (51, "⑤①"), (65, "⑥⑤")):
            self.assertIn(f"{label} KOL{n}\n", "\n".join(pages))
        self.assertEqual(sum(kol.telegram_report_row_count(p) for p in pages), 65)

    def test_non_bmp_characters_fit_telegram_pages_without_losing_posts(self):
        section = "\U0001f4c8" * 2300
        blocks = [{"title": "Alice", "sections": [section, "正文" * 650], "count": 2}]
        pages = kol.public_report_pages(blocks, 24, 0)
        self.assertTrue(all(len(p.encode("utf-16-le")) <= 8192 for p in pages))
        self.assertEqual("".join(pages).count("\U0001f4c8"), 2300)
        self.assertEqual("".join(pages).count("正文"), 650)
        self.assertEqual(sum(map(kol.telegram_report_row_count, pages)), 2)

    def test_oversized_section_is_split_without_loss(self):
        blocks = [{"title": "", "sections": ["x" * 5000], "count": 1}]
        pages = kol.public_report_pages(blocks, 24, 0)
        self.assertTrue(all(len(p) <= kol.TELEGRAM_MESSAGE_LIMIT for p in pages))
        self.assertEqual(sum(p.count("x") for p in pages), 5000)
        self.assertEqual(sum(kol.telegram_report_row_count(p) for p in pages), 1)

    def test_dedupe_only_identical_news_not_different_amounts(self):
        text = "A whale transferred 500 $BTC from an unknown wallet to Binance. "
        results = [
            dict(item, tweets=[kol.public_post(post(i + 1, item["name"], text=body), item["handle"], NOW)])
            for i, (item, body) in enumerate(zip(KOLS, [
                text + "https://example.org/1", text + "https://example.org/2",
                text.replace("500", "510"), text.replace("to Binance", "to Coinbase"),
            ]))
        ]
        args = kol.argparse.Namespace(telegram_mode="full", telegram_per_kol=8, include_low_signal=False)
        rows = kol.public_preview_rows(results, args)
        self.assertEqual(len(rows), 3)
        self.assertIn("@Bob", kol.telegram_section(1, rows[0], 0))
        self.assertNotIn("https://", kol.telegram_section(1, rows[0], 0))

    def test_public_mode_cannot_send_or_run_browser(self):
        for flag in ("--send", "--market-only", "--cloudflare-probe", "--headed"):
            with patch.object(kol.sys, "argv", ["kol", "--public-kol", flag]), \
                    redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as raised:
                kol.main()
            self.assertEqual(raised.exception.code, 2)

    def test_formal_delivery_is_explicit_translated_and_idempotent(self):
        roster = [KOLS[0] | {"user_id": "123"}]
        data = page(post(10) | {"author": {"id": "123", "screen_name": "Alice"}})
        argv = ["kol", "--public-kol", "--send", "--send-once-key", "offline"]
        with tempfile.TemporaryDirectory() as root, patch.multiple(
            kol, REPORT_DIR=Path(root), STATE_DIR=Path(root), SENT_STATE=Path(root)/"sent.json", cn_now=lambda: NOW,
        ), patch.object(kol.sys, "argv", argv), patch.object(kol, "parse_kols", return_value=roster), \
                patch.object(kol, "fetch_public_page", return_value=data) as fetch, \
                patch.object(kol, "translate_source_to_zh", return_value="比特币 ETF 最新市场消息。"), \
                patch.object(kol, "telegram_send_chunk") as send, patch.object(kol.time, "sleep"), \
                patch.object(kol, "load_dotenv", side_effect=AssertionError), \
                redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            self.assertEqual(kol.main(), 0)
            self.assertEqual(kol.main(), 0)
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(send.call_count, 1)
            text = send.call_args.args[0]
            self.assertIn("比特币 ETF", text)
            self.assertNotIn("https:", text)
            self.assertEqual(kol.telegram_report_row_count(text), 1)

    def test_translation_429_stops_the_whole_queue_and_never_switches_endpoint(self):
        rows = [post(i, text=f"Bitcoin ETF daily market update number {i}") for i in range(1, 69)]
        checkpoints = []
        with patch.object(kol.urllib.request, "urlopen", side_effect=[error(429) for _ in range(3)]) as opened, \
                patch.object(kol.time, "sleep") as sleep, patch.object(kol, "cn_now", return_value=NOW), \
                redirect_stderr(io.StringIO()):
            stats = kol.translate_rows(rows, 0, set(), persist=False, budget_seconds=900,
                                       checkpoint=checkpoints.append)
        self.assertEqual(opened.call_count, 3)
        self.assertEqual(len({c.args[0].full_url for c in opened.call_args_list}), 1)
        self.assertEqual([c.args[0] for c in sleep.call_args_list], [120, 300])
        self.assertEqual(checkpoints[-1], NOW + dt.timedelta(seconds=600))
        self.assertEqual((stats["failed"], stats["deferred"]), (0, 68))

    def test_untranslated_english_is_not_accepted_as_a_chinese_translation(self):
        text = "Bitcoin trading volume increased after the announcement."
        rows = [post(text=text)]
        with patch.object(kol, "translate_source_to_zh", return_value=text), redirect_stderr(io.StringIO()):
            stats = kol.translate_rows(rows, 0, set(), persist=False)
        self.assertEqual((stats["translated"], stats["failed"]), (0, 1))
        self.assertTrue(kol.translation_needed(rows[0] | {
            "translation_zh": text, "translation_version": kol.TRANSLATION_VERSION,
        }))
        self.assertFalse(kol.translation_needed(rows[0] | {
            "translation_zh": "公告发布后 Bitcoin 成交量上涨。", "translation_version": kol.TRANSLATION_VERSION,
        }))

    def test_translation_cooldown_handles_http_dates_and_invalid_values(self):
        limited = error(429)
        self.addCleanup(limited.close)
        for value, expected in (("Mon, 14 Dec 2026 18:05:00 GMT", 300), ("invalid", 120), ("0", 120)):
            limited.headers["Retry-After"] = value
            self.assertEqual(kol.translation_cooldown(limited, 120, NOW), expected)

    def test_translation_429_waits_for_provider_then_retries_only_current_post(self):
        rows = [post(i, text=f"Bitcoin ETF daily market update number {i}") for i in range(1, 4)]
        limited = error(429)
        self.addCleanup(limited.close)
        limited.headers["Retry-After"] = "240"
        with patch.object(kol, "translate_source_to_zh", side_effect=["甲", limited, "乙", "丙"]) as translate, \
                patch.object(kol.time, "sleep") as sleep, redirect_stderr(io.StringIO()):
            stats = kol.translate_rows(rows, 0, set(), persist=False, budget_seconds=900, checkpoint=lambda _: None)
        self.assertEqual([r["translation_zh"] for r in rows], ["甲", "乙", "丙"])
        self.assertEqual(translate.call_args_list[1], translate.call_args_list[2])
        self.assertEqual([c.args[0] for c in sleep.call_args_list if c.args[0] >= 2], [240])
        self.assertEqual((stats["translated"], stats["deferred"]), (3, 0))

    def test_translation_budget_saves_progress_before_ten_items(self):
        rows = [post(i, text=f"Bitcoin ETF daily market update number {i}") for i in range(1, 4)]
        saved = []
        with patch.object(kol.time, "monotonic", return_value=0) as clock, \
                patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()):
            def translate(*args):
                clock.return_value = 100
                return "市场消息"

            with patch.object(kol, "translate_source_to_zh", side_effect=translate):
                stats = kol.translate_rows(rows, 0, set(), persist=False, budget_seconds=60,
                                           checkpoint=lambda _: saved.append(sum("translation_zh" in r for r in rows)))
        self.assertEqual(saved, [1])
        self.assertEqual((stats["translated"], stats["deferred"]), (1, 2))

    def test_translation_checkpoint_survives_rate_limit_without_rescan_or_duplicate_send(self):
        roster = [KOLS[0] | {"user_id": "123"}]
        data = page(*(post(i, text=f"Bitcoin daily market update number {i}") | {
            "author": {"id": "123", "screen_name": "Alice"}} for i in range(1, 4)))
        argv = ["kol", "--public-kol", "--public-retry", "--send", "--send-once-key", "throttle"]
        limited = error(429)
        self.addCleanup(limited.close)
        limited.headers["Retry-After"] = "1200"
        with tempfile.TemporaryDirectory() as root, patch.multiple(
            kol, REPORT_DIR=Path(root), STATE_DIR=Path(root), SENT_STATE=Path(root)/"sent.json",
        ), patch.object(kol.sys, "argv", argv), patch.object(kol, "parse_kols", return_value=roster), \
                patch.object(kol, "cn_now", return_value=NOW) as clock, patch.object(kol.time, "sleep"), \
                patch.object(kol, "fetch_public_page", return_value=data) as fetch, \
                patch.object(kol, "translate_source_to_zh", side_effect=["第一条市场消息", limited,
                                                                      "第二条市场消息", "第三条市场消息"]) as translate, \
                patch.object(kol, "telegram_send_chunk") as send, redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            self.assertEqual(kol.main(), 2)
            path = Path(root)/"kol-scan.json"
            saved = kol.load_json(path, {})
            self.assertEqual(saved["batch"], "public-kol:throttle")
            self.assertEqual(saved["results"][0]["tweets"][0]["translation_zh"], "第一条市场消息")
            clock.return_value = NOW + dt.timedelta(minutes=5)
            self.assertEqual(kol.main(), 2)
            self.assertEqual(translate.call_count, 2)
            send.assert_not_called()
            clock.return_value = NOW + dt.timedelta(minutes=21)
            self.assertEqual(kol.main(), 0)
            self.assertEqual(kol.main(), 0)
            fetch.assert_called_once()
            self.assertEqual(translate.call_count, 4)
            send.assert_called_once()
            self.assertIn("第一条市场消息", send.call_args.args[0])
            self.assertNotIn("Bitcoin daily", send.call_args.args[0])
            self.assertFalse(path.exists())

    def test_daily_delivery_finishes_slow_translations_beyond_preview_budget(self):
        roster = [dict(name=f"Name{i}", handle=f"@user{i}", user_id=str(i + 1)) for i in range(65)]
        results = [dict(r, status="ok", tweets=[]) for r in roster]
        for i in range(195):
            user = results[i % 48]
            text = f"Bitcoin ETF market update number {i}" if i < 150 else f"比特币市场行情更新第{i}条"
            user["tweets"].append(kol.public_post(post(i + 1, user["handle"][1:], text=text), user["handle"], NOW))

        elapsed = 0.0

        def advance_batch(_):
            nonlocal elapsed
            elapsed += 2.665  # 45 batches (90 translations) in 119.9 seconds.

        argv = ["kol", "--public-kol", "--send", "--send-once-key", "slow", "--telegram-per-kol", "8"]
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as root, patch.multiple(
            kol, REPORT_DIR=Path(root), STATE_DIR=Path(root), SENT_STATE=Path(root)/"sent.json", cn_now=lambda: NOW,
        ), patch.object(kol.sys, "argv", argv), patch.object(kol, "parse_kols", return_value=roster), \
                patch.object(kol, "scan_public_kols", return_value=results), \
                patch.object(kol, "translate_source_to_zh", return_value="比特币 ETF 市场动态"), \
                patch.object(kol.time, "monotonic", lambda: elapsed), patch.object(kol.time, "sleep", advance_batch), \
                patch.object(kol, "telegram_send_chunk"), redirect_stderr(io.StringIO()), redirect_stdout(output):
            self.assertEqual(kol.main(), 0, output.getvalue())
            record = kol.load_json(kol.SENT_STATE, {})["sent"]["public-kol:slow"]
            self.assertTrue(record["completed"])
            self.assertEqual(record["rows"], 195)
            self.assertEqual(sum("translation_zh" in t for r in results for t in r["tweets"]), 150)

    def test_daily_batch_is_ready_before_market_and_kol_are_sent_together(self):
        roster = [KOLS[0] | {"user_id": "123"}]
        data = page(post(10) | {"author": {"id": "123", "screen_name": "Alice"}})
        argv = ["kol", "--public-kol", "--send", "--with-market", "--send-once-key", "20261216:24h:full"]
        events = []
        with tempfile.TemporaryDirectory() as root, patch.multiple(
            kol, REPORT_DIR=Path(root), STATE_DIR=Path(root), SENT_STATE=Path(root)/"sent.json", cn_now=lambda: NOW,
        ), patch.object(kol.sys, "argv", argv), patch.object(kol, "parse_kols", return_value=roster), \
                patch.object(kol, "fetch_public_page", return_value=data), \
                patch.object(kol, "translate_source_to_zh", side_effect=lambda *_: events.append("translated") or "比特币 ETF 市场消息。"), \
                patch.object(kol, "fetch_stablecoin_summary", side_effect=lambda: events.append("market") or "加密市场\n总市值 2.1万亿美元"), \
                patch.object(kol, "telegram_send_chunk", side_effect=events.append), patch.object(kol.time, "sleep"), \
                redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            self.assertEqual(kol.main(), 0)
            self.assertEqual(kol.main(), 0)
            self.assertEqual(len(events), 4)
            self.assertEqual(events[:2], ["translated", "market"])
            self.assertIn("市场全景 24H | 第1/2页", events[2])
            self.assertIn("KOL推文 24H | 第2/2页", events[3])
            self.assertIn("比特币 ETF", events[3])
            record = kol.load_json(kol.SENT_STATE, {})["sent"]["public-kol:20261216:24h:full"]
            self.assertEqual(record["completed_chunks"], 2)
            self.assertEqual(record["rows"], 1)

    def test_combined_delivery_never_sends_a_standalone_market_page_on_failure(self):
        argv = ["kol", "--public-kol", "--send", "--with-market", "--send-once-key", "failed"]
        with tempfile.TemporaryDirectory() as root, patch.multiple(
            kol, REPORT_DIR=Path(root), STATE_DIR=Path(root), SENT_STATE=Path(root)/"sent.json", cn_now=lambda: NOW,
        ), patch.object(kol.sys, "argv", argv), patch.object(kol, "parse_kols", return_value=[KOLS[0] | {"user_id": "123"}]), \
                patch.object(kol, "fetch_public_page", side_effect=error(403)), \
                patch.object(kol, "fetch_stablecoin_summary", side_effect=AssertionError), \
                patch.object(kol, "telegram_send_chunk", side_effect=AssertionError), \
                patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
            self.assertEqual(kol.main(), 2)

    def test_daily_outage_recovers_dec26_without_restarting_or_resending(self):
        roster = [dict(name=f"User{i}", handle=f"@user{i}", user_id=str(i)) for i in range(1, 66)]
        first = {2, 3, 6, 7, 11, 12, 13, 14, 16, 17, 18, 23, 29, 38, 48, 54}
        missing = first - {3, 6, 7, 13}
        calls = []

        def fetch(handle, cursor):
            i = int(handle.split(":")[1])
            attempt = calls.count((i, cursor)) + 1
            calls.append((i, cursor))
            author = {"screen_name": f"user{i}", "id": str(i)}
            if i in (14, 23) and not cursor:
                return page(post(100+i, text=f"本期市场分析第{i}条") | {"author": author}, cursor="more")
            if (i in first and attempt == 1) or (i in missing and i <= 29 and attempt == 2):
                raise error(500)
            return page(post(90000+i) | {"author": author})

        argv = ["kol", "--public-kol", "--public-retry", "--send", "--send-once-key", "20261226:24h:full"]
        with tempfile.TemporaryDirectory() as root, patch.multiple(
            kol, REPORT_DIR=Path(root), STATE_DIR=Path(root), SENT_STATE=Path(root)/"sent.json", cn_now=lambda: NOW,
        ), patch.object(kol.sys, "argv", argv), patch.object(kol, "parse_kols", return_value=roster), \
                patch.object(kol, "fetch_public_page", side_effect=fetch), patch.object(kol.time, "sleep") as sleep, \
                patch.object(kol, "telegram_send_chunk") as send, redirect_stderr(io.StringIO()), \
                redirect_stdout(io.StringIO()) as output:
            self.assertEqual(kol.main(), 0)
            self.assertEqual(kol.main(), 0)
            self.assertEqual(json.loads(output.getvalue().splitlines()[0])["errors"], {})
            self.assertEqual(sorted(i for i, _ in calls[-12:]), sorted(missing))
            self.assertEqual(len(calls), 65 + 2 + 13 + 12)
            for i in (14, 23):
                self.assertEqual(calls.count((i, "")), 1)
                self.assertEqual(calls.count((i, "more")), 3)
                self.assertIn(f"本期市场分析第{i}条", send.call_args.args[0])
            send.assert_called_once()
            self.assertFalse((Path(root)/"kol-scan.json").exists())
            self.assertEqual([c.args[0] for c in sleep.call_args_list if c.args[0] >= 90][:3], [90, 180, 360])

    def test_dec27_rechecks_tail_before_repeating_earlier_failures(self):
        roster = [dict(name=f"User{i}", handle=f"@user{i}", user_id=str(i)) for i in range(1, 66)]
        failed = [1, 3, 4, 5, 6, 7, 8, 10, 12, 15, 21, 25, 28, 30, 35, 38, 42, 45, 52, 53, 58, 60, 63, 64, 65]
        recovered = {1, 3, 6, 12, 21, 25}
        argv = ["kol", "--public-kol", "--public-retry", "--send", "--send-once-key", "20261227:24h:full"]
        for restored in (False, True):
            calls = []
            waits = []
            def fetch(handle, cursor):
                i = int(handle.split(":")[1])
                author = {"screen_name": f"user{i}", "id": str(i)}
                if i == 38 and not cursor:
                    return page(post(25, text="比特币 ETF 今日市场行情更新") | {"author": author}, cursor="more")
                calls.append(i)
                if i in failed and (calls.count(i) == 1 or (
                    i not in recovered and (not restored or i <= 45 and calls.count(i) == 2)
                )):
                    raise error(500)
                return page(post(90000+i) | {"author": author})

            with self.subTest(restored=restored), tempfile.TemporaryDirectory() as root, patch.multiple(
                kol, REPORT_DIR=Path(root), STATE_DIR=Path(root), SENT_STATE=Path(root)/"sent.json", cn_now=lambda: NOW,
            ), patch.object(kol.sys, "argv", argv), patch.object(kol, "parse_kols", return_value=roster), \
                    patch.object(kol, "fetch_public_page", side_effect=fetch) as request, \
                    patch.object(kol.time, "sleep", side_effect=waits.append), \
                    patch.object(kol.time, "monotonic", side_effect=lambda: sum(waits)), \
                    patch.object(kol, "telegram_send_chunk") as send, redirect_stderr(io.StringIO()), \
                    redirect_stdout(io.StringIO()):
                code = kol.main()
                self.assertEqual(calls[:65], list(range(1, 66)))
                self.assertEqual([s for s in waits if s >= 30][:4], [90, 180, 30, 360])
                self.assertLess(sum(waits), 1800)
                self.assertTrue(all(i in failed for i in calls[65:]))
                if restored:
                    self.assertEqual(calls[65:90], failed)
                    self.assertEqual(code, 0)
                    send.assert_called_once()
                    self.assertIn("比特币 ETF", send.call_args.args[0])
                    self.assertEqual([c.args[1] for c in request.call_args_list if c.args[0] == "@id:38"],
                                     ["", "more", "more", "more"])
                else:
                    self.assertEqual(code, 2)
                    send.assert_not_called()
                    saved = kol.load_json(Path(root)/"kol-scan.json", {})
                    self.assertEqual(saved["results"][37]["next_page"], "more")
                    self.assertEqual(saved["batch"], "public-kol:20261227:24h:full")

    def test_productive_recovery_can_continue_but_stalls_stop(self):
        for remaining, restriction, attempts in ((1800, None, 5), (700, None, 4), (1800, 429, 3)):
            results = [dict(item, user_id=str(i), status="error", error="http_500", tweets=[])
                       for i, item in enumerate(KOLS[:2], 1)]
            replies = [error(500), error(500), error(restriction) if restriction else
                       page(post() | {"author": {"screen_name": "Alice", "id": "1"}})]
            if not restriction:
                replies.append(error(500))
                if remaining == 1800:
                    replies.append(page(post() | {"author": {"screen_name": "Bob", "id": "2"}}))
            with self.subTest(remaining=remaining, restriction=restriction), patch.object(
                kol, "fetch_public_page", side_effect=replies,
            ) as fetch, patch.object(kol.time, "sleep") as sleep, \
                    patch.object(kol.time, "monotonic", side_effect=lambda: sum(c.args[0] for c in sleep.call_args_list)), \
                    redirect_stderr(io.StringIO()):
                kol.recover_public_delivery(results, NOW, 24, 0, lambda _: None, kol.RecoveryBudget(remaining))
                self.assertEqual(fetch.call_count, attempts)
                self.assertEqual(kol.public_delivery_blocked(results), bool(restriction or remaining == 700))

    def test_saved_outage_resumes_after_last_stop_without_reordering_checkpoint(self):
        roster = [item | {"user_id": str(i)} for i, item in enumerate(KOLS, 1)]
        previous = [dict(item, status="error", error="http_500", tweets=[]) for item in roster]
        previous[0]["next_page"] = "next"
        previous[1]["halted"] = True
        previous[2] = dict(roster[2], status="ok", tweets=[])
        order = []
        def fetch(handle, cursor):
            i = int(handle.split(":")[1])
            return page(post(i) | {"author": {"screen_name": roster[i-1]["name"], "id": str(i)}})

        with patch.object(kol.time, "sleep"), patch.object(kol, "fetch_public_page", side_effect=fetch) as request, \
                redirect_stderr(io.StringIO()):
            rows = kol.scan_public_kols(roster, NOW, 24, 0, previous=previous, retry=True,
                                        checkpoint=lambda items: order.append([r["handle"] for r in items]))
        self.assertEqual([c.args for c in request.call_args_list], [("@id:4", ""), ("@id:1", "next"), ("@id:2", "")])
        self.assertEqual(order, [[r["handle"] for r in roster]] * 3)
        self.assertTrue(all(r["status"] == "ok" and not r.get("halted") for r in rows))

    def test_daily_recovery_is_bounded_and_stops_on_restriction(self):
        roster = [dict(name=f"User{i}", handle=f"@user{i}", user_id=str(i)) for i in range(1, 21)]
        argv = ["kol", "--public-kol", "--public-retry", "--send", "--send-once-key", "outage"]
        for code in (500, 401, 403, 429):
            replies = [error(500) for _ in range(12)] + [error(code) for _ in range(6 if code == 500 else 1)]
            with self.subTest(code=code), tempfile.TemporaryDirectory() as root, patch.multiple(
                kol, REPORT_DIR=Path(root), STATE_DIR=Path(root), SENT_STATE=Path(root)/"sent.json", cn_now=lambda: NOW,
            ), patch.object(kol.sys, "argv", argv), patch.object(kol, "parse_kols", return_value=roster), \
                    patch.object(kol, "fetch_public_page", side_effect=replies) as fetch, \
                    patch.object(kol.time, "sleep") as sleep, patch.object(kol, "telegram_send_chunk") as send, \
                    redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
                self.assertEqual(kol.main(), 2)
                send.assert_not_called()
                count = 18 if code == 500 else 13
                self.assertEqual([c.args[0] for c in fetch.call_args_list], [f"@id:{i}" for i in range(1, count+1)])
                self.assertEqual([c.args[0] for c in sleep.call_args_list if c.args[0] >= 90],
                                 [90, 180, 360, 180] + ([420] if code == 500 else []))
                cache = Path(root)/"kol-scan.json"
                self.assertEqual(cache.exists(), code == 500)
                if cache.exists():
                    rows = kol.load_json(cache, {})["results"]
                    self.assertEqual([r["handle"] for r in rows], [r["handle"] for r in roster])
                    self.assertEqual([r["status"] for r in rows], ["error"]*18 + ["unvisited"]*2)

    def test_daily_recovery_reserves_time_and_never_retries_access_or_identity_errors(self):
        for reason, remaining in (("http_500", 190), ("http_429", 900), ("identity_mismatch", 900)):
            results = [dict(KOLS[0], status="error", error="http_500", tweets=[]),
                       dict(KOLS[1], status="error", error=reason, tweets=[])]
            with self.subTest(reason=reason), patch.object(kol.time, "sleep", side_effect=AssertionError), \
                    patch.object(kol, "fetch_public_page", side_effect=AssertionError):
                kol.recover_public_delivery(results, NOW, 24, 0, lambda _: None, kol.RecoveryBudget(remaining))

    def test_recovery_deadline_preserves_last_page_and_cursor(self):
        results = [dict(KOLS[0], user_id="1", status="error", error="http_500", tweets=[])]
        original = post() | {"author": {"screen_name": "Alice", "id": "1"}}
        with patch.object(kol.time, "monotonic", return_value=0) as clock, \
                patch.object(kol.time, "sleep"), redirect_stderr(io.StringIO()):
            budget = kol.RecoveryBudget(200)

            def first_page(handle, cursor):
                clock.return_value = 190
                return page(original, cursor="next")

            with patch.object(kol, "fetch_public_page", side_effect=first_page) as fetch:
                kol.recover_public_delivery(results, NOW, 24, 0, lambda _: None, budget)
            fetch.assert_called_once_with("@id:1", "")
            self.assertEqual(results[0]["error"], "recovery_budget")
            self.assertEqual(results[0]["next_page"], "next")
            self.assertEqual(len(results[0]["tweets"]), 1)

    def test_blocked_daily_scan_resumes_only_same_batch_and_window(self):
        roster = [item | {"user_id": str(i)} for i, item in enumerate(KOLS[:2], 1)]
        def entry(name, uid, age):
            return post(age, text=f"Bitcoin market news number {age}") | {
                "author": {"id": uid, "screen_name": name}}

        for second_key, elapsed, resume in (("day1", 1, True), ("day2", 1, False), ("day1", 7, False)):
            with self.subTest(key=second_key, elapsed=elapsed), tempfile.TemporaryDirectory() as root, \
                    patch.multiple(kol, REPORT_DIR=Path(root), STATE_DIR=Path(root), SENT_STATE=Path(root)/"sent.json"), \
                    patch.object(kol, "cn_now", return_value=NOW) as clock, \
                    patch.object(kol, "parse_kols", return_value=roster), patch.object(kol.time, "sleep"), \
                    patch.object(kol, "translate_source_to_zh", return_value="比特币市场消息"), \
                    patch.object(kol, "telegram_send_chunk") as send, redirect_stderr(io.StringIO()), \
                    redirect_stdout(io.StringIO()):
                argv = ["kol", "--public-kol", "--public-retry", "--send", "--send-once-key"]
                with patch.object(kol.sys, "argv", argv + ["day1"]), patch.object(kol, "fetch_public_page", side_effect=[
                    page(entry("Alice", "1", 10)), page(entry("Bob", "2", 20), cursor="next"),
                    error(500), error(500), error(500), error(500), error(500),
                ]):
                    self.assertEqual(kol.main(), 2)
                send.assert_not_called()
                clock.return_value = NOW + dt.timedelta(hours=elapsed)
                fresh = [page(entry("Alice", "1", 10)), page(entry("Bob", "2", 20))]
                with patch.object(kol.sys, "argv", argv + [second_key]), patch.object(
                    kol, "fetch_public_page", side_effect=[page(entry("Bob", "2", 30))] if resume else fresh,
                ) as fetch:
                    self.assertEqual(kol.main(), 0)
                    self.assertEqual(kol.main(), 0)
                self.assertEqual([c.args for c in fetch.call_args_list],
                                 [("@id:2", "next")] if resume else [("@id:1", ""), ("@id:2", "")])
                self.assertEqual(send.call_count, 1)
                self.assertIn((NOW if resume else clock.return_value).strftime("%m-%d %H:%M"), send.call_args.args[0])
                self.assertFalse((Path(root)/"kol-scan.json").exists())

    def test_daily_batch_discloses_small_gaps_and_blocks_large_gaps(self):
        roster = [{"name": f"Name{i}", "handle": f"@user{i}", "user_id": str(i + 1)} for i in range(10)]
        for failed in (1, 2):
            results = [dict(r, status="ok", tweets=[]) for r in roster]
            results[0]["tweets"] = [kol.public_post(post(10, "user0", text="比特币 ETF 今日市场行情更新"), "@user0", NOW)]
            for row in results[-failed:]:
                row.update(status="error", error="http_500")
            argv = ["kol", "--public-kol", "--send", "--with-market", "--send-once-key", "gap"]
            with tempfile.TemporaryDirectory() as root, patch.multiple(
                kol, REPORT_DIR=Path(root), STATE_DIR=Path(root), SENT_STATE=Path(root)/"sent.json", cn_now=lambda: NOW,
            ), patch.object(kol.sys, "argv", argv), patch.object(kol, "parse_kols", return_value=roster), \
                    patch.object(kol, "scan_public_kols", return_value=results), \
                    patch.object(kol, "fetch_stablecoin_summary", return_value="加密市场\n总市值 2.1万亿美元"), \
                    patch.object(kol, "telegram_send_chunk") as send, patch.object(kol.time, "sleep"), \
                    redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
                self.assertEqual(kol.main(), 0 if failed == 1 else 2)
                self.assertEqual(send.call_count, 2 if failed == 1 else 0)
                if failed == 1:
                    self.assertIn("未完整取得：@user9", send.call_args_list[0].args[0])

    def test_daily_translation_failures_are_isolated_before_pagination(self):
        roster = [dict(name=f"Name{i}", handle=f"@user{i}", user_id=str(i + 1)) for i in range(65)]
        argv = ["kol", "--public-kol", "--send", "--send-once-key", "isolated", "--telegram-per-kol", "8"]
        scenarios = (
            (1, False, False, 165),
            (8, False, False, 158),
            (11, False, False, 155),
            (8, True, False, 153),
            (17, False, False, 0),
            (17, True, False, 0),
            (8, False, True, 0),
        )
        for failures, resend, combined, expected in scenarios:
            results = [dict(r, status="ok", tweets=[]) for r in roster]
            for i in range(161 if resend else 166):
                user = results[0 if not i else 1 + (i - 1) % 47]
                text = f"Bitcoin ETF market update number {i}" if i < 134 else f"比特币市场行情更新第{i}条"
                user["tweets"].append(kol.public_post(post(i + 1, user["handle"][1:], text=text), user["handle"], NOW))

            def translate(source, language):
                if int(source.split()[-1]) < failures:
                    raise ValueError("translation changed protected values")
                return "比特币行情更新 " + source.split()[-1]

            log = io.StringIO()
            command = argv + (["--with-market"] if combined else [])
            with self.subTest(failures=failures, resend=resend, combined=combined), patch.dict(kol.os.environ, KOL_ONLY_RESEND=str(resend).lower()), tempfile.TemporaryDirectory() as root, patch.multiple(
                kol, REPORT_DIR=Path(root), STATE_DIR=Path(root), SENT_STATE=Path(root)/"sent.json", cn_now=lambda: NOW,
            ), patch.object(kol.sys, "argv", command), patch.object(kol, "parse_kols", return_value=roster), \
                    patch.object(kol, "scan_public_kols", return_value=results), patch.object(kol.time, "sleep"), \
                    patch.object(kol, "translate_source_to_zh", side_effect=translate), \
                    patch.object(kol, "telegram_send_chunk") as send, redirect_stderr(log), redirect_stdout(io.StringIO()):
                code = kol.main()
                if not expected:
                    self.assertEqual(code, 2)
                    send.assert_not_called()
                    continue
                self.assertEqual(code, 0, log.getvalue())
                self.assertIn(f"id={post(1)['id']} handle=@user0", log.getvalue())
                self.assertEqual(kol.main(), 0)
                messages = [c.args[0] for c in send.call_args_list]
                self.assertIn(f"展示 47 人 | 共 {expected} 条", messages[0])
                self.assertIn(f"翻译未通过，已跳过 {failures} 条", messages[0])
                self.assertNotIn("Bitcoin ETF", "".join(messages))
                self.assertNotIn("@user0", "".join(messages))
                self.assertEqual(sum(kol.telegram_report_row_count(m) for m in messages), expected)
                record = kol.load_json(kol.SENT_STATE, {})["sent"]["public-kol:isolated"]
                self.assertTrue(record["completed"])
                self.assertEqual(record["rows"], expected)

    def test_partial_or_untranslated_public_report_never_sends(self):
        roster = [KOLS[0] | {"user_id": "123"}]
        data = page(post(10) | {"author": {"id": "123", "screen_name": "Alice"}})
        for response, code in ((error(404), 2), (data, 2)):
            with tempfile.TemporaryDirectory() as root, patch.multiple(
                kol, REPORT_DIR=Path(root), STATE_DIR=Path(root), SENT_STATE=Path(root)/"sent.json", cn_now=lambda: NOW,
            ), patch.object(kol.sys, "argv", ["kol", "--public-kol", "--send", "--send-once-key", "offline"]), \
                    patch.object(kol, "parse_kols", return_value=roster), patch.object(kol.time, "sleep"), \
                    patch.object(kol, "fetch_public_page", side_effect=[response]), \
                    patch.object(kol, "translate_source_to_zh", side_effect=ValueError("bad amount")), \
                    patch.object(kol, "telegram_send_chunk", side_effect=AssertionError), \
                    redirect_stderr(io.StringIO()), redirect_stdout(io.StringIO()):
                self.assertEqual(kol.main(), code)

    def test_giveaway_filter_requires_a_call_to_participate(self):
        self.assertTrue(kol.is_excluded_telegram_row({"tweet": {
            "text": "Giving away $20,000 in Bitcoin. To enter: like and retweet.",
        }}))
        self.assertFalse(kol.is_excluded_telegram_row({"tweet": {
            "text": "Researchers have uncovered a Bitcoin giveaway fraud.",
        }}))

    def test_dry_run_filters_without_network_or_credentials(self):
        output = io.StringIO()
        with patch.object(kol.sys, "argv", ["kol", "--public-kol", "--dry-run", "--max-kols", "1"]), \
                patch.object(kol, "parse_kols", return_value=KOLS), \
                patch.object(kol, "load_dotenv", side_effect=AssertionError), \
                patch.object(kol, "fetch_public_page", side_effect=AssertionError), redirect_stdout(output):
            self.assertEqual(kol.main(), 0)
        self.assertEqual(json.loads(output.getvalue())["kols"], 1)
