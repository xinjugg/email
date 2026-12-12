#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
邮箱接码链接实时监控脚本
=========================

读取形如下面的账号文本（邮箱 ---- 接码链接）：

    rodrigueziuw343@gmail.com----https://api.online-disposablemail.com/api/latest/code?orderId=2128670957729816578

并发轮询每条链接，实时判断接口返回。已适配三类接口（新增接口按同格式登记即可）：

  A. online-disposablemail 系
     等待验证码：{"code": 401, "msg": "Waiting to receive verification code", "data": null}
     已收到    ：{"code": 200, "msg": "...", "data": {"code": "12340", ...}}
     邮箱失效  ：{"code": 403, "msg": "The email is no longer valid and cannot be used", "data": null}

  B. b2u.me / bhdata 系（账号链接是短链，服务端 302 跳到 bsh.bhdata.com，验证码在 data.result）
     等待验证码：{"code": 7, "msg": "没有发现匹配的邮件。"}
     已收到    ：{"code": 0, "data": {"result": "26104", "id": "1526-77-Inbox"}}

  C. api.okotp.com 系（文案字段是 message，不是 msg；验证码在 data.code）
     等待验证码：{"code": 520, "message": "Waiting for verification code", "requestId": "..."}
     已收到    ：{"code": 0, "message": "success", "data": {"code": "39821", "receiveTimestamp": "..."}, "requestId": "..."}
     邮箱失效  ：{"code": 521, "message": "Email dead", "requestId": "..."}

一旦某条链接返回了验证码，立即在控制台高亮提示（带响铃），并写入结果文件。

两种工作模式
------------
并发模式（默认）：所有邮箱同时轮询，谁先来验证码就收谁的。
串行模式（-s）  ：从第一个邮箱开始逐个接码，收到验证码自动切到下一个邮箱；
                  等待时按 Enter（或 s）手动跳过当前邮箱，按 q 退出。

用法示例
--------
    python email_code_monitor.py accounts.txt                 # 并发模式
    python email_code_monitor.py accounts.txt -s              # 串行接码模式
    python email_code_monitor.py accounts.txt -s --start 5    # 从第 5 个邮箱开始
    python email_code_monitor.py accounts.txt -i 3
    python email_code_monitor.py accounts.txt --once          # 只查一遍

只依赖 Python 标准库，无需 pip 安装。
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import queue
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

# ----------------------------------------------------------------------------
# 常量
# ----------------------------------------------------------------------------

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
URL_RE = re.compile(r"https?://[^\s\"'<>]+")

# 认为是“还没收到验证码”的接口 code
#   401 = A 系（online-disposablemail）等待中
#     7 = B 系（b2u.me / bhdata）“没有发现匹配的邮件”
#   520 = C 系（api.okotp.com）“Waiting for verification code”
# 注意：成功码各家不同（A 系 200、B 系 0、C 系 0），验证码分别在 data.code / data.result / data.code，
# 但“是否收到”的最终判据始终是能否签出验证码，不靠成功码。
WAITING_API_CODES = {401, 7, 520}

# 邮箱已失效——永久终态，不再重试
#   403/404/410 = A 系（含链接失效时的 404 unknown action）
#   521         = C 系“Email dead”
INVALID_API_CODES = {403, 404, 410, 521}

# 邮箱失效的文案特征（接口换 code 时兜底）
INVALID_MSG_HINTS = (
    "no longer valid",
    "not valid",
    "invalid email",
    "email is invalid",
    "email dead",
    "email is dead",
    "cannot be used",
    "can not be used",
    "email expired",
    "has expired",
    "not exist",
    "does not exist",
    "not found",
    "邮箱失效",
    "邮箱已失效",
    "邮箱不存在",
)

