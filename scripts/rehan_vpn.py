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


def _run_tor_attempt(country_code, country_name, strict_mode, timeout_sec, stdscr):
    stop_vpn()
    ensure_dirs()
    try:
        if os.path.exists(LOG_PATH):
            os.remove(LOG_PATH)
    except Exception:
        pass

    lines = [
        f"SocksPort 127.0.0.1:{SOCKS_PORT}",
        f"HTTPTunnelPort 127.0.0.1:{HTTP_PORT}",
        f"DataDirectory {DATA_DIR}",
        f"ExitNodes {{{country_code}}}",
        f"StrictNodes {1 if strict_mode else 0}",
        "FascistFirewall 1",
        f"Log notice file {LOG_PATH}",
    ]
    with open(TORRC_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")

    try:
        proc = subprocess.Popen(
            ["tor", "-f", TORRC_PATH],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except FileNotFoundError:
        return "NO_TOR", "Tor installed nahi hai. 'pkg install -y tor' chalayein."
    except Exception as e:
        return "ERR", f"Start error: {e}"

    with open(PID_PATH, "w", encoding="utf-8") as f:
        f.write(str(proc.pid))

    stdscr.nodelay(True)
    start_ts = time.time()
    progress = "0%"
    connected = False
    cancelled = False

    mode_label = "STRICT" if strict_mode else "AUTO-FALLBACK"

    while time.time() - start_ts < timeout_sec:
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
        draw_box_header(stdscr, w, f"CONNECTING ({mode_label})")
        safe_addstr(stdscr, 4, 2, f"Server  : {country_name} ({country_code.upper()})", curses.color_pair(2) | curses.A_BOLD)
        safe_addstr(stdscr, 6, 2, f"Status  : Connecting... {progress}", curses.color_pair(3) | curses.A_BOLD)
        safe_addstr(stdscr, 8, 2, "0%/50% par atakne par auto fallback try hoga...", curses.color_pair(4))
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
        return "CANCEL", "Connection cancelled."

    if connected:
        write_state({
            "code": country_code,
            "name": country_name,
            "mode": mode_label,
            "connected_at": int(time.time()),
        })
        return "OK", f"Connected ({mode_label})! Proxy: 127.0.0.1:{HTTP_PORT}"

    stop_vpn()
    return "TIMEOUT", f"{mode_label} timeout"


def start_vpn(country_code, country_name, stdscr):
    status, msg = _run_tor_attempt(country_code, country_name, True, 20, stdscr)
    if status in ("OK", "CANCEL", "NO_TOR"):
        return status == "OK", msg

    status2, msg2 = _run_tor_attempt(country_code, country_name, False, 30, stdscr)
    if status2 == "OK":
        return True, msg2
    if status2 == "CANCEL":
        return False, msg2
    return False, "Network par Tor block/slow hai. 2.LIVE OVPN se .ovpn try karein."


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

    tab = "countries"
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

        per_page = max(3, (h - 13) // 2)

        if tab == "countries":
            total_pages = max(1, (len(COUNTRIES) + per_page - 1) // per_page)
            page = max(0, min(page, total_pages - 1))
            start_i = page * per_page
            end_i = min(len(COUNTRIES), start_i + per_page)

            safe_addstr(
                stdscr, 7, 2,
                f"Total Countries: {len(COUNTRIES)} (Page {page + 1}/{total_pages}) - Tap to Connect",
                curses.color_pair(3),
            )
            y = 9
            for idx in range(start_i, end_i):
                code, cname, region = COUNTRIES[idx]
                is_cur = running_pid and state.get("code") == code
                tag = "[CONNECTED]" if is_cur else "[ TAP ]"
                line = f" {tag}  {cname} ({code.upper()}) - {region}"
                attr = curses.color_pair(7) | curses.A_BOLD if is_cur else curses.color_pair(4) | curses.A_BOLD
                safe_addstr(stdscr, y, 1, line, attr)
                hitboxes.append((y, y, 0, w - 1, ("connect", idx)))
                y += 2

        elif tab == "live":
            if not live_loaded:
                safe_addstr(stdscr, 8, 2, "Live OpenVPN servers (VPNGate) load karne ke liye", curses.color_pair(4))
                safe_addstr(stdscr, 9, 2, "niche button par TAP karein:", curses.color_pair(4))
                btn = " [ TAP TO FETCH LIVE SERVERS ] "
                safe_addstr(stdscr, 11, 2, btn, curses.color_pair(6) | curses.A_BOLD)
                hitboxes.append((11, 11, 2, 2 + len(btn), ("fetch_live", None)))
            else:
                total_pages = max(1, (len(live_servers) + per_page - 1) // per_page)
                page = max(0, min(page, total_pages - 1))
                start_i = page * per_page
                end_i = min(len(live_servers), start_i + per_page)

                safe_addstr(
                    stdscr, 7, 2,
                    f"Live VPNGate Servers: {len(live_servers)} (Page {page + 1}/{total_pages}) - Tap to Save .ovpn",
                    curses.color_pair(2) | curses.A_BOLD,
                )
                y = 9
                for idx in range(start_i, end_i):
                    s = live_servers[idx]
                    line = f" [SAVE] {s['country'][:14]} ({s['code']}) | {s['ping']}ms | {s['speed']}Mbps"
                    safe_addstr(stdscr, y, 1, line, curses.color_pair(4))
                    hitboxes.append((y, y, 0, w - 1, ("save_ovpn", idx)))
                    y += 2

        elif tab == "ip":
            safe_addstr(stdscr, 7, 2, "LIVE IP & LOCATION CHECK", curses.color_pair(3) | curses.A_BOLD)
            if ip_info:
                safe_addstr(stdscr, 9, 2, f"IP Address : {ip_info['ip']}", curses.color_pair(2) | curses.A_BOLD)
                safe_addstr(stdscr, 10, 2, f"Country    : {ip_info['country']}", curses.color_pair(1) | curses.A_BOLD)
                safe_addstr(stdscr, 11, 2, f"City       : {ip_info['city']}", curses.color_pair(4))
                safe_addstr(stdscr, 12, 2, f"ISP / Org  : {ip_info['org']}", curses.color_pair(4))
            else:
                safe_addstr(stdscr, 9, 2, "Niche button par tap karke apna live IP check karein.", curses.color_pair(4))

            btn = " [ TAP TO CHECK MY IP NOW ] "
            safe_addstr(stdscr, 14, 2, btn, curses.color_pair(6) | curses.A_BOLD)
            hitboxes.append((14, 14, 2, 2 + len(btn), ("check_ip", None)))

        elif tab == "guide":
            lines = [
                "REHAN VPN - FULL GUIDE",
                "",
                "1. DIRECT TERMUX TUNNEL (Countries Tab):",
                "   - Kisi bhi desh (US, UK, JP...) par TAP karein.",
                "   - Pehle STRICT, phir AUTO-FALLBACK try hoga.",
                f"   - HTTP Proxy  : 127.0.0.1:{HTTP_PORT}",
                f"   - SOCKS5 Proxy: 127.0.0.1:{SOCKS_PORT}",
                "",
                "2. TERMUX COMMANDS MEIN USE KAREIN:",
                f"   export http_proxy=http://127.0.0.1:{HTTP_PORT}",
                f"   export https_proxy=http://127.0.0.1:{HTTP_PORT}",
                "",
                "3. PURE PHONE BROWSER / WI-FI MEIN:",
                "   Wi-Fi settings > Proxy > Manual:",
                f"   Host: 127.0.0.1  |  Port: {HTTP_PORT}",
                "",
                "4. FULL PHONE VPN (Live OVPN Tab):",
                "   - Live server tap karke .ovpn file save karein.",
                "   - OpenVPN Connect app mein import karke ON karein.",
            ]
            y = 7
            for ln in lines:
                if y >= h - 5:
                    break
                c = curses.color_pair(3) | curses.A_BOLD if ln.startswith(("1.", "2.", "3.", "4.", "REHAN")) else curses.color_pair(4)
                safe_addstr(stdscr, y, 2, ln, c)
                y += 1

        bar_y = h - 4
        safe_addstr(stdscr, bar_y - 1, 0, "-" * max(1, w - 1), curses.color_pair(1))

        bx = 1
        if tab in ("countries", "live"):
            b_prev = " < PREV "
            b_next = " NEXT > "
            safe_addstr(stdscr, bar_y, bx, b_prev, curses.color_pair(1) | curses.A_BOLD)
            hitboxes.append((bar_y, bar_y, bx, bx + len(b_prev) - 1, ("prev", None)))
            bx += len(b_prev) + 1

            safe_addstr(stdscr, bar_y, bx, b_next, curses.color_pair(1) | curses.A_BOLD)
            hitboxes.append((bar_y, bar_y, bx, bx + len(b_next) - 1, ("next", None)))
            bx += len(b_next) + 2

        if running_pid:
            b_off = " DISCONNECT "
            safe_addstr(stdscr, bar_y, bx, b_off, curses.color_pair(5) | curses.A_BOLD)
            hitboxes.append((bar_y, bar_y, bx, bx + len(b_off) - 1, ("disconnect", None)))
            bx += len(b_off) + 2

        b_exit = " EXIT "
        safe_addstr(stdscr, bar_y, bx, b_exit, curses.color_pair(3) | curses.A_BOLD)
        hitboxes.append((bar_y, bar_y, bx, bx + len(b_exit) - 1, ("exit", None)))

        safe_addstr(stdscr, h - 2, 2, f"> {toast}", curses.color_pair(2))
        stdscr.refresh()

        ch = stdscr.getch()
        action = None

        if ch == curses.KEY_MOUSE:
            try:
                _, mx, my, _, _ = curses.getmouse()
                for y1, y2, x1, x2, act in hitboxes:
                    if y1 <= my <= y2 and x1 <= mx <= x2:
                        action = act
                        break
            except Exception:
                pass
        elif ch in (ord("q"), ord("Q")):
            action = ("exit", None)
        elif ch == ord("1"):
            action = ("tab", "countries")
        elif ch == ord("2"):
            action = ("tab", "live")
        elif ch == ord("3"):
            action = ("tab", "ip")
        elif ch == ord("4"):
            action = ("tab", "guide")
        elif ch == curses.KEY_RIGHT:
            action = ("next", None)
        elif ch == curses.KEY_LEFT:
            action = ("prev", None)

        if not action:
            continue

        kind, val = action
        if kind == "exit":
            break
        elif kind == "tab":
            tab = val
            page = 0
        elif kind == "prev":
            page = max(0, page - 1)
        elif kind == "next":
            page += 1
        elif kind == "disconnect":
            stop_vpn()
            ip_info = None
            toast = "VPN Disconnected."
        elif kind == "connect":
            code, cname, _ = COUNTRIES[val]
            ok, msg = start_vpn(code, cname, stdscr)
            toast = msg
            if ok:
                ip_info = None
        elif kind == "fetch_live":
            safe_addstr(stdscr, h - 2, 2, "> Fetching live servers from VPNGate...          ", curses.color_pair(3))
            stdscr.refresh()
            try:
                live_servers = fetch_vpngate_servers()
                live_loaded = True
                page = 0
                toast = f"Loaded {len(live_servers)} live servers! Tap any to save .ovpn"
            except Exception as e:
                toast = f"Fetch error: {str(e)[:40]}"
        elif kind == "save_ovpn":
            try:
                toast = save_ovpn_server(live_servers[val])
            except Exception as e:
                toast = f"Save error: {str(e)[:40]}"
        elif kind == "check_ip":
            safe_addstr(stdscr, h - 2, 2, "> Checking live IP...                            ", curses.color_pair(3))
            stdscr.refresh()
            res = check_ip_info(bool(is_tor_running()))
            if res:
                ip_info = res
                toast = f"Live IP: {res['ip']} ({res['country']})"
            else:
                toast = "IP check failed. Internet ya VPN connection check karein."


if __name__ == "__main__":
    ensure_dirs()
    curses.wrapper(main_ui)
