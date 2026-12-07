@echo off
setlocal
cd /d "%~dp0"
chcp 65001 >nul
mode con: cols=160 lines=50 >nul 2>nul

where py >nul 2>nul
if %errorlevel%==0 (
    py -3 hos_pdf_artwork_extractor.py %*
    goto :finish
)

where python >nul 2>nul
if %errorlevel%==0 (
    python hos_pdf_artwork_extractor.py %*
    goto :finish
)

echo Python 3 was not found. Install Python 3 and try again.

:finish
if not defined HOS_PDFARTWORKEXTRACTOR_NO_PAUSE pause
