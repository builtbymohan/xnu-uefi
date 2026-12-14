@echo off
rem Double-click on Windows: read the phone that is plugged in, make its EFI folder and boot it from RAM.
rem Nothing is flashed (the loader keeps its log in the logdump partition); a restart brings Android back.
call "%~dp0opencore.bat" auto %*
pause
