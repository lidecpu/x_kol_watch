import re
import unittest
from pathlib import Path


class MarketWorkflowTests(unittest.TestCase):
    def test_legacy_dispatch_can_only_run_market_commands(self):
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/x-kol-daily.yml").read_text(
            encoding="utf-8"
        )
        # These inputs are still sent by the deployed Worker.
        for name in ("public_kol_delivery", "scan_kol", "send_kol", "send_once_key"):
            self.assertIn(f"      {name}:\n", workflow)
        commands = re.findall(r"x_kol_daily\.py ([^\n]+)", workflow)
        self.assertTrue(commands)
        self.assertTrue(all(cmd.startswith("--market-only") for cmd in commands))
        for forbidden in ("--public-kol", "--with-market", "offline_translation.py",
                          "secrets.X_AUTH", "secrets.X_CT0", "public_kol_only:", "public_kol_preview:"):
            self.assertNotIn(forbidden, workflow)
        self.assertIn("--no-send --telegram-preview", workflow)
        self.assertIn('--send-once-key "$SEND_ONCE_KEY"', workflow)
