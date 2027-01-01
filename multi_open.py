# -*- coding: utf-8 -*-
"""一台电脑多开账号做联机模拟测试

用法（在项目根目录执行）：
    python multi_open.py                # 默认开 6 个窗口：玩家1 自动开房，玩家2~6 自动加入
    python multi_open.py 6 --port 5000  # 指定人数 / 房间端口
    python multi_open.py 3 --no-auto    # 只开窗口（各自已登录为 玩家1/玩家2/玩家3），手动操作

每个窗口使用独立的数据目录 profiles/pN（配置、账号、数据、日志互不干扰），
账号已预先登录为「玩家N」；主目录里的 accounts.json 等真实数据不会被改动。
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from datetime import datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
PROFILES_DIR = os.path.join(ROOT, "profiles")


def _now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _screen_size():
    try:
        if sys.platform == "win32":
            import ctypes
            user32 = ctypes.windll.user32
            w, h = int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))
            if w > 0 and h > 0:
                return w, h
    except Exception:
        pass
    return 1920, 1080


def _window_rect(index, total):
    """错开摆放的窗口位置（最小窗口 1040x700，阶梯错开方便切换）"""
    sw, sh = _screen_size()
    w, h = 1040, 700
    if sw >= w + 8 and sh >= h + 48:
        max_x = sw - w - 8
        max_y = sh - h - 56
    else:
        max_x = max(0, sw - w - 8)
        max_y = max(0, sh - h - 56)
    step_x, step_y = 56, 40
    cols = max(1, min(total, 5))
    x = 12 + (index % cols) * step_x
    y = 12 + index * step_y
    x = max(0, min(x, max_x))
    y = max(0, min(y, max_y))
    return [x, y, w, h]


def _read_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError):
        return default


def _write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def _seed_profile(index, total, name):
    home = os.path.join(PROFILES_DIR, f"p{index}")
    os.makedirs(home, exist_ok=True)

    # 数据文件：每次启动都从主目录同步最新的角色 / 板子（只读主目录，不改动它）
    for fname in ("characters.json", "boards.json"):
        src = os.path.join(ROOT, fname)
        dst = os.path.join(home, fname)
        if os.path.isfile(src):
            try:
                shutil.copyfile(src, dst)
            except OSError:
                pass
    logs_path = os.path.join(home, "logs.json")
    if not os.path.exists(logs_path):
        _write_json(logs_path, [])

    # 账号：首次使用自动创建一个已登录的离线账号「玩家N」
    accounts_path = os.path.join(home, "accounts.json")
    if not os.path.exists(accounts_path):
        now = _now_iso()
        acc_id = "acc_multi_" + uuid.uuid4().hex[:12]
        account = {
            "id": acc_id,
            "provider": "offline",
            "provider_uid": name.casefold(),
            "nickname": name,
            "email": "",
            "password_hash": "",
            "created_at": now,
            "last_login_at": now,
        }
        _write_json(accounts_path, {
            "version": 1,
            "accounts": [account],
            "session": {"account_id": acc_id, "since": now},
        })

    # 配置：错开窗口位置；语言 / 主题跟随主目录配置
    config_path = os.path.join(home, "config.json")
    cfg = _read_json(config_path, {})
    root_cfg = _read_json(os.path.join(ROOT, "config.json"), {})
    for key in ("language", "theme"):
        if key not in cfg and key in root_cfg:
            cfg[key] = root_cfg[key]
    cfg["remember_window"] = True
    cfg["window_maximized"] = False
    cfg["window_rect"] = _window_rect(index, total)
    _write_json(config_path, cfg)
    return home


def _launch(home, extra_args):
    cmd = [sys.executable, os.path.join(ROOT, "main.py"),
           "--home", home, *extra_args]
    creation = 0
    if sys.platform == "win32":
        # 独立进程组，关掉启动器控制台不影响窗口
        creation = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    return subprocess.Popen(
        cmd, cwd=ROOT, creationflags=creation,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def main():
    parser = argparse.ArgumentParser(description="WPKO2 多开模拟测试")
    parser.add_argument("count", nargs="?", type=int, default=6,
                        help="窗口数量（默认 6，建议 2~6）")
    parser.add_argument("--port", type=int, default=5000,
                        help="房主窗口创建的房间端口（默认 5000）")
    parser.add_argument("--prefix", default="玩家",
                        help="账号昵称前缀（默认「玩家」，即 玩家1 ~ 玩家N）")
    parser.add_argument("--no-auto", action="store_true",
                        help="只开窗口，不自动开房 / 加入")
    args = parser.parse_args()

    count = max(1, min(int(args.count), 12))
    names = [f"{args.prefix}{i + 1}" for i in range(count)]
    homes = [_seed_profile(i + 1, count, names[i]) for i in range(count)]

    print(f"正在启动 {count} 个测试窗口（数据目录：{PROFILES_DIR}）...")
    if args.no_auto:
        for home, name in zip(homes, names):
            _launch(home, [])
            print(f"  {name}：已打开（手动操作）")
        print("窗口已全部启动，关闭窗口即可退出。")
        return

    # 玩家1 自动开房（无密码，默认板子与设置）
    _launch(homes[0], ["--auto-host", str(args.port)])
    print(f"  {names[0]}：房主，自动创建房间「模拟测试房」（端口 {args.port}）")
    time.sleep(3.0)
    for home, name in zip(homes[1:], names[1:]):
        _launch(home, ["--auto-join", f"127.0.0.1:{args.port}"])
        print(f"  {name}：自动加入 127.0.0.1:{args.port}")
    print("全部窗口已启动：玩家1 自动开房，其余自动加入（房主尚未开好时会自动重试）。")
    print("关闭对应窗口即可让该玩家退出；再次运行会复用这些 profile（窗口位置会重新错开）。")


if __name__ == "__main__":
    main()
