@echo off
rem Starts Local Recorder from this folder on Windows. Nothing to install, no admin rights: the
rem first start fetches uv (one small program, checked against its published checksum), and uv
rem fetches a private Python and the app's libraries into %LOCALAPPDATA%\LocalRecorder.
rem Later starts take a second. Uses curl, tar and certutil, which ship with Windows 10 and 11.
rem
rem   localrecorder.cmd            start the app
rem   localrecorder.cmd toggle     start or stop recording (bind this to a key)
setlocal EnableExtensions

set "APP=%~dp0"
set "APP=%APP:~0,-1%"
if defined LOCALRECORDER_HOME (set "DATA=%LOCALRECORDER_HOME%") else (set "DATA=%LOCALAPPDATA%\LocalRecorder")
set "ENV=%DATA%\env"
set "LOG=%DATA%\setup.log"
set "UV_VERSION=0.13.12"
if not exist "%DATA%" mkdir "%DATA%"
set "UV_PROJECT_ENVIRONMENT=%ENV%"
rem Copy, never hardlink: OneDrive's cloud-file filter refuses uv's hardlinks (os error 396).
if not defined UV_LINK_MODE set "UV_LINK_MODE=copy"

rem The shortcut must answer fast: once set up, skip uv.
if /i "%~1"=="toggle" if exist "%ENV%\Scripts\pythonw.exe" (
  start "" "%ENV%\Scripts\pythonw.exe" -m localrecorder %*
  exit /b 0
)

echo Starting Local Recorder...
echo This window closes by itself.

set "UV=%DATA%\uv\uv.exe"
where uv >nul 2>&1 && for /f "delims=" %%u in ('where uv') do if not exist "%UV%" set "UV=%%u"
if exist "%UV%" goto :have_uv

if /i "%PROCESSOR_ARCHITECTURE%"=="AMD64" (set "ARCH=x86_64-pc-windows-msvc") else if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" (set "ARCH=aarch64-pc-windows-msvc") else (
  echo This computer's processor ^(%PROCESSOR_ARCHITECTURE%^) is not supported.
  goto :fail
)
set "URL=https://github.com/astral-sh/uv/releases/download/%UV_VERSION%/uv-%ARCH%.zip"
set "TMPD=%TEMP%\localrecorder-uv-%RANDOM%"
mkdir "%TMPD%"
echo Getting uv %UV_VERSION% from %URL%>>"%LOG%"
curl -fsSL "%URL%" -o "%TMPD%\uv.zip" || goto :download_failed
curl -fsSL "%URL%.sha256" -o "%TMPD%\uv.sha256" || goto :download_failed
set "WANT="
set "GOT="
for /f "usebackq tokens=1" %%h in ("%TMPD%\uv.sha256") do if not defined WANT set "WANT=%%h"
for /f "skip=1 delims=" %%h in ('certutil -hashfile "%TMPD%\uv.zip" SHA256') do if not defined GOT set "GOT=%%h"
set "GOT=%GOT: =%"
if /i not "%WANT%"=="%GOT%" (
  echo The uv download did not match its checksum.
  rmdir /s /q "%TMPD%"
  goto :fail
)
if not exist "%DATA%\uv" mkdir "%DATA%\uv"
tar -xf "%TMPD%\uv.zip" -C "%DATA%\uv" || goto :download_failed
rmdir /s /q "%TMPD%"
set "UV=%DATA%\uv\uv.exe"

:have_uv
if not exist "%ENV%\Scripts\pythonw.exe" (
  echo.
  echo The first start takes a few minutes: it gets Python and the app's libraries.
  echo %DATE% %TIME% First start: getting Python and the app's libraries>>"%LOG%"
)
"%UV%" sync --project "%APP%" --extra transcribe --python 3.12 --quiet >>"%LOG%" 2>&1
if errorlevel 1 (
  echo Setup failed. The details are in:
  echo   %LOG%
  goto :fail
)
start "" "%ENV%\Scripts\pythonw.exe" -m localrecorder %*
exit /b 0

:download_failed
echo Could not download uv. Is this PC online, and may it reach github.com?
if exist "%TMPD%" rmdir /s /q "%TMPD%"

:fail
echo.
pause
exit /b 1
