@echo off
rem Starts Local Recorder from this folder on Windows. Nothing to install, no admin rights: the
rem first start fetches uv (one small program, checked against its published checksum) and
rem python.org's Python (its NuGet package, checked against the checksum below), and uv fetches
rem the app's libraries into %LOCALAPPDATA%\LocalRecorder.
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
rem python.org's own build: its programs are signed by the Python Software Foundation. uv's
rem Python is not signed, and Smart App Control blocks unsigned programs (2026-12-17).
rem 3.12.10 is the last 3.12 that python.org built for Windows. A new version needs both
rem checksums: certutil -hashfile <package> SHA256.
set "PY_VERSION=3.12.10"
set "PY_SHA_AMD64=0eb85c2dfccccf1b17352de4c397f69194035b7d37149eacc16f1147d93de3b8"
set "PY_SHA_ARM64=e397423b13b1f1db294cd822b13a695b9f95193f2dc4572ff30dd5cd83b99c37"
set "PYDIR=%DATA%\python-%PY_VERSION%"
set "PY=%PYDIR%\tools\python.exe"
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

call :arch || goto :fail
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
if not exist "%PYDIR%\tools\pythonw.exe" call :get_python || goto :fail
rem An env made from another Python (uv's, before 0.21.2) is made again from this one.
set "HOME_NOW="
if exist "%ENV%\pyvenv.cfg" for /f "usebackq tokens=1,* delims== " %%a in ("%ENV%\pyvenv.cfg") do if /i "%%a"=="home" set "HOME_NOW=%%b"
if exist "%ENV%" if /i not "%HOME_NOW%"=="%PYDIR%\tools" (
  echo %DATE% %TIME% Making the env again from python.org's Python %PY_VERSION%>>"%LOG%"
  rmdir /s /q "%ENV%" >nul 2>&1
  if exist "%ENV%" (
    echo Local Recorder is still running. Quit it from its icon by the clock, then start it again.
    goto :fail
  )
)
set SYNC="%UV%" sync --project "%APP%" --extra transcribe --python "%PY%" --no-python-downloads --quiet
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
rem No copy of Python under a name of our own: 0.19.5 ran the app from program\LocalRecorder.exe,
rem an unsigned copy of pythonw.exe, and Smart App Control blocked it on a personal PC
rem (2026-12-17). A copy left by an older version is removed. The tray icon may hide in the
rem overflow again after a Python update (DESIGN section 28): the maintainer's choice.
set "PYW=%ENV%\Scripts\pythonw.exe"
set "BASE="
if exist "%DATA%\program" rmdir /s /q "%DATA%\program" >nul 2>&1
if not exist "%ENV%\pyvenv.cfg" exit /b 0
for /f "usebackq tokens=1,* delims== " %%a in ("%ENV%\pyvenv.cfg") do (
  if /i "%%a"=="home" if exist "%%b\pythonw.exe" set "BASE=%%b"
)
if not defined BASE exit /b 0
set "PYW=%BASE%\pythonw.exe"
set "__PYVENV_LAUNCHER__=%ENV%\Scripts\pythonw.exe"
exit /b 0

:arch
if /i "%PROCESSOR_ARCHITECTURE%"=="AMD64" (
  set "ARCH=x86_64-pc-windows-msvc"
  set "PYPKG=python"
  set "PY_SHA=%PY_SHA_AMD64%"
  exit /b 0
)
if /i "%PROCESSOR_ARCHITECTURE%"=="ARM64" (
  set "ARCH=aarch64-pc-windows-msvc"
  set "PYPKG=pythonarm64"
  set "PY_SHA=%PY_SHA_ARM64%"
  exit /b 0
)
echo This computer's processor (%PROCESSOR_ARCHITECTURE%) is not supported.
exit /b 1

rem python.org's NuGet package is a zip with the whole Python in tools\: no installer, no admin.
:get_python
call :arch || exit /b 1
set "PYURL=https://api.nuget.org/v3-flatcontainer/%PYPKG%/%PY_VERSION%/%PYPKG%.%PY_VERSION%.nupkg"
set "TMPD=%TEMP%\localrecorder-py-%RANDOM%"
mkdir "%TMPD%"
echo Getting Python %PY_VERSION%, python.org's build...
echo Getting Python from %PYURL%>>"%LOG%"
curl -fsSL "%PYURL%" -o "%TMPD%\python.zip" || goto :python_download_failed
set "GOT="
for /f "skip=1 delims=" %%h in ('certutil -hashfile "%TMPD%\python.zip" SHA256') do if not defined GOT set "GOT=%%h"
set "GOT=%GOT: =%"
if /i not "%PY_SHA%"=="%GOT%" (
  echo The Python download did not match its checksum.
  rmdir /s /q "%TMPD%"
  exit /b 1
)
if exist "%PYDIR%" rmdir /s /q "%PYDIR%"
mkdir "%PYDIR%"
tar -xf "%TMPD%\python.zip" -C "%PYDIR%" tools || goto :python_download_failed
rmdir /s /q "%TMPD%"
exit /b 0
:python_download_failed
echo Could not download Python. Is this PC online, and may it reach api.nuget.org?
if exist "%TMPD%" rmdir /s /q "%TMPD%"
exit /b 1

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
