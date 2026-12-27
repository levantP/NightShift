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
from tkinter import filedialog, messagebox, simpledialog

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

root = tk.Tk()
root.title("NightShift")
try:  # works both from source and inside the exe
    root.iconbitmap(default=os.path.join(getattr(sys, "_MEIPASS",
                    os.path.dirname(os.path.abspath(__file__))), "nightshift.ico"))
except tk.TclError:
    pass
root.geometry("1100x700")
root.attributes("-fullscreen", True)
c = tk.Canvas(root, bg=BG, highlightthickness=0)
c.pack(fill="both", expand=True)

total = remaining = 25 * 60
end_at = None
studied, began = 0.0, None
on_break, study_total, rounds = False, total, 0

try:
    with open(LOG_FILE, encoding="utf-8") as f:
        logs = json.load(f)
except (OSError, ValueError):
    logs = []

label_box = tk.Entry(root, bg=CARD, fg=TEXT, insertbackground=TEXT, relief="flat",
                     justify="center", font=("Segoe UI", 14))
label_box.insert(0, "Math")
label_box.bind("<Return>", lambda e: c.focus_set())
c.bind("<Button-1>", lambda e: c.focus_set())


GOAL_FILE = os.path.join(os.path.expanduser("~"), "study_clock_goal.json")
try:
    with open(GOAL_FILE, encoding="utf-8") as f:
        goal = int(json.load(f))
except (OSError, ValueError, TypeError):
    goal = 120


def set_goal(step):
    global goal
    goal = min(960, max(15, goal + step))
    with open(GOAL_FILE, "w", encoding="utf-8") as f:
        json.dump(goal, f)


