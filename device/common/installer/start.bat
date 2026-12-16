@echo off
rem Start Darwin on the @TITLE@ from the phone's RAM (Windows). Nothing is flashed:
rem "fastboot boot" is the only thing this does to it, and a reboot brings Android back. (The loader that then runs keeps
rem its log in the phone's logdump partition, if there is one.)
setlocal EnableExtensions
set "PRODUCTS=@PRODUCT@"
set "SHA256=@SHA256@"
set "IMAGE=%~dp0boot.img"

set "FASTBOOT=%~dp0platform-tools\fastboot.exe"
if exist "%FASTBOOT%" goto have_fastboot
set "FASTBOOT=fastboot"
where fastboot >nul 2>nul
if errorlevel 1 (
    echo fastboot is not installed: Android's platform-tools ^(INSTALL.md, step 1^)
    goto failed
)
:have_fastboot

rem 1. the file is the one that was packed
if not exist "%IMAGE%" (
    echo boot.img is not beside this script: unpack the whole zip
    goto failed
)
set "FOUND="
for /f "skip=1 delims=" %%h in ('certutil -hashfile "%IMAGE%" SHA256') do if not defined FOUND set "FOUND=%%h"
set "FOUND=%FOUND: =%"
if /i not "%FOUND%"=="%SHA256%" (
    echo boot.img is damaged or is not this package's: download the zip again
    goto failed
)

rem 2. the phone, in its bootloader
set "COUNT=0"
for /f "delims=" %%l in ('""%FASTBOOT%" devices"') do set /a COUNT+=1
if "%COUNT%"=="0" (
    echo No phone in fastboot: switch it off, hold power and volume down, plug in the cable.
    goto failed
)
if not "%COUNT%"=="1" (
    echo More than one phone is connected: leave only the one to start.
    goto failed
)

rem 3. the right phone, unlocked
set "PRODUCT="
for /f "tokens=1,2" %%a in ('""%FASTBOOT%" getvar product 2^>^&1"') do if "%%a"=="product:" set "PRODUCT=%%b"
set "MATCH="
for %%n in (%PRODUCTS%) do if "%%n"=="%PRODUCT%" set "MATCH=1"
if not defined MATCH (
    echo This phone says it is "%PRODUCT%"; this package is for "%PRODUCTS%". Nothing was started.
    goto failed
)
set "UNLOCKED="
for /f "tokens=1,2" %%a in ('""%FASTBOOT%" getvar unlocked 2^>^&1"') do if "%%a"=="unlocked:" set "UNLOCKED=%%b"
if /i "%UNLOCKED%"=="no" (
    echo The bootloader is locked: "fastboot boot" needs it unlocked ^(INSTALL.md, step 2^)
    goto failed
)

rem 4. start it
set "ANSWER="
set /p "ANSWER=Start Darwin on this %PRODUCT% from RAM now? [y/N] "
if /i not "%ANSWER%"=="y" (
    echo Nothing was started.
    goto done
)
"%FASTBOOT%" boot "%IMAGE%"
if errorlevel 1 (
    echo fastboot boot failed
    goto failed
)
echo Sent. The phone runs from RAM. To go back to Android: hold power for 15 seconds.
:done
pause
exit /b 0
:failed
pause
exit /b 1
