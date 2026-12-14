@echo off
title WiFi Driver Auto-Installer
where python >nul 2>nul
if errorlevel 1 (
    echo Python is not found.
    echo Install Python via https://www.python.org/downloads/
    echo and enable "Add Python to PATH" aan.
    pause
    exit /b 1
)
python "%~dp0wifi_driver_installer.py"
