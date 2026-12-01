#!/usr/bin/env python3
"""Raw serial console bridge.

raw 模式的 agent 只透传字节，没有协议通道：`sdb info/exec/shell` 会返回
`ERR: ` 或 `ERR: <设备回显>`，且无法登录设备。这个脚本把 stdin/stdout 直接桥到
raw agent，用于在 Linux/login 或 LK 控制台里手动操作。

用法：
    python3 raw-console.py [HOST:PORT]

不传端点时依次解析 SDB_TCP、~/.config/serial-debug-bridge/target、127.0.0.1:17801。
需要在真 TTY 里运行（Ctrl+C 退出）。
"""
import os
import select
import socket
import sys
from pathlib import Path

DEFAULT_CONFIG = Path.home() / ".config/serial-debug-bridge/target"


def resolve(spec):
    if spec:
        return spec
    env = os.environ.get("SDB_TCP")
    if env:
        return env
    try:
        for line in DEFAULT_CONFIG.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith("SDB_TCP="):
                return line.split("=", 1)[1].strip().strip("'\"")
    except OSError:
        pass
    return "127.0.0.1:17801"


def main():
    endpoint = resolve(sys.argv[1] if len(sys.argv) > 1 else None)
    host, _, port = endpoint.rpartition(":")
    if not host:
        sys.exit("invalid endpoint: %r (expect HOST:PORT)" % endpoint)

    sock = socket.create_connection((host, int(port)), timeout=5)
    sock.setblocking(False)
    print("raw console -> %s:%s (Ctrl+C to quit)" % (host, port), file=sys.stderr, flush=True)

    fd = sys.stdin.fileno()
    while True:
        r, _, _ = select.select([sock, fd], [], [], 0.05)
        if sock in r:
            data = sock.recv(65536)
            if not data:
                print("raw connection closed", file=sys.stderr, flush=True)
                return 1
            os.write(sys.stdout.fileno(), data)
        if fd in r:
            data = os.read(fd, 4096)
            if not data:
                return 0
            sock.sendall(data)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
