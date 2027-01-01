# -*- coding: utf-8 -*-
"""WPKO2 单机多开管理工具

用法（在项目根目录执行）：
    python multi_open.py                  # 开 6 个窗口：玩家1 自动开房，玩家2~6 自动加入
    python multi_open.py 6 --port 5000    # 指定人数 / 房间端口
    python multi_open.py 3 --no-auto      # 只开窗口，不自动开房 / 加入
    python multi_open.py 6 --auto-start --board "6 人基础局"
                                          # 用指定板子，人齐后自动开始对局
    python multi_open.py --names "狼王,小明,阿花"   # 自定义每个窗口的账号昵称
    python multi_open.py status           # 查看各测试窗口运行状态
    python multi_open.py stop [2 3]       # 关闭全部 / 指定编号的测试窗口
    python multi_open.py restart 4        # 重启（先关掉已开窗口）
    python multi_open.py logs 2 --lines 50  # 查看 2 号窗口最近日志

其他选项：
    --host <编号>     哪个窗口当房主（默认 1，即玩家1）
    --board <板子名>  房主自动开房时使用的板子（板子名称或序号，默认第一个）
    --auto-start      房主开房后等房间人数达到板子人数时自动开始对局
    --language <zh|en> / --theme <system|light|dark>
    --port <端口>     房间端口（默认 5000）
    --prefix <前缀>   昵称前缀（默认「玩家」，即 玩家1 ~ 玩家N）
    --names <a,b,c>   直接指定每个窗口的昵称（用逗号分隔）
    --no-auto         只开窗口（窗口已登录对应账号），手动操作

每个窗口使用独立的数据目录 profiles/pN（配置、账号、数据、日志互不干扰），
账号已预先登录为对应昵称；主目录里的 accounts.json 等真实数据不会被改动。
"""

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import uuid
from datetime import datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
PROFILES_DIR = os.path.join(ROOT, "profiles")
STATE_PATH = os.path.join(PROFILES_DIR, ".state.json")
COMMANDS = ("start", "stop", "restart", "status", "logs")


def _now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _now_hm():
    return datetime.now().strftime("%H:%M:%S")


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
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


# ==================== 进程状态（管理已打开的测试窗口） ====================
def _load_state():
    data = _read_json(STATE_PATH, {})
    windows = data.get("windows") if isinstance(data, dict) else None
    if not isinstance(windows, dict):
        windows = {}
    return {"windows": windows}


def _save_state(state):
    try:
        _write_json(STATE_PATH, state)
    except OSError:
        pass


def _pid_alive(pid):
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if sys.platform == "win32":
        try:
            out = subprocess.run(
                ["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                capture_output=True, text=True, timeout=5,
            ).stdout or ""
            return str(pid) in out
        except Exception:
            return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _kill_pid(pid):
    pid = int(pid)
    if sys.platform == "win32":
        try:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/T", "/F"],
                capture_output=True, timeout=8,
            )
        except Exception:
            pass
    else:
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass


def _profile_dir(index):
    return os.path.join(PROFILES_DIR, f"p{index}")


def _profile_nickname(index):
    accounts = _read_json(
        os.path.join(_profile_dir(index), "accounts.json"), {})
    if not isinstance(accounts, dict):
        return ""
    session = accounts.get("session") if isinstance(
        accounts.get("session"), dict) else {}
    sid = session.get("account_id")
    for acc in accounts.get("accounts") or []:
        if isinstance(acc, dict) and acc.get("id") == sid:
            return str(acc.get("nickname") or "")
    accs = accounts.get("accounts") or []
    if accs and isinstance(accs[0], dict):
        return str(accs[0].get("nickname") or "")
    return ""


def _profile_indices():
    result = []
    try:
        for name in os.listdir(PROFILES_DIR):
            if name.startswith("p") and name[1:].isdigit():
                result.append(int(name[1:]))
    except OSError:
        pass
    return sorted(set(result))


