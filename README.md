# NightShift

A full-screen study timer for Windows 10/11.

- Timer, study log with labels, daily goal, streak, and a calendar with events and reminders
- Now playing with album art and synced lyrics (from LRCLIB)
- Tracks which apps and tabs are in front while the timer runs
- Themes, live wallpapers, click sounds and settings

## Run it

Install Python, then:

    pip install -r requirements.txt
    python study_clock.py

Optional Discord status: put your Application ID in `DISCORD_APP_ID`.

## Privacy

Logs, settings and app or tab names are saved in your user folder. The song
title and artist are sent to LRCLIB to look up lyrics.

Made by levantp.
and help from Claude, A fun project for getting some hands-on experience with Python and GitHub :)
