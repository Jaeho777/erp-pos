"""
API Client 테스트 (mock 사용)
"""

import json
import pytest
from unittest.mock import patch, MagicMock

from agent.api_client import APIClient


@pytest.fixture
def client():
    """테스트용 API 클라이언트"""
    return APIClient(
        base_url="http://test-server:8000",
        max_retries=2,
        retry_delay=0,  # 테스트에서 대기 없음
    )


@pytest.fixture
def sample_payload():
    """테스트용 페이로드"""
    return {
        "date": "2026-02-19",
        "sales_by_menu": [
            {"menu": "아메리카노", "quantity": 45},
            {"menu": "카페라떼", "quantity": 30},
        ],
    }


class TestSendDailySales:
    """API 전송 테스트"""

    @patch("agent.api_client.requests.Session.post")
    def test_send_success(self, mock_post, client, sample_payload):
        """전송 성공 (201)"""
        mock_response = MagicMock()
        mock_response.status_code = 201
        mock_response.json.return_value = {
            "date": "2026-02-19",
            "sales_by_menu": [],
            "total_amount": 352500,
        }
        mock_post.return_value = mock_response

        result = client.send_daily_sales(sample_payload)

        assert result["success"] is True
        assert result["status_code"] == 201
        mock_post.assert_called_once()

    @patch("agent.api_client.requests.Session.post")
    def test_send_client_error_no_retry(self, mock_post, client, sample_payload):
        """4xx 에러 — 재시도하지 않음"""
        mock_response = MagicMock()
        mock_response.status_code = 400
        mock_response.json.return_value = {"detail": "이미 동일한 날짜의 데이터가 존재합니다."}
        mock_post.return_value = mock_response

        result = client.send_daily_sales(sample_payload)

        assert result["success"] is False
        assert result["status_code"] == 400
        assert "이미 동일한 날짜" in result["error"]
        mock_post.assert_called_once()  # 재시도 없음

    @patch("agent.api_client.requests.Session.post")
    def test_send_server_error_retries(self, mock_post, client, sample_payload):
        """5xx 에러 — 재시도"""
        mock_response = MagicMock()
        mock_response.status_code = 500
        mock_response.json.return_value = {"detail": "서버 오류"}
        mock_post.return_value = mock_response

        result = client.send_daily_sales(sample_payload)

        assert result["success"] is False
        assert mock_post.call_count == 2  # max_retries=2

    @patch("agent.api_client.requests.Session.post")
    def test_send_connection_error_retries(self, mock_post, client, sample_payload):
        """연결 실패 — 재시도"""
        import requests
        mock_post.side_effect = requests.ConnectionError("Connection refused")

        result = client.send_daily_sales(sample_payload)

        assert result["success"] is False
        assert "연결 실패" in result["error"]
        assert mock_post.call_count == 2  # max_retries=2

    @patch("agent.api_client.requests.Session.post")
    def test_send_timeout_retries(self, mock_post, client, sample_payload):
        """타임아웃 — 재시도"""
        import requests
        mock_post.side_effect = requests.Timeout("Read timed out")

        result = client.send_daily_sales(sample_payload)

        assert result["success"] is False
        assert "타임아웃" in result["error"]


class TestHealthCheck:
    """헬스 체크 테스트"""

    @patch("agent.api_client.requests.Session.get")
    def test_health_check_success(self, mock_get, client):
        """서버 정상"""
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_get.return_value = mock_response

        assert client.health_check() is True

    @patch("agent.api_client.requests.Session.get")
    def test_health_check_failure(self, mock_get, client):
        """서버 다운"""
        import requests
        mock_get.side_effect = requests.ConnectionError()

        assert client.health_check() is False
