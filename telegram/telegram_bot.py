#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Telegram Bot 接码控制台
=======================

把 email_code_monitor.py 的接码能力封装成 Telegram 机器人：
在手机上发账号、点按钮接码、收到验证码自动推送。

直接调用 Telegram 官方 Bot API（不需要任何第三方中转服务）。

准备
----
1. 在 Telegram 找 @BotFather，/newbot 建机器人，拿到 token
2. 把 token 填进同目录 bot_config.json
3. 运行：python telegram_bot.py    （或双击 start_bot.bat）
4. 在 Telegram 里给你的机器人发 /start

命令
----
/start   /help        使用说明
/add                  直接发账号文本，或用 /add 作说明后上传 .txt 文件
                      也可以直接把 .txt 文件发给机器人
/list                 查看已导入的账号
/run [seq|con]        开始接码（seq 串行，con 并发）
/status               查看进度
/skip                 跳过当前邮箱（串行模式）
/stop                 停止
/codes                查看已收到的验证码
/export               导出结果文件（CSV）
/set 间隔 5           改参数：间隔 / 并发 / 起始 / 超时 / 重试
/clear                清空本次账号
/myid                 查看自己的 chat id
"""

from __future__ import annotations

import json
import os
import queue
import re
import secrets
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

# 复用主脚本的解析与轮询逻辑
HERE = Path(__file__).resolve().parent

# 引擎文件 email_code_monitor.py 放在 cli/ 目录（全项目只保留一份，避免两份不同步）。
# 查找顺序：本目录 → ../cli → 上一级，兼容单独拷走 telegram 文件夹的情况。
_CORE_DIR = None
for _cand in (HERE, HERE.parent / "cli", HERE.parent):
    if (_cand / "email_code_monitor.py").exists():
        _CORE_DIR = _cand
        break
if _CORE_DIR is None:
    raise SystemExit(
        "[错误] 找不到 email_code_monitor.py（接码引擎）。\n"
        f"已查找：{HERE}、{HERE.parent / 'cli'}、{HERE.parent}\n"
        "请保持 cli/ 与 telegram/ 在同一目录下，或把该文件复制到本目录。"
    )
sys.path.insert(0, str(_CORE_DIR))
import email_code_monitor as core  # noqa: E402

CONFIG_PATH = HERE / "bot_config.json"
RESULT_DIR = HERE / "bot_results"

DEFAULT_CONFIG = {
    "token": "",
    "api_base": "https://api.telegram.org",
    "owner_chat_id": None,

    # ---- 分享与权限 ----
    # share_mode:
    #   "owner_only"  只有主人能用（默认，最安全）
    #   "approval"    陌生人发 /start 会通知主人审批，批准后才能用
    #   "invite"      必须持有有效邀请码才能用（主人 /invite 生成）
    #   "public"      谁都能用，但仅限受限功能（不认识的人拿不到任何管理能力）
    "share_mode": "owner_only",
    "invite_codes": {},          # {"邀请码": {"created": 时间戳, "max_uses": 5, "uses": 0}}
    "users": {},                 # {"chat_id": {"name":..., "since":..., "banned": false, ...}}
    "blocked_chat_ids": [],      # 黑名单（优先于一切）

    # ---- 分享后普通用户的使用上限 ----
    "limits": {
        "max_accounts": 50,      # 单次最多导入账号数
        "max_runs_per_day": 10,  # 每天最多接码次数
        "max_concurrent": 8,     # 并发模式下最多线程
        "min_interval": 2,       # 轮询间隔不得低于（秒）
        "allow_param_set": False,   # 是否允许普通用户改参数
        "allow_export": True,       # 是否允许普通用户导出 CSV
        "allow_auto_forward": False,  # 是否允许他们要求把码推给自己（默认推给本人所在 chat）
    },

    "defaults": {
        "interval": 5,
        "workers": 8,
        "start_at": 1,
        "request_timeout": 20,
        "max_errors": 0,
    },
}

# 普通用户（共享使用者）可用的命令白名单 —— 这是“不能做其它操作”的硬边界
USER_COMMANDS = {
    "start", "help", "myid", "add",
    "list", "run", "status", "skip", "stop",
    "codes", "export", "clear", "refetch",
}
# 其中还需要二次校验的
OWNER_ONLY_COMMANDS = {
    "share", "invite", "users", "ban", "unban", "kick", "unshare",
    "owner", "limits", "broadcast", "stats", "set",
}

HELP_TEXT = """<b>邮箱接码监控机器人</b>

<b>1. 导入账号</b>
直接把 <code>.txt</code> 文件发给我，或直接发送文本：
<pre>abc@gmail.com----https://api.xxx.com/code?orderId=123</pre>
每行一个，空行和 # 注释会被忽略。

<b>2. 开始接码</b>
/run seq  串行：逐个邮箱，收到验证码自动下一个
/run con  并发：所有邮箱同时轮询

<b>3. 运行中</b>
/status  看进度
/skip    跳过当前邮箱（串行）
/stop    停止
🔄 重取验证码  按钮：对已收到码的邮箱重新获取

<b>4. 重新获取验证码</b>
已收到码的邮箱后续可能还需要新码：
/refetch        列出可选邮箱
/refetch 3      直接重取第 3 个
- 串行模式：自动跳到该邮箱，取到新码后回到原进度继续
- 并发模式：直接加进队列，不影响其他邮箱
- 新码必须与旧码不同，且连续两次读到一致才算成功

<b>5. 结果</b>
/codes   看已收到的验证码
/export  导出 CSV 文件

<b>6. 参数</b>
/set 间隔 3      轮询间隔（秒）
/set 并发 16     并发数
/set 起始 5      串行从第 5 个开始
/set 超时 30     总时长（分钟，0=不限）
/set 重试 5      连续失败几次放弃（0=不放弃）
"""

# 共享使用者看到的帮助（不含任何管理命令）
USER_HELP_TEXT = """<b>邮箱接码机器人</b>

<b>1. 导入账号</b>
把 <code>.txt</code> 文件发给我，或直接发文本：
<pre>abc@gmail.com----https://api.xxx.com/code?orderId=123</pre>

<b>2. 开始接码</b>
/run seq  串行（逐个，收到自动下一个）
/run con  并发（同时轮询）

<b>3. 运行中</b>
/status  看进度　/skip  跳过当前　/stop  停止
🔄 重取验证码  按钮：对已收到码的邮箱再取一次

<b>4. 重新获取验证码</b>
/refetch      列出已收到码的邮箱
/refetch 3    直接重取第 3 个
串行模式会自动跳过去，取到新码后回到原进度继续；
并发模式直接加入队列，不影响其他邮箱。

<b>5. 结果</b>
/codes   看验证码
/export  导出 CSV

