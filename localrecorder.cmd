@echo off
rem Starts Local Recorder from this folder on Windows. Nothing to install, no admin rights: the
rem first start fetches uv (one small program, checked against its published checksum), and uv
rem fetches a private Python and the app's libraries into %LOCALAPPDATA%\LocalRecorder.
rem Later starts take a second. Uses curl, tar and certutil, which ship with Windows 10 and 11.
rem
rem   localrecorder.cmd            start the app
rem   localrecorder.cmd toggle     start or stop recording (bind this to a key)
setlocal EnableExtensions

set "SELF=%~f0"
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
if /i "%~1"=="toggle" if exist "%ENV%\Scripts\pythonw.exe" goto :run
rem The first start runs uv in the background through this file, while the slides show.
if "%~1"=="__sync" goto :sync_child

rem The version in the title bar, from pyproject.toml (version = "X.Y.Z").
set "VER="
for /f "usebackq tokens=3" %%v in (`findstr /b /c:"version = " "%APP%\pyproject.toml"`) do set "VER=%%~v"
title Local Recorder %VER%
echo Starting Local Recorder...
echo This window closes by itself.

rem What the app does, with pictures: a page in the browser on the first start of each version
rem (a new user, and everyone after an update), and its address on every start, to see it again.
set "PAGE=%APP%\docs\welcome.html"
call :page_url
echo.
echo How it works: %PAGE_URL%
set "SEEN="
if exist "%DATA%\welcome.seen" set /p SEEN=<"%DATA%\welcome.seen"
if not "%SEEN%"=="%VER%" if exist "%PAGE%" (
  start "" "%PAGE%"
  >"%DATA%\welcome.seen" echo %VER%
)

rem Nothing changed since the last sync (the same uv.lock and pyproject.toml): no need for uv,
rem which takes a moment to find and to ask. A new env has no copies, so it is synced.
set "SYNCED=%ENV%\synced"
if exist "%ENV%\Scripts\pythonw.exe" fc /b "%APP%\uv.lock" "%SYNCED%\uv.lock" >nul 2>&1 && fc /b "%APP%\pyproject.toml" "%SYNCED%\pyproject.toml" >nul 2>&1 && goto :run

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
set SYNC="%UV%" sync --project "%APP%" --extra transcribe --python 3.12 --quiet
if exist "%ENV%\Scripts\pythonw.exe" (
  %SYNC% >>"%LOG%" 2>&1
) else (
  echo %DATE% %TIME% First start: getting Python and the app's libraries>>"%LOG%"
  call :slides
)
if errorlevel 1 (
  echo Setup failed. The details are in:
  echo   %LOG%
  goto :fail
)
if not exist "%SYNCED%" mkdir "%SYNCED%"
copy /y "%APP%\uv.lock" "%SYNCED%\uv.lock" >nul
copy /y "%APP%\pyproject.toml" "%SYNCED%\pyproject.toml" >nul
:run
call :find_python
rem This window stays until the app's window shows (at most 20 s), so there is no gap between
rem them: the app makes the file LOCALRECORDER_READY names once its window is drawn.
set "LOCALRECORDER_READY=%TEMP%\localrecorder-ready-%RANDOM%%RANDOM%"
if exist "%LOCALRECORDER_READY%" del "%LOCALRECORDER_READY%"
start "" "%PYW%" -m localrecorder %*
set /a WAITED=0
:wait_ready
if exist "%LOCALRECORDER_READY%" goto :app_ready
if %WAITED% geq 20 exit /b 0
ping -n 2 127.0.0.1 >nul
set /a WAITED+=1
goto :wait_ready
:app_ready
del "%LOCALRECORDER_READY%" >nul 2>&1
exit /b 0

