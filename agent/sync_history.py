"""
POS Agent - 동기화 이력 관리
전송 완료/실패 기록, 중복 방지, 실패 데이터 재전송
"""

import json
import os
from datetime import datetime
from pathlib import Path
from typing import List, Optional


class SyncHistory:
    """
    동기화 이력 관리자.
    
    - 전송 성공한 날짜 기록 → 중복 전송 방지
    - 전송 실패한 데이터 저장 → 다음 실행 시 자동 재전송
    """

    def __init__(self, data_dir: str = "./data"):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)

        self.history_file = self.data_dir / "sync_history.json"
        self.failed_queue_file = self.data_dir / "failed_queue.json"

        self._history = self._load_json(self.history_file, default={"synced_dates": {}})
        self._failed_queue = self._load_json(self.failed_queue_file, default={"items": []})

    # ─── 전송 이력 ───

    def is_already_synced(self, date_str: str) -> bool:
        """해당 날짜가 이미 전송되었는지 확인"""
        return date_str in self._history.get("synced_dates", {})

    def mark_synced(self, date_str: str, menu_count: int, total_quantity: int):
        """전송 성공 기록"""
        self._history.setdefault("synced_dates", {})[date_str] = {
            "synced_at": datetime.now().isoformat(),
            "menu_count": menu_count,
            "total_quantity": total_quantity,
        }
        self._save_json(self.history_file, self._history)

    def get_synced_dates(self) -> dict:
        """전송 완료된 날짜 목록"""
        return self._history.get("synced_dates", {})

    def remove_synced(self, date_str: str):
        """특정 날짜 이력 삭제 (재전송 허용)"""
        synced = self._history.get("synced_dates", {})
        if date_str in synced:
            del synced[date_str]
            self._save_json(self.history_file, self._history)

    # ─── 실패 큐 ───

    def add_to_failed_queue(self, payload: dict, error: str):
        """전송 실패 데이터를 큐에 저장"""
        self._failed_queue.setdefault("items", []).append({
            "payload": payload,
            "error": error,
            "failed_at": datetime.now().isoformat(),
            "retry_count": 0,
        })
        self._save_json(self.failed_queue_file, self._failed_queue)

    def get_failed_queue(self) -> List[dict]:
        """실패 큐 조회"""
        return self._failed_queue.get("items", [])

    def remove_from_failed_queue(self, date_str: str):
        """실패 큐에서 특정 날짜 제거 (재전송 성공 시)"""
        items = self._failed_queue.get("items", [])
        self._failed_queue["items"] = [
            item for item in items
            if item.get("payload", {}).get("date") != date_str
        ]
        self._save_json(self.failed_queue_file, self._failed_queue)

    def increment_retry_count(self, date_str: str):
        """재시도 횟수 증가"""
        for item in self._failed_queue.get("items", []):
            if item.get("payload", {}).get("date") == date_str:
                item["retry_count"] = item.get("retry_count", 0) + 1
        self._save_json(self.failed_queue_file, self._failed_queue)

    def clear_failed_queue(self):
        """실패 큐 초기화"""
        self._failed_queue = {"items": []}
        self._save_json(self.failed_queue_file, self._failed_queue)

    # ─── 내부 유틸 ───

    def _load_json(self, path: Path, default: dict) -> dict:
        """JSON 파일 안전 로드"""
        if not path.exists():
            return default.copy()
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                if not isinstance(data, dict):
                    return default.copy()
                return data
        except (json.JSONDecodeError, IOError, OSError):
            # 파일이 손상된 경우 백업 후 초기화
            backup = path.with_suffix(".json.bak")
            try:
                if path.exists():
                    path.rename(backup)
            except OSError:
                pass
            return default.copy()

    def _save_json(self, path: Path, data: dict):
        """JSON 파일 안전 저장 (atomic write)"""
        tmp_path = path.with_suffix(".json.tmp")
        try:
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            # atomic rename
            tmp_path.replace(path)
        except OSError:
            # tmp 파일 직접 쓰기 실패 시 직접 저장
            try:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
            except OSError:
                pass  # 로그로 처리 (logger는 상위에서)