<b>6. 其它</b>
/list    查看已导入账号
/clear   清空本次账号
/myid    查看自己的 ID
"""


# ---------------------------------------------------------------------------
# 配置
# ---------------------------------------------------------------------------


def load_config() -> dict:
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))  # 深拷贝
    if CONFIG_PATH.exists():
        try:
            user = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception as exc:
            raise SystemExit(f"[错误] 无法解析 {CONFIG_PATH.name}：{exc}")
        for k, v in user.items():
            if k == "defaults" and isinstance(v, dict):
                cfg["defaults"].update(v)
            else:
                cfg[k] = v
    else:
        CONFIG_PATH.write_text(
            json.dumps(DEFAULT_CONFIG, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    return cfg


def save_config(cfg: dict) -> None:
    try:
        CONFIG_PATH.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
    except Exception as exc:
        log(f"保存配置失败：{exc}")


# ---------------------------------------------------------------------------
# 日志
# ---------------------------------------------------------------------------


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


# ---------------------------------------------------------------------------
# Telegram API
# ---------------------------------------------------------------------------


class TgError(Exception):
    def __init__(self, code: int, desc: str):
        super().__init__(f"{code} {desc}")
        self.code = code
        self.desc = desc


class Bot:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.token = str(cfg.get("token") or "").strip()
        self.api_base = str(cfg.get("api_base") or "https://api.telegram.org").rstrip("/")
        self.me = {}
        self._lock = threading.Lock()

    # -- 底层请求 ---------------------------------------------------------
    def call(self, method: str, params: dict | None = None, timeout: float = 40.0) -> dict:
        url = f"{self.api_base}/bot{self.token}/{method}"
        data = json.dumps(params or {}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            url, data=data, method="POST",
            headers={"Content-Type": "application/json; charset=utf-8"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode("utf-8", "replace")
                payload = json.loads(body)
            except Exception:
                raise TgError(exc.code, body or exc.reason)
            raise TgError(int(payload.get("error_code", exc.code)),
                          str(payload.get("description", body)))
        if not payload.get("ok"):
            raise TgError(int(payload.get("error_code", 0)),
                          str(payload.get("description", "unknown error")))
        return payload.get("result")

    # -- 便捷封装 ---------------------------------------------------------
    def send(self, chat_id, text: str, markup: dict | None = None,
             reply_to: int | None = None) -> dict | None:
        params = {
            "chat_id": chat_id,
            "text": truncate(text, 4000),
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if markup:
            params["reply_markup"] = markup
        if reply_to:
            params["reply_parameters"] = {"message_id": reply_to, "allow_sending_without_reply": True}
        try:
            return self.call("sendMessage", params)
        except TgError as exc:
            # HTML 解析失败时降级成纯文本
            if "parse" in exc.desc.lower():
                params.pop("parse_mode", None)
                params["text"] = strip_html(params["text"])
                return self.call("sendMessage", params)
            log(f"sendMessage 失败（chat {chat_id}）：{exc}")
            return None

    def edit(self, chat_id, message_id: int, text: str, markup: dict | None = None) -> bool:
        params = {
            "chat_id": chat_id, "message_id": message_id,
            "text": truncate(text, 4000), "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        if markup:
            params["reply_markup"] = markup
        try:
            self.call("editMessageText", params)
            return True
        except TgError as exc:
            if "not modified" in exc.desc.lower():
                return True
            return False

    def answer_callback(self, cb_id: str, text: str = "", alert: bool = False) -> None:
        try:
            self.call("answerCallbackQuery", {
                "callback_query_id": cb_id, "text": text[:200], "show_alert": alert,
            }, timeout=15)
        except TgError as exc:
            log(f"answerCallbackQuery 失败：{exc}")

    def send_file(self, chat_id, path: Path, caption: str = "") -> bool:
        boundary = "----dsh" + uuid.uuid4().hex
        fields = {"chat_id": str(chat_id)}
        if caption:
            fields["caption"] = truncate(caption, 1000)
            fields["parse_mode"] = "HTML"
        chunks: list[bytes] = []
        for k, v in fields.items():
            chunks.append(
                (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n").encode()
                + str(v).encode("utf-8") + b"\r\n"
            )
        chunks.append(
            (f"--{boundary}\r\nContent-Disposition: form-data; name=\"document\"; "
             f"filename=\"{path.name}\"\r\nContent-Type: application/octet-stream\r\n\r\n").encode()
            + path.read_bytes() + b"\r\n"
        )
        chunks.append(f"--{boundary}--\r\n".encode())
        body = b"".join(chunks)
        url = f"{self.api_base}/bot{self.token}/sendDocument"
        req = urllib.request.Request(
            url, data=body, method="POST",
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                return bool(payload.get("ok"))
        except Exception as exc:
            log(f"sendDocument 失败：{exc}")
            return False

    def download_file(self, file_id: str) -> bytes:
        info = self.call("getFile", {"file_id": file_id}, timeout=30)
        file_path = info.get("file_path")
        if not file_path:
            raise TgError(400, "getFile 未返回 file_path")
        url = f"{self.api_base}/file/bot{self.token}/{file_path}"
        with urllib.request.urlopen(url, timeout=60) as resp:
            return resp.read()

    def set_commands(self) -> None:
        """默认命令菜单只暴露普通功能；管理命令不写进菜单。"""
        cmds = [
            {"command": "run", "description": "开始接码 /run seq 或 /run con"},
            {"command": "status", "description": "查看进度"},
            {"command": "skip", "description": "跳过当前邮箱"},
            {"command": "stop", "description": "停止接码"},
            {"command": "codes", "description": "查看已收到的验证码"},
            {"command": "refetch", "description": "对已收到码的邮箱重新获取验证码"},
            {"command": "export", "description": "导出结果文件"},
            {"command": "list", "description": "查看已导入账号"},
            {"command": "myid", "description": "查看自己的 ID"},
            {"command": "help", "description": "使用说明"},
        ]
        try:
            self.call("setMyCommands", {"commands": cmds}, timeout=20)
        except Exception as exc:
            log(f"setMyCommands 失败（不影响使用）：{exc}")


# ---------------------------------------------------------------------------
# 文本工具
# ---------------------------------------------------------------------------


def esc(s) -> str:
    return (str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))


def strip_html(s: str) -> str:
    return re.sub(r"<[^>]+>", "", s)


def truncate(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 3] + "..."


def chunk_text(s: str, n: int = 3500) -> list[str]:
    return [s[i:i + n] for i in range(0, len(s), n)] or [""]


# ---------------------------------------------------------------------------
# 会话状态
# ---------------------------------------------------------------------------


@dataclass
class ChatSession:
    chat_id: int
    accounts: list = field(default_factory=list)   # list[core.Account]
    running: bool = False
    stop_evt: threading.Event = field(default_factory=threading.Event)
    skip_evt: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None
    mode: str = "seq"
    interval: float = 5.0
    workers: int = 8
    start_at: int = 1
    request_timeout: float = 20.0
    max_errors: int = 0
    status_msg_id: int | None = None
    started_at: float = 0.0
    last_push: dict = field(default_factory=dict)
    writer: object = None
    total: int = 0
    finished: bool = False

    # 重新获取验证码
    refetch_req: tuple | None = None      # 串行模式：待处理的跳转请求 (索引, 旧码)
    refetch_busy: set = field(default_factory=set)   # 正在重取的账号索引

    def pending(self):
        return [a for a in self.accounts if not a.done]

    def received(self):
        return [a for a in self.accounts if a.status == "received"]


# ---------------------------------------------------------------------------
# 账号解析
# ---------------------------------------------------------------------------


def parse_accounts_text(text: str) -> tuple[list, int]:
    """从文本解析账号，返回 (Account 列表, 跳过行数)。"""
    accounts, seen, skipped = [], set(), 0
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        urls = core.URL_RE.findall(line)
        emails = core.EMAIL_RE.findall(line)
        if not urls or not emails:
            skipped += 1
            continue
        url = urls[0].rstrip("),.;")
        email = emails[0].strip(".")
        key = (email.lower(), url)
        if key in seen:
            continue
        seen.add(key)
        accounts.append(core.Account(email=email, url=url))
    return accounts, skipped


# ---------------------------------------------------------------------------
# 机器人主体
# ---------------------------------------------------------------------------


class CodeBot:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.bot = Bot(cfg)
        self.sessions: dict[int, ChatSession] = {}
        self.offset = 0
        self.stop_evt = threading.Event()
        d = cfg.get("defaults") or {}

        def num(key, cast, fallback, lo=None, hi=None):
            try:
                v = cast(d.get(key, fallback))
            except Exception:
                v = cast(fallback)
            if lo is not None:
                v = max(lo, v)
            if hi is not None:
                v = min(hi, v)
            return v

        self.defaults = {
            "interval": num("interval", float, 5, 0.5, 3600),
            "workers": num("workers", int, 8, 1, 50),
            "start_at": num("start_at", int, 1, 1),
            "request_timeout": num("request_timeout", float, 20, 3, 120),
            "max_errors": num("max_errors", int, 0, 0),
        }

    # -- 会话 -------------------------------------------------------------
    def session(self, chat_id: int) -> ChatSession:
        s = self.sessions.get(chat_id)
        if s is None:
            s = ChatSession(chat_id=chat_id)
            s.interval = self.defaults["interval"]
            s.workers = self.defaults["workers"]
            s.start_at = self.defaults["start_at"]
            s.request_timeout = self.defaults["request_timeout"]
            s.max_errors = self.defaults["max_errors"]
            self.sessions[chat_id] = s
        return s

    # -- 权限 -------------------------------------------------------------
    def role(self, chat_id: int) -> str:
        """返回 owner / user / guest / banned。owner 未绑定时自动绑定首个使用者。"""
        if chat_id in (self.cfg.get("blocked_chat_ids") or []):
            return "banned"
        owner = self.cfg.get("owner_chat_id")
        if owner is None:
            # 首个使用者自动成为 owner
            self.cfg["owner_chat_id"] = chat_id
            save_config(self.cfg)
            log(f"已绑定 owner chat_id = {chat_id}")
            return "owner"
        if chat_id == owner:
            return "owner"
        users = self.cfg.get("users") or {}
        info = users.get(str(chat_id))
        if info and info.get("banned"):
            return "banned"
        if info:
            return "user"
        mode = str(self.cfg.get("share_mode") or "owner_only")
        if mode == "public":
            return "user"
        return "guest"

    def register_user(self, chat_id: int, name: str = "") -> None:
        users = self.cfg.setdefault("users", {})
        key = str(chat_id)
        if key not in users:
            users[key] = {
                "name": name or "",
                "since": int(time.time()),
                "runs": {},      # {"2026-12-05": 3}
                "runs_total": 0,
                "banned": False,
            }
            save_config(self.cfg)
            log(f"新用户加入：{chat_id} {name}")

    def quota_left(self, chat_id: int) -> int:
        """当天剩余接码次数。"""
        lim = self.cfg.get("limits") or {}
        cap = int(lim.get("max_runs_per_day", 10) or 0)
        if cap <= 0:
            return 10 ** 9
        users = self.cfg.get("users") or {}
        info = users.get(str(chat_id)) or {}
        today = datetime.now().strftime("%Y-%m-%d")
        used = int((info.get("runs") or {}).get(today, 0))
        return max(0, cap - used)

    def consume_quota(self, chat_id: int) -> None:
        users = self.cfg.get("users") or {}
        info = users.get(str(chat_id))
        if not info:
            return
        today = datetime.now().strftime("%Y-%m-%d")
        runs = info.setdefault("runs", {})
        runs[today] = int(runs.get(today, 0)) + 1
        info["runs_total"] = int(info.get("runs_total", 0)) + 1
        save_config(self.cfg)

    def user_limits(self) -> dict:
        return self.cfg.get("limits") or {}

    def invite_valid(self, code: str) -> tuple[bool, str]:
        codes = self.cfg.get("invite_codes") or {}
        rec = codes.get(code)
        if not rec:
            return False, "邀请码不存在"
        if rec.get("revoked"):
            return False, "邀请码已失效"
        max_uses = int(rec.get("max_uses") or 0)
        if max_uses > 0 and int(rec.get("uses") or 0) >= max_uses:
            return False, "邀请码已用尽"
        import time as _t
        if rec.get("expires_at") and _t.time() > float(rec["expires_at"]):
            return False, "邀请码已过期"
        return True, ""

    def use_invite(self, code: str) -> None:
        codes = self.cfg.get("invite_codes") or {}
        rec = codes.get(code)
        if rec:
            rec["uses"] = int(rec.get("uses") or 0) + 1
            save_config(self.cfg)

    def is_allowed(self, chat_id: int) -> bool:
        return self.role(chat_id) in ("owner", "user")

    # -- 更新循环 ---------------------------------------------------------
    def _connect_with_retry(self) -> dict:
        """获取机器人信息；网络抖动（代理不稳）时自动重试，不直接让进程退出。"""
        delays = [2, 3, 5, 8, 12, 20, 30, 30, 30, 30]
        last_err = None
        for attempt in range(1, len(delays) + 2):
            try:
                me = self.bot.call("getMe", {}, timeout=30) or {}
                log(f"已连接：@{me.get('username')}（{me.get('first_name')}）")
                return me
            except TgError as exc:
                if exc.code == 401:
                    raise SystemExit(
                        "[错误] token 无效（401 Unauthorized），请检查 bot_config.json 里的 token"
                    )
                last_err = exc
            except Exception as exc:      # 网络错误、代理隧道失败等
                last_err = exc
            if attempt <= len(delays):
                wait = delays[attempt - 1]
                log(f"连接 Telegram 失败（{last_err}），{wait}s 后重试（第 {attempt} 次）")
                time.sleep(wait)
        raise SystemExit(
            f"[错误] 多次尝试仍无法连接 Telegram：{last_err}\n"
            f"  1) 检查网络能否访问 {self.bot.api_base}\n"
            f"  2) 国内服务器需要在 .env 里配置 PROXY_URL\n"
            f"  3) 确认 bot_config.json 里的 token 正确"
        )

    def run(self) -> None:
        log("获取机器人信息中...")
        self.me = self._connect_with_retry()

        try:
            self.bot.call("deleteWebhook", {"drop_pending_updates": False}, timeout=20)
        except Exception:
            pass
        self.bot.set_commands()
        log("开始监听消息（Ctrl+C 退出）...")

        backoff = 0
        while not self.stop_evt.is_set():
            try:
                updates = self.bot.call("getUpdates", {
                    "offset": self.offset,
                    "timeout": 25,
                    "allowed_updates": ["message", "callback_query"],
                }, timeout=45) or []
                backoff = 0
            except TgError as exc:
                log(f"getUpdates 出错：{exc}")
                if exc.code == 401:
                    raise SystemExit("[错误] token 无效（401 Unauthorized），请检查 bot_config.json")
                backoff = min(backoff + 1, 6)
                time.sleep([1, 2, 5, 10, 20, 30][backoff])
                continue
            except Exception as exc:
                log(f"网络异常：{exc}")
                backoff = min(backoff + 1, 6)
                time.sleep([1, 2, 5, 10, 20, 30][backoff])
                continue

            for upd in updates:
                self.offset = max(self.offset, int(upd.get("update_id", 0)) + 1)
                try:
                    self.handle_update(upd)
                except Exception:
                    log("处理更新异常：\n" + traceback.format_exc())

        log("机器人已停止")

    # -- 分发 -------------------------------------------------------------
    def handle_update(self, upd: dict) -> None:
        if "callback_query" in upd:
            self.handle_callback(upd["callback_query"])
            return
        msg = upd.get("message")
        if not msg:
            return
        chat = msg.get("chat", {})
        chat_id = chat.get("id")
        if chat_id is None:
            return
        # 只服务私聊，群组/频道一律忽略（避免被拉进群滥用）
        if chat.get("type") != "private":
            if msg.get("text", "").startswith("/"):
                self.bot.send(chat_id, "请在私聊里使用我。")
            return

        # 首条消息自动绑定 owner
        r = self.role(chat_id)

        if r == "banned":
            self.bot.send(chat_id, "⛔ 你已被禁用。")
            return

        text = (msg.get("text") or "").strip()

        if r == "guest":
            self.handle_guest(chat_id, text, msg, chat)
            return

        if r == "user":
            self.register_user(chat_id, self.display_name(msg))

        if msg.get("document"):
            self.handle_document(chat_id, msg["document"], msg.get("message_id"))
            return
        if text.startswith("/"):
            self.handle_command(chat_id, text, msg.get("message_id"))
            return
        if text:
            self.handle_accounts_text(chat_id, text)

    @staticmethod
    def display_name(msg: dict) -> str:
        f = msg.get("from") or {}
        name = " ".join(x for x in (f.get("first_name"), f.get("last_name")) if x)
        if not name and f.get("username"):
            name = "@" + f["username"]
        return name or ""

    # -- 陌生人（未获授权）-----------------------------------------------
    def handle_guest(self, chat_id: int, text: str, msg: dict, chat: dict) -> None:
        mode = str(self.cfg.get("share_mode") or "owner_only")
        name = self.display_name(msg)

        if mode == "invite":
            # 支持两种方式：发 /start 邀请码  或  直接发邀请码
            code = ""
            if text.startswith("/start"):
                parts = text.split(maxsplit=1)
                if len(parts) > 1:
                    code = parts[1].strip()
            elif text and not text.startswith("/"):
                code = text.strip()
            if code:
                ok, why = self.invite_valid(code)
                if ok:
                    self.use_invite(code)
                    self.register_user(chat_id, name)
                    self.bot.send(chat_id,
                                  f"✅ 邀请码有效，欢迎使用！\n\n{USER_HELP_TEXT}")
                    self.notify_owner(f"👤 新用户通过邀请码加入：\n<b>{esc(name)}</b> "
                                      f"<code>{chat_id}</code>")
                    return
                self.bot.send(chat_id, f"❌ 邀请码无效：{esc(why)}")
                return
            self.bot.send(chat_id,
                          "🔒 这个机器人需要邀请码。\n\n"
                          "把邀请码发给我，或点开邀请链接 /start 邀请码。")
            return

        if mode == "approval":
            pending = self.cfg.setdefault("pending_approvals", {})
            if str(chat_id) in pending:
                self.bot.send(chat_id, "⏳ 你的申请已提交，等主人批准。")
                return
            pending[str(chat_id)] = {"name": name, "at": int(time.time())}
            save_config(self.cfg)
            self.bot.send(chat_id, "⏳ 已向主人提交使用申请，请稍候。")
            self.notify_owner(
                "🔔 <b>有人申请使用</b>\n"
                f"名称：{esc(name)}\nID：<code>{chat_id}</code>\n\n"
                f"批准：<code>/approve {chat_id}</code>\n"
                f"拒绝：<code>/deny {chat_id}</code>"
            )
            return

        if mode == "public":
            self.register_user(chat_id, name)
            self.bot.send(chat_id, f"✅ 欢迎使用！\n\n{USER_HELP_TEXT}")
            return

        # owner_only
        self.bot.send(chat_id, "🔒 这是私人机器人，未对外开放。")

    # -- 通知主人 ---------------------------------------------------------
    def notify_owner(self, text: str) -> None:
        owner = self.cfg.get("owner_chat_id")
        if owner:
            self.bot.send(owner, text)

    # -- 命令 -------------------------------------------------------------
    def handle_command(self, chat_id: int, text: str, reply_to: int | None) -> None:
        parts = text.split()
        cmd = parts[0].lower().lstrip("/").split("@")[0]
        args = parts[1:]
        sess = self.session(chat_id)
        role = self.role(chat_id)
        is_owner = role == "owner"

        # ---- 硬边界：普通用户只能碰白名单里的命令 ----
        if not is_owner and cmd not in USER_COMMANDS:
            self.bot.send(chat_id, "⛔ 这个命令仅限管理员使用。\n发 /help 看你能用的功能。",
                          reply_to=reply_to)
            log(f"越权拦截：{chat_id} 尝试 /{cmd}")
            return

        if cmd in ("start", "help"):
            self.bot.send(chat_id, HELP_TEXT if is_owner else USER_HELP_TEXT, reply_to=reply_to)

        elif cmd == "myid":
            self.bot.send(chat_id, f"你的 chat id：<code>{chat_id}</code>", reply_to=reply_to)

        elif cmd == "add":
            self.bot.send(chat_id, "把账号文本直接发给我，或上传 .txt 文件即可。", reply_to=reply_to)

        elif cmd == "list":
            self.cmd_list(sess, reply_to)

        elif cmd == "run":
            mode = (args[0].lower() if args else sess.mode)
            if mode not in ("seq", "con"):
                self.bot.send(chat_id, "用法：/run seq 或 /run con", reply_to=reply_to)
                return
            self.start_run(sess, mode, reply_to)

        elif cmd == "status":
            self.cmd_status(sess, reply_to)

        elif cmd == "skip":
            if not sess.running:
                self.bot.send(chat_id, "当前没有在接码。", reply_to=reply_to)
            elif sess.mode != "seq":
                self.bot.send(chat_id, "跳过只在串行模式有效。", reply_to=reply_to)
            else:
                sess.skip_evt.set()
                self.bot.send(chat_id, "↷ 已请求跳过当前邮箱", reply_to=reply_to)

        elif cmd == "stop":
            if not sess.running:
                self.bot.send(chat_id, "当前没有在接码。", reply_to=reply_to)
            else:
                sess.stop_evt.set()
                self.bot.send(chat_id, "⏸ 正在暂停…（可随时 /run seq 继续）", reply_to=reply_to)

        elif cmd == "codes":
            self.cmd_codes(sess, reply_to)

        elif cmd == "refetch":
            # /refetch        → 弹出可选的邮箱列表
            # /refetch 3      → 直接对第 3 个邮箱重取
            if args:
                try:
                    n = int(args[0])
                except ValueError:
                    self.bot.send(chat_id, "用法：/refetch 或 /refetch 序号", reply_to=reply_to)
                    return
                self.do_refetch(sess, n - 1, reply_to)
            else:
                self.cmd_refetch_menu(sess, reply_to)

        elif cmd == "export":
            if not is_owner and not self.user_limits().get("allow_export", True):
                self.bot.send(chat_id, "⛔ 当前设置不允许导出，请联系管理员。", reply_to=reply_to)
                return
            self.cmd_export(sess, reply_to)

        elif cmd == "set":
            if not is_owner and not self.user_limits().get("allow_param_set", False):
                self.bot.send(chat_id, "⛔ 你没有修改参数的权限。", reply_to=reply_to)
                return
            self.cmd_set(sess, args, reply_to)

        elif cmd == "clear":
            if sess.running:
                self.bot.send(chat_id, "请先 /stop 再清空。", reply_to=reply_to)
                return
            sess.accounts = []
            sess.total = 0
            sess.finished = False
            self.bot.send(chat_id, "已清空账号。", reply_to=reply_to)

        # ---------------- 以下是主人专属 ----------------
        elif cmd == "share":
            self.cmd_share(args, reply_to)

        elif cmd == "invite":
            self.cmd_invite(args, reply_to)

        elif cmd == "users":
            self.cmd_users(reply_to)

        elif cmd in ("ban", "unban"):
            self.cmd_ban(args, cmd == "ban", reply_to)

        elif cmd == "kick":
            self.cmd_kick(args, reply_to)

        elif cmd == "approve":
            self.cmd_approve(args, reply_to)

        elif cmd == "deny":
            self.cmd_approve(args, reply_to, deny=True)

        elif cmd == "limits":
            self.cmd_limits(args, reply_to)

        elif cmd == "stats":
            self.cmd_stats(reply_to)

        elif cmd == "broadcast":
            self.cmd_broadcast(args, reply_to)

        else:
            self.bot.send(chat_id, f"未知命令：<code>{esc(cmd)}</code>\n发 /help 看说明。",
                          reply_to=reply_to)

    # -- 主人：分享管理 ---------------------------------------------------
    def cmd_share(self, args: list, reply_to) -> None:
        owner = self.cfg.get("owner_chat_id")
        modes = {
            "owner_only": "仅自己可用",
            "approval": "需申请，你手动批准",
            "invite": "凭邀请码进入",
            "public": "任何人可用（受限功能）",
        }
        if not args:
            cur = str(self.cfg.get("share_mode") or "owner_only")
            lines = [f"<b>当前分享模式：{modes.get(cur, cur)}</b>", ""]
            for k, v in modes.items():
                mark = "▶ " if k == cur else "   "
                lines.append(f"{mark}<code>/share {k}</code> — {v}")
            lines.append("")
            lines.append("无论哪种模式，对方都只能用接码相关功能，")
            lines.append("不能改你的配置、不能看别人数据、不能管理机器人。")
            self.bot.send(owner, "\n".join(lines), reply_to=reply_to)
            return
        mode = args[0].lower()
        if mode not in modes:
            self.bot.send(owner, f"未知模式：{esc(mode)}\n可选：{' / '.join(modes)}",
                          reply_to=reply_to)
            return
        self.cfg["share_mode"] = mode
        save_config(self.cfg)
        self.bot.send(owner, f"已切换为：<b>{modes[mode]}</b>", reply_to=reply_to)

    def cmd_invite(self, args: list, reply_to) -> None:
        owner = self.cfg.get("owner_chat_id")
        # /invite 5        生成 5 次有效
        # /invite 5 24h    24 小时内有效
        max_uses = 1
        hours = 0.0
        if args:
            try:
                max_uses = max(1, int(args[0]))
            except ValueError:
                pass
        if len(args) > 1:
            m = re.fullmatch(r"(\d+(?:\.\d+)?)([hd])", args[1].lower())
            if m:
                n = float(m.group(1))
                hours = n if m.group(2) == "h" else n * 24

        code = secrets.token_urlsafe(6).replace("-", "").replace("_", "")[:8]
        rec = {"created": int(time.time()), "max_uses": max_uses, "uses": 0}
        if hours:
            rec["expires_at"] = int(time.time() + hours * 3600)
        self.cfg.setdefault("invite_codes", {})[code] = rec
        save_config(self.cfg)

        me_username = self.me.get("username") if self.me else ""
        text = (
            "<b>✅ 邀请码已生成</b>\n"
            f"<code>{code}</code>\n\n"
            f"可用次数：{max_uses}\n"
            + (f"有效期：{hours:g} 小时\n" if hours else "有效期：不限\n")
            + "\n对方把邀请码直接发给我即可。\n"
            + (f"\n或分享链接：\nhttps://t.me/{me_username}?start={code}"
               if me_username else "")
        )
        self.bot.send(owner, text, reply_to=reply_to)

    def cmd_users(self, reply_to) -> None:
        owner = self.cfg.get("owner_chat_id")
        users = self.cfg.get("users") or {}
        pending = self.cfg.get("pending_approvals") or {}
        lines = [f"<b>用户列表</b>（共 {len(users)} 人）", ""]
        if not users:
            lines.append("还没有其他用户。")
        for cid, info in users.items():
            name = info.get("name") or "?"
            if info.get("banned"):
                tag = "🚫 已禁用"
            else:
                tag = f"今日 {self.quota_left(int(cid))} 次额度"
            lines.append(f"<code>{cid}</code> {esc(name)} — {tag}")
        if pending:
            lines.append("")
            lines.append(f"<b>待批准（{len(pending)}）</b>")
            for cid, info in pending.items():
                lines.append(f"<code>{cid}</code> {esc(info.get('name') or '?')}")
        self.bot.send(owner, "\n".join(lines), reply_to=reply_to)

    def cmd_ban(self, args: list, ban: bool, reply_to) -> None:
        owner = self.cfg.get("owner_chat_id")
        if not args:
            self.bot.send(owner, "用法：/ban 123456789", reply_to=reply_to)
            return
        try:
            target = int(args[0])
        except ValueError:
            self.bot.send(owner, "ID 必须是数字。", reply_to=reply_to)
            return
        if target == owner:
            self.bot.send(owner, "不能操作自己。", reply_to=reply_to)
            return
        users = self.cfg.setdefault("users", {})
        key = str(target)
        if ban:
            users.setdefault(key, {"name": "", "since": int(time.time()),
                                   "runs": {}, "runs_total": 0})
            users[key]["banned"] = True
            blocked = self.cfg.setdefault("blocked_chat_ids", [])
            if target not in blocked:
                blocked.append(target)
            save_config(self.cfg)
            self.bot.send(owner, f"🚫 已禁用 <code>{target}</code>", reply_to=reply_to)
        else:
            if key in users:
                users[key]["banned"] = False
            blocked = self.cfg.get("blocked_chat_ids") or []
            if target in blocked:
                blocked.remove(target)
            save_config(self.cfg)
            self.bot.send(owner, f"✅ 已解除 <code>{target}</code>", reply_to=reply_to)

    def cmd_kick(self, args: list, reply_to) -> None:
        owner = self.cfg.get("owner_chat_id")
        if not args:
            self.bot.send(owner, "用法：/kick 123456789", reply_to=reply_to)
            return
        try:
            target = int(args[0])
        except ValueError:
            self.bot.send(owner, "ID 必须是数字。", reply_to=reply_to)
            return
        if target == owner:
            self.bot.send(owner, "不能操作自己。", reply_to=reply_to)
            return
        users = self.cfg.get("users") or {}
        users.pop(str(target), None)
        self.cfg["users"] = users
        save_config(self.cfg)
        # 清理其会话
        sess = self.sessions.get(target)
        if sess and sess.running:
            sess.stop_evt.set()
        self.sessions.pop(target, None)
        self.bot.send(owner, f"已移除用户 <code>{target}</code> 及其会话数据。", reply_to=reply_to)

    def cmd_approve(self, args: list, reply_to, deny: bool = False) -> None:
        owner = self.cfg.get("owner_chat_id")
        pending = self.cfg.get("pending_approvals") or {}
        if not args:
            if not pending:
                self.bot.send(owner, "没有待批准的申请。", reply_to=reply_to)
                return
            lines = ["<b>待批准</b>"]
            for cid, info in pending.items():
                lines.append(f"<code>{cid}</code> {esc(info.get('name') or '?')}")
            lines.append("\n/approve ID  或  /deny ID")
            self.bot.send(owner, "\n".join(lines), reply_to=reply_to)
            return
        try:
            target = int(args[0])
        except ValueError:
            self.bot.send(owner, "ID 必须是数字。", reply_to=reply_to)
            return
        info = pending.pop(str(target), None)
        self.cfg["pending_approvals"] = pending
        if deny:
            save_config(self.cfg)
            self.bot.send(owner, f"已拒绝 <code>{target}</code>", reply_to=reply_to)
            try:
                self.bot.send(target, "❌ 你的使用申请被拒绝了。")
            except Exception:
                pass
            return
        self.register_user(target, (info or {}).get("name", ""))
        save_config(self.cfg)
        self.bot.send(owner, f"✅ 已批准 <code>{target}</code>", reply_to=reply_to)
        try:
            self.bot.send(target, f"✅ 申请已通过，欢迎使用！\n\n{USER_HELP_TEXT}")
        except Exception:
            pass

    def cmd_limits(self, args: list, reply_to) -> None:
        owner = self.cfg.get("owner_chat_id")
        lim = self.cfg.setdefault("limits", {})
        fields = {
            "账号数": ("max_accounts", int, 1, 10000),
            "次数": ("max_runs_per_day", int, 0, 10000),
            "并发": ("max_concurrent", int, 1, 50),
            "最短间隔": ("min_interval", float, 0.5, 3600),
        }
        if len(args) >= 2:
            key, raw = args[0], args[1]
            if key in fields:
                attr, cast, lo, hi = fields[key]
                try:
                    v = cast(float(raw))
                except ValueError:
                    self.bot.send(owner, "数值无效。", reply_to=reply_to)
                    return
                lim[attr] = cast(max(lo, min(hi, v)))
                save_config(self.cfg)
                self.bot.send(owner, f"已设置 {esc(key)} = {lim[attr]:g}", reply_to=reply_to)
                return
            bools = {
                "改参数": "allow_param_set",
                "导出": "allow_export",
            }
            if key in bools and raw.lower() in ("on", "off", "1", "0", "true", "false", "是", "否"):
                val = raw.lower() in ("on", "1", "true", "是")
                lim[bools[key]] = val
                save_config(self.cfg)
                self.bot.send(owner, f"已设置 {esc(key)} = {'开' if val else '关'}",
                              reply_to=reply_to)
                return
            self.bot.send(owner, "未知参数。用法：\n"
                                  "/limits 账号数 50\n/limits 次数 10\n"
                                  "/limits 并发 8\n/limits 最短间隔 2\n"
                                  "/limits 改参数 off\n/limits 导出 on",
                          reply_to=reply_to)
            return
        self.bot.send(owner,
                      "<b>普通用户上限</b>\n"
                      f"单次账号数：{lim.get('max_accounts', 50)}\n"
                      f"每日次数：{lim.get('max_runs_per_day', 10)}（0=不限）\n"
                      f"最大并发：{lim.get('max_concurrent', 8)}\n"
                      f"最短间隔：{lim.get('min_interval', 2)} 秒\n"
                      f"允许改参数：{'开' if lim.get('allow_param_set') else '关'}\n"
                      f"允许导出：{'开' if lim.get('allow_export', True) else '关'}\n\n"
                      "修改：/limits 账号数 50  /limits 次数 10  /limits 并发 8\n"
                      "      /limits 最短间隔 2  /limits 改参数 off  /limits 导出 on",
                      reply_to=reply_to)

    def cmd_stats(self, reply_to) -> None:
        owner = self.cfg.get("owner_chat_id")
        users = self.cfg.get("users") or {}
        running = [s for s in self.sessions.values() if s.running]
        total_runs = sum(int(i.get("runs_total", 0)) for i in users.values())
        codes = sum(len(s.received()) for s in self.sessions.values())
        self.bot.send(owner,
                      "<b>运行统计</b>\n"
                      f"分享模式：{self.cfg.get('share_mode')}\n"
                      f"用户数：{len(users)}\n"
                      f"正在接码：{len(running)}\n"
                      f"累计接码次数：{total_runs}\n"
                      f"当前会话中已收验证码：{codes}",
                      reply_to=reply_to)

    def cmd_broadcast(self, args: list, reply_to) -> None:
        owner = self.cfg.get("owner_chat_id")
        text = " ".join(args).strip()
        if not text:
            self.bot.send(owner, "用法：/broadcast 内容", reply_to=reply_to)
            return
        users = self.cfg.get("users") or {}
        ok = bad = 0
        for cid, info in users.items():
            if info.get("banned"):
                continue
            try:
                self.bot.send(int(cid), f"📢 {esc(text)}")
                ok += 1
            except Exception:
                bad += 1
            time.sleep(0.05)
        self.bot.send(owner, f"已发送：成功 {ok}，失败 {bad}", reply_to=reply_to)

    def cmd_set(self, sess: ChatSession, args: list, reply_to) -> None:
        if len(args) < 2:
            self.bot.send(
                sess.chat_id,
                "<b>当前参数</b>\n"
                f"轮询间隔：{sess.interval:g} 秒\n"
                f"并发数：{sess.workers}\n"
                f"起始邮箱：第 {sess.start_at} 个\n"
                f"请求超时：{sess.request_timeout:g} 秒\n"
                f"失败放弃：{sess.max_errors} 次（0=不放弃）\n\n"
                "改法：/set 间隔 3  /set 并发 16  /set 起始 5  /set 超时 30  /set 重试 5",
                reply_to=reply_to,
            )
            return
        if sess.running:
            self.bot.send(sess.chat_id, "运行中不能改参数，请先 /stop。", reply_to=reply_to)
            return
        key, raw = args[0], args[1]
        try:
            val = float(raw)
        except ValueError:
            self.bot.send(sess.chat_id, f"数值无效：{esc(raw)}", reply_to=reply_to)
            return
        mapping = {
            "间隔": ("interval", 0.5, 3600, float),
            "interval": ("interval", 0.5, 3600, float),
            "并发": ("workers", 1, 50, int),
            "workers": ("workers", 1, 50, int),
            "起始": ("start_at", 1, 100000, int),
            "start": ("start_at", 1, 100000, int),
            "超时": ("request_timeout", 3, 120, float),
            "timeout": ("request_timeout", 3, 120, float),
            "时长": ("duration", 0, 100000, float),
            "duration": ("duration", 0, 100000, float),
            "重试": ("max_errors", 0, 1000, int),
            "max_errors": ("max_errors", 0, 1000, int),
        }
        if key not in mapping:
            self.bot.send(sess.chat_id, f"未知参数：{esc(key)}，发 /set 看可改项。", reply_to=reply_to)
            return
        attr, lo, hi, cast = mapping[key]
        v = cast(max(lo, min(hi, val)))
        setattr(sess, attr, v)
        self.bot.send(sess.chat_id, f"已设置 <b>{esc(key)}</b> = {v:g}", reply_to=reply_to)

    def cmd_list(self, sess: ChatSession, reply_to) -> None:
        if not sess.accounts:
            self.bot.send(sess.chat_id, "还没有账号。发 .txt 文件或账号文本给我。", reply_to=reply_to)
            return
        lines = [f"<b>已导入 {len(sess.accounts)} 个账号</b>"]
        for i, a in enumerate(sess.accounts[:20], 1):
            mark = {"received": "✅", "skipped": "↷", "invalid": "⊘",
                    "timeout": "⛔", "error": "❌", "waiting": "⏳"}.get(a.status, "·")
            tail = f" → <code>{esc(a.code)}</code>" if a.code else ""
            lines.append(f"{i}. {mark} {esc(a.email)}{tail}")
        if len(sess.accounts) > 20:
            lines.append(f"… 其余 {len(sess.accounts) - 20} 个省略")
        self.bot.send(sess.chat_id, "\n".join(lines), reply_to=reply_to)

    def cmd_status(self, sess: ChatSession, reply_to) -> None:
        if not sess.accounts:
            self.bot.send(sess.chat_id, "还没有账号。", reply_to=reply_to)
            return
        self.bot.send(sess.chat_id, self.status_text(sess), reply_to=reply_to)

    def cmd_refetch_menu(self, sess: ChatSession, reply_to=None) -> None:
        """列出已收到验证码的邮箱，供用户选择重新获取。"""
        picked = [(i, a) for i, a in enumerate(sess.accounts)
                  if a.code and a.status in ("received", "pending", "waiting", "timeout")]
        if not picked:
            self.bot.send(sess.chat_id,
                          "还没有收到过验证码的邮箱，无法重新获取。", reply_to=reply_to)
            return

        lines = [f"<b>🔄 选择要重新获取验证码的邮箱</b>（共 {len(picked)} 个）", ""]
        rows = []
        for i, a in picked[:30]:
            idx = sess.accounts.index(a)
            lines.append(f"{idx + 1}. {esc(a.email)} → <code>{esc(a.code)}</code>")
            rows.append([{
                "text": f"{idx + 1}. {a.email[:30]}  [{a.code}]",
                "callback_data": f"ref:{idx}",
            }])
        if len(picked) > 30:
            lines.append(f"… 其余 {len(picked) - 30} 个未列出")
        lines.append("")
        lines.append("点下面的按钮即可重新获取；新码必须与旧码不同才算成功。")
        self.bot.send(sess.chat_id, "\n".join(lines),
                      markup={"inline_keyboard": rows}, reply_to=reply_to)

    def cmd_codes(self, sess: ChatSession, reply_to) -> None:
        recv = sess.received()
        if not recv:
            self.bot.send(sess.chat_id, "还没有收到验证码。", reply_to=reply_to)
            return
        lines = [f"<b>已收到 {len(recv)} 个验证码</b>"]
        for a in recv:
            lines.append(f"<code>{esc(a.code or '(无)')}</code>  {esc(a.email)}")
        for part in chunk_text("\n".join(lines)):
            self.bot.send(sess.chat_id, part, reply_to=reply_to)

    def cmd_export(self, sess: ChatSession, reply_to) -> None:
        if not sess.accounts:
            self.bot.send(sess.chat_id, "还没有数据可导出。", reply_to=reply_to)
            return
        tag = datetime.now().strftime("%Y%m%d-%H%M%S")
        writer = core.ResultWriter(RESULT_DIR, tag)
        try:
            writer.write_all(sess.accounts)
        except Exception as exc:
            self.bot.send(sess.chat_id, f"生成文件失败：{esc(exc)}", reply_to=reply_to)
            return
        ok = self.bot.send_file(sess.chat_id, writer.csv_path, "接码结果 CSV")
        if not ok:
            self.bot.send(sess.chat_id, "文件发送失败，结果在服务器：\n" + esc(writer.csv_path),
                          reply_to=reply_to)

    # -- 导入 -------------------------------------------------------------
    def check_import_limit(self, chat_id: int, count: int) -> tuple[bool, str]:
        """普通用户导入数量上限。"""
        if self.role(chat_id) == "owner":
            return True, ""
        cap = int(self.user_limits().get("max_accounts", 50) or 0)
        if cap > 0 and count > cap:
            return False, f"一次最多导入 {cap} 个账号（你给了 {count} 个）。"
        return True, ""

    def handle_accounts_text(self, chat_id: int, text: str) -> None:
        sess = self.session(chat_id)
        if sess.running:
            self.bot.send(chat_id, "正在接码中，先 /stop 再换账号。")
            return
        accounts, skipped = parse_accounts_text(text)
        if not accounts:
            self.bot.send(chat_id, "没解析到账号。格式：\n<pre>邮箱----链接</pre>每行一个。")
            return
        ok, why = self.check_import_limit(chat_id, len(accounts))
        if not ok:
            self.bot.send(chat_id, f"⛔ {esc(why)}")
            return
        sess.accounts = accounts
        sess.total = len(accounts)
        sess.finished = False
        msg = f"已导入 <b>{len(accounts)}</b> 个账号"
        if skipped:
            msg += f"（忽略 {skipped} 行）"
        msg += "\n\n选择接码方式："
        markup = {"inline_keyboard": [[
            {"text": "▶ 串行接码", "callback_data": "run:seq"},
            {"text": "▶ 并发接码", "callback_data": "run:con"},
        ], [
            {"text": "📋 账号列表", "callback_data": "list"},
        ]]}
        self.bot.send(chat_id, msg, markup=markup)

    def handle_document(self, chat_id: int, doc: dict, reply_to) -> None:
        sess = self.session(chat_id)
        if sess.running:
            self.bot.send(chat_id, "正在接码中，先 /stop 再上传。", reply_to=reply_to)
            return
        name = doc.get("file_name") or "file"
        if not name.lower().endswith((".txt", ".csv")):
            self.bot.send(chat_id, "请上传 .txt 文件。", reply_to=reply_to)
            return
        try:
            raw = self.bot.download_file(doc["file_id"])
        except Exception as exc:
            self.bot.send(chat_id, f"下载文件失败：{esc(exc)}", reply_to=reply_to)
            return

        text = None
        for enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16", "latin-1"):
            try:
                text = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if text is None:
            text = raw.decode("utf-8", "replace")

        accounts, skipped = parse_accounts_text(text)
        if not accounts:
            self.bot.send(chat_id, "文件里没解析到「邮箱----链接」数据。", reply_to=reply_to)
            return
        ok, why = self.check_import_limit(chat_id, len(accounts))
        if not ok:
            self.bot.send(chat_id, f"⛔ {esc(why)}", reply_to=reply_to)
            return
        sess.accounts = accounts
        sess.total = len(accounts)
        sess.finished = False
        msg = f"文件 <code>{esc(name)}</code> 已导入 <b>{len(accounts)}</b> 个账号"
        if skipped:
            msg += f"（忽略 {skipped} 行）"
        msg += "\n\n选择接码方式："
        markup = {"inline_keyboard": [[
            {"text": "▶ 串行接码", "callback_data": "run:seq"},
            {"text": "▶ 并发接码", "callback_data": "run:con"},
        ], [
            {"text": "📋 账号列表", "callback_data": "list"},
        ]]}
        self.bot.send(chat_id, msg, markup=markup)

    # -- 回调 -------------------------------------------------------------
    def handle_callback(self, cb: dict) -> None:
        chat_id = cb.get("message", {}).get("chat", {}).get("id")
        data = cb.get("data") or ""
        cb_id = cb.get("id", "")
        if chat_id is None:
            return
        role = self.role(chat_id)
        if role not in ("owner", "user"):
            self.bot.answer_callback(cb_id, "无权限", alert=True)
            return
        sess = self.session(chat_id)
        mid = cb.get("message", {}).get("message_id")

        if data.startswith("run:"):
            mode = data.split(":", 1)[1]
            self.bot.answer_callback(cb_id, "开始接码")
            self.start_run(sess, mode, mid)
        elif data == "skip":
            if sess.running and sess.mode == "seq":
                sess.skip_evt.set()
                self.bot.answer_callback(cb_id, "已请求跳过")
            else:
                self.bot.answer_callback(cb_id, "当前不可跳过")
        elif data == "stop":
            if sess.running:
                sess.stop_evt.set()
                self.bot.answer_callback(cb_id, "正在暂停")
            else:
                self.bot.answer_callback(cb_id, "没有在运行")
        elif data == "status":
            self.bot.answer_callback(cb_id)
            self.bot.send(chat_id, self.status_text(sess))
        elif data == "codes":
            self.bot.answer_callback(cb_id)
            self.cmd_codes(sess, None)
        elif data == "refmenu":
            self.bot.answer_callback(cb_id)
            self.cmd_refetch_menu(sess, None)
        elif data.startswith("ref:"):
            self.bot.answer_callback(cb_id, "正在安排重新获取")
            try:
                idx = int(data.split(":", 1)[1])
            except ValueError:
                return
            self.do_refetch(sess, idx, None)
        elif data == "list":
            self.bot.answer_callback(cb_id)
            self.cmd_list(sess, None)
        else:
            self.bot.answer_callback(cb_id)

    # -- 状态文本 ---------------------------------------------------------
    def status_text(self, sess: ChatSession) -> str:
        counts = {"received": 0, "skipped": 0, "invalid": 0, "timeout": 0,
                  "error": 0, "waiting": 0, "pending": 0}
        for a in sess.accounts:
            counts[a.status] = counts.get(a.status, 0) + 1
        total = len(sess.accounts)
        left = sum(1 for a in sess.accounts if not a.done)
        if sess.running:
            head = "🟢 正在接码"
        elif sess.finished and left:
            head = "⏸ 已暂停"
        elif sess.finished:
            head = "⚪ 已结束"
        else:
            head = "⚪ 未开始"
        mode = "串行" if sess.mode == "seq" else "并发"
        lines = [
            f"<b>{head}</b>（{mode}）",
            f"总数 {total} ｜ ✅ 收到 {counts['received']} ｜ ↷ 跳过 {counts['skipped']}",
        ]
        line3 = (f"⏳ 等待 {counts['waiting']} ｜ · 待继续 {counts['pending']} ｜ "
                 f"⛔ 超时 {counts['timeout']} ｜ ❌ 出错 {counts['error']}")
        if counts["invalid"]:
            line3 += f"\n⊘ 邮箱失效 {counts['invalid']}"
        lines.append(line3)
        if left and not sess.running:
            lines.append(f"\n发 /run {sess.mode} 继续剩余 {left} 个")
        cur = self.current_account(sess)
        if sess.running and cur is not None:
            idx = sess.accounts.index(cur) + 1
            lines.append(f"\n当前：<b>{esc(cur.email)}</b>（第 {idx}/{total} 个）")
            lines.append(f"已请求 {cur.attempts} 次，间隔 {sess.interval:g}s")
        if sess.started_at:
            el = int(time.time() - sess.started_at)
            lines.append(f"用时 {el // 60} 分 {el % 60} 秒")
        return "\n".join(lines)

    def current_account(self, sess: ChatSession):
        for a in sess.accounts:
            if a.status == "waiting":
                return a
        return None

    def run_markup(self, sess: ChatSession) -> dict:
        if sess.mode == "seq":
            return {"inline_keyboard": [[
                {"text": "↷ 跳过当前", "callback_data": "skip"},
                {"text": "🔄 重取验证码", "callback_data": "refmenu"},
            ], [
                {"text": "⏸ 暂停", "callback_data": "stop"},
                {"text": "📊 进度", "callback_data": "status"},
            ]]}
        return {"inline_keyboard": [[
            {"text": "🔄 重取验证码", "callback_data": "refmenu"},
            {"text": "⏸ 暂停", "callback_data": "stop"},
            {"text": "📊 进度", "callback_data": "status"},
        ]]}

    # -- 启动接码 ---------------------------------------------------------
    def start_run(self, sess: ChatSession, mode: str, reply_to) -> None:
        if sess.running:
            self.bot.send(sess.chat_id, "已经在接码中。发 /status 看进度。", reply_to=reply_to)
            return
        if not sess.accounts:
            self.bot.send(sess.chat_id, "还没有账号，先发 .txt 或账号文本给我。", reply_to=reply_to)
            return

        is_owner = self.role(sess.chat_id) == "owner"

        # 普通用户：每日次数配额
        if not is_owner:
            left = self.quota_left(sess.chat_id)
            if left <= 0:
                self.bot.send(sess.chat_id,
                              "⛔ 今天的接码次数已用完，明天再来或联系管理员。",
                              reply_to=reply_to)
                return
            # 并发上限 / 最短间隔
            lim = self.user_limits()
            cap = int(lim.get("max_concurrent", 8) or 0)
            if mode == "con" and cap > 0 and sess.workers > cap:
                sess.workers = cap
            min_iv = float(lim.get("min_interval", 2) or 0)
            if min_iv > 0 and sess.interval < min_iv:
                sess.interval = min_iv
            self.consume_quota(sess.chat_id)

        # 重置未完成项
        for a in sess.accounts:
            if not a.done:
                a.status = "pending"
                a.note = ""
        sess.mode = mode
        sess.running = True
        sess.finished = False
        sess.stop_evt.clear()
        sess.skip_evt.clear()
        sess.started_at = time.time()
        sess.last_push = {}

        tag = datetime.now().strftime("%Y%m%d-%H%M%S")
        sess.writer = core.ResultWriter(RESULT_DIR, tag)

        mode_txt = "串行" if mode == "seq" else "并发"
        extra = (f"从第 {sess.start_at} 个开始" if mode == "seq" else f"并发 {sess.workers}")
        tail = ""
        if not is_owner:
            tail = f"\n今日剩余 {self.quota_left(sess.chat_id)} 次"
        head = self.bot.send(
            sess.chat_id,
            f"<b>▶ 开始{mode_txt}接码</b>\n共 {len(sess.accounts)} 个账号，"
            f"间隔 {sess.interval:g}s，{extra}{tail}",
            markup=self.run_markup(sess),
        )
        sess.status_msg_id = head.get("message_id") if head else None

        sess.thread = threading.Thread(
            target=self._run_worker, args=(sess,), name=f"run-{sess.chat_id}", daemon=True
        )
        sess.thread.start()

    # -- 工作线程 ---------------------------------------------------------
    def _run_worker(self, sess: ChatSession) -> None:
        try:
            if sess.mode == "seq":
                self._run_seq(sess)
            else:
                self._run_con(sess)
        except Exception:
            log("接码线程异常：\n" + traceback.format_exc())
            self.bot.send(sess.chat_id, "接码过程异常，已停止。详情见服务器日志。")
        finally:
            sess.running = False
            sess.finished = True
            try:
                if sess.writer:
                    sess.writer.write_all(sess.accounts)
            except Exception as exc:
                log(f"写结果失败：{exc}")
            self._send_summary(sess)

    def _push_code(self, sess: ChatSession, acc) -> None:
        """推送一个验证码（同一账号只推一次）。"""
        if sess.last_push.get(acc.email) == acc.code:
            return
        sess.last_push[acc.email] = acc.code
        recv = len(sess.received())
        lines = [
            "🔔 <b>收到验证码</b>",
            f"邮箱：<code>{esc(acc.email)}</code>",
            f"验证码：<code>{esc(acc.code or '(未找到数字)')}</code>",
        ]
        if acc.receive_time:
            lines.append(f"到件：{esc(acc.receive_time)}")
        if sess.total > 1:
            lines.append(f"进度：{recv}/{sess.total}")
        self.bot.send(sess.chat_id, "\n".join(lines))

    def _push_invalid(self, sess: ChatSession, acc) -> None:
        """邮箱失效提示（同一账号只推一次）。"""
        key = "invalid:" + acc.email
        if sess.last_push.get(acc.email) == key:
            return
        sess.last_push[acc.email] = key
        lines = [
            "⊘ <b>邮箱已失效</b>",
            f"邮箱：<code>{esc(acc.email)}</code>",
            f"原因：{esc(acc.note or '接口返回邮箱不可用')}",
        ]
        if sess.total > 1:
            left = sum(1 for a in sess.accounts if not a.done)
            lines.append(f"剩余 {left} 个账号继续")
        self.bot.send(sess.chat_id, "\n".join(lines))

    # -- 重新获取验证码 ---------------------------------------------------
    #
    # 语义：某个邮箱已经拿到过验证码，但后续可能还需要新码。
    # 重新获取必须取到与旧码不同的码；为了排除接口抖动/缓存导致误判，
    # 还要「连续两次读到同一个新码」才确认成功（即校验两次）。
    # 探测走独立函数，不修改账号原有的显示状态。

    def _probe_code(self, acc, timeout: float) -> tuple[str, str]:
        """探测一次邮箱，返回 (code, state)。

        state: "ok" 拿到码 / "waiting" 还没收到 / "invalid" 邮箱失效 / "error" 请求失败
        不修改 acc 的 status/note，避免影响界面显示。
        """
        status, text, err = core.http_get(acc.url, timeout)
        if err:
            return "", "error"
        payload = core.parse_json(text)
        if not isinstance(payload, dict):
            return "", "error"
        if core.is_invalid(payload):
            return "", "invalid"
        code = core.extract_code(payload)
        if code:
            return code, "ok"
        return "", "waiting"

    def _confirm_new_code(self, sess: ChatSession, acc, old_code: str,
                          idx: int, deadline: float) -> tuple[bool, str, str]:
        """轮询直到确认新码。返回 (成功, 新码, 失败原因)。"""
        seen = ""   # 上一次看到的新码
        last_state = "waiting"
        while not sess.stop_evt.is_set() and time.time() < deadline:
            code, state = self._probe_code(acc, sess.request_timeout)
            last_state = state
            if state == "invalid":
                return False, "", "邮箱已失效"
            if state == "ok":
                if code == old_code:
                    # 还是旧码，继续等新邮件
                    seen = ""
                elif code == seen:
                    # 连续两次读到同一个新码 → 确认
                    return True, code, ""
                else:
                    # 第一次看到这个新码，记下来等下一次确认
                    seen = code
            # 分段等待，便于响应停止
            waited = 0.0
            while waited < sess.interval:
                if sess.stop_evt.is_set():
                    break
                time.sleep(min(0.25, sess.interval - waited))
                waited += 0.25
        if sess.stop_evt.is_set():
            return False, "", "已停止"
        return False, "", f"超时（最后状态：{last_state}）"

    def do_refetch(self, sess: ChatSession, idx: int, reply_to=None) -> None:
        """对指定账号重新获取验证码。

        串行模式正在运行：交给主循环处理——跳到该邮箱重取，完成后回到原进度。
        并发模式运行中 / 空闲：开独立线程，不影响其他账号。
        """
        if idx < 0 or idx >= len(sess.accounts):
            self.bot.send(sess.chat_id, "账号不存在。", reply_to=reply_to)
            return

        acc = sess.accounts[idx]
        if not acc.code:
            self.bot.send(
                sess.chat_id,
                f"⚠️ <code>{esc(acc.email)}</code> 还没有收到过验证码，"
                "直接用 /run 正常接码即可。",
                reply_to=reply_to,
            )
            return

        if sess.running and sess.mode == "seq":
            sess.refetch_req = (idx, acc.code)
            self.bot.send(
                sess.chat_id,
                f"🔄 已安排重新获取 <code>{esc(acc.email)}</code>\n"
                "当前邮箱处理完这一步后自动跳过去，取到新码再回到原进度。",
                reply_to=reply_to,
            )
            return

        if idx in sess.refetch_busy:
            self.bot.send(sess.chat_id, "这个邮箱正在重新获取中，请稍候。", reply_to=reply_to)
            return

        sess.refetch_busy.add(idx)
        threading.Thread(
            target=self._refetch_worker, args=(sess, idx),
            name=f"refetch-{sess.chat_id}-{idx}", daemon=True,
        ).start()

    def _refetch_worker(self, sess: ChatSession, idx: int) -> None:
        """独立线程：并发模式或空闲时使用。"""
        acc = sess.accounts[idx]
        old = acc.code or ""
        try:
            self.bot.send(
                sess.chat_id,
                f"🔄 正在重新获取 <code>{esc(acc.email)}</code> 的验证码…\n"
                f"旧码 <code>{esc(old)}</code>，需取到不同的新码。",
            )
            ok, new_code, why = self._confirm_new_code(
                sess, acc, old, idx, time.time() + 3600)
            if ok:
                self._apply_new_code(sess, acc, new_code, old)
            elif why:
                self.bot.send(sess.chat_id,
                              f"⚠️ <code>{esc(acc.email)}</code> 重新获取未完成：{esc(why)}")
        except Exception:
            log("重新获取异常：\n" + traceback.format_exc())
            self.bot.send(sess.chat_id, "重新获取过程出错，详情见服务器日志。")
        finally:
            sess.refetch_busy.discard(idx)

    def _apply_new_code(self, sess: ChatSession, acc, new_code: str, old_code: str) -> None:
        """确认新码后落库并推送。"""
        acc.code = new_code
        acc.status = "received"
        acc.note = "重新获取"
        sess.last_push[acc.email] = new_code
        self.bot.send(
            sess.chat_id,
            "🔔 <b>重新获取到新验证码</b>\n"
            f"邮箱：<code>{esc(acc.email)}</code>\n"
            f"新验证码：<code>{esc(new_code)}</code>\n"
            f"（旧码 <code>{esc(old_code)}</code> 已替换）",
        )
        try:
            if sess.writer:
                sess.writer.write_all(sess.accounts)
        except Exception as exc:
            log(f"写结果失败：{exc}")

    def _handle_refetch_req(self, sess: ChatSession) -> None:
        """串行主循环：跳转重取，完成后恢复原进度。"""
        req = sess.refetch_req
        if not req:
            return
        sess.refetch_req = None
        idx, old_code = req
        if idx < 0 or idx >= len(sess.accounts):
            return
        target = sess.accounts[idx]
        cur = self.current_account(sess)

        resume_acc = cur
        resume_state = (cur.status, cur.note) if cur is not None else None
        if cur is not None:
            cur.status = "pending"
            cur.note = "重取验证码中"

        self.bot.send(
            sess.chat_id,
            f"🔄 跳转到 <code>{esc(target.email)}</code> 重新获取验证码…\n"
            f"旧码 <code>{esc(old_code)}</code>，需取到不同的新码。",
        )

        ok, new_code, why = self._confirm_new_code(
            sess, target, old_code, idx, time.time() + 3600)
        if ok:
            self._apply_new_code(sess, target, new_code, old_code)
        elif why and why != "已停止":
            self.bot.send(sess.chat_id,
                          f"⚠️ <code>{esc(target.email)}</code> 重新获取未完成：{esc(why)}")

        # 恢复原来的邮箱继续
        if resume_acc is not None and resume_state is not None:
            if not resume_acc.done:
                resume_acc.status, resume_acc.note = resume_state
            if not sess.stop_evt.is_set():
                self.bot.send(
                    sess.chat_id,
                    f"↩ 已回到 <code>{esc(resume_acc.email)}</code> 继续接码。",
                )
        self._update_status(sess)

    def _run_seq(self, sess: ChatSession) -> None:
        start = max(0, min(sess.start_at - 1, len(sess.accounts) - 1))
        for idx in range(start, len(sess.accounts)):
            if sess.stop_evt.is_set():
                log("收到停止指令")
                break
            acc = sess.accounts[idx]
            if acc.done:
                continue
            sess.skip_evt.clear()
            if acc.status != "received":
                acc.status = "waiting"
            self._update_status(sess)

            while not acc.done:
                if sess.stop_evt.is_set():
                    # 停止 = 暂停：保留为待继续，不标记成放弃
                    if acc.status == "waiting":
                        acc.status = "pending"
                        acc.note = "已暂停"
                    break
                if sess.skip_evt.is_set():
                    sess.skip_evt.clear()
                    if acc.status != "received":
                        acc.status = "skipped"
                        acc.note = "手动跳过"
                        self.bot.send(sess.chat_id,
                                      f"↷ 已跳过：<code>{esc(acc.email)}</code>")
                    break

                # 有重取请求：跳过去处理，完成后回到本例继续
                if sess.refetch_req is not None:
                    self._handle_refetch_req(sess)
                    if sess.stop_evt.is_set():
                        break
                    # 恢复后继续轮询当前邮箱
                    if acc.done:
                        break
                    continue

                core.poll_one(acc, sess.request_timeout)
                if acc.status == "received":
                    self._push_code(sess, acc)
                    break
                if acc.status == "invalid":
                    self._push_invalid(sess, acc)
                    break
                if acc.status == "error":
                    if sess.max_errors and acc.errors >= sess.max_errors:
                        acc.status = "timeout"
                        acc.note = f"连续失败 {acc.errors} 次，已放弃"
                        break
                if acc.status == "waiting":
                    self._update_status(sess)

                # 分段等待，便于及时响应跳过/停止/重取
                waited = 0.0
                while waited < sess.interval:
                    if (sess.stop_evt.is_set() or sess.skip_evt.is_set()
                            or sess.refetch_req is not None):
                        break
                    time.sleep(min(0.25, sess.interval - waited))
                    waited += 0.25
            self._update_status(sess)

    def _run_con(self, sess: ChatSession) -> None:
        from concurrent.futures import ThreadPoolExecutor

        alive = [a for a in sess.accounts if not a.done]
        if not alive:
            return

        def worker(acc):
            while not acc.done:
                if sess.stop_evt.is_set():
                    if acc.status == "waiting":
                        acc.status = "pending"
                        acc.note = "已暂停"
                    return
                core.poll_one(acc, sess.request_timeout)
                if acc.status == "received":
                    self._push_code(sess, acc)
                    return
                if acc.status == "invalid":
                    self._push_invalid(sess, acc)
                    return
                if acc.status == "error" and sess.max_errors and acc.errors >= sess.max_errors:
                    acc.status = "timeout"
                    acc.note = f"连续失败 {acc.errors} 次，已放弃"
                    return
                if sess.stop_evt.is_set():
                    return
                waited = 0.0
                while waited < sess.interval and not sess.stop_evt.is_set():
                    time.sleep(min(0.25, sess.interval - waited))
                    waited += 0.25

        with ThreadPoolExecutor(max_workers=max(1, sess.workers)) as pool:
            list(pool.map(worker, alive))
        for acc in alive:
            if acc.status == "waiting":
                # 被停止时是暂停；真正跑完仍未收到才算超时
                if sess.stop_evt.is_set():
                    acc.status = "pending"
                    acc.note = acc.note or "已暂停"
                else:
                    acc.status = "timeout"
                    acc.note = acc.note or "未收到验证码"

    def _update_status(self, sess: ChatSession) -> None:
        """低频更新状态消息，避免刷屏。"""
        if not sess.status_msg_id:
            return
        now = time.time()
        if now - getattr(sess, "_last_status_at", 0) < 4:
            return
        sess._last_status_at = now
        self.bot.edit(sess.chat_id, sess.status_msg_id, self.status_text(sess),
                      markup=self.run_markup(sess))

    def _send_summary(self, sess: ChatSession) -> None:
        recv = sess.received()
        counts = {}
        for a in sess.accounts:
            counts[a.status] = counts.get(a.status, 0) + 1
        el = int(time.time() - sess.started_at) if sess.started_at else 0

        # 判断是「中途暂停」还是「全部跑完」
        left = [a for a in sess.accounts if not a.done]
        paused = sess.stop_evt.is_set() and bool(left)
        title = "⏸ <b>接码已暂停</b>" if paused else "<b>⏹ 接码结束</b>"

        lines = [
            title,
            f"总数 {len(sess.accounts)} ｜ ✅ 收到 {len(recv)}",
        ]
        if counts.get("skipped"):
            lines.append(f"↷ 跳过 {counts['skipped']}")
        if counts.get("invalid"):
            lines.append(f"⊘ 邮箱失效 {counts['invalid']}")
        if counts.get("timeout"):
            lines.append(f"⛔ 超时/放弃 {counts['timeout']}")
        if counts.get("pending"):
            lines.append(f"· 待继续 {counts['pending']}")
        lines.append(f"用时 {el // 60} 分 {el % 60} 秒")

        # 还有未完成的账号就给「继续接码」入口
        buttons = []
        if left:
            lines.append(f"\n<i>还有 {len(left)} 个邮箱未完成，点下方按钮继续</i>")
            buttons.append([
                {"text": "▶ 继续接码", "callback_data": f"run:{sess.mode}"},
            ])
        buttons.append([
            {"text": "📋 全部验证码", "callback_data": "codes"},
            {"text": "📊 账号状态", "callback_data": "list"},
        ])
        if recv:
            buttons.append([
                {"text": "🔄 重新获取验证码", "callback_data": "refmenu"},
            ])
        self.bot.send(sess.chat_id, "\n".join(lines),
                      markup={"inline_keyboard": buttons})


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    if os.name == "nt":
        core.setup_console()

    cfg = load_config()
    if not cfg.get("token"):
        print("=" * 66)
        print(" 还没有配置 Token")
        print("=" * 66)
        print(f" 配置文件：{CONFIG_PATH}")
        print()
        print(" 1. 在 Telegram 搜索 @BotFather")
        print(" 2. 发送 /newbot，按提示起名字，得到形如")
        print("    123456789:AAHxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx 的 token")
        print(" 3. 把 token 填进 bot_config.json 的 \"token\" 字段")
        print(" 4. 重新运行本脚本")
        return 2

    bot = CodeBot(cfg)
    try:
        bot.run()
    except KeyboardInterrupt:
        print()
        print("已退出")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