rem The first start takes a few minutes: the page in the browser says what the app does
rem meanwhile, and one line here shows it still works. The line is rewritten in place (it ends
rem in a carriage return), not redrawn: the slides that were redrawn here each second blinked.
:slides
set "DONE=%DATA%\setup.done"
if exist "%DONE%" del "%DONE%"
start "" /b cmd /d /c ""%SELF%" __sync"
rem A carriage return, from copy's output (cmd.exe: the launcher may be in OneDrive, where copy /z fails).
for /f %%c in ('copy /z "%ComSpec%" nul') do set "CR=%%c"
echo.
set /a SEC=0
:progress
if exist "%DONE%" goto :slides_done
set /a M=SEC/60, S=SEC %% 60, K=SEC %% 4
if %S% lss 10 set "S=0%S%"
if %K%==0 set "SP=-"
if %K%==1 set "SP=\"
if %K%==2 set "SP=|"
if %K%==3 set "SP=/"
if exist "%ENV%\Scripts\python.exe" (set "STEP=Getting libraries") else (set "STEP=Getting Python   ")
setlocal EnableDelayedExpansion
<nul set /p "=[ %SP% ]  %STEP%  %M%:%S%  !CR!"
endlocal
ping -n 2 127.0.0.1 >nul
set /a SEC+=1
goto :progress
:slides_done
echo.
set /p RC=<"%DONE%"
del "%DONE%"
exit /b %RC%

rem The page's address as a file: link the terminal can open: forward slashes, spaces as %20.
:page_url
set "PAGE_URL=%PAGE:\=/%"
setlocal EnableDelayedExpansion
set "PAGE_URL=!PAGE_URL: =%%20!"
for /f "delims=" %%u in ("!PAGE_URL!") do endlocal & set "PAGE_URL=file:///%%u"
exit /b 0

:find_python
rem The env's own Python, started directly: the env's pythonw.exe is a redirector that starts it
rem anyway and costs most of a second. __PYVENV_LAUNCHER__ tells it which env it runs in, as the
rem redirector does; set only now, so uv never sees it. Without pyvenv.cfg's home, the redirector.
rem The app runs from a copy of it that keeps one path, program\LocalRecorder.exe: Windows
rem remembers per program file whether a tray icon shows, and uv's Python is a new file after each
rem update, so the dot hid (2026-12-07). Copied again when Python changes; if that cannot be done
rem (the copy is running), the base Python starts.
set "PYW=%ENV%\Scripts\pythonw.exe"
set "BASE="
if not exist "%ENV%\pyvenv.cfg" exit /b 0
for /f "usebackq tokens=1,* delims== " %%a in ("%ENV%\pyvenv.cfg") do (
  if /i "%%a"=="home" if exist "%%b\pythonw.exe" set "BASE=%%b"
)
if not defined BASE exit /b 0
set "PYW=%BASE%\pythonw.exe"
set "__PYVENV_LAUNCHER__=%ENV%\Scripts\pythonw.exe"
set "PROG=%DATA%\program"
set "STALE="
call :differs "%BASE%\pythonw.exe" "%PROG%\LocalRecorder.exe"
for %%f in ("%BASE%\*.dll") do call :differs "%%~f" "%PROG%\%%~nxf"
if not defined STALE goto :program_ready
if not exist "%PROG%" mkdir "%PROG%"
copy /y "%BASE%\pythonw.exe" "%PROG%\LocalRecorder.exe" >nul 2>&1 || exit /b 0
for %%f in ("%BASE%\*.dll") do copy /y "%%~f" "%PROG%\" >nul 2>&1 || exit /b 0
:program_ready
set "PYW=%PROG%\LocalRecorder.exe"
exit /b 0

rem Copies keep their date, so the same size and date means the same file, without reading it.
:differs
if not exist "%~2" (set "STALE=1") else if not "%~z1 %~t1"=="%~z2 %~t2" set "STALE=1"
exit /b 0

:sync_child
%SYNC% >>"%LOG%" 2>&1
>"%DONE%.tmp" echo %ERRORLEVEL%
move /y "%DONE%.tmp" "%DONE%" >nul
exit /b

:download_failed
echo Could not download uv. Is this PC online, and may it reach github.com?
if exist "%TMPD%" rmdir /s /q "%TMPD%"

:fail
echo.
pause
exit /b 1
