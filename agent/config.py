"""
POS Agent - 설정 관리
config.yaml 파일을 로드하고 검증합니다.
"""

import os
import yaml
from pathlib import Path
from dataclasses import dataclass, field
from typing import Dict, Optional


@dataclass
class StoreConfig:
    """매장 정보 (등록 코드로 활성화 후 자동 설정)"""
    store_id: str = ""
    api_key: str = ""
    store_name: str = ""

    @property
    def is_registered(self) -> bool:
        return bool(self.store_id and self.api_key)


@dataclass
class APIConfig:
    """ERP API 서버 설정"""
    base_url: str = "http://localhost:8000"
    endpoint: str = "/api/agent/daily-sales"
    timeout: int = 30
    max_retries: int = 3
    retry_delay: int = 5

    @property
    def url(self) -> str:
        return f"{self.base_url.rstrip('/')}{self.endpoint}"


@dataclass
class CSVConfig:
    """CSV 리더 설정"""
    directory: str = "./data"
    file_pattern: str = "sales_{date}.csv"
    encoding: str = "utf-8"
    delimiter: str = ","
    columns: Dict[str, str] = field(default_factory=lambda: {
        "menu": "메뉴명",
        "quantity": "수량",
    })


@dataclass
class AccessConfig:
    """Access DB 리더 설정"""
    db_path: str = ""
    query: str = "SELECT 메뉴명, 수량 FROM 일일매출 WHERE 날짜 = ?"
    columns: Dict[str, str] = field(default_factory=lambda: {
        "menu": "메뉴명",
        "quantity": "수량",
    })


@dataclass
class ReaderConfig:
    """데이터 리더 설정"""
    type: str = "csv"
    csv: CSVConfig = field(default_factory=CSVConfig)
    access: AccessConfig = field(default_factory=AccessConfig)


@dataclass
class ScheduleConfig:
    """스케줄 설정"""
    time: str = "22:00"
    run_on_start: bool = False
    random_delay_minutes: int = 60


@dataclass
class LoggingConfig:
    """로깅 설정"""
    level: str = "INFO"
    directory: str = "./logs"
    max_days: int = 30


@dataclass
class AgentConfig:
    """에이전트 전체 설정"""
    store: StoreConfig = field(default_factory=StoreConfig)
    api: APIConfig = field(default_factory=APIConfig)
    reader: ReaderConfig = field(default_factory=ReaderConfig)
    menu_mapping: Dict[str, str] = field(default_factory=dict)
    schedule: ScheduleConfig = field(default_factory=ScheduleConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)


def load_config(config_path: Optional[str] = None) -> AgentConfig:
    """
    설정 파일 로드.
    
    Args:
        config_path: config.yaml 경로. None이면 프로젝트 루트의 config.yaml 사용.
    
    Returns:
        AgentConfig 인스턴스
    """
    if config_path is None:
        config_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "config.yaml"
        )

    config_path = Path(config_path)

    if not config_path.exists():
        print(f"[WARN] 설정 파일 없음: {config_path} → 기본값 사용")
        return AgentConfig()

    with open(config_path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}

    # Store 설정
    store_raw = raw.get("store", {})
    store = StoreConfig(
        store_id=store_raw.get("store_id", ""),
        api_key=store_raw.get("api_key", ""),
        store_name=store_raw.get("store_name", ""),
    )

    # API 설정
    api_raw = raw.get("api", {})
    api = APIConfig(
        base_url=api_raw.get("base_url", "http://localhost:8000"),
        endpoint=api_raw.get("endpoint", "/api/agent/daily-sales"),
        timeout=api_raw.get("timeout", 30),
        max_retries=api_raw.get("max_retries", 3),
        retry_delay=api_raw.get("retry_delay", 5),
    )

    # Reader 설정
    reader_raw = raw.get("reader", {})
    csv_raw = reader_raw.get("csv", {})
    access_raw = reader_raw.get("access", {})

    reader = ReaderConfig(
        type=reader_raw.get("type", "csv"),
        csv=CSVConfig(
            directory=csv_raw.get("directory", "./data"),
            file_pattern=csv_raw.get("file_pattern", "sales_{date}.csv"),
            encoding=csv_raw.get("encoding", "utf-8"),
            delimiter=csv_raw.get("delimiter", ","),
            columns=csv_raw.get("columns", {"menu": "메뉴명", "quantity": "수량"}),
        ),
        access=AccessConfig(
            db_path=access_raw.get("db_path", ""),
            query=access_raw.get("query", ""),
            columns=access_raw.get("columns", {"menu": "메뉴명", "quantity": "수량"}),
        ),
    )

    # 메뉴 매핑
    menu_mapping = raw.get("menu_mapping", {}) or {}

    # 스케줄
    sched_raw = raw.get("schedule", {})
    schedule = ScheduleConfig(
        time=sched_raw.get("time", "22:00"),
        run_on_start=sched_raw.get("run_on_start", False),
        random_delay_minutes=sched_raw.get("random_delay_minutes", 60),
    )

    # 로깅
    log_raw = raw.get("logging", {})
    logging_cfg = LoggingConfig(
        level=log_raw.get("level", "INFO"),
        directory=log_raw.get("directory", "./logs"),
        max_days=log_raw.get("max_days", 30),
    )

    return AgentConfig(
        store=store,
        api=api,
        reader=reader,
        menu_mapping=menu_mapping,
        schedule=schedule,
        logging=logging_cfg,
    )


def save_config(config: AgentConfig, config_path: Optional[str] = None):
    """
    설정을 config.yaml에 저장합니다.
    --activate 후 store_id/api_key를 영구 저장할 때 사용.
    """
    if config_path is None:
        config_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "config.yaml"
        )

    config_path = Path(config_path)

    # 기존 raw YAML 로드 (주석 보존을 위해)
    if config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
    else:
        raw = {}

    # store 섹션만 업데이트
    raw["store"] = {
        "store_id": config.store.store_id,
        "api_key": config.store.api_key,
        "store_name": config.store.store_name,
    }

    with open(config_path, "w", encoding="utf-8") as f:
        yaml.dump(raw, f, default_flow_style=False, allow_unicode=True, sort_keys=False)
