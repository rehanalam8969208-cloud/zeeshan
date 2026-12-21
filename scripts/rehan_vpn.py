#!/usr/bin/env python3
import base64
import curses
import json
import os
import signal
import subprocess
import time
import urllib.request

HOME = os.path.expanduser("~")
APP_DIR = os.path.join(HOME, ".rehan_vpn")
DATA_DIR = os.path.join(APP_DIR, "data")
TORRC_PATH = os.path.join(APP_DIR, "torrc")
LOG_PATH = os.path.join(APP_DIR, "tor.log")
PID_PATH = os.path.join(APP_DIR, "tor.pid")
STATE_PATH = os.path.join(APP_DIR, "state.json")
OVPN_DIR = os.path.join(HOME, "Workspace", "vpn_configs")

HTTP_PORT = 8080
SOCKS_PORT = 9050

COUNTRIES = [
    ("us", "United States", "Fast North America"),
    ("gb", "United Kingdom", "London / Europe"),
    ("de", "Germany", "Frankfurt / High Speed"),
    ("sg", "Singapore", "Low Ping Asia"),
    ("jp", "Japan", "Tokyo / Asia"),
    ("nl", "Netherlands", "Amsterdam / Privacy"),
    ("ca", "Canada", "Toronto / North America"),
    ("fr", "France", "Paris / Europe"),
    ("ch", "Switzerland", "Zurich / Privacy"),
    ("se", "Sweden", "Stockholm / Europe"),
    ("au", "Australia", "Sydney / Oceania"),
    ("fi", "Finland", "Helsinki / Europe"),
]


def ensure_dirs():
    os.makedirs(DATA_DIR, exist_ok=True)
    os.makedirs(OVPN_DIR, exist_ok=True)


def read_state():
    try:
        with open(STATE_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def write_state(data):
    ensure_dirs()
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f)


def is_tor_running():
    try:
        with open(PID_PATH, "r", encoding="utf-8") as f:
            pid = int(f.read().strip())
        os.kill(pid, 0)
        return pid
    except Exception:
        return None


def stop_vpn():
    pid = is_tor_running()
    if pid:
        try:
            os.kill(pid, signal.SIGTERM)
            time.sleep(0.5)
            try:
                os.kill(pid, signal.SIGKILL)
            except Exception:
                pass
        except Exception:
            pass
    for p in (PID_PATH, STATE_PATH):
        try:
            if os.path.exists(p):
                os.remove(p)
        except Exception:
            pass


