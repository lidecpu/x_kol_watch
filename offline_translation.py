"""Pinned local translation runtime. Model acquisition is separate from inference."""

import argparse
import datetime as dt
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import tarfile
import tempfile
import time
import urllib.request
import zipfile


REVISION = "f6d5376be1edb4d416d56da11e5397a961aca8ae"
MODEL_ID = f"qwen3.5-2b-q4:{REVISION}:v6"
MODEL_DIR = Path(__file__).resolve().parent / "state" / "offline-en-zh"
MODEL = "Qwen3.5-2B-Q4_K_M.gguf"
BUILD = "b13733"
SLOTS = 4
WINDOWS = os.name == "nt"
RUNTIME = f"llama-{BUILD}-bin-" + ("win-cpu-x64.zip" if WINDOWS else "ubuntu-x64.tar.gz")
FILES = {
    RUNTIME: (
        f"https://github.com/ggml-org/llama.cpp/releases/download/{BUILD}/{RUNTIME}",
        27793754 if WINDOWS else 24844284,
        "0fe30e1333eaf1ffa085372efd5b1830edf431259450a5ce5db07f465c0b0c68" if WINDOWS else
        "c802158d8e14a35c5ea9283627ffef40bcbcb52e5bb67a0584050f3eaa81877e",
    ),
    MODEL: (
        f"https://huggingface.co/unsloth/Qwen3.5-2B-GGUF/resolve/{REVISION}/{MODEL}",
        1280835840, "aaf42c8b7c3cab2bf3d69c355048d4a0ee9973d48f16c731c0520ee914699223",
    ),
}


def verified(path: Path, size: int, digest: str) -> bool:
    if not path.is_file() or path.stat().st_size != size:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == digest


def prepare_model() -> None:
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    for name, (url, size, digest) in FILES.items():
        path = MODEL_DIR / name
        if verified(path, size, digest):
            continue
        tmp = path.with_suffix(".part")
        try:
            with urllib.request.urlopen(url, timeout=120) as response, tmp.open("wb") as stream:
                while block := response.read(1024 * 1024):
                    stream.write(block)
                    if stream.tell() > size:
                        raise ValueError(f"oversized offline file: {name}")
            if not verified(tmp, size, digest):
                raise ValueError(f"invalid offline file: {name}")
            tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)


PROMPT = (
    "将以下金融推文逐句翻译成简体中文，只输出译文，不要解释或回答问题。"
    "保留所有换行、数字、单位和币种。所有【】内的内容必须原样保留并保持原顺序。"
)
MARKER = re.compile(r"ZXQ\d+QXZ|\[\[KOL\d+\]\]", re.I)
NUMBER = re.compile(r"\d+(?:\.\d+)?")
FIELD = re.compile(MARKER.pattern + r"|0x[a-f\d]{4,}", re.I)
ORDERED_VALUE = re.compile(MARKER.pattern + r"|(?:(?<!\d)[+\-−])?" + NUMBER.pattern, re.I)
LABEL = re.compile(r"【[^【】\r\n]+】")
GRAMMAR_FIELD = re.compile(LABEL.pattern + "|" + ORDERED_VALUE.pattern, re.I)
MONTHS = {name: i for i, name in enumerate(
    "January February March April May June July August September October November December".split(), 1
)}
MONTHS.update({name[:3]: i for name, i in MONTHS.items()})
MONTH = r"(?P<month>" + "|".join(MONTHS) + r")"
DAY = r"(?P<day>0?[1-9]|[12][0-9]|3[01])(?:st|nd|rd|th)?"


def value_grammar(text: str) -> str:
    # Only program-generated labels and numeric tokens enter the grammar.
    fields = GRAMMAR_FIELD.findall(text)
    if len(fields) > 80:
        raise ValueError("too many fields for offline decoding")
    tokens = " ".join(json.dumps(v, ensure_ascii=False) + " part" for v in fields)
    return f"root ::= part {tokens}\npart ::= [^0-9【】]*"


def normalize_dates(text: str) -> str:
    # Render explicit dates before matching numeric sequences. A standalone
    # month name, especially "May", is not sufficient evidence of a date.
    def month_day(match):
        return f"{MONTHS[match['month']]}月{int(match['day'])}日"

    text = re.sub(rf"\b{DAY} {MONTH}\b", month_day, text)
    text = re.sub(rf"\b{MONTH} {DAY}\b", month_day, text)
    return re.sub(rf"\b{MONTH} ((?:19|20)\d\d)\b", lambda m: f"{m[2]}年{MONTHS[m[1]]}月", text)


