"""
Sync History 테스트 - 중복 방지 + 실패 큐
"""

import json
import pytest
from pathlib import Path

from agent.sync_history import SyncHistory


@pytest.fixture
def history(tmp_path):
    """테스트용 SyncHistory"""
    return SyncHistory(data_dir=str(tmp_path))


class TestSyncedDates:
    """전송 이력 테스트"""

    def test_initial_state(self, history):
        """초기 상태: 전송된 날짜 없음"""
        assert history.is_already_synced("2026-02-19") is False
        assert history.get_synced_dates() == {}

    def test_mark_synced(self, history):
        """전송 성공 기록"""
        history.mark_synced("2026-02-19", menu_count=10, total_quantity=158)
        assert history.is_already_synced("2026-02-19") is True
        assert history.is_already_synced("2026-02-20") is False

    def test_mark_synced_persists(self, tmp_path):
        """이력이 파일에 저장되는지 확인"""
        h1 = SyncHistory(data_dir=str(tmp_path))
        h1.mark_synced("2026-02-19", 10, 158)

        # 새 인스턴스에서도 이력이 유지되어야 함
        h2 = SyncHistory(data_dir=str(tmp_path))
        assert h2.is_already_synced("2026-02-19") is True

    def test_remove_synced(self, history):
        """이력 삭제 (재전송 허용)"""
        history.mark_synced("2026-02-19", 10, 158)
        assert history.is_already_synced("2026-02-19") is True

        history.remove_synced("2026-02-19")
        assert history.is_already_synced("2026-02-19") is False

    def test_synced_info(self, history):
        """전송 정보 확인"""
        history.mark_synced("2026-02-19", 10, 158)
        info = history.get_synced_dates()

        assert "2026-02-19" in info
        assert info["2026-02-19"]["menu_count"] == 10
        assert info["2026-02-19"]["total_quantity"] == 158
        assert "synced_at" in info["2026-02-19"]


class TestFailedQueue:
    """실패 큐 테스트"""

    def test_empty_queue(self, history):
        """초기 상태: 빈 큐"""
        assert history.get_failed_queue() == []

    def test_add_to_queue(self, history):
        """실패 데이터 큐에 추가"""
        payload = {"date": "2026-02-19", "sales_by_menu": []}
        history.add_to_failed_queue(payload, "연결 실패")

        queue = history.get_failed_queue()
        assert len(queue) == 1
        assert queue[0]["payload"]["date"] == "2026-02-19"
        assert queue[0]["error"] == "연결 실패"
        assert queue[0]["retry_count"] == 0

    def test_remove_from_queue(self, history):
        """큐에서 제거 (재전송 성공)"""
        payload = {"date": "2026-02-19", "sales_by_menu": []}
        history.add_to_failed_queue(payload, "연결 실패")

        history.remove_from_failed_queue("2026-02-19")
        assert len(history.get_failed_queue()) == 0

    def test_increment_retry(self, history):
        """재시도 카운트 증가"""
        payload = {"date": "2026-02-19", "sales_by_menu": []}
        history.add_to_failed_queue(payload, "에러")

        history.increment_retry_count("2026-02-19")
        assert history.get_failed_queue()[0]["retry_count"] == 1

        history.increment_retry_count("2026-02-19")
        assert history.get_failed_queue()[0]["retry_count"] == 2

    def test_clear_queue(self, history):
        """큐 초기화"""
        history.add_to_failed_queue({"date": "a"}, "err")
        history.add_to_failed_queue({"date": "b"}, "err")
        assert len(history.get_failed_queue()) == 2

        history.clear_failed_queue()
        assert len(history.get_failed_queue()) == 0

    def test_corrupted_file_recovery(self, tmp_path):
        """손상된 JSON 파일 복구"""
        # 손상된 파일 생성
        history_file = tmp_path / "sync_history.json"
        history_file.write_text("{{invalid json!!", encoding="utf-8")

        # SyncHistory가 안전하게 로드되어야 함
        h = SyncHistory(data_dir=str(tmp_path))
        assert h.is_already_synced("2026-02-19") is False

        # 정상 동작 확인
        h.mark_synced("2026-02-19", 5, 50)
        assert h.is_already_synced("2026-02-19") is True


class TestValidatorIntegration:
    """설정 검증 통합 테스트"""

    def test_valid_config(self):
        """유효한 기본 설정"""
        from agent.config import AgentConfig
        from agent.validator import validate_config

        config = AgentConfig()
        is_valid, errors, warnings = validate_config(config)
        assert is_valid is True
        assert len(errors) == 0

    def test_invalid_api_url(self):
        """잘못된 API URL"""
        from agent.config import AgentConfig, APIConfig
        from agent.validator import validate_config

        config = AgentConfig(api=APIConfig(base_url="not-a-url"))
        is_valid, errors, warnings = validate_config(config)
        assert is_valid is False
        assert any("URL" in e for e in errors)

    def test_invalid_schedule_time(self):
        """잘못된 스케줄 시간"""
        from agent.config import AgentConfig, ScheduleConfig
        from agent.validator import validate_config

        config = AgentConfig(schedule=ScheduleConfig(time="25:00"))
        is_valid, errors, warnings = validate_config(config)
        assert is_valid is False
        assert any("시간" in e for e in errors)

    def test_missing_reader_columns(self):
        """리더 컬럼 매핑 누락"""
        from agent.config import AgentConfig, ReaderConfig, CSVConfig
        from agent.validator import validate_config

        config = AgentConfig(
            reader=ReaderConfig(
                type="csv",
                csv=CSVConfig(columns={}),
            )
        )
        is_valid, errors, warnings = validate_config(config)
        assert is_valid is False
        assert any("menu" in e for e in errors)
