"""
POS Agent - CSV 파일 리더
CSV 형식의 매출 데이터를 읽어옵니다.
개발/테스트용 및 CSV 기반 POS 시스템 연동.
"""

import csv
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from .base import BaseReader, SalesItem


class CSVReader(BaseReader):
    """
    CSV 파일에서 매출 데이터를 읽는 리더.
    
    config.yaml의 reader.csv 설정을 사용합니다:
    - directory: CSV 파일 디렉토리
    - file_pattern: 파일명 패턴 ({date} → YYYYMMDD)
    - columns: 컬럼명 매핑
    """

    def __init__(
        self,
        directory: str = "./data",
        file_pattern: str = "sales_{date}.csv",
        encoding: str = "utf-8",
        delimiter: str = ",",
        columns: Optional[dict] = None,
    ):
        self.directory = Path(directory)
        self.file_pattern = file_pattern
        self.encoding = encoding
        self.delimiter = delimiter
        self.columns = columns or {"menu": "메뉴명", "quantity": "수량"}

    def _resolve_file_path(self, date_str: str) -> Path:
        """
        날짜에 해당하는 CSV 파일 경로를 반환합니다.
        
        Args:
            date_str: "YYYY-MM-DD" 형식
        
        Returns:
            CSV 파일의 Path 객체
        """
        # YYYY-MM-DD → YYYYMMDD
        date_compact = date_str.replace("-", "")
        filename = self.file_pattern.replace("{date}", date_compact)
        return self.directory / filename

    def read_sales(self, date_str: str) -> List[SalesItem]:
        """
        CSV 파일에서 매출 데이터를 읽습니다.
        
        Args:
            date_str: "YYYY-MM-DD" 형식의 날짜
        
        Returns:
            SalesItem 리스트
        
        Raises:
            FileNotFoundError: CSV 파일이 없을 때
            ValueError: CSV 파싱 오류
        """
        file_path = self._resolve_file_path(date_str)

        if not file_path.exists():
            # 패턴 매칭으로 유사 파일 찾기 시도
            alt_files = self._find_alternative_files(date_str)
            if alt_files:
                file_path = alt_files[0]
            else:
                raise FileNotFoundError(
                    f"매출 데이터 파일을 찾을 수 없습니다: {file_path}\n"
                    f"디렉토리 '{self.directory}'에 '{self.file_pattern}' 패턴의 파일이 필요합니다."
                )

        return self._parse_csv(file_path)

    def _find_alternative_files(self, date_str: str) -> List[Path]:
        """날짜 기반 대체 파일 검색"""
        if not self.directory.exists():
            return []

        date_compact = date_str.replace("-", "")
        patterns = [
            f"*{date_compact}*",
            f"*{date_str}*",
        ]

        results = []
        for pattern in patterns:
            results.extend(self.directory.glob(f"{pattern}.csv"))

        return sorted(results)

    def _parse_csv(self, file_path: Path) -> List[SalesItem]:
        """
        CSV 파일을 파싱하여 SalesItem 리스트를 반환합니다.
        """
        items = []
        menu_col = self.columns.get("menu", "메뉴명")
        qty_col = self.columns.get("quantity", "수량")

        try:
            with open(file_path, "r", encoding=self.encoding) as f:
                reader = csv.DictReader(f, delimiter=self.delimiter)

                # 필요한 컬럼 존재 확인
                if reader.fieldnames is None:
                    raise ValueError(f"CSV 파일에 헤더가 없습니다: {file_path}")

                if menu_col not in reader.fieldnames:
                    raise ValueError(
                        f"메뉴 컬럼 '{menu_col}'을 찾을 수 없습니다.\n"
                        f"사용 가능한 컬럼: {reader.fieldnames}\n"
                        f"config.yaml의 reader.csv.columns.menu 설정을 확인하세요."
                    )

                if qty_col not in reader.fieldnames:
                    raise ValueError(
                        f"수량 컬럼 '{qty_col}'을 찾을 수 없습니다.\n"
                        f"사용 가능한 컬럼: {reader.fieldnames}\n"
                        f"config.yaml의 reader.csv.columns.quantity 설정을 확인하세요."
                    )

                for row_num, row in enumerate(reader, start=2):
                    menu = row.get(menu_col, "").strip()
                    qty_str = row.get(qty_col, "0").strip()

                    if not menu:
                        continue  # 빈 행 스킵

                    try:
                        quantity = int(float(qty_str))  # "10.0" 같은 형식도 처리
                    except (ValueError, TypeError):
                        raise ValueError(
                            f"행 {row_num}: 수량 값이 올바르지 않습니다: '{qty_str}'"
                        )

                    if quantity > 0:
                        items.append(SalesItem(menu=menu, quantity=quantity))

        except UnicodeDecodeError:
            # 인코딩 실패 시 다른 인코딩 시도
            alt_encodings = ["utf-8-sig", "cp949", "euc-kr"]
            for enc in alt_encodings:
                if enc == self.encoding:
                    continue
                try:
                    return self._parse_csv_with_encoding(file_path, enc)
                except UnicodeDecodeError:
                    continue
            raise ValueError(
                f"CSV 파일 인코딩을 감지할 수 없습니다: {file_path}\n"
                f"config.yaml의 reader.csv.encoding 설정을 확인하세요."
            )

        return items

    def _parse_csv_with_encoding(self, file_path: Path, encoding: str) -> List[SalesItem]:
        """다른 인코딩으로 CSV 파싱 재시도"""
        items = []
        menu_col = self.columns.get("menu", "메뉴명")
        qty_col = self.columns.get("quantity", "수량")

        with open(file_path, "r", encoding=encoding) as f:
            reader = csv.DictReader(f, delimiter=self.delimiter)
            for row in reader:
                menu = row.get(menu_col, "").strip()
                qty_str = row.get(qty_col, "0").strip()
                if menu and qty_str:
                    try:
                        quantity = int(float(qty_str))
                        if quantity > 0:
                            items.append(SalesItem(menu=menu, quantity=quantity))
                    except (ValueError, TypeError):
                        continue
        return items

    def test_connection(self) -> bool:
        """
        CSV 디렉토리 존재 여부 확인.
        """
        if not self.directory.exists():
            return False

        # CSV 파일이 하나라도 있는지 확인
        csv_files = list(self.directory.glob("*.csv"))
        return len(csv_files) > 0

    def list_available_dates(self) -> List[str]:
        """
        데이터가 존재하는 날짜 목록을 반환합니다.
        """
        if not self.directory.exists():
            return []

        dates = []
        for csv_file in sorted(self.directory.glob("*.csv")):
            # 파일명에서 날짜 추출 시도 (YYYYMMDD 패턴)
            name = csv_file.stem
            for part in name.split("_"):
                if len(part) == 8 and part.isdigit():
                    try:
                        dt = datetime.strptime(part, "%Y%m%d")
                        dates.append(dt.strftime("%Y-%m-%d"))
                    except ValueError:
                        continue
        return dates