# 可能存验证码的字段名
#   "code"   = A 系（data.code 就是验证码）
#   "result" = B 系（data.result 就是验证码，如 {"result":"26104","id":"1526-77-Inbox"}）
#   "id" 属于元数据，已在 META_FIELDS 中排除，不会被当成验证码
CODE_FIELDS = (
    "code", "verificationCode", "verification_code", "verifyCode",
    "verify_code", "otp", "pin", "password", "captcha", "result",
)

# 可能承载邮件正文的字段名
TEXT_FIELDS = (
    "content", "text", "body", "message", "emailContent", "email_content",
    "mail", "html", "subject", "title",
)

# 这些字段是时间/ID/元数据，绝不能当作验证码
META_FIELDS = (
    "receiveTimestamp", "receive_timestamp", "timestamp", "time", "date",
    "id", "orderId", "order_id", "uid", "mid", "messageId", "message_id",
    "createTime", "create_time", "sendTime", "send_time",
)

# 颜色
CLR = {
    "reset": "\033[0m",
    "dim": "\033[2m",
    "red": "\033[91m",
    "green": "\033[92m",
    "yellow": "\033[93m",
    "blue": "\033[94m",
    "magenta": "\033[95m",
    "cyan": "\033[96m",
}
COLOR_ENABLED = True


def c(text: str, color: str) -> str:
    if not COLOR_ENABLED:
        return text
    return CLR.get(color, "") + text + CLR["reset"]


def setup_console() -> None:
    """Windows 控制台：开启 ANSI 颜色 + 切换 UTF-8 代码页，避免中文乱码。"""
    global COLOR_ENABLED
    if os.name == "nt":
        try:
            import ctypes

            kernel32 = ctypes.windll.kernel32
            kernel32.SetConsoleOutputCP(65001)
            kernel32.SetConsoleCP(65001)
            handle = kernel32.GetStdHandle(-11)
            mode = ctypes.c_uint32()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
        except Exception:
            COLOR_ENABLED = False
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def clock() -> str:
    return datetime.now().strftime("%H:%M:%S")


# ----------------------------------------------------------------------------
# 数据模型
# ----------------------------------------------------------------------------


@dataclass
class Account:
    email: str
    url: str
    status: str = "pending"        # pending / waiting / received / skipped / invalid / error / timeout
    attempts: int = 0
    errors: int = 0
    http_status: int | None = None
    api_code: int | None = None
    msg: str = ""
    code: str = ""
    data_text: str = ""
    receive_time: str = ""
    raw: str = ""
    first_seen: str = ""
    last_seen: str = ""
    next_due: float = 0.0
    note: str = ""

    @property
    def done(self) -> bool:
        return self.status in ("received", "skipped", "invalid", "timeout")


# ----------------------------------------------------------------------------
# 解析账号文件
# ----------------------------------------------------------------------------


def parse_accounts(path: Path) -> list[Account]:
    if not path.exists():
        raise SystemExit(f"[错误] 文件不存在：{path}")
    if path.is_dir():
        raise SystemExit(f"[错误] 这是一个目录而不是文件：{path}")

    raw_bytes = path.read_bytes()
    text = None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16", "latin-1"):
        try:
            text = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:  # pragma: no cover
        text = raw_bytes.decode("utf-8", "replace")

    accounts: list[Account] = []
    seen: set[tuple[str, str]] = set()
    skipped = 0

    for line_no, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue

        urls = URL_RE.findall(line)
        emails = EMAIL_RE.findall(line)
        if not urls or not emails:
            skipped += 1
            print(c(f"[跳过] 第 {line_no} 行缺少邮箱或链接：{line[:100]}", "yellow"))
            continue

        url = urls[0].rstrip("),.;")
        email = emails[0].strip(".")
        key = (email.lower(), url)
        if key in seen:
            continue
        seen.add(key)
        accounts.append(Account(email=email, url=url))

    if skipped:
        print(c(f"[提示] 共跳过 {skipped} 行非账号数据。", "dim"))
    return accounts


# ----------------------------------------------------------------------------
# HTTP 请求
# ----------------------------------------------------------------------------