def check_output(text: str, output: str) -> None:
    def numbers(value):
        normalized = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", value.replace("−", "-"))
        return ["marker" if MARKER.fullmatch(v) else v for v in ORDERED_VALUE.findall(normalized)]

    if not output or re.search(r"<[|/]|https?://|(.{8,80})\1{3,}|ZXQ|QXZ|\[\[KOL", MARKER.sub(" ", output), re.I):
        raise ValueError("invalid offline response")
    if numbers(text) != numbers(output):
        raise ValueError("offline translation changed numbers")
    negative = re.search(r"\b(?:no(?!\.?\s*\d)|not|never|without|cannot)\b|n['’]t\b", text, re.I)
    if negative and not re.search(r"[不未没无否勿别拒非]", output):
        raise ValueError("offline translation lost negation")
    if "PPI" in text and "CPI" not in text and re.search(r"消费者|居民消费", output):
        raise ValueError("offline translation confused price indices")
    if re.search(r"\bunstaked\b", text, re.I) and not re.search(r"解除|取消|解押|赎回|撤出|解质押|退出质押", output):
        raise ValueError("offline translation lost unstaking")
    for side, term in (("long", "多"), ("short", "空")):
        if re.search(rf"\b(?:{side} positions?|(?:went|go) {side})\b", text, re.I) and term not in output:
            raise ValueError("offline translation lost position direction")
        for verb, action in (("open(?:ed|ing)?", "开|建立|建仓|做"), ("clos(?:e|ed|ing)", "平|关闭|了结")):
            if re.search(rf"\b{verb} (?:(?:a|the|my|his|her|its|their) )?{side} positions?\b", text, re.I):
                if not re.search(rf"(?:{action})[^，。；\n]{{0,10}}{term}|{term}(?:头|仓)[^，。；\n]{{0,6}}(?:{action})", output):
                    raise ValueError("offline translation lost position action")


class OfflineTranslator:
    model_id = MODEL_ID

    def __init__(self, deadline: float):
        self.deadline = deadline
        if not all(verified(MODEL_DIR / name, size, digest) for name, (_, size, digest) in FILES.items()):
            raise ValueError("missing or invalid offline model")
        self.temp = tempfile.TemporaryDirectory(dir=MODEL_DIR.parent)
        self.proc = None
        try:
            self.start()
        except BaseException:
            self.close()
            raise

    def start(self):
        # Extract only from the just-verified release, never execute cached loose files.
        folder = Path(self.temp.name)
        if WINDOWS:
            with zipfile.ZipFile(MODEL_DIR / RUNTIME) as archive:
                archive.extractall(folder)
            exe = folder / "llama-server.exe"
        else:
            with tarfile.open(MODEL_DIR / RUNTIME) as archive:
                archive.extractall(folder, filter="data")
            exe = folder / f"llama-{BUILD}" / "llama-server"
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.key = secrets.token_hex(24)
        env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "TMP", "TEMP", "PATH")}
        env["LLAMA_API_KEY"] = self.key
        self.proc = subprocess.Popen([
            str(exe), "-m", str(MODEL_DIR / MODEL), "--host", "127.0.0.1", "--port", str(self.port),
            "--offline", "--no-webui", "--no-warmup", "-np", str(SLOTS), "-c", str(SLOTS * 4096),
            "-t", "2", "-tb", "2",
        ], cwd=exe.parent, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            env=env, creationflags=subprocess.CREATE_NO_WINDOW if WINDOWS else 0)
        until = min(self.deadline, time.monotonic() + 45)
        while time.monotonic() < until and self.proc.poll() is None:
            try:
                if self.request("/health", None, 1).get("status") == "ok":
                    return
            except (OSError, http.client.HTTPException):
                pass
            time.sleep(0.25)
        raise RuntimeError("offline translator did not start")

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self.temp.cleanup()

    def request(self, path, payload, timeout):
        # Direct loopback only: no proxy, redirect, credentials or remote translation API.
        if self.proc.poll() is not None:
            raise RuntimeError("offline translator stopped")
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)
        try:
            conn.request("POST" if payload else "GET", path, json.dumps(payload).encode() if payload else None,
                         {"Content-Type": "application/json", "Authorization": "Bearer " + self.key})
            response = conn.getresponse()
            if response.status != 200:
                raise OSError(f"offline status {response.status}")
            try:
                return json.load(response)
            except ValueError as exc:
                raise RuntimeError("invalid offline runtime response") from exc
        finally:
            conn.close()

    def infer(self, text: str) -> str:
        remaining = self.deadline - time.monotonic()
        if remaining < 1:
            raise TimeoutError("translation budget exhausted")
        reply = self.request("/v1/chat/completions", {
            "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": text}],
            "chat_template_kwargs": {"enable_thinking": False},
            "grammar": value_grammar(text),
            "temperature": 0, "max_tokens": min(1400, max(96, len(text) + 32)),
        }, min(remaining, 210))
        try:
            choice = reply["choices"][0]
            output = choice["message"]["content"].strip()
        except (TypeError, IndexError, KeyError, AttributeError) as exc:
            raise RuntimeError("missing offline runtime response") from exc
        if choice.get("finish_reason") != "stop":
            raise ValueError("incomplete offline output")
        return output

    def translate_part(self, text: str, literals: list[str]) -> str:
        values = []

        def protect(match):
            values.append(match[0])
            if match[0].lower().startswith("0x"):
                return f"【{match[0]}】"
            index = int(NUMBER.search(match[0])[0])
            if index >= len(literals):
                raise ValueError("unknown financial marker")
            return f"【{literals[index]}】"

        marked = FIELD.sub(protect, text)
        marked = re.sub(r"(【[^】]+枚 [A-Z]+】)\s+(?:worth|valued at)\s+(【\$[^】]+】)",
                        r"\1 (价值：\2)", marked, flags=re.I)
        if not re.search("[A-Za-z]{2}", LABEL.sub("", marked)):
            return text
        output = self.infer(re.sub(r"\bunstaked\b", "解除了质押", marked, flags=re.I))
        labels = LABEL.findall(marked)
        if labels != LABEL.findall(output) or MARKER.search(output):
            raise ValueError("changed offline labels")
        remaining = iter(values)
        restored = LABEL.sub(lambda _: next(remaining), output)
        check_output(text, restored)
        return restored

    def translate_chunk(self, text: str, language: str, literals: list[str] | None = None) -> str:
        if language not in ("auto", "en") or "<|" in text or "【" in text or "】" in text:
            raise ValueError("unsupported offline input")
        literals = literals or []
        text = normalize_dates(text)
        if "\n" in text and re.search(r"(?m)^[ \t]*[•*-][ \t]+", text):
            return "\n".join(self.translate_chunk(line, language, literals) if line.strip() else line
                             for line in text.split("\n"))
        parts = [s for s in re.split(r"\n+|(?<=[.!?。！？;])\s+", text.strip()) if s]
        if len(text) > 320 and len(parts) > 1:
            return "\n".join(self.translate_chunk(part, language, literals) for part in parts)
        try:
            return self.translate_part(text, literals)
        except ValueError:
            if 2 <= len(parts) <= 8:
                return "\n".join(self.translate_part(part, literals) for part in parts)
            if not FIELD.search(text):
                raise
            # Retry the original protected representation, not a guessed repair.
            output = self.infer(text)
            if LABEL.search(output):
                raise ValueError("unexpected offline label")
            check_output(text, output)
            return output