# ==================== 初始化 profile ====================
def _seed_profile(index, total, name, force_name=False,
                  language="", theme=""):
    home = _profile_dir(index)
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

    # 账号：首次使用自动创建一个已登录的离线账号；指定 --names 时同步改名
    accounts_path = os.path.join(home, "accounts.json")
    if os.path.exists(accounts_path):
        if force_name:
            data = _read_json(accounts_path, {})
            accs = data.get("accounts") if isinstance(
                data.get("accounts"), list) else []
            session = data.get("session") if isinstance(
                data.get("session"), dict) else {}
            sid = session.get("account_id")
            target = None
            for acc in accs:
                if isinstance(acc, dict) and acc.get("id") == sid:
                    target = acc
                    break
            if target is None and accs and isinstance(accs[0], dict):
                target = accs[0]
            if target is not None:
                target["nickname"] = name
                target["provider_uid"] = name.casefold()
                if not sid:
                    data["session"] = {
                        "account_id": target.get("id"),
                        "since": _now_iso(),
                    }
                _write_json(accounts_path, data)
    else:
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

    # 配置：错开窗口位置；语言 / 主题可指定，否则跟随主目录配置
    config_path = os.path.join(home, "config.json")
    cfg = _read_json(config_path, {})
    root_cfg = _read_json(os.path.join(ROOT, "config.json"), {})
    for key in ("language", "theme"):
        if key not in cfg and key in root_cfg:
            cfg[key] = root_cfg[key]
    if language:
        cfg["language"] = language
    if theme:
        cfg["theme"] = theme
    cfg["remember_window"] = True
    cfg["window_maximized"] = False
    cfg["window_rect"] = _window_rect(index - 1, total)
    _write_json(config_path, cfg)
    return home


