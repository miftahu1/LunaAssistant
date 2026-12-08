"""Things Luna can do to your computer. Windows is the primary target;
macOS and Linux have simpler fallbacks. No Qt in here, so it is easy to test.

Every function returns (ok: bool, message: str) so the caller can speak the outcome.
"""
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser

IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"
IS_LINUX = sys.platform.startswith("linux")
NO_WINDOW = 0x08000000 if IS_WIN else 0   # CREATE_NO_WINDOW


def _run(cmd, timeout=8, **kw):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                          creationflags=NO_WINDOW, **kw)


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


# =============================================================== media & volume
_VK = {"next": 0xB0, "prev": 0xB1, "stop": 0xB2, "playpause": 0xB3,
       "mute": 0xAD, "vol_down": 0xAE, "vol_up": 0xAF}


def _win_key(name, times=1, gap=0.0):
    import ctypes
    user32 = ctypes.windll.user32
    vk = _VK[name]
    for _ in range(times):
        user32.keybd_event(vk, 0, 0x0001, 0)           # key down (extended)
        user32.keybd_event(vk, 0, 0x0001 | 0x0002, 0)  # key up
        if gap:
            time.sleep(gap)


def _osa(script):
    r = _run(["osascript", "-e", script])
    return r.stdout.strip()


def _mac_player():
    for app in ("Spotify", "Music"):
        if _osa(f'application "{app}" is running') == "true":
            return app
    return None


def _has(cmd):
    return shutil.which(cmd) is not None


def media(action):
    """action: next | prev | playpause | stop"""
    if IS_WIN:
        _win_key(action)
        return True, ""
    if IS_MAC:
        app = _mac_player()
        if not app:
            return False, "I couldn't find Spotify or Music running."
        verb = {"next": "next track", "prev": "previous track", "playpause": "playpause", "stop": "pause"}[action]
        _osa(f'tell application "{app}" to {verb}')
        return True, ""
    if _has("playerctl"):
        verb = {"next": "next", "prev": "previous", "playpause": "play-pause", "stop": "stop"}[action]
        _run(["playerctl", verb])
        return True, ""
    return False, "I need playerctl installed to control music on Linux."


def volume_step(direction, steps=5):
    """direction: up | down. On Windows each step is about 2%."""
    if IS_WIN:
        _win_key("vol_up" if direction == "up" else "vol_down", times=steps, gap=0.004)
        return True, ""
    if IS_MAC:
        cur = int(_osa("output volume of (get volume settings)") or 50)
        new = max(0, min(100, cur + (steps * 2 if direction == "up" else -steps * 2)))
        _osa(f"set volume output volume {new}")
        return True, ""
    if _has("pactl"):
        _run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", ("+" if direction == "up" else "-") + f"{steps * 2}%"])
        return True, ""
    if _has("amixer"):
        _run(["amixer", "-q", "set", "Master", f"{steps * 2}%{'+' if direction == 'up' else '-'}"])
        return True, ""
    return False, "I couldn't find a way to change the volume."


