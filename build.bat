@echo off
chcp 949 > nul
rem ===== PrivacyMask.exe 만들기 =====
rem 결과: dist\PrivacyMask.exe + dist\규칙\ (규칙은 exe 안에 넣지 않고 옆에 둔다)
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo [오류] .venv 가 없어요. 먼저: py -3.13 -m venv .venv  그리고  .venv\Scripts\pip install openpyxl pyinstaller
  pause
  exit /b 1
)
echo 시험을 먼저 돌려요...
".venv\Scripts\python.exe" -m pytest tests -q
if errorlevel 1 (
  echo [오류] 시험이 실패해서 빌드를 멈췄어요.
  pause
  exit /b 1
)
echo exe 를 만들어요 (1~2분)...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed --name PrivacyMask ^
  --paths src --distpath dist --workpath build --specpath build ^
  --exclude-module pytest --exclude-module PIL --exclude-module numpy ^
  src\main.py
if errorlevel 1 (
  echo [오류] exe 만들기 실패
  pause
  exit /b 1
)
if not exist "dist\규칙" mkdir "dist\규칙"
copy /y "규칙\*.json" "dist\규칙\" > nul
echo.
echo 완료: dist\PrivacyMask.exe  (규칙: dist\규칙\가림규칙.json)
echo 동료에게는 dist 폴더 안의 PrivacyMask.exe 와 규칙 폴더를 함께 주세요.
pause