def _launch(home, extra_args, language="", theme="", dev=False):
    cmd = [sys.executable, os.path.join(ROOT, "main.py"),
           "--home", home]
    if language:
        cmd += ["--language", language]
    if theme:
        cmd += ["--theme", theme]
    if dev:
        cmd.append("--dev")
    cmd += list(extra_args)
    creation = 0
    if sys.platform == "win32":
        # 独立进程组 + 尝试脱离作业对象，关掉启动器控制台（或 IDE 终端）不影响窗口
        group = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        breakaway = 0x01000000  # CREATE_BREAKAWAY_FROM_JOB
        try:
            return subprocess.Popen(
                cmd, cwd=ROOT, creationflags=group | breakaway,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        except OSError:
            creation = group
    return subprocess.Popen(
        cmd, cwd=ROOT, creationflags=creation,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )


def _stop_windows(indices, state, quiet=False):
    windows = state.get("windows") or {}
    stopped = []
    for idx in indices:
        key = f"p{idx}"
        entry = windows.get(key)
        if not isinstance(entry, dict):
            continue
        pid = entry.get("pid")
        if _pid_alive(pid):
            _kill_pid(pid)
            stopped.append(f"{entry.get('name') or key}(PID {pid})")
        windows.pop(key, None)
    if not indices:
        # 停止全部：包括 state 中记录的其它 profile
        for key in list(windows.keys()):
            entry = windows.get(key)
            if not isinstance(entry, dict):
                windows.pop(key, None)
                continue
            pid = entry.get("pid")
            if _pid_alive(pid):
                _kill_pid(pid)
                stopped.append(f"{entry.get('name') or key}(PID {pid})")
            windows.pop(key, None)
    state["windows"] = windows
    _save_state(state)
    if not quiet:
        if stopped:
            print("已关闭：" + "、".join(stopped))
        else:
            print("没有正在运行的测试窗口。")
    return stopped


# ==================== 命令实现 ====================
def _split_names(text):
    raw = str(text or "").replace("，", ",")
    return [p.strip() for p in raw.split(",") if p.strip()]


def _resolve_launch(args):
    items = list(args.items or [])
    count = None
    if items and str(items[0]).isdigit():
        count = int(items[0])
    names_arg = _split_names(args.names)
    if names_arg:
        count = count or len(names_arg)
    if count is None:
        count = 6
    count = max(1, min(int(count), 12))
    names = []
    for i in range(count):
        if i < len(names_arg):
            names.append(names_arg[i])
        else:
            names.append(f"{args.prefix}{i + 1}")
    return count, names, bool(names_arg)


def cmd_start(args):
    count, names, custom_names = _resolve_launch(args)
    host = max(1, min(int(args.host), count))
    port = int(args.port)
    if not (1 <= port <= 65535):
        print("端口无效：", port)
        return 1
    state = _load_state()
    # 先关掉这些编号里还在运行的旧窗口，避免同一账号重复开
    _stop_windows(list(range(1, count + 1)), state, quiet=True)
    homes = [
        _seed_profile(i + 1, count, names[i], force_name=custom_names,
                      language=args.language, theme=args.theme)
        for i in range(count)
    ]
    windows = state.setdefault("windows", {})

    print(f"正在启动 {count} 个测试窗口（数据目录：{PROFILES_DIR}）...")
    if args.no_auto:
        for i, home in enumerate(homes):
            proc = _launch(home, [], args.language, args.theme, args.dev)
            windows[f"p{i + 1}"] = {
                "pid": proc.pid, "name": names[i], "role": "manual",
                "port": 0, "started_at": _now_hm(),
            }
            print(f"  {names[i]}：已打开（手动操作）")
        _save_state(state)
        print("窗口已全部启动；用 `python multi_open.py status` 查看，"
              "`python multi_open.py stop` 全部关闭。")
        return 0

    # 房主先启动（自动进入联机并创建房间）
    host_extra = ["--auto-host", str(port)]
    if args.board:
        host_extra += ["--auto-board", args.board]
    if args.auto_start:
        host_extra.append("--auto-start")
    proc = _launch(
        homes[host - 1], host_extra, args.language, args.theme, args.dev)
    windows[f"p{host}"] = {
        "pid": proc.pid, "name": names[host - 1], "role": "host",
        "port": port, "started_at": _now_hm(),
    }
    board_text = f"，板子：{args.board}" if args.board else ""
    start_text = "，人齐后自动开始" if args.auto_start else ""
    print(f"  {names[host - 1]}：房主，自动创建房间"
          f"「模拟测试房」（端口 {port}{board_text}{start_text}）")
    if count > 1:
        time.sleep(3.0)
    for i, home in enumerate(homes):
        if i + 1 == host:
            continue
        proc = _launch(home, ["--auto-join", f"127.0.0.1:{port}"],
                       args.language, args.theme, args.dev)
        windows[f"p{i + 1}"] = {
            "pid": proc.pid, "name": names[i], "role": "guest",
            "port": port, "started_at": _now_hm(),
        }
        print(f"  {names[i]}：自动加入 127.0.0.1:{port}")
    _save_state(state)
    print("全部窗口已启动：房主自动开房，其余自动加入（房主尚未开好时会自动重试）。")
    print("管理：`python multi_open.py status` 查看 / `stop [编号]` 关闭 / "
          "`restart` 重启 / `logs 编号` 看日志；再次运行会复用 profile。")
    return 0


def cmd_stop(args):
    state = _load_state()
    nums = []
    for item in args.items or []:
        if str(item).isdigit():
            nums.append(int(item))
    if nums:
        _stop_windows(nums, state)
    else:
        _stop_windows([], state)
    return 0


def cmd_status(args):
    state = _load_state()
    windows = state.get("windows") or {}
    indices = sorted(set(_profile_indices()) | {
        int(k[1:]) for k in windows
        if isinstance(k, str) and k.startswith("p") and k[1:].isdigit()
    })
    if not indices:
        print("还没有创建任何测试窗口，先运行 `python multi_open.py`。")
        return 0
    print(f"数据目录：{PROFILES_DIR}")
    print(f"{'编号':<6}{'昵称':<12}{'角色':<8}{'端口':<8}{'状态':<8}"
          f"{'PID':<10}{'启动时间':<10}")
    for idx in indices:
        key = f"p{idx}"
        entry = windows.get(key) if isinstance(windows.get(key), dict) else {}
        name = entry.get("name") or _profile_nickname(idx) or "-"
        role = {"host": "房主", "guest": "玩家", "manual": "手动"}.get(
            entry.get("role"), "-")
        port = entry.get("port") or "-"
        pid = entry.get("pid") or "-"
        alive = isinstance(entry.get("pid"), int) and _pid_alive(pid)
        status = "运行中" if alive else "未运行"
        started = entry.get("started_at") or "-"
        print(f"p{idx:<5}{name:<12}{role:<8}{str(port):<8}{status:<8}"
              f"{str(pid):<10}{started:<10}")
    return 0


def cmd_logs(args):
    idx = 1
    for item in args.items or []:
        if str(item).isdigit():
            idx = int(item)
            break
    home = _profile_dir(idx)
    log_dir = os.path.join(home, "logs")
    if not os.path.isdir(log_dir):
        print(f"p{idx} 还没有日志目录：{log_dir}")
        return 0
    files = [os.path.join(log_dir, n) for n in os.listdir(log_dir)
             if os.path.isfile(os.path.join(log_dir, n))]
    if not files:
        print(f"p{idx} 还没有日志文件。")
        return 0
    newest = max(files, key=os.path.getmtime)
    try:
        with open(newest, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except OSError as e:
        print("读取日志失败：", e)
        return 1
    n = max(1, int(args.lines))
    print(f"=== p{idx} 日志（{newest}） ===")
    for line in lines[-n:]:
        print(line.rstrip())
    return 0


def cmd_restart(args):
    state = _load_state()
    _stop_windows([], state, quiet=True)
    time.sleep(0.5)
    return cmd_start(args)


def main():
    argv = list(sys.argv[1:])
    cmd = "start"
    if argv and argv[0] in COMMANDS:
        cmd = argv.pop(0)
    parser = argparse.ArgumentParser(
        description="WPKO2 单机多开管理工具",
        epilog="示例：python multi_open.py 6 --auto-start --board \"6 人基础局\"；"
               "python multi_open.py status / stop / restart / logs 2",
    )
    parser.add_argument("items", nargs="*",
                        help="start/restart: 窗口数量；stop: 要关闭的编号；logs: 编号")
    parser.add_argument("--port", type=int, default=5000,
                        help="房主窗口创建的房间端口（默认 5000）")
    parser.add_argument("--prefix", default="玩家",
                        help="账号昵称前缀（默认「玩家」，即 玩家1 ~ 玩家N）")
    parser.add_argument("--names", default="",
                        help="直接指定每个窗口的昵称，逗号分隔")
    parser.add_argument("--host", type=int, default=1,
                        help="哪个编号的窗口当房主（默认 1）")
    parser.add_argument("--board", default="",
                        help="房主自动开房使用的板子（名称或序号）")
    parser.add_argument("--auto-start", action="store_true",
                        help="人数达到板子人数后自动开始对局")
    parser.add_argument("--no-auto", action="store_true",
                        help="只开窗口，不自动开房 / 加入")
    parser.add_argument("--language", choices=["zh", "en"], default="",
                        help="启动窗口的界面语言")
    parser.add_argument("--theme", choices=["system", "light", "dark"],
                        default="", help="启动窗口的主题")
    parser.add_argument("--dev", action="store_true",
                        help="以开发者模式启动每个窗口")
    parser.add_argument("--lines", type=int, default=30,
                        help="logs 命令显示的最后行数（默认 30）")
    args = parser.parse_args(argv)

    if cmd == "start":
        code = cmd_start(args)
    elif cmd == "stop":
        code = cmd_stop(args)
    elif cmd == "status":
        code = cmd_status(args)
    elif cmd == "logs":
        code = cmd_logs(args)
    elif cmd == "restart":
        code = cmd_restart(args)
    else:
        parser.print_help()
        code = 0
    sys.exit(code or 0)


if __name__ == "__main__":
    main()
