@echo off
setlocal
cd /d "%~dp0"
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean NoParty.spec
if errorlevel 1 exit /b 1
if exist "dist\NoParty\sessions" rmdir /s /q "dist\NoParty\sessions"
xcopy /E /I /Y "sessions" "dist\NoParty\sessions" >nul
copy /Y "config.json" "dist\NoParty\config.json" >nul
echo Build complete: dist\NoParty\NoParty.exe
endlocal