def start_vpn(country_code, country_name, stdscr):
    stop_vpn()
    ensure_dirs()
    try:
        if os.path.exists(LOG_PATH):
            os.remove(LOG_PATH)
    except Exception:
        pass

    torrc_content = (
        f"SocksPort 127.0.0.1:{SOCKS_PORT}\n"
        f"HTTPTunnelPort 127.0.0.1:{HTTP_PORT}\n"
        f"DataDirectory {DATA_DIR}\n"
        f"ExitNodes {{{country_code}}}\n"
        f"StrictNodes 1\n"
        f"Log notice file {LOG_PATH}\n"
    )
    with open(TORRC_PATH, "w", encoding="utf-8") as f:
        f.write(torrc_content)

    try:
        proc = subprocess.Popen(
            ["tor", "-f", TORRC_PATH],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except FileNotFoundError:
        return False, "Tor installed nahi hai. 'pkg install -y tor' chalayein."
    except Exception as e:
        return False, f"Start error: {e}"

    with open(PID_PATH, "w", encoding="utf-8") as f:
        f.write(str(proc.pid))

    stdscr.nodelay(True)
    start_ts = time.time()
    progress = "0%"
    connected = False
    cancelled = False

    while time.time() - start_ts < 45:
        if proc.poll() is not None:
            break

        if os.path.exists(LOG_PATH):
            try:
                with open(LOG_PATH, "r", encoding="utf-8", errors="ignore") as lf:
                    log_txt = lf.read()
                for line in reversed(log_txt.splitlines()):
                    if "Bootstrapped " in line:
                        part = line.split("Bootstrapped ", 1)[1]
                        progress = part.split("%", 1)[0] + "%"
                        break
                if "Bootstrapped 100%" in log_txt:
                    connected = True
                    break
            except Exception:
                pass

        h, w = stdscr.getmaxyx()
        stdscr.erase()
        draw_box_header(stdscr, w, "CONNECTING TUNNEL")
        safe_addstr(stdscr, 4, 2, f"Server  : {country_name} ({country_code.upper()})", curses.color_pair(2) | curses.A_BOLD)
        safe_addstr(stdscr, 6, 2, f"Status  : Connecting... {progress}", curses.color_pair(3) | curses.A_BOLD)
        safe_addstr(stdscr, 8, 2, "Please wait 10-25 seconds...", curses.color_pair(4))
        safe_addstr(stdscr, 11, 2, "[ TAP HERE OR PRESS Q TO CANCEL ]", curses.color_pair(5) | curses.A_BOLD)
        stdscr.refresh()

        ch = stdscr.getch()
        if ch in (ord("q"), ord("Q"), 27):
            cancelled = True
            break
        if ch == curses.KEY_MOUSE:
            try:
                _, mx, my, _, _ = curses.getmouse()
                if 10 <= my <= 12:
                    cancelled = True
                    break
            except Exception:
                pass
        time.sleep(0.35)

    stdscr.nodelay(False)

    if cancelled:
        stop_vpn()
        return False, "Connection cancelled."

    if connected:
        write_state({
            "code": country_code,
            "name": country_name,
            "connected_at": int(time.time()),
        })
        return True, f"Connected to {country_name}! Proxy: 127.0.0.1:{HTTP_PORT}"

    stop_vpn()
    return False, "Timeout! Internet check karein ya dusra country tap karein."


def check_ip_info(use_tunnel):
    cmd = ["curl", "-s", "--max-time", "14"]
    if use_tunnel:
        cmd += ["--socks5-hostname", f"127.0.0.1:{SOCKS_PORT}"]
    cmd.append("https://ipinfo.io/json")
    try:
        out = subprocess.check_output(cmd, stderr=subprocess.DEVNULL).decode("utf-8", errors="ignore").strip()
        if out.startswith("{"):
            d = json.loads(out)
            if d.get("ip"):
                return {
                    "ip": d.get("ip", "-"),
                    "country": d.get("country", "-"),
                    "city": d.get("city", "-"),
                    "org": d.get("org", "-"),
                }
    except Exception:
        pass

    cmd2 = ["curl", "-s", "--max-time", "14"]
    if use_tunnel:
        cmd2 += ["--socks5-hostname", f"127.0.0.1:{SOCKS_PORT}"]
    cmd2.append("http://ip-api.com/json")
    try:
        out = subprocess.check_output(cmd2, stderr=subprocess.DEVNULL).decode("utf-8", errors="ignore").strip()
        if out.startswith("{"):
            d = json.loads(out)
            return {
                "ip": d.get("query", "-"),
                "country": d.get("country", "-"),
                "city": d.get("city", "-"),
                "org": d.get("isp", "-"),
            }
    except Exception:
        pass
    return None


def fetch_vpngate_servers():
    url = "https://www.vpngate.net/api/iphone/"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    servers = []
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read().decode("utf-8", errors="ignore")
    for line in raw.splitlines():
        if not line or line.startswith("*") or line.startswith("#"):
            continue
        parts = line.split(",")
        if len(parts) < 15:
            continue
        b64 = parts[14].strip()
        if not b64:
            continue
        ip = parts[1].strip()
        ping = parts[3].strip() or "999"
        try:
            speed_mbps = round(int(parts[4].strip()) / 1_000_000, 1)
        except Exception:
            speed_mbps = 0.0
        country_long = parts[5].strip()
        country_short = parts[6].strip()
        servers.append({
            "ip": ip,
            "ping": ping,
            "speed": speed_mbps,
            "country": country_long,
            "code": country_short,
            "b64": b64,
        })
    return servers[:60]


def save_ovpn_server(srv):
    ensure_dirs()
    fname = f"RehanVPN_{srv['code']}_{srv['ip'].replace('.', '_')}.ovpn"
    data = base64.b64decode(srv["b64"])
    path1 = os.path.join(OVPN_DIR, fname)
    with open(path1, "wb") as f:
        f.write(data)
    dl_dir = os.path.join(HOME, "storage", "downloads")
    saved_msg = f"Saved: ~/Workspace/vpn_configs/{fname}"
    if os.path.isdir(dl_dir):
        try:
            path2 = os.path.join(dl_dir, fname)
            with open(path2, "wb") as f:
                f.write(data)
            saved_msg = f"Saved in Downloads & Workspace: {fname}"
        except Exception:
            pass
    return saved_msg


def safe_addstr(stdscr, y, x, text, attr=0):
    h, w = stdscr.getmaxyx()
    if y < 0 or y >= h or x >= w:
        return
    max_len = w - x - 1
    if max_len <= 0:
        return
    try:
        stdscr.addstr(y, x, text[:max_len], attr)
    except curses.error:
        pass


def draw_box_header(stdscr, w, subtitle):
    safe_addstr(stdscr, 0, 0, "=" * max(1, w - 1), curses.color_pair(1))
    safe_addstr(stdscr, 1, 2, f"REHAN VPN  //  {subtitle}", curses.color_pair(1) | curses.A_BOLD)
    safe_addstr(stdscr, 2, 0, "=" * max(1, w - 1), curses.color_pair(1))


def main_ui(stdscr):
    curses.curs_set(0)
    stdscr.keypad(True)
    curses.mousemask(curses.ALL_MOUSE_EVENTS)
    curses.mouseinterval(0)

    try:
        curses.start_color()
        curses.use_default_colors()
        curses.init_pair(1, curses.COLOR_CYAN, -1)
        curses.init_pair(2, curses.COLOR_GREEN, -1)
        curses.init_pair(3, curses.COLOR_YELLOW, -1)
        curses.init_pair(4, curses.COLOR_WHITE, -1)
        curses.init_pair(5, curses.COLOR_RED, -1)
        curses.init_pair(6, curses.COLOR_BLACK, curses.COLOR_CYAN)
        curses.init_pair(7, curses.COLOR_BLACK, curses.COLOR_GREEN)
    except Exception:
        pass

    tab = "countries"  # countries | live | ip | guide
    page = 0
    live_servers = []
    live_loaded = False
    ip_info = None
    toast = "Tap any country to connect!"

    while True:
        h, w = stdscr.getmaxyx()
        stdscr.erase()
        hitboxes = []

        running_pid = is_tor_running()
        state = read_state() if running_pid else {}
        if running_pid:
            status_line = f"ONLINE: {state.get('name', 'Active')}  |  Proxy 127.0.0.1:{HTTP_PORT}"
            status_color = curses.color_pair(2) | curses.A_BOLD
        else:
            status_line = f"OFFLINE  |  {len(COUNTRIES)} Countries Ready"
            status_color = curses.color_pair(5) | curses.A_BOLD

        draw_box_header(stdscr, w, "TOUCH EDITION")
        safe_addstr(stdscr, 3, 2, status_line, status_color)

        # Top Touch Navigation Tabs (Row 5)
        tabs = [
            ("countries", "1.COUNTRIES"),
            ("live", "2.LIVE OVPN"),
            ("ip", "3.IP"),
            ("guide", "4.GUIDE"),
        ]
        tx = 1
        for tid, label in tabs:
            btn_txt = f" {label} "
            is_act = (tab == tid)
            attr = curses.color_pair(6) | curses.A_BOLD if is_act else curses.color_pair(1)
            safe_addstr(stdscr, 5, tx, btn_txt, attr)
            hitboxes.append((5, 5, tx, tx + len(btn_txt) - 1, ("tab", tid)))
            tx += len(btn_txt) + 1

        safe_addstr(stdscr, 6, 0, "-" * max(1, w - 1), curses.color_pair(1))

        # Content Area (Rows 7 to h-5)
        per_page = max(3, (h - 13) // 2)

        if tab == "countries":
            total
