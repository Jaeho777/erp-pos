"""
POS Agent - 데이터 변환기
POS 원본 데이터 → ERP API 요청 포맷 변환
"""

from typing import Dict, List, Optional
from collections import defaultdict

from .reader.base import SalesItem


def transform_sales(
    items: List[SalesItem],
    date_str: str,
    menu_mapping: Optional[Dict[str, str]] = None,
) -> dict:
    """
    POS 매출 데이터를 ERP DailySalesCreate 형식으로 변환합니다.
    
    1. 메뉴명 매핑 적용 (POS 메뉴명 → ERP 메뉴명)
    2. 동일 메뉴 수량 합산
    3. ERP API 요청 body 생성
    
    Args:
        items: SalesItem 리스트 (리더에서 읽은 원본)
        date_str: 날짜 "YYYY-MM-DD"
        menu_mapping: POS메뉴→ERP메뉴 매핑 딕셔너리
    
    Returns:
        ERP API 요청 body:
        {
            "date": "2026-02-19",
            "sales_by_menu": [
                {"menu": "아메리카노", "quantity": 45},
                ...
            ]
        }
    """
    if menu_mapping is None:
        menu_mapping = {}

    # 1. 메뉴명 매핑 + 수량 합산
    aggregated: Dict[str, int] = defaultdict(int)

    for item in items:
        # 매핑에 있으면 변환, 없으면 원본 그대로
        erp_menu = menu_mapping.get(item.menu, item.menu)
        aggregated[erp_menu] += item.quantity

    # 2. ERP 포맷으로 변환
    sales_by_menu = [
        {"menu": menu, "quantity": qty}
        for menu, qty in sorted(aggregated.items())
        if qty > 0
    ]

    return {
        "date": date_str,
        "sales_by_menu": sales_by_menu,
    }


def validate_payload(payload: dict) -> List[str]:
    """
    API 전송 전 페이로드 검증.
    
    Args:
        payload: transform_sales()의 결과
    
    Returns:
        오류 메시지 리스트 (비어있으면 유효)
    """
    errors = []

    if not payload.get("date"):
        errors.append("날짜(date)가 비어있습니다.")

    date_str = payload.get("date", "")
    if date_str:
        parts = date_str.split("-")
        if len(parts) != 3 or not all(p.isdigit() for p in parts):
            errors.append(f"날짜 형식이 올바르지 않습니다: '{date_str}' (YYYY-MM-DD 필요)")

    sales = payload.get("sales_by_menu", [])
    if not sales:
        errors.append("매출 데이터(sales_by_menu)가 비어있습니다.")

    for item in sales:
        if not item.get("menu"):
            errors.append("메뉴명이 비어있는 항목이 있습니다.")
        qty = item.get("quantity", 0)
        if not isinstance(qty, int) or qty <= 0:
            errors.append(f"메뉴 '{item.get('menu', '?')}': 수량이 올바르지 않습니다 ({qty})")

    return errors
