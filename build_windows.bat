@echo off
setlocal
cd /d "%~dp0"
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean NoParty.spec
if errorlevel 1 exit /b 1
if exist "dist\NoParty\sessions" (
  rmdir /s /q "dist\NoParty\sessions"
  if errorlevel 1 (
    echo Failed to clean dist\NoParty\sessions
    exit /b 1
  )
)
xcopy /E /I /Y "sessions" "dist\NoParty\sessions" >nul
if errorlevel 1 (
  echo Failed to copy sessions into dist\NoParty
  exit /b 1
)
copy /Y "config.json" "dist\NoParty\config.json" >nul
if errorlevel 1 (
  echo Failed to copy config.json into dist\NoParty
  exit /b 1
)
echo Build complete: dist\NoParty\NoParty.exe
endlocal
