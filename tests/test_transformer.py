"""
Transformer 테스트
"""

import pytest
from agent.transformer import transform_sales, validate_payload
from agent.reader.base import SalesItem


class TestTransformSales:
    """데이터 변환 테스트"""

    def test_basic_transform(self):
        """기본 변환"""
        items = [
            SalesItem(menu="아메리카노", quantity=10),
            SalesItem(menu="카페라떼", quantity=5),
        ]
        result = transform_sales(items, "2026-02-19")

        assert result["date"] == "2026-02-19"
        assert len(result["sales_by_menu"]) == 2

        # 알파벳/가나다 순 정렬
        menus = {m["menu"]: m["quantity"] for m in result["sales_by_menu"]}
        assert menus["아메리카노"] == 10
        assert menus["카페라떼"] == 5

    def test_aggregate_duplicates(self):
        """동일 메뉴 수량 합산"""
        items = [
            SalesItem(menu="아메리카노", quantity=10),
            SalesItem(menu="아메리카노", quantity=5),
            SalesItem(menu="카페라떼", quantity=3),
        ]
        result = transform_sales(items, "2026-02-19")

        menus = {m["menu"]: m["quantity"] for m in result["sales_by_menu"]}
        assert menus["아메리카노"] == 15  # 10 + 5
        assert menus["카페라떼"] == 3

    def test_menu_mapping(self):
        """메뉴명 매핑 적용"""
        items = [
            SalesItem(menu="아메리카노(H)", quantity=10),
            SalesItem(menu="카페라떼(I)", quantity=5),
        ]
        mapping = {
            "아메리카노(H)": "아메리카노",
            "카페라떼(I)": "카페라떼",
        }
        result = transform_sales(items, "2026-02-19", menu_mapping=mapping)

        menus = {m["menu"]: m["quantity"] for m in result["sales_by_menu"]}
        assert "아메리카노" in menus
        assert "카페라떼" in menus
        assert "아메리카노(H)" not in menus

    def test_mapping_with_aggregation(self):
        """매핑 후 동일 메뉴 합산"""
        items = [
            SalesItem(menu="아메리카노(H)", quantity=10),
            SalesItem(menu="아메리카노(I)", quantity=5),
        ]
        mapping = {
            "아메리카노(H)": "아메리카노",
            "아메리카노(I)": "아메리카노",
        }
        result = transform_sales(items, "2026-02-19", menu_mapping=mapping)

        menus = {m["menu"]: m["quantity"] for m in result["sales_by_menu"]}
        assert menus["아메리카노"] == 15

    def test_empty_items(self):
        """빈 항목 리스트"""
        result = transform_sales([], "2026-02-19")
        assert result["date"] == "2026-02-19"
        assert result["sales_by_menu"] == []

    def test_unmapped_menu_passthrough(self):
        """매핑에 없는 메뉴는 원본 그대로"""
        items = [SalesItem(menu="신메뉴", quantity=3)]
        mapping = {"아메리카노": "AMR"}
        result = transform_sales(items, "2026-02-19", menu_mapping=mapping)

        assert result["sales_by_menu"][0]["menu"] == "신메뉴"


class TestValidatePayload:
    """페이로드 검증 테스트"""

    def test_valid_payload(self):
        """유효한 페이로드"""
        payload = {
            "date": "2026-02-19",
            "sales_by_menu": [
                {"menu": "아메리카노", "quantity": 10},
            ],
        }
        errors = validate_payload(payload)
        assert errors == []

    def test_missing_date(self):
        """날짜 누락"""
        payload = {"date": "", "sales_by_menu": [{"menu": "A", "quantity": 1}]}
        errors = validate_payload(payload)
        assert any("날짜" in e for e in errors)

    def test_invalid_date_format(self):
        """잘못된 날짜 형식"""
        payload = {"date": "20260219", "sales_by_menu": [{"menu": "A", "quantity": 1}]}
        errors = validate_payload(payload)
        assert any("형식" in e for e in errors)

    def test_empty_sales(self):
        """매출 데이터 비어있음"""
        payload = {"date": "2026-02-19", "sales_by_menu": []}
        errors = validate_payload(payload)
        assert any("비어있습니다" in e for e in errors)

    def test_invalid_quantity(self):
        """잘못된 수량"""
        payload = {
            "date": "2026-02-19",
            "sales_by_menu": [{"menu": "A", "quantity": -1}],
        }
        errors = validate_payload(payload)
        assert any("수량" in e for e in errors)

    def test_empty_menu_name(self):
        """빈 메뉴명"""
        payload = {
            "date": "2026-02-19",
            "sales_by_menu": [{"menu": "", "quantity": 1}],
        }
        errors = validate_payload(payload)
        assert any("메뉴명" in e for e in errors)
