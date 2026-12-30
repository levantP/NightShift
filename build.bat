@echo off
cd /d "%~dp0"
python -m pip install -r requirements.txt pyinstaller || goto :failed
python -m PyInstaller --noconfirm --clean --onefile --noconsole --name NightShift --icon nightshift.ico --add-data "nightshift.ico;." --collect-all winrt study_clock.py || goto :failed
echo.
echo Done. Your exe is dist\NightShift.exe
pause
exit /b 0
:failed
echo.
echo Build failed. Read the error above.
pause
exit /b 1
