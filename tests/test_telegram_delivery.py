import io
import json
import unittest
import urllib.error
from contextlib import redirect_stderr
from unittest.mock import Mock, patch

import x_kol_daily as kol


class TelegramDeliveryTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(kol.os.environ, TELEGRAM_BOT_TOKEN="123456:" + "x"*24,
                                     TELEGRAM_CHAT_ID="test-destination"))
        self.sleep = self.enterContext(patch.object(kol.time, "sleep"))
        self.enterContext(redirect_stderr(io.StringIO()))

    def test_connect_retries_reset_before_any_post(self):
        conn = kol.TelegramIPv4HTTPSConnection("example.org")
        self.addCleanup(conn.close)
        connection = Mock()
        addresses = [(2, 1, 0, "", ("192.0.2.1", 443))]
        with patch.object(kol.socket, "getaddrinfo", return_value=addresses), \
                patch.object(kol.socket, "create_connection", return_value=connection) as create, \
                patch.object(conn._context, "wrap_socket", side_effect=[ConnectionResetError(), Mock()]):
            conn.connect()
        self.assertEqual(create.call_count, 2)
        connection.close.assert_called_once()
        self.sleep.assert_called_once_with(2)

    def test_connect_retries_are_bounded_and_never_ignore_tls_errors(self):
        for exc, attempts in ((TimeoutError(), 3), (OSError("invalid certificate"), 1)):
            conn = kol.TelegramIPv4HTTPSConnection("example.org")
            self.addCleanup(conn.close)
            with self.subTest(exc=exc), patch.object(kol.socket, "getaddrinfo", return_value=[
                (2, 1, 0, "", ("192.0.2.1", 443))]), \
                    patch.object(kol.socket, "create_connection", side_effect=exc) as create:
                with self.assertRaises(OSError):
                    conn.connect()
                self.assertEqual(create.call_count, attempts)

    def test_uncertain_delivery_is_never_retried(self):
        for outcome in (urllib.error.URLError(ConnectionResetError()), ConnectionResetError(),
                        kol.http.client.IncompleteRead(b"partial"), io.BytesIO(b"bad json"),
                        io.BytesIO(b'{"ok":"false"}')):
            with self.subTest(outcome=outcome), patch.object(kol.TELEGRAM_OPENER, "open",
                                                            side_effect=[outcome]) as send:
                with self.assertRaisesRegex(RuntimeError, "uncertain"):
                    kol.telegram_send_chunk("post")
                send.assert_called_once()
        self.sleep.assert_not_called()

    def test_telegram_respects_longer_delay_and_closes_response(self):
        body = io.BytesIO(json.dumps({"parameters": {"retry_after": 60}}).encode())
        limited = urllib.error.HTTPError("https://example.org", 429, "", {"Retry-After": "35"}, body)
        with patch.object(kol.TELEGRAM_OPENER, "open", side_effect=[
            limited, io.BytesIO(b'{"ok":true,"result":{"message_id":1}}')
        ]) as send:
            kol.telegram_send_chunk("post")
        self.assertTrue(body.closed)
        self.assertEqual(send.call_count, 2)
        self.sleep.assert_called_once_with(60)

    def test_telegram_does_not_retry_before_excessive_wait_or_log_response(self):
        for code, payload in ((429, b'{"parameters":{"retry_after":3600}}'), (500, b"private-response")):
            failure = urllib.error.HTTPError("https://example.org", code, "", {}, io.BytesIO(payload))
            with self.subTest(code=code), patch.object(kol.TELEGRAM_OPENER, "open", side_effect=failure) as send:
                with self.assertRaisesRegex(RuntimeError, f"HTTP {code}") as caught:
                    kol.telegram_send_chunk("post")
                self.assertNotIn("private-response", str(caught.exception))
                send.assert_called_once()
        self.sleep.assert_not_called()
