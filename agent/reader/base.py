"""
POS Agent - 데이터 리더 추상 인터페이스
모든 리더는 이 인터페이스를 구현해야 합니다.
POS 프로그램 설치 후 새 리더를 추가하면 됩니다.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List


@dataclass
class SalesItem:
    """개별 매출 항목"""
    menu: str       # 메뉴명
    quantity: int   # 판매 수량

    def to_dict(self) -> dict:
        return {"menu": self.menu, "quantity": self.quantity}


class BaseReader(ABC):
    """
    POS 데이터 리더 추상 클래스.
    
    새로운 POS 프로그램 연동 시 이 클래스를 상속받아 구현:
    
        class NewPOSReader(BaseReader):
            def read_sales(self, date_str):
                # POS DB에서 데이터 읽기
                ...
    """

    @abstractmethod
    def read_sales(self, date_str: str) -> List[SalesItem]:
        """
        특정 날짜의 매출 데이터를 읽어옵니다.
        
        Args:
            date_str: 날짜 문자열 (YYYY-MM-DD 형식)
        
        Returns:
            SalesItem 리스트
        
        Raises:
            FileNotFoundError: 데이터 파일/테이블을 찾을 수 없을 때
            ValueError: 데이터 파싱 오류
        """
        pass

    @abstractmethod
    def test_connection(self) -> bool:
        """
        데이터 소스 연결 테스트.
        
        Returns:
            연결 성공 여부
        """
        pass