def http_get(url: str, timeout: float) -> tuple[int | None, str, str]:
    """返回 (HTTP 状态码, 响应正文, 错误信息)。"""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json, text/plain, */*",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
            "Accept-Encoding": "identity",
            "Cache-Control": "no-cache",
            "Pragma": "no-cache",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read()
            charset = resp.headers.get_content_charset() or "utf-8"
            return resp.status, body.decode(charset, "replace"), ""
    except urllib.error.HTTPError as exc:
        try:
            body = exc.read().decode("utf-8", "replace")
        except Exception:
            body = ""
        return exc.code, body, f"HTTP {exc.code} {exc.reason}"
    except Exception as exc:  # 超时、断网、SSL 等
        return None, "", f"{type(exc).__name__}: {exc}"


# ----------------------------------------------------------------------------
# 响应解析
# ----------------------------------------------------------------------------


def parse_json(text: str):
    text = text.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except Exception:
        pass
    # 容错：截取第一个 { 到最后一个 }
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start:end + 1])
        except Exception:
            return None
    return None


def find_digit_code(value) -> str:
    """从任意值里找出最像验证码的数字串。"""
    if value is None:
        return ""
    if isinstance(value, bool):
        return ""
    if isinstance(value, (int, float)):
        s = str(int(value))
        return s if 4 <= len(s) <= 8 else ""
    if not isinstance(value, str):
        return ""

    s = value.strip()
    if re.fullmatch(r"\d{4,8}", s):
        return s

    # 优先 6 位，其次 4/5/7/8 位
    for length in (6, 4, 5, 7, 8):
        m = re.search(rf"(?<!\d)(\d{{{length}}})(?!\d)", s)
        if m:
            return m.group(1)
    return ""


def payload_msg(payload: dict) -> str:
    """接口文案字段：A/B 系用 msg，C 系（api.okotp.com）用 message。"""
    for key in ("msg", "message"):
        value = payload.get(key)
        if value not in (None, ""):
            return str(value)
    return ""


def extract_code(payload: dict) -> str:
    """从接口返回里提取验证码；找不到返回空字符串。"""
    data = payload.get("data")

    if isinstance(data, dict):
        # 1) 显式验证码字段（此时 data["code"] 就是验证码，不是接口状态码）
        for key in CODE_FIELDS:
            if key in data:
                found = find_digit_code(data[key])
                if found:
                    return found
        # 2) 正文 / 标题
        for key in TEXT_FIELDS:
            if key in data:
                found = find_digit_code(data[key])
                if found:
                    return found
        # 3) 兜底：遍历其它字段，跳过时间戳、ID 等元数据
        for key, value in data.items():
            if key in META_FIELDS:
                continue
            if isinstance(value, (dict, list)):
                found = find_digit_code(value)
            else:
                found = find_digit_code(value)
            if found:
                return found
    else:
        found = find_digit_code(data)
        if found:
            return found

    found = find_digit_code(payload_msg(payload))
    if found:
        return found
    return ""


def receive_time(payload: dict) -> str:
    """把 data.receiveTimestamp（毫秒时间戳）转成可读时间，失败返回原值。"""
    data = payload.get("data")
    if not isinstance(data, dict):
        return ""
    raw = data.get("receiveTimestamp") or data.get("receive_timestamp")
    if raw in (None, ""):
        return ""
    try:
        ts = float(str(raw).strip())
        if ts > 1e11:  # 毫秒
            ts /= 1000.0
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return str(raw)


def data_as_text(payload: dict) -> str:
    data = payload.get("data")
    if data is None:
        return ""
    if isinstance(data, str):
        return data.strip()
    try:
        return json.dumps(data, ensure_ascii=False)
    except Exception:
        return str(data)


def is_invalid(payload: dict) -> bool:
    """判断邮箱是否已失效（永久终态）。

    典型返回：
        A 系 {"code": 403, "msg": "The email is no longer valid and cannot be used", "data": null}
        B 系 链接失效时返回 {"code": 404, "msg": "unknown action."}（同样按终态处理）
        C 系 {"code": 521, "message": "Email dead", "requestId": "..."}

    注意：B 系等待态是 {"code": 7, "msg": "没有发现匹配的邮件。"}，
    意思是“这一轮没匹配到邮件”，**不是**邮箱失效，文案里也没有失效特征词，
    因此不会被误判；后续扩展失效文案时也不要往里加“没有发现”之类的中性词。
    """
    code = payload.get("code")
    lower = payload_msg(payload).lower()

    if isinstance(code, str) and code.strip().isdigit():
        code = int(code.strip())
    if isinstance(code, int) and code in INVALID_API_CODES:
        return True
    for hint in INVALID_MSG_HINTS:
        if hint in lower:
            return True
    return False


def is_waiting(payload: dict) -> bool:
    """判断是否还在等待验证码。

    以“能否真的取到验证码”为准：只有签出验证码才算收到，
    这样 data 里只有时间戳/空正文（解析未完成）时不会误报。
    """
    code = payload.get("code")
    msg = payload_msg(payload).lower()
    data = payload.get("data")

    if isinstance(code, str) and code.strip().isdigit():
        code = int(code.strip())

    # 邮箱失效优先判定——绝不能继续等
    if is_invalid(payload):
        return False

    if extract_code(payload):
        return False

    # 取不到验证码，一律继续等：
    #   1) code 明确是等待态（A 系 401 / B 系 7 / C 系 520）
    #   2) data 为空 —— A 系等待时 data=null；B、C 系等待时根本没有 data 字段
    #   3) 文案里带 wait
    #   4) data 有内容但还没有数字（接口已成功、正文解析未就绪）
    if isinstance(code, int) and code in WAITING_API_CODES:
        return True
    if data in (None, "", [], {}):
        return True
    if "wait" in msg:
        return True
    return True


# ----------------------------------------------------------------------------
# 轮询单个账号
# ----------------------------------------------------------------------------


def poll_one(acc: Account, req_timeout: float) -> Account:
    acc.attempts += 1
    http_status, text, err = http_get(acc.url, req_timeout)
    acc.last_seen = now_str()
    acc.http_status = http_status

    if err:
        acc.errors += 1
        acc.note = err
        acc.status = "error"
        return acc

    payload = parse_json(text)
    if not isinstance(payload, dict):
        acc.errors += 1
        acc.raw = text[:2000]
        acc.note = "响应不是 JSON"
        acc.status = "error"
        return acc

    acc.raw = text[:4000]
    acc.msg = payload_msg(payload)
    api_code = payload.get("code")
    try:
        acc.api_code = int(api_code) if api_code is not None else None
    except (TypeError, ValueError):
        acc.api_code = None

    if is_invalid(payload):
        acc.status = "invalid"
        acc.errors = 0
        acc.note = acc.msg or "邮箱已失效"
        if not acc.first_seen:
            acc.first_seen = acc.last_seen
        return acc

    if is_waiting(payload):
        if not acc.first_seen:
            acc.first_seen = acc.last_seen
        acc.status = "waiting"
        return acc

    # 走到这里说明取到了验证码
    acc.status = "received"
    if not acc.first_seen:
        acc.first_seen = acc.last_seen
    acc.code = extract_code(payload)
    acc.data_text = data_as_text(payload)
    acc.receive_time = receive_time(payload)
    return acc


# ----------------------------------------------------------------------------
# 结果输出
# ----------------------------------------------------------------------------


class ResultWriter:
    FIELDS = [
        "email", "link", "status", "verification_code", "receive_time", "api_code",
        "msg", "http_status", "attempts", "data", "first_seen", "last_seen", "note",
    ]

    def __init__(self, out_dir: Path, tag: str):
        out_dir.mkdir(parents=True, exist_ok=True)
        self.csv_path = out_dir / f"code_result_{tag}.csv"
        self.txt_path = out_dir / f"code_result_{tag}.txt"
        self.tag = tag

    def write_all(self, accounts: list[Account]) -> None:
        # CSV（utf-8-sig 便于 Excel 直接打开）
        with self.csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=self.FIELDS)
            writer.writeheader()
            for acc in accounts:
                writer.writerow({
                    "email": acc.email,
                    "link": acc.url,
                    "status": acc.status,
                    "verification_code": acc.code,
                    "receive_time": acc.receive_time,
                    "api_code": "" if acc.api_code is None else acc.api_code,
                    "msg": acc.msg,
                    "http_status": "" if acc.http_status is None else acc.http_status,
                    "attempts": acc.attempts,
                    "data": acc.data_text or acc.raw,
                    "first_seen": acc.first_seen,
                    "last_seen": acc.last_seen,
                    "note": acc.note,
                })

        received = [a for a in accounts if a.status == "received"]
        lines = [f"# 生成时间 {now_str()}  共 {len(accounts)} 个账号，收到验证码 {len(received)} 个"]
        for acc in accounts:
            if acc.status == "received":
                lines.append(f"{acc.email}----{acc.code or '(无数字)'}----{acc.url}")
        self.txt_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ----------------------------------------------------------------------------
# 键盘监听（串行模式：Enter/s 跳过当前邮箱，q 退出）
# ----------------------------------------------------------------------------


def start_key_listener() -> "queue.Queue[str] | bool":
    """后台线程读取按键，返回队列；管道/非交互环境下返回 False。

    使用 msvcrt 直接读键，避免 input() 阻塞导致轮询卡住。
    """
    if os.name != "nt":
        return False
    try:
        import msvcrt
    except Exception:
        return False
    if not sys.stdin or not sys.stdin.isatty():
        return False

    keys: "queue.Queue[str]" = queue.Queue()

    def reader() -> None:
        while True:
            try:
                if msvcrt.kbhit():
                    ch = msvcrt.getwch()
                    if ch in ("\r", "\n", "s", "S", " "):
                        keys.put("skip")
                    elif ch in ("q", "Q", "\x03", "\x1a"):  # q / Ctrl+C / Ctrl+Z
                        keys.put("quit")
                else:
                    time.sleep(0.08)
            except Exception:
                return

    threading.Thread(target=reader, name="key-listener", daemon=True).start()
    return keys


# ----------------------------------------------------------------------------
# 两种工作模式
# ----------------------------------------------------------------------------


def run_concurrent(accounts, args, interval, deadline, log, announce, log_error) -> None:
    """并发模式：所有邮箱同时轮询。"""
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        while True:
            alive = [a for a in accounts if not a.done]
            if not alive:
                break
            if deadline is not None and time.time() >= deadline:
                for a in alive:
                    if a.status != "received":
                        a.status = "timeout"
                        a.note = a.note or "超过总监控时长"
                log(c(f"[{clock()}] 到达监控时长上限，剩余 {len(alive)} 个账号未收到验证码。", "yellow"))
                break

            now = time.time()
            due = [a for a in alive if a.next_due <= now]
            if not due:
                wait = min(a.next_due for a in alive) - now
                time.sleep(max(0.1, min(wait, 0.5)))
                continue

            futures = {}
            for acc in due:
                acc.next_due = time.time() + interval
                futures[pool.submit(poll_one, acc, args.request_timeout)] = acc

            for fut in as_completed(futures):
                acc = futures[fut]
                try:
                    fut.result()
                except Exception as exc:
                    acc.errors += 1
                    acc.note = f"内部错误: {exc}"
                    acc.status = "error"

                if acc.status == "received":
                    announce(acc)
                elif acc.status == "invalid":
                    log(c(f"[{clock()}] ⊘ {acc.email} 邮箱已失效，已停止尝试"
                          f"（{acc.note}）", "red"))
                elif acc.status == "error":
                    log_error(acc)
                elif acc.status == "waiting" and not args.quiet:
                    log(f"[{clock()}] {c('…', 'yellow')} {acc.email}  等待验证码"
                        f"（第 {acc.attempts} 次，HTTP {acc.http_status}）")

                if args.once and acc.status == "waiting":
                    acc.note = "单轮检查，未收到验证码"

            if args.once:
                break

            remaining = sum(1 for a in accounts if not a.done)
            if not args.quiet and remaining:
                log(c(f"[{clock()}] ---- 本轮结束，仍在等待 {remaining} 个 ----", "blue"))


def run_sequential(accounts, args, interval, deadline, log, announce, log_error) -> None:
    """串行接码：逐个邮箱，收到验证码自动切下一个，可按 Enter/s 跳过。"""
    start_idx = max(0, min(args.start - 1, len(accounts) - 1))
    if start_idx:
        log(c(f"[提示] 从第 {start_idx + 1} 个邮箱开始，前 {start_idx} 个不参与接码。", "yellow"))

    keys = start_key_listener()
    interactive = keys is not False
    if not interactive and not args.quiet:
        log(c("[提示] 当前环境无法读取按键，跳过只能用 Ctrl+C；建议在 cmd 窗口运行。", "dim"))

    total = len(accounts) - start_idx
    stop_requested = False

    for idx in range(start_idx, len(accounts)):
        acc = accounts[idx]
        if acc.done:
            continue
        if deadline is not None and time.time() >= deadline:
            log(c(f"[{clock()}] 到达监控时长上限，剩余邮箱不再接码。", "yellow"))
            break
        if stop_requested:
            break

        # 清空之前残留的按键，避免误跳过
        if interactive:
            while not keys.empty():
                try:
                    keys.get_nowait()
                except queue.Empty:
                    break

        seq_no = idx - start_idx + 1
        acc.status = "waiting"
        log("")
        log(c(f"[{clock()}] ▶ 开始接码 第 {seq_no}/{total} 个：{acc.email}", "magenta"))
        if not args.quiet:
            log(f"          {c(acc.url, 'dim')}")

        skipped = False
        while not acc.done:
            if deadline is not None and time.time() >= deadline:
                acc.status = "timeout"
                acc.note = "超过总监控时长"
                log(c(f"[{clock()}] 到达监控时长上限，停止接码。", "yellow"))
                stop_requested = True
                break

            if interactive:
                acted = False
                while not keys.empty():
                    try:
                        key = keys.get_nowait()
                    except queue.Empty:
                        break
                    if key == "quit":
                        log(c(f"[{clock()}] 收到退出指令，停止接码。", "yellow"))
                        stop_requested = True
                        acted = True
                        break
                    if key == "skip":
                        acc.status = "skipped"
                        acc.note = "手动跳过"
                        skipped = True
                        acted = True
                        log(c(f"[{clock()}] ↷ 手动跳过：{acc.email}", "yellow"))
                        break
                if stop_requested:
                    break
                if acted and acc.done:
                    break

            poll_one(acc, args.request_timeout)

            if acc.status == "received":
                announce(acc)
                break
            if acc.status == "invalid":
                log(c(f"[{clock()}] ⊘ {acc.email} 邮箱已失效，跳过（{acc.note}）", "red"))
                break
            if acc.status == "error":
                log_error(acc)
                if acc.done:  # 已达放弃阈值
                    break
            elif acc.status == "waiting" and not args.quiet:
                log(f"[{clock()}] {c('…', 'yellow')} {acc.email}  等待验证码"
                    f"（第 {acc.attempts} 次）"
                    + (c("   [Enter/s 跳过，q 退出]", "dim") if interactive else ""))

            if args.once:
                acc.note = "单轮检查，未收到验证码"
                break

            # 分段睡眠，期间仍可响应按键
            slept = 0.0
            while slept < interval:
                if interactive:
                    try:
                        key = keys.get_nowait()
                    except queue.Empty:
                        key = None
                    if key == "quit":
                        log(c(f"[{clock()}] 收到退出指令，停止接码。", "yellow"))
                        stop_requested = True
                        break
                    if key == "skip":
                        acc.status = "skipped"
                        acc.note = "手动跳过"
                        skipped = True
                        log(c(f"[{clock()}] ↷ 手动跳过：{acc.email}", "yellow"))
                        break
                if deadline is not None and time.time() >= deadline:
                    break
                time.sleep(min(0.15, interval - slept))
                slept += 0.15

            if stop_requested or skipped or acc.done:
                break

        if args.once:
            break

        if not args.quiet:
            done_n = sum(1 for a in accounts if a.done)
            log(c(f"[{clock()}] ---- 进度 {done_n}/{len(accounts)} ----", "blue"))


# ----------------------------------------------------------------------------
# 主流程
# ----------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    if os.name == "nt":
        setup_console()
    else:
        try:
            sys.stdout.reconfigure(errors="replace")
            sys.stderr.reconfigure(errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(
        description="监控邮箱接码链接，实时提取验证码（仅用 Python 标准库）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例:\n"
            "  python email_code_monitor.py accounts.txt\n"
            "  python email_code_monitor.py accounts.txt -i 3 -w 16 --once\n"
        ),
    )
    parser.add_argument("file", help="账号文本文件（邮箱----接码链接，每行一个）")
    parser.add_argument("-i", "--interval", type=float, default=5.0,
                        help="每个账号的轮询间隔秒数，默认 5")
    parser.add_argument("-w", "--workers", type=int, default=8,
                        help="并发线程数，默认 8")
    parser.add_argument("-t", "--timeout", type=float, default=0,
                        help="总监控时长（分钟），0 表示一直监控直到全部收到或 Ctrl+C，默认 0")
    parser.add_argument("--request-timeout", type=float, default=20.0,
                        help="单次请求超时秒数，默认 20")
    parser.add_argument("--max-errors", type=int, default=0,
                        help="单个账号连续失败多少次后放弃，0 表示不放弃，默认 0")
    parser.add_argument("--once", action="store_true", help="只查一轮就退出")
    parser.add_argument("-s", "--sequential", action="store_true",
                        help="串行接码：从第一个邮箱开始，收到验证码自动切到下一个，"
                             "等待时按 Enter/s 跳过当前邮箱，按 q 退出")
    parser.add_argument("--start", type=int, default=1,
                        help="串行模式从第几个邮箱开始（1 起），默认 1")
    parser.add_argument("-o", "--out-dir", default=".", help="结果输出目录，默认当前目录")
    parser.add_argument("-q", "--quiet", action="store_true", help="只输出关键信息")
    args = parser.parse_args(argv)

    accounts = parse_accounts(Path(args.file))
    if not accounts:
        print(c("[错误] 没有解析到任何“邮箱----链接”数据。", "red"))
        return 2

    tag = datetime.now().strftime("%Y%m%d-%H%M%S")
    writer = ResultWriter(Path(args.out_dir), tag)

    print(c("=" * 78, "cyan"))
    print(c(" 邮箱接码实时监控", "cyan"))
    print(f" 账号文件 : {Path(args.file).resolve()}")
    print(f" 账号数量 : {len(accounts)}")
    if args.sequential:
        print(f" 工作模式 : 串行接码（逐个邮箱，收到即切下一个）")
        print(f" 起始邮箱 : 第 {args.start} 个")
    else:
        print(f" 工作模式 : 并发接码（同时轮询所有邮箱）")
    print(f" 轮询间隔 : {args.interval}s    并发: {args.workers}    单次超时: {args.request_timeout}s")
    print(f" 结果输出 : {writer.csv_path.resolve()}")
    if args.timeout:
        print(f" 监控时长 : {args.timeout} 分钟")
    if args.sequential:
        print(" 操作说明 : 等待验证码时按 Enter/s 跳过当前邮箱，按 q 退出")
    print(" 提示     : 收到验证码会立即响铃并高亮显示；Ctrl+C 可随时停止")
    print(c("=" * 78, "cyan"))

    interval = max(0.5, args.interval)
    deadline = time.time() + args.timeout * 60 if args.timeout and args.timeout > 0 else None
    started = time.time()
    counters = {"received": 0}

    def log(msg: str) -> None:
        print(msg, flush=True)

    def announce(acc: Account) -> None:
        """打印并落盘一个已收到的验证码。"""
        counters["received"] += 1
        code_txt = acc.code or c("(响应里没找到数字)", "yellow")
        print()
        print(c("  █ 收到验证码 █", "green"))
        log(f"  {c(clock(), 'dim')}  邮箱: {c(acc.email, 'green')}")
        log(f"           验证码: {c(code_txt, 'green')}   （第 {acc.attempts} 次请求）")
        if acc.receive_time:
            log(f"           到件时间: {acc.receive_time}")
        if acc.data_text:
            log(f"           数据: {c(acc.data_text[:300], 'dim')}")
        print("\a", end="", flush=True)
        writer.write_all(accounts)

    def log_error(acc: Account) -> None:
        if args.max_errors and acc.errors >= args.max_errors:
            acc.status = "timeout"
            acc.note = f"连续失败 {acc.errors} 次，已放弃：{acc.note}"
            log(c(f"[{clock()}] ✗ {acc.email} 放弃：{acc.msg or acc.note}", "red"))
        elif not args.quiet:
            log(c(f"[{clock()}] ✗ {acc.email} 请求失败：{acc.note}", "red"))

    try:
        if args.sequential:
            run_sequential(accounts, args, interval, deadline, log, announce, log_error)
        else:
            run_concurrent(accounts, args, interval, deadline, log, announce, log_error)
    except KeyboardInterrupt:
        log("")
        log(c("收到 Ctrl+C，正在保存当前结果…", "yellow"))

    writer.write_all(accounts)

    received = [a for a in accounts if a.status == "received"]
    skipped = [a for a in accounts if a.status == "skipped"]
    invalid = [a for a in accounts if a.status == "invalid"]
    waiting = [a for a in accounts if a.status == "waiting"]
    pending = [a for a in accounts if a.status == "pending"]
    errors = [a for a in accounts if a.status == "error"]
    timeouts = [a for a in accounts if a.status == "timeout"]
    elapsed = time.time() - started

    print()
    print(c("=" * 78, "cyan"))
    log(f" 结束：用时 {elapsed:.1f}s，共 {len(accounts)} 个账号")
    log(f"   ✔ 已收到验证码 : {len(received)}")
    if skipped:
        log(f"   ↷ 手动跳过     : {len(skipped)}")
    if invalid:
        log(f"   ⊘ 邮箱已失效   : {len(invalid)}")
    if timeouts:
        log(f"   ✗ 超时/放弃    : {len(timeouts)}")
    if errors:
        log(f"   ! 当前出错     : {len(errors)}")
    if waiting:
        log(f"   … 仍在等待     : {len(waiting)}")
    if pending:
        log(f"   · 未开始       : {len(pending)}")
    log(f" 结果已保存:")
    log(f"   {writer.csv_path.resolve()}")
    log(f"   {writer.txt_path.resolve()}")
    if received:
        log("")
        log(c(" 收到的验证码：", "green"))
        for acc in received:
            log(f"   {acc.email:<40} {c(acc.code or '(无数字)', 'green')}")
    if invalid:
        log("")
        log(c(" 已失效的邮箱：", "red"))
        for acc in invalid:
            log(f"   {acc.email}")
    print(c("=" * 78, "cyan"))

    if not received:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
