"""NightShift: timer, music, study log, calendar and focus tracker (Windows 10/11)."""
import asyncio
import webbrowser
import math
import random
import struct
import sys
import wave
import calendar
import ctypes
from ctypes import wintypes
import datetime
import io
import json
import os
import re
import threading
import urllib.parse
import urllib.request
import time
import tkinter as tk
from tkinter import filedialog, messagebox

state = {"music": "Nothing playing",
         "art": None, "lyrics": [], "pos": 0.0, "at": 0.0, "playing": False}
LOG_FILE = os.path.join(os.path.expanduser("~"), "study_clock_log.json")


def get_lyrics(title, artist):
    """Time-stamped lyrics from the free LRCLIB service."""
    try:
        query = urllib.parse.urlencode({"track_name": title, "artist_name": artist})
        request = urllib.request.Request("https://lrclib.net/api/search?" + query,
                                         headers={"User-Agent": "StudyClock/1.0"})
        with urllib.request.urlopen(request, timeout=8) as reply:
            results = json.load(reply)
        synced = next((r["syncedLyrics"] for r in results if r.get("syncedLyrics")), "")
        lines = re.findall(r"\[(\d+):(\d+\.?\d*)\](.*)", synced)
        if state["music"].startswith(title):
            state["lyrics"] = [(int(m) * 60 + float(sec), t.strip()) for m, sec, t in lines]
    except Exception:
        pass


async def get_art(info):
    try:
        from winrt.windows.storage.streams import DataReader
        stream = await info.thumbnail.open_read_async()
        reader = DataReader(stream.get_input_stream_at(0))
        await reader.load_async(stream.size)
        data = bytearray(stream.size)
        reader.read_bytes(data)
        return bytes(data)
    except Exception:
        return None


def load(path):
    """Read a save file, falling back to its backup if it is damaged."""
    for name in (path, path + ".bak"):
        try:
            with open(name, encoding="utf-8") as f:
                return json.load(f)
        except OSError:
            pass
        except ValueError:
            os.replace(name, name + ".damaged")  # keep it, don't overwrite it
    raise OSError("no saved data")


def write_json(path, data):
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(data, f)
    if os.path.exists(path):
        os.replace(path, path + ".bak")
    os.replace(path + ".tmp", path)


async def watch():
    try:
        from winrt.windows.media.control import (
            GlobalSystemMediaTransportControlsSessionManager as Media)
    except ImportError:
        state["music"] = "Packages missing (see setup)"
        return

    media = None
    try:
        media = await Media.request_async()
    except Exception as e:
        state["music"] = f"Music unavailable: {e}"
    song = None
    while True:
        if media:
            try:
                session = media.get_current_session()
                if session:
                    info = await session.try_get_media_properties_async()
                    state["music"] = " - ".join(x for x in (info.title, info.artist) if x)
                    if state["music"] != song:
                        song, state["lyrics"] = state["music"], []
                        state["art"] = None
                        threading.Thread(target=get_lyrics, daemon=True,
                                         args=(info.title, info.artist)).start()
                    if not state["art"]:
                        state["art"] = await get_art(info)
                    line = session.get_timeline_properties()
                    playing = int(session.get_playback_info().playback_status) == 4
                    age = time.time() - line.last_updated_time.timestamp() if playing else 0
                    state.update(pos=line.position.total_seconds() + max(0, age),
                                 at=time.time(), playing=playing)
                else:
                    song = None
                    state.update(music="Nothing playing", art=None, lyrics=[])
            except Exception:
                state["music"] = "Couldn't read music"
        await asyncio.sleep(2)


BG, CARD, TEXT, DIM = "#0d0f17", "#171a26", "#f2f3f8", "#7f869f"
BLUE, GREEN = "#8ea1ff", "#7ee0a1"

try:  # stop Windows from stretching (and blurring) the window
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except (AttributeError, OSError):
    pass
root = tk.Tk()
root.title("NightShift")
try:  # works both from source and inside the exe
    root.iconbitmap(default=os.path.join(getattr(sys, "_MEIPASS",
                    os.path.dirname(os.path.abspath(__file__))), "nightshift.ico"))
except tk.TclError:
    pass
root.geometry("1100x700")
root.attributes("-fullscreen", True)  # settings may turn this off below
c = tk.Canvas(root, bg=BG, highlightthickness=0)
c.pack(fill="both", expand=True)

total = remaining = 25 * 60
end_at = None
studied, began = 0.0, None
on_break, study_total, rounds = False, total, 0

try:
    logs = load(LOG_FILE)
except (OSError, ValueError):
    logs = []

label_box = tk.Entry(root, bg=CARD, fg=TEXT, insertbackground=TEXT, relief="flat",
                     justify="center", font=("Segoe UI", 14))
label_box.insert(0, "Math")
label_box.bind("<Return>", lambda e: c.focus_set())
c.bind("<Button-1>", lambda e: c.focus_set())


GOAL_FILE = os.path.join(os.path.expanduser("~"), "study_clock_goal.json")
try:
    goal = int(load(GOAL_FILE))
except (OSError, ValueError, TypeError):
    goal = 120


def set_goal(step):
    global goal
    goal = min(960, max(15, goal + step))
    write_json(GOAL_FILE, goal)


def seconds_of(e):
    return e.get("seconds", e["minutes"] * 60)


def day_seconds(logs, day):
    return sum(seconds_of(e) for e in logs if e["date"] == day)


def write_logs():
    write_json(LOG_FILE, logs)


def delete_entry(i):
    if i < len(logs):
        entry = logs[-1 - i]
        if messagebox.askyesno("Delete session",
                               f'Delete "{entry["label"]}" ({entry["minutes"]} min)?'):
            if entry in logs:
                logs.remove(entry)
                write_logs()


def stop_session():
    save()
    reset()


def count():
    global studied, began
    if began:
        studied += min(time.time(), end_at or time.time()) - began
        began = None


