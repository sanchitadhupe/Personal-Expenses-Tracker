@echo off
title Personal Expense Tracker - Startup
color 0A

echo.
echo ========================================
echo   Personal Expense Tracker
echo   Starting Flask + ngrok...
echo ========================================
echo.

:: Start Flask in a new window
start "Flask Server" cmd /k "cd /d "%~dp0" && python app.py"

:: Wait 4 seconds for Flask to start
timeout /t 4 /nobreak > nul

:: Start ngrok in a new window
start "ngrok Tunnel" cmd /k "ngrok http 5000"

echo.
echo ========================================
echo   Both started!
echo   - Flask:  http://127.0.0.1:5000
echo   - ngrok:  check the ngrok window
echo             for your public URL
echo ========================================
echo.
echo You can close THIS window.
echo Keep the Flask and ngrok windows open.
echo.
pause