def volume_set(percent):
    percent = max(0, min(100, int(percent)))
    if IS_WIN:
        _win_key("vol_down", times=50, gap=0.002)          # to zero
        _win_key("vol_up", times=percent // 2, gap=0.004)  # back up (2% per press)
        return True, ""
    if IS_MAC:
        _osa(f"set volume output volume {percent}")
        return True, ""
    if _has("pactl"):
        _run(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{percent}%"])
        return True, ""
    if _has("amixer"):
        _run(["amixer", "-q", "set", "Master", f"{percent}%"])
        return True, ""
    return False, "I couldn't find a way to set the volume."


def volume_mute_toggle():
    if IS_WIN:
        _win_key("mute")
        return True, ""
    if IS_MAC:
        _osa("set volume output muted (not (output muted of (get volume settings)))")
        return True, ""
    if _has("pactl"):
        _run(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"])
        return True, ""
    return False, "I couldn't find a way to mute the sound."


# ======================================================================= web
SITES = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com",
    "gmail": "https://mail.google.com", "google drive": "https://drive.google.com",
    "drive": "https://drive.google.com", "google maps": "https://maps.google.com",
    "maps": "https://maps.google.com", "google docs": "https://docs.google.com",
    "github": "https://github.com", "netflix": "https://www.netflix.com",
    "twitter": "https://x.com", "x": "https://x.com", "reddit": "https://www.reddit.com",
    "instagram": "https://www.instagram.com", "facebook": "https://www.facebook.com",
    "linkedin": "https://www.linkedin.com", "amazon": "https://www.amazon.com",
    "wikipedia": "https://www.wikipedia.org", "chatgpt": "https://chatgpt.com",
    "claude": "https://claude.ai", "whatsapp web": "https://web.whatsapp.com",
    "prime video": "https://www.primevideo.com", "twitch": "https://www.twitch.tv",
    # spoken variants: speech recognition often splits or abbreviates these names
    "chat gpt": "https://chatgpt.com", "openai": "https://openai.com", "open ai": "https://openai.com",
    "fb": "https://www.facebook.com", "insta": "https://www.instagram.com", "yt": "https://www.youtube.com",
    "youtube music": "https://music.youtube.com", "prime": "https://www.primevideo.com",
    "whatsapp": "https://web.whatsapp.com", "stack overflow": "https://stackoverflow.com",
    "stackoverflow": "https://stackoverflow.com", "google translate": "https://translate.google.com",
    "google photos": "https://photos.google.com", "google sheets": "https://docs.google.com/spreadsheets",
    "google slides": "https://docs.google.com/presentation", "google meet": "https://meet.google.com",
    "google calendar": "https://calendar.google.com", "calendar": "https://calendar.google.com",
    # AI assistants
    "gemini": "https://gemini.google.com", "perplexity": "https://www.perplexity.ai",
    "copilot": "https://copilot.microsoft.com", "deepseek": "https://chat.deepseek.com",
    # social and messaging
    "pinterest": "https://www.pinterest.com", "tiktok": "https://www.tiktok.com",
    "snapchat": "https://web.snapchat.com", "telegram": "https://web.telegram.org",
    "discord": "https://discord.com", "threads": "https://www.threads.net",
    # video, music and streaming
    "spotify web": "https://open.spotify.com",
    "hulu": "https://www.hulu.com", "disney plus": "https://www.disneyplus.com",
    # work and productivity
    "notion": "https://www.notion.so", "canva": "https://www.canva.com", "zoom": "https://zoom.us",
    "microsoft teams": "https://teams.microsoft.com", "teams": "https://teams.microsoft.com",
    "outlook": "https://outlook.live.com", "office": "https://www.office.com",
    "dropbox": "https://www.dropbox.com", "trello": "https://trello.com", "slack": "https://app.slack.com",
    "gitlab": "https://gitlab.com", "stack exchange": "https://stackexchange.com",
    # search and reference
    "bing": "https://www.bing.com", "duckduckgo": "https://duckduckgo.com", "yahoo": "https://www.yahoo.com",
    "medium": "https://medium.com", "hacker news": "https://news.ycombinator.com",
    # news
    "bbc": "https://www.bbc.com", "bbc news": "https://www.bbc.com", "cnn": "https://www.cnn.com",
    # shopping
    "ebay": "https://www.ebay.com", "flipkart": "https://www.flipkart.com", "myntra": "https://www.myntra.com",
}


def open_url(url):
    try:
        webbrowser.open(url)
        return True, ""
    except Exception as ex:
        return False, str(ex)


def web_search(query, site="google"):
    q = urllib.parse.quote_plus(query)
    if site == "youtube":
        return open_url(f"https://www.youtube.com/results?search_query={q}")
    return open_url(f"https://www.google.com/search?q={q}")


def play_song_search(query, service="spotify"):
    """Opens a search for the song. (Auto-pressing play inside Spotify is not possible without its API.)"""
    q = urllib.parse.quote(query)
    if service == "spotify":
        try:
            if IS_WIN:
                os.startfile(f"spotify:search:{q}")
                return True, "spotify"
            if IS_MAC:
                if _run(["open", f"spotify:search:{q}"]).returncode == 0:
                    return True, "spotify"
            elif _has("xdg-open"):
                if _run(["xdg-open", f"spotify:search:{q}"]).returncode == 0:
                    return True, "spotify"
        except Exception:
            pass
    ok, _ = web_search(query, "youtube")
    return ok, "youtube"


# ============================================================== opening apps
WIN_BUILTIN = {
    "notepad": "notepad.exe", "calculator": "calc.exe", "calc": "calc.exe", "paint": "mspaint.exe",
    "file explorer": "explorer.exe", "explorer": "explorer.exe", "files": "explorer.exe",
    "this pc": "explorer.exe", "my computer": "explorer.exe", "task manager": "taskmgr.exe",
    "command prompt": "cmd.exe", "cmd": "cmd.exe", "terminal": "wt.exe", "windows terminal": "wt.exe",
    "powershell": "powershell.exe", "settings": "ms-settings:", "control panel": "control.exe",
    "snipping tool": "snippingtool.exe", "wordpad": "write.exe", "camera": "microsoft.windows.camera:",
    "clock": "ms-clock:", "microsoft store": "ms-windows-store:", "store": "ms-windows-store:",
    "chrome": "chrome", "google chrome": "chrome", "edge": "msedge", "microsoft edge": "msedge",
    "firefox": "firefox", "brave": "brave", "opera": "opera",
    "word": "winword", "excel": "excel", "powerpoint": "powerpnt", "outlook": "outlook",
    "onenote": "onenote", "vs code": "code", "vscode": "code", "visual studio code": "code",
    "spotify": "spotify:", "discord": "discord", "steam": "steam", "vlc": "vlc",
    "zoom": "zoom", "telegram": "telegram", "obs": "obs64",
}
MAC_NAMES = {"chrome": "Google Chrome", "vs code": "Visual Studio Code", "vscode": "Visual Studio Code",
             "edge": "Microsoft Edge", "word": "Microsoft Word", "excel": "Microsoft Excel",
             "powerpoint": "Microsoft PowerPoint", "terminal": "Terminal", "settings": "System Settings",
             "files": "Finder", "file explorer": "Finder", "calculator": "Calculator", "notes": "Notes"}
LINUX_NAMES = {"chrome": "google-chrome", "vs code": "code", "vscode": "code", "files": "nautilus",
               "terminal": "gnome-terminal", "calculator": "gnome-calculator", "settings": "gnome-control-center",
               "firefox": "firefox", "spotify": "spotify", "discord": "discord", "vlc": "vlc"}


class AppIndex:
    """Windows Start-menu apps (so "open whatsapp" works for Store apps too)."""

    def __init__(self):
        self.apps = {}      # normalised name -> (display name, AppID)
        self.ready = False
        if IS_WIN:
            threading.Thread(target=self._build, daemon=True).start()

    def _build(self):
        try:
            r = subprocess.run(
                ["powershell", "-NoProfile", "-NoLogo", "-Command",
                 "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                capture_output=True, timeout=40, creationflags=NO_WINDOW)
            data = json.loads(r.stdout.decode("utf-8", "ignore") or "[]")
            if isinstance(data, dict):
                data = [data]
            for item in data:
                name, appid = item.get("Name"), item.get("AppID")
                if name and appid:
                    self.apps[_norm(name)] = (name, appid)
        except Exception:
            pass
        self.ready = True

    def find(self, spoken):
        key = _norm(spoken)
        if not key or not self.apps:
            return None
        if key in self.apps:
            return self.apps[key]
        starts = [k for k in self.apps if k.startswith(key)]
        if starts:
            return self.apps[min(starts, key=len)]
        inside = [k for k in self.apps if key in k and len(key) >= 4]
        if inside:
            return self.apps[min(inside, key=len)]
        close = difflib.get_close_matches(key, list(self.apps), n=1, cutoff=0.78)
        return self.apps[close[0]] if close else None


def _launch_windows(target):
    os.startfile(target)    # works for exe names, paths and URIs such as ms-settings: or spotify:


def open_app(spoken, index, custom=None):
    """Try hard to open `spoken`. Returns (ok, display_name)."""
    key = spoken.lower().strip()
    custom = custom or {}
    for k, v in custom.items():
        if k.lower() == key:
            try:
                if v.startswith(("http://", "https://")):
                    webbrowser.open(v)
                elif IS_WIN:
                    os.startfile(v)
                else:
                    subprocess.Popen(v, shell=True)
                return True, spoken
            except Exception:
                return False, spoken

    if IS_WIN:
        if key in WIN_BUILTIN:
            try:
                _launch_windows(WIN_BUILTIN[key])
                return True, spoken
            except OSError:
                pass
        hit = index.find(spoken) if index else None
        if hit:
            try:
                subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{hit[1]}"], creationflags=NO_WINDOW)
                return True, hit[0]
            except Exception:
                pass
        exe = shutil.which(spoken) or shutil.which(spoken.replace(" ", ""))
        if exe:
            subprocess.Popen([exe], creationflags=NO_WINDOW)
            return True, spoken
        try:
            os.startfile(spoken.replace(" ", ""))
            return True, spoken
        except OSError:
            return False, spoken

    if IS_MAC:
        name = MAC_NAMES.get(key, spoken.title())
        return (_run(["open", "-a", name]).returncode == 0), name

    # Linux
    cmd = LINUX_NAMES.get(key, spoken.replace(" ", "-").lower())
    path = shutil.which(cmd)
    if path:
        subprocess.Popen([path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True, spoken
    if _has("gtk-launch") and _run(["gtk-launch", cmd]).returncode == 0:
        return True, spoken
    return False, spoken


# ============================================================== closing apps
PROC_NAMES = {
    "chrome": ["chrome.exe", "Google Chrome"], "google chrome": ["chrome.exe", "Google Chrome"],
    "edge": ["msedge.exe"], "microsoft edge": ["msedge.exe"], "firefox": ["firefox.exe", "firefox"],
    "brave": ["brave.exe"], "spotify": ["Spotify.exe", "Spotify", "spotify"],
    "notepad": ["notepad.exe", "Notepad.exe"], "vs code": ["Code.exe", "code"], "vscode": ["Code.exe", "code"],
    "visual studio code": ["Code.exe", "code"], "discord": ["Discord.exe", "Discord"],
    "word": ["WINWORD.EXE"], "excel": ["EXCEL.EXE"], "powerpoint": ["POWERPNT.EXE"], "outlook": ["OUTLOOK.EXE"],
    "calculator": ["CalculatorApp.exe", "Calculator.exe", "calc.exe"], "paint": ["mspaint.exe"],
    "vlc": ["vlc.exe", "vlc"], "teams": ["ms-teams.exe", "Teams.exe"], "steam": ["steam.exe"],
    "zoom": ["Zoom.exe"], "telegram": ["Telegram.exe"], "whatsapp": ["WhatsApp.exe", "WhatsApp.Root.exe"],
    "slack": ["slack.exe"], "obs": ["obs64.exe"], "task manager": ["Taskmgr.exe"],
    "file explorer": [], "explorer": [],     # closing Explorer would kill the taskbar: refuse
    "settings": ["SystemSettings.exe"], "camera": ["WindowsCamera.exe"],
}
PROTECTED = {"system", "explorer.exe", "winlogon.exe", "csrss.exe", "svchost.exe", "services.exe",
             "lsass.exe", "dwm.exe", "smss.exe", "wininit.exe", "python.exe", "pythonw.exe",
             "python", "python3", "finder", "systemd", "init", "launchd", "loginwindow"}
SAFE_TO_FORCE = {"calculator", "spotify", "discord", "vlc", "steam", "settings", "camera",
                 "teams", "zoom", "slack", "obs", "task manager"}


def _running(names):
    import psutil
    wanted = {n.lower() for n in names}
    out = []
    me = os.getpid()
    for p in psutil.process_iter(["name", "pid"]):
        n = (p.info.get("name") or "")
        if p.info["pid"] != me and n.lower() in wanted and n.lower() not in PROTECTED:
            out.append(p)
    return out


def _guess_process_names(spoken):
    """Fall back to matching running process names against what was said."""
    import psutil
    key = _norm(spoken)
    if len(key) < 3:
        return []
    names = set()
    for p in psutil.process_iter(["name"]):
        n = p.info.get("name") or ""
        stem = _norm(os.path.splitext(n)[0])
        if n.lower() in PROTECTED or not stem:
            continue
        if stem == key or (len(key) >= 4 and (key in stem or (len(stem) >= 4 and stem in key))):
            names.add(n)
    return sorted(names)


def close_app(spoken, force=False):
    """Returns (ok, message_key) where message_key is 'closed', 'notrunning', 'refused',
    'stubborn' or 'unsupported'."""
    key = spoken.lower().strip()
    if key in ("file explorer", "explorer", "windows", "system", "desktop"):
        return False, "refused"
    try:
        import psutil  # noqa: F401
    except ImportError:
        return False, "unsupported"

    if IS_MAC:
        name = MAC_NAMES.get(key, spoken.title())
        if _osa(f'application "{name}" is running') != "true":
            return False, "notrunning"
        _osa(f'tell application "{name}" to quit')
        return True, "closed"

    names = PROC_NAMES.get(key) or _guess_process_names(spoken)
    procs = _running(names) if names else []
    if not procs:
        return False, "notrunning"
    names_found = sorted({p.info["name"] for p in procs})

    if IS_WIN:
        use_force = force or key in SAFE_TO_FORCE
        for n in names_found:
            cmd = ["taskkill", "/IM", n, "/T"] + (["/F"] if use_force else [])
            _run(cmd, timeout=10)
    else:
        for p in procs:
            try:
                p.terminate()
            except Exception:
                pass

    deadline = time.time() + 3.0
    while time.time() < deadline:
        if not _running(names_found):
            return True, "closed"
        time.sleep(0.25)
    if force and not IS_WIN:
        for p in _running(names_found):
            try:
                p.kill()
            except Exception:
                pass
        return True, "closed"
    return False, "stubborn"


# =================================================================== misc
def lock_screen():
    try:
        if IS_WIN:
            subprocess.Popen(["rundll32.exe", "user32.dll,LockWorkStation"], creationflags=NO_WINDOW)
        elif IS_MAC:
            _run(["pmset", "displaysleepnow"])
        else:
            _run(["loginctl", "lock-session"])
        return True, ""
    except Exception as ex:
        return False, str(ex)


def battery():
    """Returns (percent, plugged) or None."""
    try:
        import psutil
        b = psutil.sensors_battery()
        if b is None:
            return None
        return int(round(b.percent)), bool(b.power_plugged)
    except Exception:
        return None


# ============================================================ health & folders
def system_status():
    """(cpu %, memory %, disk %) as whole numbers, or None if psutil is not installed."""
    try:
        import psutil
    except ImportError:
        return None
    cpu = psutil.cpu_percent(interval=0.4)
    ram = psutil.virtual_memory().percent
    disk = psutil.disk_usage(os.path.expanduser("~")).percent
    return round(cpu), round(ram), round(disk)


FOLDER_NAMES = {"downloads": "Downloads", "documents": "Documents", "pictures": "Pictures",
                "photos": "Pictures", "music": "Music", "videos": "Videos",
                "desktop": "Desktop", "home": ""}


def open_folder(name):
    """Open one of the usual folders in the file manager. Returns (ok, message)."""
    rel = FOLDER_NAMES.get(name, "")
    home = os.path.expanduser("~")
    if rel:
        candidates = [os.path.join(home, rel), os.path.join(home, "OneDrive", rel)]   # OneDrive moves these on Windows
    else:
        candidates = [home]
    path = next((p for p in candidates if os.path.isdir(p)), None)
    if path is None:
        return False, f"I can't find your {name} folder."
    try:
        if IS_WIN:
            os.startfile(path)
        elif IS_MAC:
            _run(["open", path])
        else:
            _run(["xdg-open", path])
    except Exception as ex:
        return False, str(ex)
    return True, ""
