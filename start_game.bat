@echo off
cd /d "%~dp0"
python -c "import pygame" >nul 2>&1
if errorlevel 1 (
    echo Pygame is missing. Run install_dependencies.bat first.
    pause
    exit /b 1
)
python main.py
if errorlevel 1 pause