def preview_checkpoint(batch: str) -> None:
    """Read a saved batch without acquiring X data, contacting Google, or sending."""
    import x_kol_daily as kol

    saved = kol.load_json(kol.SENT_STATE.with_name("kol-scan.json"), {}, strict=True)
    start = kol.parse_cache_timestamp(saved.get("as_of"))
    if (not batch or saved.get("batch") != "public-kol:" + batch or saved.get("stage") != "translation"
            or not start or not dt.timedelta(0) <= kol.cn_now() - start <= dt.timedelta(hours=6)):
        raise SystemExit("No matching active translation checkpoint")
    args = argparse.Namespace(telegram_mode="full", telegram_per_kol=8, include_low_signal=False)
    rows = kol.public_preview_rows(saved["results"], args)
    pending = [r["tweet"] for r in rows if kol.translation_needed(r["tweet"])]
    if not pending:
        raise SystemExit("No pending translations")
    started = time.monotonic()
    stats = kol.translate_rows(pending, 0, set(), persist=False, offline_only=True, checkpoint=lambda _: None,
                               budget_seconds=kol.PUBLIC_DELIVERY_TRANSLATION_BUDGET_SECONDS)
    elapsed = time.monotonic() - started
    print(json.dumps({"selected": len(rows), "pending": len(pending), "accepted": stats["translated"],
                      "failed": stats["failed"], "deferred": stats["deferred"], "elapsed_seconds": round(elapsed, 1)}))
    if stats["deferred"] or stats["failed"] * 10 > len(rows) or elapsed >= kol.PUBLIC_DELIVERY_TRANSLATION_BUDGET_SECONDS:
        raise SystemExit("Offline delivery would be blocked")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--prepare", action="store_true")
    mode.add_argument("--preview-batch")
    args = parser.parse_args()
    if args.prepare:
        prepare_model()
        print(f"Verified {MODEL_ID} and llama.cpp {BUILD}")
    else:
        preview_checkpoint(args.preview_batch)
