@echo off
chcp 65001 >nul
title Web FPGA - dang chay (dong cua so nay de tat web)
cd /d "%~dp0backend"
if not exist "run.py" (
  echo Khong tim thay thu muc backend.
  echo Hay dat file MO_WEB.bat ngay canh thu muc backend.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  echo Lan dau chay: dang cai dat thu vien, vui long cho vai phut...
  python -m venv .venv
  if errorlevel 1 (
    echo Khong tao duoc moi truong Python. Kiem tra may da cai Python chua.
    pause
    exit /b 1
  )
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt
  if errorlevel 1 (
    echo Cai thu vien that bai. Kiem tra ket noi mang roi chay lai.
    pause
    exit /b 1
  )
)
rem --- cong 8000 dang bi chuong trinh khac giu? (ban web cu, nut "Demo tren web" cua launcher...) ---
set "OLDPID="
for /f "tokens=5" %%p in ('netstat -ano ^| findstr /R /C:":8000 .*LISTENING"') do set "OLDPID=%%p"
if defined OLDPID (
  echo.
  echo   CANH BAO: cong 8000 dang bi mot chuong trinh khac giu, PID %OLDPID%:
  tasklist /FI "PID eq %OLDPID%" /FO LIST | findstr /I "Image"
  echo   Thuong la ban web CU con chay, hoac nut "Demo tren web" cua launcher.
  echo   Trinh duyet se hien ban cu cho toi khi tat chuong trinh do.
  echo.
  echo   Bam phim bat ky de TAT chuong trinh do va chay ban web moi,
  echo   hoac dong cua so nay neu khong muon tat.
  pause >nul
  taskkill /PID %OLDPID% /F >nul 2>nul
  timeout /t 2 /nobreak >nul
)
start "" cmd /c "timeout /t 3 /nobreak >nul & start http://localhost:8000"
echo.
echo   Web dang chay tai http://localhost:8000
echo   Trinh duyet se tu mo sau vai giay. Neu trang van cu: bam Ctrl+F5.
echo   DE TAT WEB: dong cua so nay.
echo.
".venv\Scripts\python.exe" run.py
echo.
echo Web da dung. Neu co dong bao loi o tren, chup man hinh gui lai.
pause
