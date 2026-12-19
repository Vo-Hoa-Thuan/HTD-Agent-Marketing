@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist "backups" mkdir backups
for /f "tokens=2 delims==" %%I in ('wmic os get localdatetime /value') do set datetime=%%I
set ts=%datetime:~0,8%_%datetime:~8,6%
if exist "data\htd_office.db" (
    copy "data\htd_office.db" "backups\htd_office_manual_%ts%.db" >nul
    echo Da sao luu SQLite tai: backups\htd_office_manual_%ts%.db
) else (
    echo Chua co file data\htd_office.db de sao luu.
)
pause
