# NightShift

A full-screen study timer for Windows 10/11.

- Timer, study log with labels, daily goal, streak, and a calendar with events and reminders
- Now playing with album art and synced lyrics (from LRCLIB)
- Tracks which apps and tabs are in front while the timer runs
- Themes, live wallpapers, click sounds and settings

## Get it

**Easy way:** download `NightShift.exe` from [Releases](https://github.com/levantP/NightShift/releases) and double-click it. Windows may warn you because the app isn't signed: click **More info > Run anyway**.

**Older versions:** every past release stays on the Releases page.

**From source:** install Python (tick "Add Python to PATH"), click **Code > Download ZIP**, extract it and double-click `run.bat`.

Discord status: if Discord is open, NightShift shows on your profile as "Studying" or "Taking a break". It's on by default; turn it off in NightShift under Settings → General.

## Build the exe yourself

Double-click `build.bat`. The result is `dist\NightShift.exe`.

## Privacy

Logs, settings and app or tab names are saved in your user folder. The song
title and artist are sent to LRCLIB to look up lyrics.

Made by levantp with help from Claude. A fun project for getting some hands-on experience with Python and GitHub :)
