"""
POS Agent - 설정 유효성 검증
시작 시 모든 설정을 검증하여 문제를 사전에 차단합니다.
"""

import os
import re
from pathlib import Path
from typing import List, Tuple

from .config import AgentConfig


def validate_config(config: AgentConfig) -> Tuple[bool, List[str], List[str]]:
    """
    설정 유효성 전체 검증.
    
    Returns:
        (통과여부, 에러 목록, 경고 목록)
    """
    errors = []
    warnings = []

    # ─── API 설정 검증 ───
    if not config.api.base_url:
        errors.append("[api.base_url] ERP 서버 URL이 비어있습니다.")
    elif not config.api.base_url.startswith(("http://", "https://")):
        errors.append(f"[api.base_url] 올바른 URL이 아닙니다: '{config.api.base_url}'")

    if config.api.base_url == "http://localhost:8000":
        warnings.append(
            "[api.base_url] 로컬 서버(localhost:8000)로 설정되어 있습니다. "
            "배포된 ERP 서버 URL로 변경하세요."
        )

    # ─── 매장 등록 검증 ───
    if not config.store.is_registered:
        warnings.append(
            "[store] 매장이 아직 등록되지 않았습니다. "
            "python main.py --activate <등록코드>로 활성화하세요."
        )

    if not config.api.endpoint:
        errors.append("[api.endpoint] API 엔드포인트가 비어있습니다.")

    if config.api.timeout < 5:
        warnings.append(f"[api.timeout] 타임아웃이 너무 짧습니다: {config.api.timeout}초")

    if config.api.max_retries < 1:
        warnings.append("[api.max_retries] 재시도 횟수가 0입니다. 네트워크 일시 오류 시 실패할 수 있습니다.")

    # ─── Reader 설정 검증 ───
    reader_type = config.reader.type.lower()
    if reader_type not in ("csv", "access"):
        errors.append(f"[reader.type] 지원하지 않는 타입: '{reader_type}' (csv 또는 access)")

    if reader_type == "csv":
        csv_dir = Path(config.reader.csv.directory)
        if not csv_dir.exists():
            warnings.append(
                f"[reader.csv.directory] 디렉토리가 존재하지 않습니다: '{csv_dir}' "
                f"(에이전트가 자동 생성합니다)"
            )

        if not config.reader.csv.file_pattern:
            errors.append("[reader.csv.file_pattern] 파일명 패턴이 비어있습니다.")
        elif "{date}" not in config.reader.csv.file_pattern:
            warnings.append(
                f"[reader.csv.file_pattern] 패턴에 '{{date}}'가 없습니다: '{config.reader.csv.file_pattern}'. "
                f"날짜별 파일을 찾을 수 없을 수 있습니다."
            )

        cols = config.reader.csv.columns
        if "menu" not in cols:
            errors.append("[reader.csv.columns] 'menu' 컬럼 매핑이 없습니다.")
        if "quantity" not in cols:
            errors.append("[reader.csv.columns] 'quantity' 컬럼 매핑이 없습니다.")

    if reader_type == "access":
        if not config.reader.access.db_path:
            errors.append("[reader.access.db_path] Access DB 경로가 비어있습니다.")
        else:
            db_path = Path(config.reader.access.db_path)
            if not db_path.exists():
                warnings.append(
                    f"[reader.access.db_path] DB 파일이 존재하지 않습니다: '{db_path}'"
                )
            elif db_path.suffix.lower() not in (".mdb", ".accdb"):
                warnings.append(
                    f"[reader.access.db_path] 파일 확장자가 .mdb/.accdb가 아닙니다: '{db_path.suffix}'"
                )

        if not config.reader.access.query:
            errors.append("[reader.access.query] SQL 쿼리가 비어있습니다.")

    # ─── 스케줄 검증 ───
    time_pattern = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
    if not time_pattern.match(config.schedule.time):
        errors.append(
            f"[schedule.time] 올바른 시간 형식이 아닙니다: '{config.schedule.time}' (HH:MM 필요)"
        )

    # ─── 로깅 검증 ───
    valid_levels = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
    if config.logging.level.upper() not in valid_levels:
        errors.append(
            f"[logging.level] 올바르지 않은 로그 레벨: '{config.logging.level}' "
            f"({', '.join(valid_levels)} 중 하나)"
        )

    # ─── 결과 ───
    is_valid = len(errors) == 0
    return is_valid, errors, warnings


def print_validation_report(config: AgentConfig) -> bool:
    """
    설정 검증 결과를 콘솔에 출력.
    
    Returns:
        통과 여부
    """
    is_valid, errors, warnings = validate_config(config)

    if errors:
        print("\n❌ 설정 오류 (반드시 수정 필요):")
        for err in errors:
            print(f"   • {err}")

    if warnings:
        print("\n⚠️  설정 경고 (확인 권장):")
        for warn in warnings:
            print(f"   • {warn}")

    if is_valid and not warnings:
        print("\n✅ 설정 검증 통과!")

    print()
    return is_valid
