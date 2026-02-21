"""
CSV Reader 테스트
"""

import os
import tempfile
import pytest

from agent.reader.csv_reader import CSVReader
from agent.reader.base import SalesItem


@pytest.fixture
def sample_csv_dir(tmp_path):
    """테스트용 CSV 파일 생성"""
    csv_content = "메뉴명,수량,금액\n아메리카노,45,202500\n카페라떼,30,150000\n바닐라라떼,15,82500\n"
    csv_file = tmp_path / "sales_20260219.csv"
    csv_file.write_text(csv_content, encoding="utf-8")
    return tmp_path


@pytest.fixture
def empty_csv_dir(tmp_path):
    """빈 CSV 파일용 디렉토리"""
    csv_content = "메뉴명,수량,금액\n"
    csv_file = tmp_path / "sales_20260219.csv"
    csv_file.write_text(csv_content, encoding="utf-8")
    return tmp_path


@pytest.fixture
def euckr_csv_dir(tmp_path):
    """EUC-KR 인코딩 CSV"""
    csv_content = "메뉴명,수량\n아메리카노,10\n카페라떼,5\n"
    csv_file = tmp_path / "sales_20260219.csv"
    csv_file.write_text(csv_content, encoding="euc-kr")
    return tmp_path


class TestCSVReader:
    """CSV 리더 기본 테스트"""

    def test_read_sales_basic(self, sample_csv_dir):
        """기본 CSV 읽기"""
        reader = CSVReader(directory=str(sample_csv_dir))
        items = reader.read_sales("2026-02-19")

        assert len(items) == 3
        assert items[0].menu == "아메리카노"
        assert items[0].quantity == 45
        assert items[1].menu == "카페라떼"
        assert items[1].quantity == 30
        assert items[2].menu == "바닐라라떼"
        assert items[2].quantity == 15

    def test_read_sales_returns_sales_items(self, sample_csv_dir):
        """반환 타입이 SalesItem인지 확인"""
        reader = CSVReader(directory=str(sample_csv_dir))
        items = reader.read_sales("2026-02-19")

        for item in items:
            assert isinstance(item, SalesItem)
            assert isinstance(item.menu, str)
            assert isinstance(item.quantity, int)

    def test_read_sales_file_not_found(self, tmp_path):
        """존재하지 않는 파일"""
        reader = CSVReader(directory=str(tmp_path))
        with pytest.raises(FileNotFoundError):
            reader.read_sales("2099-01-01")

    def test_read_sales_empty_file(self, empty_csv_dir):
        """빈 CSV 파일 (헤더만)"""
        reader = CSVReader(directory=str(empty_csv_dir))
        items = reader.read_sales("2026-02-19")
        assert len(items) == 0

    def test_read_sales_custom_columns(self, tmp_path):
        """커스텀 컬럼명"""
        csv_content = "menu_name,qty\nAmericano,20\nLatte,15\n"
        csv_file = tmp_path / "sales_20260219.csv"
        csv_file.write_text(csv_content, encoding="utf-8")

        reader = CSVReader(
            directory=str(tmp_path),
            columns={"menu": "menu_name", "quantity": "qty"},
        )
        items = reader.read_sales("2026-02-19")

        assert len(items) == 2
        assert items[0].menu == "Americano"
        assert items[0].quantity == 20

    def test_read_sales_euckr_fallback(self, euckr_csv_dir):
        """EUC-KR 인코딩 자동 감지"""
        reader = CSVReader(
            directory=str(euckr_csv_dir),
            encoding="utf-8",  # 일부러 잘못된 인코딩
        )
        items = reader.read_sales("2026-02-19")

        assert len(items) == 2
        assert items[0].menu == "아메리카노"

    def test_test_connection_with_files(self, sample_csv_dir):
        """CSV 파일이 있을 때 연결 테스트"""
        reader = CSVReader(directory=str(sample_csv_dir))
        assert reader.test_connection() is True

    def test_test_connection_empty_dir(self, tmp_path):
        """CSV 파일이 없을 때 연결 테스트"""
        reader = CSVReader(directory=str(tmp_path))
        assert reader.test_connection() is False

    def test_test_connection_missing_dir(self):
        """존재하지 않는 디렉토리"""
        reader = CSVReader(directory="/nonexistent/path")
        assert reader.test_connection() is False

    def test_to_dict(self, sample_csv_dir):
        """SalesItem.to_dict() 테스트"""
        reader = CSVReader(directory=str(sample_csv_dir))
        items = reader.read_sales("2026-02-19")

        d = items[0].to_dict()
        assert d == {"menu": "아메리카노", "quantity": 45}

    def test_date_format_handling(self, sample_csv_dir):
        """날짜 형식 변환 (YYYY-MM-DD → YYYYMMDD)"""
        reader = CSVReader(directory=str(sample_csv_dir))
        path = reader._resolve_file_path("2026-02-19")
        assert "20260219" in str(path)