def save():
    global studied
    count()
    seconds = round(studied)  # 3599.9999 is an hour, not 59 minutes
    if seconds >= 60:
        logs.append({"date": time.strftime("%Y-%m-%d"), "time": time.strftime("%H:%M"),
                     "label": label_box.get().strip() or "Study",
                     "minutes": seconds // 60, "seconds": seconds, "goal": goal})
        write_logs()
    studied = 0.0
    clear_pending()


PENDING_FILE = os.path.join(os.path.expanduser("~"), "study_clock_pending.json")


def keep_pending():
    seconds = studied + (time.time() - began if began else 0)
    if seconds >= 60:
        write_json(PENDING_FILE, {
            "date": time.strftime("%Y-%m-%d"), "time": time.strftime("%H:%M"),
            "label": label_box.get().strip() or "Study",
            "minutes": round(seconds) // 60, "seconds": round(seconds), "goal": goal})


def clear_pending():
    for name in (PENDING_FILE, PENDING_FILE + ".bak"):
        if os.path.exists(name):
            os.remove(name)


try:  # recover a session that never got saved
    logs.append(load(PENDING_FILE))
    write_logs()
except OSError:
    pass
clear_pending()


def start_pause(event=None):
    global remaining, end_at, began
    if event and isinstance(root.focus_get(), tk.Entry):
        return
    if end_at:
        count()
        remaining, end_at = max(0, end_at - time.time()), None
    else:
        if remaining <= 0:
            reset()
        began = None if on_break else time.time()
        end_at = time.time() + remaining


def reset(event=None):
    global remaining, end_at
    if event and isinstance(root.focus_get(), tk.Entry):
        return
    global studied, began
    studied, began = 0.0, None
    clear_pending()
    global total, on_break
    if on_break:
        total, on_break = study_total, False
    remaining, end_at = total, None


def change(minutes):
    global total
    save()
    reset()
    now = total // 60
    # Step to the next multiple of 5, so 1 goes to 5 rather than 6.
    new = (now // 5 + 1) * 5 if minutes > 0 else (now - 1) // 5 * 5
    total = min(600, max(1, new)) * 60
    reset()


editing = False
time_box = tk.Entry(root, relief="flat", justify="center")


def set_time():
    global editing
    editing = True
    time_box.delete(0, "end")
    time_box.insert(0, str(total // 60))
    time_box.select_range(0, "end")
    root.after(50, time_box.focus_set)


def finish_time(event=None, keep=True):
    global editing, total
    value = time_box.get().strip()
    editing = False
    c.focus_set()
    if keep and value.isdigit() and 1 <= int(value) <= 600 and int(value) * 60 != total:
        save()
        reset()
        total = int(value) * 60
        reset()
    draw()
    return "break"  # so Esc doesn't also leave full screen


time_box.bind("<Return>", finish_time)
time_box.bind("<Escape>", lambda e: finish_time(keep=False))

shapes = {}


def card_image(w, h, r, color):
    """A rounded, slightly see-through card, drawn large then shrunk to smooth it."""
    key = (w, h, r, color)
    if key not in shapes:
        from PIL import Image, ImageDraw, ImageTk
        rgb = tuple(v // 256 for v in root.winfo_rgb(color))
        im = Image.new("RGBA", (w * 3, h * 3), rgb + (0,))
        ImageDraw.Draw(im).rounded_rectangle(
            (0, 0, w * 3 - 1, h * 3 - 1), min(r, h // 2, w // 2) * 3,
            fill=rgb + (232,), outline=(150, 160, 200, 70), width=3)
        shapes[key] = ImageTk.PhotoImage(im.resize((w, h), Image.LANCZOS))
    return shapes[key]


def ring_image(size, width, part):
    """The timer ring with rounded ends and a soft glow."""
    key = ("ring", size, width, round(part, 3), BLUE, CARD)
    if key not in shapes:
        from PIL import Image, ImageDraw, ImageFilter, ImageTk
        for old in [k for k in shapes if k[0] == "ring"]:
            del shapes[old]
        big, w, pad = size * 2, width * 2, width * 4
        box = (pad, pad, big - pad, big - pad)
        im = Image.new("RGBA", (big, big))
        ImageDraw.Draw(im).ellipse(box, outline=CARD, width=w)
        arc = Image.new("RGBA", (big, big))
        if part > 0:
            d = ImageDraw.Draw(arc)
            d.arc(box, -90, -90 + 360 * part, fill=BLUE, width=w)
            radius = (big - 2 * pad - w) / 2
            for angle in (-90, -90 + 360 * part):
                x = big / 2 + radius * math.cos(math.radians(angle))
                y = big / 2 + radius * math.sin(math.radians(angle))
                d.ellipse((x - w/2, y - w/2, x + w/2, y + w/2), fill=BLUE)
            im.alpha_composite(arc.filter(ImageFilter.GaussianBlur(w * 0.8)))
            im.alpha_composite(arc)
        shapes[key] = ImageTk.PhotoImage(im.resize((size, size), Image.LANCZOS))
    return shapes[key]


def rounded(x1, y1, x2, y2, r, color, tag=""):
    image = card_image(max(2, int(x2 - x1)), max(2, int(y2 - y1)), int(r), color)
    c.create_image(x1, y1, image=image, anchor="nw", tags=tag)


def text(x, y, value, size, color=None, font="Segoe UI", **kw):
    # A negative font size means pixels, so text scales with the window.
    c.create_text(x, y, text=value, fill=color or TEXT, font=(font, -max(10, int(size))), **kw)


bound = set()


def button(x, y, w, h, value, tag, action, color=None, fg=None):
    color, fg = color or CARD, fg or TEXT
    rounded(x-w/2, y-h/2, x+w/2, y+h/2, h/2, color, tag)
    text(x, y, value, h*0.4, fg, "Segoe UI Semibold", tags=tag)
    if tag not in bound:
        bound.add(tag)
        c.tag_bind(tag, "<Button-1>", lambda e: (click(), action(), draw()))


TRACK_FILE = os.path.join(os.path.expanduser("~"), "study_clock_focus.json")
try:
    track = load(TRACK_FILE)
except (OSError, ValueError):
    track = {}

user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
last_tick, ticks = time.time(), 0
show_graph = False


def today_stats():
    return track.setdefault(str(datetime.date.today()), {}).setdefault("study_apps", {})


def current_window():
    """Name of the app in front; for browsers, the tab title."""
    window = user32.GetForegroundWindow()
    if not window:
        return None
    title = ctypes.create_unicode_buffer(300)
    user32.GetWindowTextW(window, title, 300)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
    path = ctypes.create_unicode_buffer(500)
    size = wintypes.DWORD(500)
    process = kernel32.OpenProcess(0x1000, False, pid.value)
    if process:
        kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size))
        kernel32.CloseHandle(process)
    app = os.path.splitext(os.path.basename(path.value))[0].lower() or "other"
    if pid.value == os.getpid():
        return "NightShift"
    if app in ("chrome", "msedge", "firefox", "brave", "opera"):
        return title.value.rsplit(" - ", 1)[0][:40] or app
    return app.title()


def save_track():
    write_json(TRACK_FILE, track)


def watch_focus():
    global last_tick, ticks
    now = time.time()
    passed, last_tick = min(now - last_tick, 2), now
    if not end_at or on_break:
        return
    name = current_window()
    if name:
        apps = today_stats()
        apps[name] = apps.get(name, 0) + passed
    ticks += 1
    if ticks % 30 == 0:
        save_track()


def duration(seconds):
    m = int(seconds // 60)
    return f"{m // 60}h {m % 60}m" if m >= 60 else f"{m}m"


def streak():
    totals, goals = {}, {}
    for e in logs:
        totals[e["date"]] = totals.get(e["date"], 0) + seconds_of(e)
        goals[e["date"]] = e.get("goal", goal)
    goals[str(datetime.date.today())] = goal
    days = {d for d, m in totals.items() if m >= goals[d] * 60}
    day, count_days = datetime.date.today(), 0
    if str(day) not in days:
        day -= datetime.timedelta(days=1)
    while str(day) in days:
        count_days, day = count_days + 1, day - datetime.timedelta(days=1)
    return count_days


def toggle_graph():
    global show_graph
    show_graph = not show_graph


def draw_graph(W, H, u):
    label_box.place_forget()
    day = today_stats()
    text(W*0.06, H*0.09, "Your focus today", 46*u, anchor="w")
    text(W*0.06, H*0.16, f'Time in apps while studying: {duration(sum(day.values()))}    '
         f'{streak()} day streak', 24*u, DIM, anchor="w")
    button(W*0.90, H*0.09, 140*u, 52*u, "Back", "back", toggle_graph)
    text(W*0.06, H*0.24, "TOP APPS AND TABS", 18*u, BLUE, anchor="w")
    top = sorted(day.items(), key=lambda a: a[1], reverse=True)[:8]
    most = max([v for _, v in top] or [1])
    for i, (name, seconds) in enumerate(top):
        y = H*0.30 + i*H*0.078
        text(W*0.06, y, name[:30], 18*u, anchor="w")
        rounded(W*0.25, y-11*u, W*0.25 + max(24*u, W*0.22*seconds/most), y+11*u, 11*u, BLUE)
        text(W*0.49, y, duration(seconds), 16*u, DIM, anchor="w")
    text(W*0.64, H*0.24, "STUDY MINUTES, LAST 7 DAYS", 18*u, GREEN, anchor="w")
    days = [datetime.date.today() - datetime.timedelta(days=n) for n in range(6, -1, -1)]
    mins = [day_seconds(logs, str(d)) // 60 for d in days]
    for i, (d, m) in enumerate(zip(days, mins)):
        x = W*0.66 + i*W*0.045
        height = H*0.50 * m / max(mins + [goal])
        c.create_rectangle(x-18*u, H*0.82-height, x+18*u, H*0.82, fill=GREEN, width=0)
        text(x, H*0.82-height-16*u, str(m), 15*u, DIM)
        text(x, H*0.855, d.strftime("%a"), 16*u, DIM)


THEMES = {  # background, card, text, dim, accent, second accent
    "Midnight": ("#0d0f17", "#171a26", "#f2f3f8", "#7f869f", "#8ea1ff", "#7ee0a1"),
    "Forest": ("#0e1712", "#18261e", "#eef5ee", "#86a091", "#8fd694", "#e6c36a"),
    "Sunset": ("#1c1017", "#2c1a24", "#fdf0ec", "#b48c96", "#ff8f70", "#ffc978"),
    "Light": ("#f4f2ee", "#ffffff", "#1d1f27", "#474b57", "#3348b8", "#12603a"),
}
SETTINGS_FILE = os.path.join(os.path.expanduser("~"), "study_clock_settings.json")
options = {"theme": "Midnight", "lyrics": True, "sound": True,
           "24-hour clock": True, "lyrics view timer": False, "full screen": True, "click sounds": True,
           "wallpaper": True, "credit": True, "auto break": True, "discord status": True, "wallpaper file": "", "click file": "",
           "moving wallpaper": False, "lyric size": 1.0, "short break": 5, "long break": 15}
try:
    options.update(load(SETTINGS_FILE))
except (OSError, ValueError):
    pass
show_settings = False


def toggle_fullscreen():
    on = not options["full screen"]
    root.attributes("-fullscreen", on)
    set_option("full screen", on)


def apply_settings():
    global BG, CARD, TEXT, DIM, BLUE, GREEN
    BG, CARD, TEXT, DIM, BLUE, GREEN = THEMES.get(options["theme"], THEMES["Midnight"])
    c.config(bg=BG)
    label_box.config(bg=CARD, fg=TEXT, insertbackground=TEXT)


def set_option(key, value):
    options[key] = value
    write_json(SETTINGS_FILE, options)
    apply_settings()


def toggle_settings():
    global show_settings
    show_settings = not show_settings


def pill(x, y, w, value, tag, action, chosen=False):
    """A small settings button, highlighted when it is the current choice."""
    button(x, y, w, 40 * ui["u"], value, tag, action,
           BLUE if chosen else BG, BG if chosen else TEXT)


def switch(right, y, key, u):
    """An on/off switch whose right edge is at `right`."""
    on, tag = options[key], "opt_" + key.replace(" ", "_")
    rounded(right - 76*u, y - 19*u, right, y + 19*u, 19*u, GREEN if on else BG, tag)
    knob = right - (19 if on else 57)*u
    c.create_oval(knob - 13*u, y - 13*u, knob + 13*u, y + 13*u,
                  fill=BG if on else DIM, width=0, tags=tag)
    text(right - 90*u, y, "On" if on else "Off", 18*u, TEXT if on else DIM,
         anchor="e", tags=tag)
    if tag not in bound:
        bound.add(tag)
        action = (toggle_fullscreen if key == "full screen"
                  else lambda: set_option(key, not options[key]))
        c.tag_bind(tag, "<Button-1>", lambda e: (click(), action(), draw()))


def stepper(right, y, key, u):
    tag = key.replace(" ", "_")
    for dx, step, symbol in ((190, -1, "-"), (25, 1, "+")):
        pill(right - dx*u, y, 50*u, symbol, f"{tag}{step}",
             lambda step=step: set_option(key, min(60, max(1, options[key] + step))))
    text(right - 107*u, y, f"{options[key]} min", 21*u)


def choices(right, y, items, width, u):
    """A row of buttons ending at `right`. Each item: (label, tag, chosen, action)."""
    x = right - len(items)*width*u - (len(items) - 1)*6*u + width*u/2
    for label, tag, chosen, action in items:
        pill(x, y, width*u, label, tag, action, chosen)
        x += (width + 6)*u


def draw_control(key, right, y, u):
    if key == "theme":
        choices(right, y, [(n, f"theme_{n}", options["theme"] == n,
                            lambda n=n: set_option("theme", n)) for n in THEMES], 88, u)
    elif key in ("short break", "long break"):
        stepper(right, y, key, u)
    elif key == "24-hour clock":
        choices(right, y, [(label, f"clock_{label}", options[key] == value,
                            lambda value=value: set_option(key, value))
                           for label, value in (("12-hour", False), ("24-hour", True))], 110, u)
    elif key == "lyrics view timer":
        choices(right, y, [(label, f"corner_{label}", options[key] == value,
                            lambda value=value: set_option(key, value))
                           for label, value in (("Clock", False), ("Timer", True))], 110, u)
    elif key == "wallpaper file":
        choices(right, y, [
            ("Choose", "pickwall", False,
             lambda: choose("wallpaper file", "*.png *.jpg *.jpeg *.gif *.webp")),
            ("Demo", "demowall", False, lambda: set_option("wallpaper file", "")),
            ("Get more", "getwall", False,
             lambda: webbrowser.open("https://alphacoders.com/"))], 108, u)
    elif key == "click file":
        choices(right, y, [
            ("Choose", "picksound", False, lambda: choose("click file", "*.wav")),
            ("Default", "defaultsound", False, lambda: set_option("click file", ""))], 110, u)
    else:
        switch(right, y, key, u)


# Four cards of four rows each: (title, ((setting, label, explanation), ...))
SETTINGS = (
    ("GENERAL", (
        ("full screen", "Full screen", "Press F11 to switch any time"),
        ("24-hour clock", "Clock style", "How the time is shown"),
        ("discord status", "Discord status", "Show when you are studying"),
        ("credit", "Creator credit", "The link in the bottom corner"))),
    ("LOOK", (
        ("theme", "Theme", "App colors"),
        ("wallpaper", "Wallpaper", "Picture behind the app"),
        ("moving wallpaper", "Animation", "Let the wallpaper move"),
        ("wallpaper file", "Picture", "Use your own image or GIF"))),
    ("TIMER", (
        ("auto break", "Auto breaks", "Start a break after each session"),
        ("short break", "Short break", "After most sessions"),
        ("long break", "Long break", "After every 4th session"),
        ("sound", "Alarm sound", "Beep when time is up"))),
    ("SOUND AND MUSIC", (
        ("click sounds", "Button clicks", "Play a sound when you click"),
        ("click file", "Click sound", "Use your own .wav file"),
        ("lyrics", "Lyrics", "Show words for the current song"),
        ("lyrics view timer", "Lyrics view corner", "What to show in the corner"))),
)
ui = {"u": 1.0}


def draw_settings(W, H, u):
    label_box.place_forget()
    ui["u"] = u
    card_w, card_h, gap = 730*u, 372*u, 20*u
    left = W/2 - card_w - gap/2
    top = (H - 2*card_h - gap)/2 + 40*u
    head = top - 46*u
    text(left, head, "Settings", 46*u, anchor="w")
    text(left + 215*u, head + 8*u, "NightShift 1.2", 16*u, DIM, anchor="w")
    button(W/2 + card_w + gap/2 - 75*u, head, 150*u, 52*u, "Done", "setback",
           toggle_settings, BLUE, BG)

    for n, (title, rows) in enumerate(SETTINGS):
        x = left + (n % 2)*(card_w + gap)
        y = top + (n // 2)*(card_h + gap)
        rounded(x, y, x + card_w, y + card_h, 30*u, CARD)
        text(x + 28*u, y + 32*u, title, 18*u, GREEN if n % 2 else BLUE,
             "Segoe UI Semibold", anchor="w")
        for i, (key, label, note) in enumerate(rows):
            row = y + (96 + 76*i)*u
            text(x + 28*u, row - 12*u, label, 22*u, anchor="w")
            text(x + 28*u, row + 16*u, note, 16*u, DIM, anchor="w")
            draw_control(key, x + card_w - 28*u, row, u)


apply_settings()
root.attributes("-fullscreen", options["full screen"])
# Paste your Discord Application ID between the quotes to show your status.
DISCORD_APP_ID = "1586703794908168244"


def discord_send(pipe, op, data):
    """Send one message to Discord and return its reply."""
    body = json.dumps(data).encode()
    pipe.write(struct.pack("<II", op, len(body)) + body)

    def read(size):
        chunk = b""
        while len(chunk) < size:
            part = pipe.read(size - len(chunk))
            if not part:
                raise OSError("Discord closed the connection")
            chunk += part
        return chunk

    code, size = struct.unpack("<II", read(8))
    reply = json.loads(read(size))
    if code == 2 or reply.get("evt") == "ERROR":
        raise OSError(f"Discord said: {reply}")
    return reply


def discord_status():
    while True:  # reconnects if Discord starts late or restarts
        for n in range(10):
            if not options["discord status"]:
                break
            try:
                with open(rf"\\.\pipe\discord-ipc-{n}", "r+b", buffering=0) as pipe:
                    discord_send(pipe, 0, {"v": 1, "client_id": DISCORD_APP_ID})
                    while options["discord status"]:  # closing the pipe clears it
                        state_text = ("Studying" if end_at and not on_break
                                      else "Taking a break")
                        discord_send(pipe, 1, {
                            "cmd": "SET_ACTIVITY", "nonce": str(time.time()),
                            "args": {"pid": os.getpid(),
                                     "activity": {"details": state_text}}})
                        for _ in range(15):
                            if options["discord status"]:
                                time.sleep(1)
            except FileNotFoundError:
                pass
            except Exception as e:
                print("Discord status unavailable:", e)
        time.sleep(5)


show_calendar = False
today = datetime.date.today()
month, picked = today.replace(day=1), str(today)


def toggle_calendar():
    global show_calendar
    show_calendar = not show_calendar


def move_month(step):
    global month
    month = (month + datetime.timedelta(days=31 if step > 0 else -1)).replace(day=1)


def pick(day):
    global picked
    picked = str(month.replace(day=day))


def draw_calendar(W, H, u):
    label_box.place_forget()
    text(W*0.34, H*0.09, month.strftime("%B %Y"), 46*u)
    button(W*0.10, H*0.09, 60*u, 52*u, "<", "prev", lambda: move_month(-1))
    button(W*0.58, H*0.09, 60*u, 52*u, ">", "next", lambda: move_month(1))
    button(W*0.90, H*0.09, 140*u, 52*u, "Back", "calback", toggle_calendar)
    for i, name in enumerate(("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")):
        text(W*(0.07 + 0.09*i), H*0.19, name, 18*u, DIM)
    for row, week in enumerate(calendar.monthcalendar(month.year, month.month)):
        for col, day in enumerate(week):
            if not day:
                continue
            date = str(month.replace(day=day))
            entries = [e for e in logs if e["date"] == date]
            mins = sum(seconds_of(e) for e in entries) // 60
            hit = entries and mins >= entries[-1].get("goal", goal)
            x, y = W*(0.07 + 0.09*col), H*(0.27 + 0.12*row)
            color = GREEN if hit else BLUE if date == picked else CARD
            fg = BG if hit or date == picked else TEXT
            tag = f"day{day}"
            rounded(x-W*0.04, y-H*0.05, x+W*0.04, y+H*0.05, 20*u, color, tag)
            text(x, y-16*u, str(day), 22*u, fg, tags=tag)
            if any(ev["date"] == date for ev in events):
                text(x+W*0.027, y-H*0.028, "\u25cf", 16*u, fg if hit else GREEN, tags=tag)
            if mins:
                text(x, y+20*u, f"{mins}m", 16*u, fg, tags=tag)
            if tag not in bound:
                bound.add(tag)
                c.tag_bind(tag, "<Button-1>", lambda e, d=day: (click(), pick(d), draw()))
    text(W*0.70, H*0.19, picked, 24*u, BLUE, anchor="w")
    text(W*0.70, H*0.25, "EVENTS", 18*u, GREEN, anchor="w")
    event_box.config(bg=CARD, fg=TEXT, insertbackground=TEXT)
    event_box.place(x=W*0.70, y=H*0.30, anchor="w", width=W*0.18, height=40*u)
    button(W*0.92, H*0.30, 90*u, 40*u, "Add", "addev", add_event, BLUE, BG)
    for i, ev in enumerate([e for e in events if e["date"] == picked][:5]):
        y = H*0.37 + 36*u*i
        text(W*0.70, y, ev["title"][:28], 18*u, anchor="w")
        button(W*0.94, y, 30*u, 28*u, "X", f"ev{i}", lambda i=i: delete_event(i), CARD, DIM)
    text(W*0.70, H*0.60, "STUDY SESSIONS", 18*u, BLUE, anchor="w")
    chosen = [e for e in logs if e["date"] == picked]
    for i, e in enumerate(chosen[-8:]):
        text(W*0.70, H*0.65 + 34*u*i,
             f'{e["time"]}  {e["label"][:18]}  {e["minutes"]}m', 18*u, anchor="w")
    if not chosen:
        text(W*0.70, H*0.65, "No sessions", 18*u, DIM, anchor="w")
    text(W*0.34, H*0.96, "Green days reached the goal", 16*u, DIM)


CLICK_FILE = os.path.join(os.path.expanduser("~"), "study_clock_click.wav")
with wave.open(CLICK_FILE, "wb") as sound:  # a short, soft click
    sound.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
    sound.writeframes(b"".join(struct.pack(
        "<h", int(9000 * math.sin(i * 0.35) * math.exp(-i / 90))) for i in range(600)))


def click():
    if not options["click sounds"]:
        return
    try:
        import winsound
        winsound.PlaySound(options["click file"] or CLICK_FILE,
                           winsound.SND_FILENAME | winsound.SND_ASYNC)
    except Exception:
        pass


def choose(key, kinds):
    path = filedialog.askopenfilename(parent=root, filetypes=[("Files", kinds)])
    if path:
        set_option(key, path)
        if key == "wallpaper file":
            set_option("wallpaper", True)


wall = {"key": None, "frames": [], "i": 0}


def demo_frames(W, H):
    """Built-in live wallpaper: a pixel night sky with twinkling stars."""
    from PIL import Image, ImageDraw
    rng = random.Random(7)
    stars = [(rng.randrange(240), rng.randrange(135), rng.random() * 6) for _ in range(90)]
    frames = []
    for f in range(12):
        im = Image.new("RGB", (240, 135), "#10142e")
        d = ImageDraw.Draw(im)
        for x, y, phase in stars:
            glow = int(150 + 105 * math.sin(phase + f * math.pi / 6))
            d.point((x, y), fill=(glow, glow, 255))
        d.ellipse((200, 12, 218, 30), fill="#fff2bd")
        d.polygon([(0, 135), (0, 112), (50, 95), (110, 118), (170, 100), (240, 120),
                   (240, 135)], fill="#1d2a4a")
        frames.append(im.resize((W, H), Image.NEAREST))
    return frames


def wall_shade(theme):
    """How strongly the wallpaper is tinted with the theme's background."""
    return 0.88 if theme == "Light" else 0.4


def load_wallpaper(W, H):
    from PIL import Image, ImageOps, ImageSequence, ImageTk
    path = options["wallpaper file"]
    try:
        if not path:
            raw = demo_frames(W, H)
        else:
            with Image.open(path) as source:
                raw = []
                for frame in ImageSequence.Iterator(source):
                    raw.append(ImageOps.fit(frame.convert("RGB"), (W, H)))
                    if len(raw) == 20:  # keeps memory use reasonable
                        break
    except Exception:
        raw = demo_frames(W, H)
    shade = Image.new("RGB", (W, H), BG)  # tint so the text stays readable
    return [ImageTk.PhotoImage(Image.blend(im, shade, wall_shade(options["theme"]))) for im in raw]


def update_wallpaper(W, H):
    key = (W, H, options["wallpaper"], options["wallpaper file"], options["theme"])
    if key == wall["key"] or W < 100:
        return
    wall.update(key=key, frames=[], i=0)
    c.delete("wall")
    if options["wallpaper"]:
        try:
            wall["frames"] = load_wallpaper(W, H)
            c.create_image(0, 0, image=wall["frames"][0], anchor="nw", tags="wall")
        except Exception as e:
            print("Wallpaper unavailable:", e)


def animate():
    if (options["moving wallpaper"] and not show_music
            and len(wall["frames"]) > 1 and root.state() != "iconic"):
        wall["i"] = (wall["i"] + 1) % len(wall["frames"])
        c.itemconfig("wall", image=wall["frames"][wall["i"]])
    root.after(200, animate)


EVENTS_FILE = os.path.join(os.path.expanduser("~"), "study_clock_events.json")
try:
    events = load(EVENTS_FILE)
except (OSError, ValueError):
    events = []
event_box = tk.Entry(root, relief="flat", font=("Segoe UI", 13))


def save_events():
    write_json(EVENTS_FILE, events)


def add_event(e=None):
    title = event_box.get().strip()
    if title:
        events.append({"date": picked, "title": title, "reminded": ""})
        save_events()
        event_box.delete(0, "end")
        c.focus_set()
        draw()


def delete_event(i):
    chosen = [e for e in events if e["date"] == picked]
    if i < len(chosen) and messagebox.askyesno("Delete event", f'Delete "{chosen[i]["title"]}"?'):
        events.remove(chosen[i])
        save_events()


event_box.bind("<Return>", add_event)


def days_left(event):
    return (datetime.date.fromisoformat(event["date"]) - datetime.date.today()).days


def when(n):
    return "today" if n == 0 else "tomorrow" if n == 1 else f"in {n} days"


def remind():
    """One popup a day for events 7, 3, 1 and 0 days away."""
    now = str(datetime.date.today())
    due = [e for e in events if days_left(e) in (7, 3, 1, 0) and e["reminded"] != now]
    if due:
        for e in due:
            e["reminded"] = now
        save_events()
        if options["sound"]:
            root.bell()
        messagebox.showinfo("NightShift reminder", "\n".join(
            f'{e["title"]}: {when(days_left(e))}' for e in due))
    root.after(60000, remind)


art_cache = {}
show_music = False
music = {"key": None, "bg": None, "art": None, "line": None, "since": 0.0}


def lyric_window(lines, now):
    """Previous, current and next lyric, plus seconds since the current began."""
    i = sum(1 for start, _ in lines if start <= now) - 1
    get = lambda j: lines[j][1] if 0 <= j < len(lines) else ""
    return get(i - 1), get(i) if i >= 0 else "", get(i + 1), now - lines[i][0] if i >= 0 else 0.0


def screen_key(now):
    """What the lyrics on screen depend on. Redraw only when this changes."""
    at = state["pos"] + (now - state["at"] if state["playing"] else 0)
    return state["music"], state["art"] is None, lyric_window(state["lyrics"], at)[1]


shown = {"key": None}


def follow_lyrics():
    key = screen_key(time.time())
    if key != shown["key"] and root.state() != "iconic":
        shown["key"] = key
        draw()
    root.after(100, follow_lyrics)


def toggle_music():
    global show_music
    show_music = not show_music


def change_size(step):
    set_option("lyric size", round(min(1.5, max(0.7, options["lyric size"] + step)), 1))


def corner_time(now, left):
    """Top corner of the lyrics view: the time of day, or the timer."""
    if options["lyrics view timer"]:
        s = max(0, int(left + 0.999))
        return f"{s // 60:02d}:{s % 60:02d}"
    pattern = "%H:%M" if options["24-hour clock"] else "%I:%M %p"
    return time.strftime(pattern, time.localtime(now))


def draw_music(W, H, u):
    from PIL import Image, ImageFilter, ImageTk
    label_box.place_forget()
    size = int(420 * u)
    if music["key"] != (state["art"], W, H):
        music.update(key=(state["art"], W, H), art=None)
        try:
            cover = Image.open(io.BytesIO(state["art"])).convert("RGB")
            music["art"] = ImageTk.PhotoImage(cover.resize((size, size), Image.LANCZOS))
        except Exception:
            cover = Image.new("RGB", (64, 64), "#24203a")
        back = cover.resize((64, 64)).filter(ImageFilter.GaussianBlur(6)).resize((W, H))
        music["bg"] = ImageTk.PhotoImage(Image.blend(back, Image.new("RGB", back.size), 0.55))
    t = time.time()
    c.create_image(0, 0, image=music["bg"], anchor="nw")
    if music["art"]:
        c.create_image(W*0.25, H*0.45, image=music["art"])
    text(W*0.25, H*0.77, state["music"][:80], 30*u, "#ffffff", width=W*0.4, justify="center")

    now = state["pos"] + (t - state["at"] if state["playing"] else 0)
    before, line, after, _ = lyric_window(state["lyrics"] if options["lyrics"] else [], now)
    for value, y, pts, colour in ((before, 0.25, 26, "#9a9aa8"), (line, 0.47, 46, "#ffffff"),
                                  (after, 0.72, 26, "#9a9aa8")):
        text(W*0.72, H*y, value, pts*u*options["lyric size"], colour, "Segoe UI Semibold",
             width=W*0.45, justify="center")
    if options["lyrics"] and not state["lyrics"]:
        text(W*0.72, H*0.47, "No synced lyrics", 30*u, "#ffffff")
    left = end_at - t if end_at else remaining
    text(W*0.04, H*0.07, corner_time(t, left), 40*u, "#ffffff", anchor="w")
    button(W*0.92, H*0.07, 140*u, 46*u, "Close", "musicclose", toggle_music)
    button(W*0.90, H*0.92, 70*u, 46*u, "A-", "smaller", lambda: change_size(-0.1))
    button(W*0.95, H*0.92, 70*u, 46*u, "A+", "bigger", lambda: change_size(0.1))



def draw():
    W, H = c.winfo_width(), c.winfo_height()
    if W < 100 or H < 100:  # window not laid out yet
        return
    u = min(W / 1600, H / 900)
    c.addtag_all("old")
    c.dtag("wall", "old")
    c.delete("old")
    update_wallpaper(W, H)
    if len(shapes) > 300:
        shapes.clear()
    if editing and not (show_calendar or show_settings or show_graph):
        time_box.config(bg=CARD, fg=TEXT, insertbackground=TEXT,
                        font=("Segoe UI Light", -int(100*u)))
        time_box.place(x=W*0.32, y=H*0.52 - 15*u, anchor="center", width=300*u)
    else:
        time_box.place_forget()
    if not show_calendar:
        event_box.place_forget()
    c.tag_lower("wall")
    if show_music:
        time_box.place_forget()
        draw_music(W, H, u)
        return
    if show_graph:
        draw_graph(W, H, u)
        return
    if show_settings:
        draw_settings(W, H, u)
        return
    if show_calendar:
        draw_calendar(W, H, u)
        return

    text(W*0.05, H*0.09, time.strftime("%H:%M" if options["24-hour clock"] else "%I:%M %p"), 90*u, font="Segoe UI Light", anchor="w")
    text(W*0.05, H*0.17, time.strftime("%A, %d %B"), 24*u, DIM, anchor="w")

    x, y, r = W*0.32, H*0.52, 220*u
    left = end_at - time.time() if end_at else remaining
    part = max(0, min(1, left / total))
    c.create_image(x, y, image=ring_image(int(2*r + 80*u), max(4, int(18*u)), part))
    s = int(left + 0.999)
    text(x, y-15*u, f"{s // 60:02d}:{s % 60:02d}", 130*u, font="Segoe UI Light", tags="settime", state="hidden" if editing else "normal")
    if "settime" not in bound:
        bound.add("settime")
        c.tag_bind("settime", "<Button-1>", lambda e: (click(), set_time(), draw()))
    if not end_at:
        text(x, y+135*u, "Enter to save, Esc to cancel" if editing else "click the time to change it", 15*u, DIM)
    status = "BREAK" if on_break else "FOCUS" if end_at else "TIME'S UP" if left <= 0 else "READY"
    text(x, y+95*u, status, 22*u, DIM, "Segoe UI Semibold")

    by = y + r + 70*u
    button(x-210*u, by, 90*u, 60*u, "- 5", "less", lambda: change(-5))
    button(x-70*u, by, 160*u, 60*u, "Pause" if end_at else "Start", "go",
           start_pause, BLUE, BG)
    button(x+85*u, by, 120*u, 60*u, "Reset", "reset", reset)
    button(x+210*u, by, 90*u, 60*u, "+ 5", "more", lambda: change(5))

    button(x, by+70*u, 260*u, 52*u, "Stop & save", "stop", stop_session, GREEN, BG)

    x1, x2 = W*0.58, W*0.95
    for top, bottom, title, color in ((0.05, 0.40, "NOW PLAYING", GREEN),
                                      (0.43, 0.62, "FOCUS", BLUE),
                                      (0.64, 0.94, "STUDY LOG", BLUE)):
        rounded(x1, H*top, x2, H*bottom, 30*u, CARD)
        text(x1+30*u, H*top+32*u, title, 18*u, color, "Segoe UI Semibold", anchor="w")

    button(x2-90*u, H*0.05+32*u, 130*u, 34*u, "Lyrics view", "musicbtn", toggle_music, BG)

    size = max(40, int(150*u))
    if state["art"] != art_cache.get("data") or size != art_cache.get("size"):
        art_cache.update(data=state["art"], size=size, image=None)
        try:
            from PIL import Image, ImageTk
            picture = Image.open(io.BytesIO(state["art"])).resize((size, size))
            art_cache["image"] = ImageTk.PhotoImage(picture)
        except Exception:
            pass
    tx = x1 + 30*u
    if art_cache["image"]:
        c.create_image(tx, H*0.05+60*u, image=art_cache["image"], anchor="nw")
        tx += size + 20*u
    text(tx, H*0.05+65*u, state["music"][:80], 24*u, anchor="nw", width=x2-tx-20*u)
    now = state["pos"] + (time.time() - state["at"] if state["playing"] else 0)
    words = [t for start, t in state["lyrics"] if start <= now]
    lyric = words[-1] if words else ("" if state["lyrics"] else "No synced lyrics")
    lyric = lyric if options["lyrics"] else ""
    text((x1+x2)/2, H*0.40-50*u, lyric, 24*u, GREEN, width=x2-x1-60*u, justify="center")

    running = studied + (time.time() - began if began else 0)
    done = (day_seconds(logs, str(datetime.date.today())) + round(running)) // 60
    for i, (value, name) in enumerate(((duration(done * 60), "studied today"),
                                       (f"{min(100, done * 100 // goal)}%", "of goal"),
                                       (f"{streak()} days", "goal streak"))):
        x3 = x1 + (x2-x1) * (i + 0.5) / 3
        text(x3, H*0.525, value, 34*u, font="Segoe UI Light")
        text(x3, H*0.575, name, 16*u, DIM)
    button(x2-90*u, H*0.43+32*u, 130*u, 34*u, "View graph", "graph", toggle_graph, BG)

    today = day_seconds(logs, time.strftime("%Y-%m-%d")) // 60
    top = H*0.64
    text(x2-130*u, top+32*u, f"Today: {today} / {goal} min", 18*u,
         GREEN if today >= goal else DIM, anchor="e")
    button(x2-85*u, top+32*u, 40*u, 32*u, "-", "goaldown", lambda: set_goal(-15), BG)
    button(x2-40*u, top+32*u, 40*u, 32*u, "+", "goalup", lambda: set_goal(15), BG)
    start, end = x1+30*u, x2-30*u
    c.create_rectangle(start, top+58*u, end, top+66*u, fill=BG, width=0)
    c.create_rectangle(start, top+58*u, start+(end-start)*min(1, today/goal), top+66*u,
                       fill=GREEN, width=0)
    for i, e in enumerate(reversed(logs[-5:])):
        row = top + (92 + 34*i)*u
        text(start, row, e["label"][:22], 18*u, anchor="w")
        text(end-50*u, row, f'{e["date"][5:]} {e["time"]}   {e["minutes"]} min',
             18*u, DIM, anchor="e")
        button(end-14*u, row, 30*u, 28*u, "X", f"del{i}",
               lambda i=i: delete_entry(i), BG, DIM)

    text(W*0.32, H*0.12, "Studying:", 18*u, DIM)
    label_box.place(x=W*0.32, y=H*0.17, anchor="center", width=220*u)

    button(W*0.50, H*0.08, 140*u, 46*u, "Settings", "settings", toggle_settings)
    button(W*0.41, H*0.08, 140*u, 46*u, "Calendar", "calendar", toggle_calendar)
    coming = sorted((e for e in events if days_left(e) >= 0), key=lambda e: e["date"])
    if coming:
        text(W*0.05, H*0.23, f'{coming[0]["title"][:24]}: {when(days_left(coming[0]))}',
             22*u, GREEN, anchor="w")
    if options["credit"]:
        text(W*0.985, H*0.975, "by levantp \u2197", 16*u, BLUE, anchor="e", tags="credit")
        if "credit" not in bound:
            bound.add("credit")
            c.tag_bind("credit", "<Button-1>", lambda e: (
                click(), webbrowser.open("https://github.com/levantp")))
    text(W/2, H*0.965, "Space: start/pause    R: reset    F11: full screen    Esc: window",
         16*u, DIM)


last_beat, last_backup = time.time(), 0.0


def tick():
    global remaining, end_at, studied, began, last_beat, last_backup
    now = time.time()
    if end_at and now - last_beat > 60:  # the computer was asleep: pause
        if began:
            studied += max(0, min(last_beat, end_at) - began)
            began = None
        remaining, end_at = max(0, end_at - last_beat), None
    last_beat = now
    if began and now - last_backup > 30:
        keep_pending()
        last_backup = now
    if end_at and time.time() >= end_at:
        save()
        remaining, end_at = 0, None
        if options["sound"]:
            root.bell()
        root.deiconify()
        global total, on_break, study_total, rounds
        if on_break:
            reset()
        elif options["auto break"]:
            rounds += 1
            study_total, on_break = total, True
            total = remaining = options["long break" if rounds % 4 == 0 else "short break"] * 60
            end_at = time.time() + total
    watch_focus()
    if root.state() != "iconic":  # don't draw while minimized
        draw()
    root.after(1000, tick)


root.bind("<space>", start_pause)
root.bind("r", reset)
root.bind("<F11>", lambda e: toggle_fullscreen())
root.bind("m", lambda e: None if isinstance(root.focus_get(), tk.Entry) else toggle_music())
root.bind("<Escape>", lambda e: toggle_music() if show_music else root.attributes("-fullscreen") and toggle_fullscreen())

def close():
    save()
    save_track()
    root.destroy()


root.protocol("WM_DELETE_WINDOW", close)
root.bind("<Alt-F4>", lambda e: close())
root.bind("<KeyRelease>", lambda e: draw())
threading.Thread(target=lambda: asyncio.run(watch()), daemon=True).start()
if DISCORD_APP_ID:
    threading.Thread(target=discord_status, daemon=True).start()
tick()
animate()
follow_lyrics()
root.after(2000, remind)
root.mainloop()
