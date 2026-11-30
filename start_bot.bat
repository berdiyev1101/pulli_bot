@echo off
rem Kino botni Windows'da ishga tushiradi va to'xtab qolsa qayta yoqadi.
rem Oynani yopsangiz bot ham to'xtaydi.

chcp 65001 >nul
cd /d "%~dp0"
title Kino bot

:loop
echo [%date% %time%] Bot ishga tushmoqda...
".venv\Scripts\python.exe" main.py
echo [%date% %time%] Bot to'xtadi. 10 soniyadan keyin qayta ishga tushadi (to'xtatish: Ctrl+C).
timeout /t 10 /nobreak >nul
goto loop
