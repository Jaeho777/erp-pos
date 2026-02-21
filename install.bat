@echo off
chcp 65001 > nul
title POS Agent 설치

echo ============================================
echo   POS Agent 안전 설치 v2.0
echo   포스 매출 데이터 → ERP 자동 전송 에이전트
echo ============================================
echo.
echo   주의: 이 프로그램은 포스기의 다른 프로그램에
echo   절대 영향을 주지 않도록 격리 설치됩니다.
echo.

:: 현재 디렉토리
set AGENT_DIR=%~dp0
echo [1/7] 설치 경로: %AGENT_DIR%

:: ─── Python 확인 ───
echo.
echo [2/7] Python 확인 중...
python --version 2>nul
if %ERRORLEVEL% neq 0 (
    echo.
    echo ❌ Python이 설치되어 있지 않습니다.
    echo    https://www.python.org/downloads/ 에서 Python 3.11 이상을 설치하세요.
    echo    설치 시 "Add Python to PATH" 체크 필수!
    echo.
    pause
    exit /b 1
)

:: ─── 가상환경 생성 (시스템 Python 오염 방지) ───
echo.
echo [3/7] 가상환경 생성 중 (시스템에 영향 없도록 격리)...
if not exist "%AGENT_DIR%.venv" (
    python -m venv "%AGENT_DIR%.venv"
    echo    ✅ .venv 가상환경 생성 완료
) else (
    echo    ✅ .venv 이미 존재
)

:: 가상환경 활성화
call "%AGENT_DIR%.venv\Scripts\activate.bat"
echo    ✅ 가상환경 활성화됨

:: ─── 의존성 설치 (가상환경 안에서만) ───
echo.
echo [4/7] 의존성 설치 중 (가상환경 내부에만)...
pip install -r "%AGENT_DIR%requirements.txt" --quiet
if %ERRORLEVEL% neq 0 (
    echo ❌ 의존성 설치 실패
    pause
    exit /b 1
)
echo    ✅ 의존성 설치 완료 (시스템 Python 미변경)

:: ─── 디렉토리 생성 ───
echo.
echo [5/7] 디렉토리 생성 중...
if not exist "%AGENT_DIR%data" mkdir "%AGENT_DIR%data"
if not exist "%AGENT_DIR%logs" mkdir "%AGENT_DIR%logs"
echo    ✅ data/, logs/ 디렉토리 준비 완료

:: ─── 매장 등록 ───
echo.
echo [6/7] 매장 등록...
echo.
echo    ERP 관리자 화면에서 발급받은 등록 코드를 입력하세요.
echo    (아직 없으면 Enter를 눌러 건너뛸 수 있습니다)
echo.
set /p REG_CODE="   등록 코드: "

if not "%REG_CODE%"=="" (
    echo.
    echo    매장 활성화 중...
    python "%AGENT_DIR%main.py" --activate %REG_CODE%
    if %ERRORLEVEL% neq 0 (
        echo.
        echo    ⚠️  등록 실패. 나중에 다시 시도할 수 있습니다:
        echo       python main.py --activate [등록코드]
    )
) else (
    echo    ⏭️  등록 건너뜀. 나중에 등록하세요:
    echo       python main.py --activate [등록코드]
)

:: ─── 연결 테스트 ───
echo.
echo [7/7] 연결 테스트...
python "%AGENT_DIR%main.py" --check
echo.

:: ─── 실행 스크립트 생성 ───
echo @echo off > "%AGENT_DIR%run_agent.bat"
echo chcp 65001 ^> nul >> "%AGENT_DIR%run_agent.bat"
echo call "%AGENT_DIR%.venv\Scripts\activate.bat" >> "%AGENT_DIR%run_agent.bat"
echo python "%AGENT_DIR%main.py" --now >> "%AGENT_DIR%run_agent.bat"
echo    ✅ run_agent.bat 생성 (실행용 스크립트)

:: ─── 스케줄러 실행 스크립트 생성 ───
echo @echo off > "%AGENT_DIR%run_scheduler.bat"
echo chcp 65001 ^> nul >> "%AGENT_DIR%run_scheduler.bat"
echo call "%AGENT_DIR%.venv\Scripts\activate.bat" >> "%AGENT_DIR%run_scheduler.bat"
echo python "%AGENT_DIR%main.py" >> "%AGENT_DIR%run_scheduler.bat"
echo    ✅ run_scheduler.bat 생성 (스케줄러 모드)

echo.
echo ============================================
echo   설치 완료!
echo ============================================
echo.
echo   안전장치:
echo     • 가상환경(.venv) 격리 — 시스템 Python 미변경
echo     • 프로세스 우선순위 '최저' — POS 프로그램 우선
echo     • 메모리 100MB 제한 — 리소스 독점 방지
echo     • 자기 폴더 외 파일 접근 없음
echo.
echo   다음 단계:
echo     1. run_agent.bat 더블클릭 (1회 테스트)
echo     2. 작업 스케줄러에 run_agent.bat 등록:
echo        schtasks /create /tn "POS Agent" /tr "%AGENT_DIR%run_agent.bat" /sc daily /st 22:00
echo.
echo   삭제 방법:
echo     이 폴더를 통째로 삭제하면 끝 (시스템에 아무것도 안 남음)
echo.
pause