def write_logs():
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(logs, f)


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
    if studied >= 60:
        logs.append({"date": time.strftime("%Y-%m-%d"), "time": time.strftime("%H:%M"),
                     "label": label_box.get().strip() or "Study",
                     "minutes": int(studied // 60), "goal": goal})
        write_logs()
    studied = 0.0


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


def set_time():
    global total
    value = simpledialog.askinteger("Set timer", "How many minutes? (1-600)", parent=root,
                                    initialvalue=total // 60, minvalue=1, maxvalue=600)
    if value:
        save()
        reset()
        total = value * 60
        reset()


def rounded(x1, y1, x2, y2, r, color, tag=""):
    pts = [x1+r, y1, x2-r, y1, x2, y1, x2, y1+r, x2, y2-r, x2, y2, x2-r, y2,
           x1+r, y2, x1, y2, x1, y2-r, x1, y1+r, x1, y1]
    c.create_polygon(pts, smooth=True, fill=color, tags=tag)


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
    with open(TRACK_FILE, encoding="utf-8") as f:
        track = json.load(f)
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
    with open(TRACK_FILE, "w", encoding="utf-8") as f:
        json.dump(track, f)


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
        totals[e["date"]] = totals.get(e["date"], 0) + e["minutes"]
        goals[e["date"]] = e.get("goal", goal)
    goals[str(datetime.date.today())] = goal
    days = {d for d, m in totals.items() if m >= goals[d]}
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
    mins = [sum(e["minutes"] for e in logs if e["date"] == str(d)) for d in days]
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
    "Light": ("#f4f2ee", "#ffffff", "#1d1f27", "#72757f", "#4c63d9", "#218a58"),
}
SETTINGS_FILE = os.path.join(os.path.expanduser("~"), "study_clock_settings.json")
options = {"theme": "Midnight", "lyrics": True, "sound": True,
           "24-hour clock": True, "always on top": False, "click sounds": True,
           "wallpaper": True, "credit": True, "auto break": True, "wallpaper file": "", "click file": ""}
try:
    with open(SETTINGS_FILE, encoding="utf-8") as f:
        options.update(json.load(f))
except (OSError, ValueError):
    pass
show_settings = False


def apply_settings():
    global BG, CARD, TEXT, DIM, BLUE, GREEN
    BG, CARD, TEXT, DIM, BLUE, GREEN = THEMES.get(options["theme"], THEMES["Midnight"])
    c.config(bg=BG)
    label_box.config(bg=CARD, fg=TEXT, insertbackground=TEXT)
    root.attributes("-topmost", options["always on top"])


def set_option(key, value):
    options[key] = value
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(options, f)
    apply_settings()


def toggle_settings():
    global show_settings
    show_settings = not show_settings


def draw_settings(W, H, u):
    label_box.place_forget()
    text(W/2, H*0.12, "Settings", 46*u)
    for i, name in enumerate(THEMES):
        chosen = options["theme"] == name
        button(W/2 + (i-1.5)*190*u, H*0.27, 170*u, 56*u, name, f"theme{i}",
               lambda n=name: set_option("theme", n),
               BLUE if chosen else CARD, BG if chosen else TEXT)
    keys = ("lyrics", "sound", "24-hour clock", "always on top",
            "click sounds", "wallpaper", "credit", "auto break")
    for i, key in enumerate(keys):
        on = options[key]
        name = "Timer sound" if key == "sound" else key.capitalize()
        button(W/2 + (-230 if i % 2 == 0 else 230)*u, H*(0.40 + 0.09*(i//2)), 420*u, 56*u,
               f'{name}: {"On" if on else "Off"}', f"opt{i}",
               lambda k=key: set_option(k, not options[k]), CARD, GREEN if on else DIM)
    for x, label, tag, action in (
            (-420, "Choose wallpaper", "pickwall",
             lambda: choose("wallpaper file", "*.png *.jpg *.jpeg *.gif *.webp")),
            (-140, "Demo wallpaper", "demowall", lambda: set_option("wallpaper file", "")),
            (140, "Free wallpapers", "getwall",
             lambda: webbrowser.open("https://alphacoders.com/")),
            (420, "Choose click sound", "picksound",
             lambda: choose("click file", "*.wav"))):
        button(W/2 + x*u, H*0.77, 260*u, 52*u, label, tag, action)
    button(W/2, H*0.87, 200*u, 56*u, "Back", "setback", toggle_settings, BLUE, BG)


apply_settings()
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
        errors = []
        for n in range(10):
            try:
                with open(rf"\\.\pipe\discord-ipc-{n}", "r+b", buffering=0) as pipe:
                    discord_send(pipe, 0, {"v": 1, "client_id": DISCORD_APP_ID})
                    print(f"Connected to Discord (pipe {n})")
                    while True:
                        state_text = ("Studying" if end_at and not on_break
                                      else "Taking a break")
                        discord_send(pipe, 1, {
                            "cmd": "SET_ACTIVITY", "nonce": str(time.time()),
                            "args": {"pid": os.getpid(),
                                     "activity": {"details": state_text}}})
                        time.sleep(15)
            except FileNotFoundError:
                pass
            except Exception as e:
                errors.append(f"pipe {n}: {e!r}")
        print("Discord status unavailable, retrying.", "; ".join(errors))
        time.sleep(15)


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
            mins = sum(e["minutes"] for e in entries)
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
    return [ImageTk.PhotoImage(Image.blend(im, shade, 0.4)) for im in raw]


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
    if len(wall["frames"]) > 1 and root.state() != "iconic":
        wall["i"] = (wall["i"] + 1) % len(wall["frames"])
        c.itemconfig("wall", image=wall["frames"][wall["i"]])
    root.after(200, animate)


EVENTS_FILE = os.path.join(os.path.expanduser("~"), "study_clock_events.json")
try:
    with open(EVENTS_FILE, encoding="utf-8") as f:
        events = json.load(f)
except (OSError, ValueError):
    events = []
event_box = tk.Entry(root, relief="flat", font=("Segoe UI", 13))


def save_events():
    with open(EVENTS_FILE, "w", encoding="utf-8") as f:
        json.dump(events, f)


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


def draw():
    W, H = c.winfo_width(), c.winfo_height()
    u = min(W / 1600, H / 900)
    c.addtag_all("old")
    c.dtag("wall", "old")
    c.delete("old")
    update_wallpaper(W, H)
    if not show_calendar:
        event_box.place_forget()
    c.tag_lower("wall")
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
    ring = (x-r, y-r, x+r, y+r)
    c.create_oval(*ring, outline=CARD, width=18*u)
    left = end_at - time.time() if end_at else remaining
    if left > 0:
        c.create_arc(*ring, start=90, extent=-359.9 * min(1, left / total),
                     style="arc", outline=BLUE, width=18*u)
    s = int(left + 0.999)
    text(x, y-15*u, f"{s // 60:02d}:{s % 60:02d}", 130*u, font="Segoe UI Light", tags="settime")
    if "settime" not in bound:
        bound.add("settime")
        c.tag_bind("settime", "<Button-1>", lambda e: (click(), set_time(), draw()))
    if not end_at:
        text(x, y+135*u, "click the time to change it", 15*u, DIM)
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

    done = sum(e["minutes"] for e in logs if e["date"] == str(datetime.date.today()))
    running = studied + (time.time() - began if began else 0)
    done += int(running // 60)
    for i, (value, name) in enumerate(((duration(done * 60), "studied today"),
                                       (f"{min(100, done * 100 // goal)}%", "of goal"),
                                       (f"{streak()} days", "goal streak"))):
        x3 = x1 + (x2-x1) * (i + 0.5) / 3
        text(x3, H*0.525, value, 34*u, font="Segoe UI Light")
        text(x3, H*0.575, name, 16*u, DIM)
    button(x2-90*u, H*0.43+32*u, 130*u, 34*u, "View graph", "graph", toggle_graph, BG)

    today = sum(e["minutes"] for e in logs if e["date"] == time.strftime("%Y-%m-%d"))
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


def tick():
    global remaining, end_at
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
            total = remaining = (15 if rounds % 4 == 0 else 5) * 60
            end_at = time.time() + total
    watch_focus()
    if root.state() != "iconic":  # don't draw while minimized
        draw()
    root.after(1000, tick)


root.bind("<space>", start_pause)
root.bind("r", reset)
root.bind("<F11>", lambda e: root.attributes("-fullscreen", not root.attributes("-fullscreen")))
root.bind("<Escape>", lambda e: root.attributes("-fullscreen", False))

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
root.after(2000, remind)
root.mainloop()
