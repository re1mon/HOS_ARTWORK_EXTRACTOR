@echo off
setlocal
cd /d "%~dp0script"
call "%~dp0script\run_hos_pdf_artwork_extractor.bat" %*
