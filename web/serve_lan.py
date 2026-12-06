#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""局域网静态服务器启动器
========================

替代「用 netstat 猜端口」的批处理做法：由 Python 自己探测并绑定端口，
绑定失败就自动换下一个，并把真实可用的访问地址打印出来。

用法：
    python serve_lan.py             # 从 8899 开始，自动找空闲端口
    python serve_lan.py 9000        # 指定起始端口

只会把 web 目录（本文件所在目录）作为站点根目录，
其他文件系统内容不会暴露。
"""

from __future__ import annotations

import http.server
import os
import socket
import sys
from functools import partial

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "email_monitor.html")
DEFAULT_START = 8899
MAX_TRIES = 50


def lan_ipv4_addresses() -> list[str]:
    """尽量列出本机的局域网 IPv4 地址（不依赖外网）。"""
    ips: list[str] = []
    try:
        host = socket.gethostname()
        for info in socket.getaddrinfo(host, None, socket.AF_INET):
            ip = info[4][0]
            if ip.startswith("127.") or ip.startswith("169.254."):
                continue
            if ip not in ips:
                ips.append(ip)
    except Exception:
        pass
    if not ips:
        # 退路：连一个外部地址看本机用的是哪个网卡（不会真的发数据）
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(0.5)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            if not ip.startswith("127."):
                ips.append(ip)
        except Exception:
            pass
    return ips


def find_free_port(start: int) -> int:
    """从 start 开始找一个能绑定的端口。

    注意：Windows 下带 SO_REUSEADDR 的 bind 会"成功"绑定已被占用的端口，
    导致误判。这里故意不带 SO_REUSEADDR，用最朴素的方式探测真实可用性。
    """
    for port in range(start, start + MAX_TRIES):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.bind(("0.0.0.0", port))
            sock.close()
            return port
        except OSError:
            sock.close()
            continue
    return 0


def main(argv: list[str] | None = None) -> int:
    # 输出重定向到文件时 Python 会块缓冲，导致看不到提示信息。
    # errors="replace" 保证即使控制台编码不支持某些字符也不会崩溃。
    try:
        sys.stdout.reconfigure(line_buffering=True, errors="replace")
        sys.stderr.reconfigure(line_buffering=True, errors="replace")
    except Exception:
        pass

    args = argv if argv is not None else sys.argv[1:]

    start = DEFAULT_START
    if args:
        try:
            start = int(args[0])
        except ValueError:
            print(f"[错误] 端口必须是数字：{args[0]}")
            return 2

    if not os.path.isfile(PAGE):
        print("[错误] 找不到 email_monitor.html")
        print(f"       期望位置：{PAGE}")
        print("       请把 serve_lan.py 和 email_monitor.html 放在同一个文件夹。")
        return 1

    port = find_free_port(start)
    if not port:
        print(f"[错误] 从 {start} 开始连续 {MAX_TRIES} 个端口都被占用。")
        print("       请关闭占用端口的程序，或换一段端口：")
        print(f"           serve_lan.bat 9000")
        return 1

    ips = lan_ipv4_addresses()

    line = "=" * 62
    print(line)
    print("  邮箱接码监控 - 局域网服务器")
    print(line)
    print()
    if port != start:
        print(f"  注意：端口 {start} 被占用，已自动改用 {port}")
        print()
    print("  在这台电脑打开：")
    print(f"      http://127.0.0.1:{port}/email_monitor.html")
    print()
    if ips:
        print("  在手机 / 平板 / 其他电脑打开（同一局域网）：")
        for ip in ips:
            print(f"      http://{ip}:{port}/email_monitor.html")
    else:
        print("  [警告] 没检测到局域网 IPv4 地址，请检查网络连接")
    print()
    print(f"  站点根目录：{HERE}")
    print(f"  监听地址  ：0.0.0.0:{port}（所有网卡）")
    print()
    print("  ★ 这个窗口要保持打开，关掉服务器就停止 ★")
    print()
    print("  如果其他设备打不开：多半是 Windows 防火墙。以管理员身份运行")
    print(f"      allow_firewall.bat {port}")
    print("  或启动时在「允许访问」弹窗里勾选专用网络并允许。")
    print(line)
    print()
    print("  正在启动…（Ctrl+C 停止）")
    print()

    handler = partial(http.server.SimpleHTTPRequestHandler, directory=HERE)

    class QuietHandler(http.server.SimpleHTTPRequestHandler):
        """只保留错误日志，减少刷屏；访问记录仍打印，便于排查。"""

        def __init__(self, *a, **kw):
            super().__init__(*a, directory=HERE, **kw)

        def log_message(self, fmt, *args):
            sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

        def end_headers(self):
            # 避免浏览器缓存旧页面
            self.send_header("Cache-Control", "no-store, must-revalidate")
            super().end_headers()

    try:
        with http.server.ThreadingHTTPServer(("0.0.0.0", port), QuietHandler) as httpd:
            httpd.serve_forever()
    except KeyboardInterrupt:
        print()
        print("  已停止。")
    except OSError as exc:
        print(f"[错误] 无法绑定端口 {port}：{exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
