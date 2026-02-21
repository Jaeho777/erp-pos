"""
POS Agent - Access DB 리더
Microsoft Access 데이터베이스(.mdb/.accdb)에서 매출 데이터를 읽어옵니다.
POS 프로그램 설치 후 실제 DB 스키마에 맞게 수정이 필요합니다.
"""

import os
from pathlib import Path
from typing import List, Optional

from .base import BaseReader, SalesItem


class AccessReader(BaseReader):
    """
    Access DB에서 매출 데이터를 읽는 리더.
    
    config.yaml의 reader.access 설정을 사용합니다:
    - db_path: .accdb 또는 .mdb 파일 경로
    - query: SQL 쿼리 (날짜 파라미터 포함)
    - columns: 결과 컬럼명 매핑
    
    주의: pyodbc 패키지와 Microsoft Access Database Engine이 필요합니다.
    Windows에서만 동작합니다.
    """

    def __init__(
        self,
        db_path: str = "",
        query: str = "SELECT 메뉴명, 수량 FROM 일일매출 WHERE 날짜 = ?",
        columns: Optional[dict] = None,
    ):
        self.db_path = Path(db_path) if db_path else None
        self.query = query
        self.columns = columns or {"menu": "메뉴명", "quantity": "수량"}
        self._connection = None

    def _get_connection_string(self) -> str:
        """ODBC 연결 문자열 생성"""
        if self.db_path is None:
            raise ValueError("Access DB 경로가 설정되지 않았습니다. config.yaml의 reader.access.db_path를 확인하세요.")
        
        ext = self.db_path.suffix.lower()
        if ext == ".accdb":
            driver = "Microsoft Access Driver (*.mdb, *.accdb)"
        elif ext == ".mdb":
            driver = "Microsoft Access Driver (*.mdb)"
        else:
            driver = "Microsoft Access Driver (*.mdb, *.accdb)"

        return f"DRIVER={{{driver}}};DBQ={self.db_path};"

    def _connect(self):
        """DB 연결"""
        try:
            import pyodbc
        except ImportError:
            raise ImportError(
                "pyodbc 패키지가 필요합니다.\n"
                "설치: pip install pyodbc\n"
                "또한 Microsoft Access Database Engine이 Windows에 설치되어 있어야 합니다."
            )

        conn_str = self._get_connection_string()
        self._connection = pyodbc.connect(conn_str)
        return self._connection

    def read_sales(self, date_str: str) -> List[SalesItem]:
        """
        Access DB에서 매출 데이터를 읽습니다.
        
        Args:
            date_str: "YYYY-MM-DD" 형식의 날짜
        
        Returns:
            SalesItem 리스트
        """
        if self.db_path is None or not self.db_path.exists():
            raise FileNotFoundError(
                f"Access DB 파일을 찾을 수 없습니다: {self.db_path}\n"
                "config.yaml의 reader.access.db_path를 확인하세요."
            )

        conn = self._connect()
        try:
            cursor = conn.cursor()
            cursor.execute(self.query, (date_str,))

            menu_col = self.columns.get("menu", "메뉴명")
            qty_col = self.columns.get("quantity", "수량")

            # 결과 컬럼명 확인
            col_names = [desc[0] for desc in cursor.description]
            menu_idx = None
            qty_idx = None

            for i, name in enumerate(col_names):
                if name == menu_col:
                    menu_idx = i
                elif name == qty_col:
                    qty_idx = i

            # 인덱스로 못 찾으면 순서대로 (첫 번째=메뉴, 두 번째=수량)
            if menu_idx is None:
                menu_idx = 0
            if qty_idx is None:
                qty_idx = 1

            items = []
            for row in cursor.fetchall():
                menu = str(row[menu_idx]).strip()
                try:
                    quantity = int(row[qty_idx])
                except (ValueError, TypeError):
                    continue

                if menu and quantity > 0:
                    items.append(SalesItem(menu=menu, quantity=quantity))

            return items

        finally:
            conn.close()
            self._connection = None

    def test_connection(self) -> bool:
        """
        Access DB 연결 테스트.
        """
        if self.db_path is None or not self.db_path.exists():
            return False

        try:
            conn = self._connect()
            conn.close()
            self._connection = None
            return True
        except Exception:
            return False
