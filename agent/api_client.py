"""
POS Agent - ERP API 클라이언트
ERP 백엔드 서버와 HTTP 통신을 담당합니다.

사용하는 API:
  1. POST /api/stores/activate     — 등록 코드 → API 키 교환 (1회)
  2. GET  /api/recipe-costs        — ERP 메뉴 목록 조회
  3. POST /api/agent/daily-sales   — 매출 데이터 전송
"""

import time
import logging
from typing import Optional, List, Dict

import requests


logger = logging.getLogger("pos_agent")


class APIClient:
    """
    ERP 백엔드 API 호출 클라이언트.
    
    - 등록 코드로 매장 활성화 (API 키 발급)
    - Bearer 토큰 인증
    - 매출 데이터 전송 + 재시도
    - ERP 메뉴 목록 조회
    """

    def __init__(
        self,
        base_url: str = "http://localhost:8000",
        endpoint: str = "/api/agent/daily-sales",
        api_key: str = "",
        timeout: int = 30,
        max_retries: int = 3,
        retry_delay: int = 5,
    ):
        self.base_url = base_url.rstrip("/")
        self.endpoint = endpoint
        self.url = f"{self.base_url}{endpoint}"
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self.retry_delay = retry_delay

        # requests 세션 (연결 재사용)
        self.session = requests.Session()
        self.session.headers.update({
            "Content-Type": "application/json",
            "User-Agent": "POS-Agent/1.0",
        })
        if api_key:
            self.session.headers["Authorization"] = f"Bearer {api_key}"

    # ─── 매장 활성화 (등록 코드 → API 키) ───

    def activate(self, registration_code: str) -> dict:
        """
        등록 코드로 매장을 활성화하고 API 키를 발급받습니다.
        
        Args:
            registration_code: 매장 등록 코드 (예: "A3F7XK")
        
        Returns:
            {"success": True, "store_id": "...", "api_key": "...", "store_name": "..."}
            또는 {"success": False, "error": "..."}
        """
        activate_url = f"{self.base_url}/api/stores/activate"
        try:
            logger.info(f"🔑 매장 활성화 요청: {activate_url}")
            response = self.session.post(
                activate_url,
                json={"registration_code": registration_code},
                timeout=self.timeout,
            )

            if response.status_code in (200, 201):
                data = response.json()
                logger.info(f"✅ 매장 활성화 성공: {data.get('store_name', '')}")
                return {
                    "success": True,
                    "store_id": data.get("store_id", ""),
                    "api_key": data.get("api_key", ""),
                    "store_name": data.get("store_name", ""),
                }
            else:
                error = self._extract_error(response)
                logger.error(f"❌ 매장 활성화 실패 ({response.status_code}): {error}")
                return {"success": False, "error": error}

        except requests.RequestException as e:
            logger.error(f"❌ 매장 활성화 요청 실패: {e}")
            return {"success": False, "error": str(e)}

    # ─── ERP 메뉴 목록 조회 ───

    def get_recipe_costs(self) -> dict:
        """
        ERP에 등록된 메뉴 목록을 가져옵니다.
        POS 메뉴명 매핑에 사용합니다.
        
        Returns:
            {"success": True, "menus": [{"menu_name": "아메리카노", "selling_price": 4500}, ...]}
            또는 {"success": False, "error": "..."}
        """
        recipe_url = f"{self.base_url}/api/recipe-costs"
        try:
            logger.info(f"📋 ERP 메뉴 목록 조회: {recipe_url}")
            response = self.session.get(recipe_url, timeout=self.timeout)

            if response.status_code == 200:
                data = response.json()
                menus = data if isinstance(data, list) else data.get("items", data.get("data", []))
                logger.info(f"✅ 메뉴 {len(menus)}개 조회 완료")
                return {"success": True, "menus": menus}
            else:
                error = self._extract_error(response)
                logger.error(f"❌ 메뉴 조회 실패 ({response.status_code}): {error}")
                return {"success": False, "error": error}

        except requests.RequestException as e:
            logger.error(f"❌ 메뉴 조회 요청 실패: {e}")
            return {"success": False, "error": str(e)}

    # ─── 매출 데이터 전송 ───

    def send_daily_sales(self, payload: dict) -> dict:
        """
        일일 매출 데이터를 ERP 서버로 전송합니다.
        
        Args:
            payload: {"date": "2026-02-19", "sales_by_menu": [...]}
        
        Returns:
            {"success": True/False, "status_code": ..., ...}
        """
        last_error = None

        for attempt in range(1, self.max_retries + 1):
            try:
                logger.info(f"API 전송 시도 {attempt}/{self.max_retries}: {self.url}")
                logger.debug(f"Payload: {payload}")

                response = self.session.post(
                    self.url,
                    json=payload,
                    timeout=self.timeout,
                )

                # 성공 (2xx)
                if response.status_code in (200, 201):
                    result = response.json()
                    logger.info(
                        f"✅ 전송 성공: {payload['date']} / "
                        f"{len(payload['sales_by_menu'])}개 메뉴"
                    )
                    return {
                        "success": True,
                        "status_code": response.status_code,
                        "data": result,
                    }

                # 클라이언트 에러 (4xx) — 재시도 불필요
                if 400 <= response.status_code < 500:
                    error_detail = self._extract_error(response)

                    # 인증 실패
                    if response.status_code == 401:
                        logger.error("❌ 인증 실패: API 키가 유효하지 않습니다. --activate로 재등록하세요.")
                        return {
                            "success": False,
                            "status_code": 401,
                            "error": "인증 실패",
                        }

                    # 날짜 중복 400 → 별도 표시
                    is_duplicate = (
                        response.status_code == 400
                        and ("중복" in error_detail or "duplicate" in error_detail.lower()
                             or "already" in error_detail.lower() or "exists" in error_detail.lower())
                    )

                    if is_duplicate:
                        logger.warning(
                            f"⚠️ {payload['date']} 이미 전송된 날짜입니다. "
                            f"(--force로 강제 재전송 가능)"
                        )

                    logger.error(
                        f"❌ API 에러 ({response.status_code}): {error_detail}"
                    )
                    return {
                        "success": False,
                        "status_code": response.status_code,
                        "error": error_detail,
                        "is_duplicate": is_duplicate,
                    }

                # 서버 에러 (5xx) — 재시도 대상
                last_error = f"서버 에러 ({response.status_code}): {self._extract_error(response)}"
                logger.warning(f"⚠️ {last_error} → {self.retry_delay}초 후 재시도")

            except requests.ConnectionError:
                last_error = f"연결 실패: {self.url}에 접속할 수 없습니다"
                logger.warning(f"⚠️ {last_error} → {self.retry_delay}초 후 재시도")

            except requests.Timeout:
                last_error = f"타임아웃: {self.timeout}초 내 응답 없음"
                logger.warning(f"⚠️ {last_error} → {self.retry_delay}초 후 재시도")

            except requests.RequestException as e:
                last_error = f"요청 실패: {str(e)}"
                logger.warning(f"⚠️ {last_error} → {self.retry_delay}초 후 재시도")

            # 재시도 대기 (마지막 시도가 아닐 때만)
            if attempt < self.max_retries:
                time.sleep(self.retry_delay)

        # 모든 재시도 실패
        logger.error(f"❌ 전송 최종 실패 (재시도 {self.max_retries}회 소진): {last_error}")
        return {
            "success": False,
            "status_code": 0,
            "error": last_error,
        }

    def delete_daily_sales(self, date_str: str) -> bool:
        """
        특정 날짜의 매출 데이터를 삭제합니다.
        --force 재전송 시 기존 데이터 삭제용.
        """
        delete_url = f"{self.url}/{date_str}"
        try:
            logger.info(f"🗑️ 기존 데이터 삭제: {date_str}")
            response = self.session.delete(delete_url, timeout=self.timeout)
            if response.status_code in (200, 204):
                logger.info(f"   ✅ 삭제 완료: {date_str}")
                return True
            elif response.status_code == 404:
                logger.debug(f"   삭제할 데이터 없음 (404): {date_str}")
                return True
            else:
                logger.warning(f"   ⚠️ 삭제 실패 ({response.status_code}): {self._extract_error(response)}")
                return False
        except requests.RequestException as e:
            logger.warning(f"   ⚠️ 삭제 요청 실패: {e}")
            return False

    # ─── 헬스 체크 ───

    def health_check(self) -> bool:
        """
        ERP 서버 접속 + 인증 확인.
        GET /api/recipe-costs로 확인합니다.
        """
        try:
            response = self.session.get(
                f"{self.base_url}/api/recipe-costs",
                timeout=10,
            )
            return response.status_code < 500
        except requests.RequestException:
            return False

    # ─── 내부 유틸 ───

    def _extract_error(self, response: requests.Response) -> str:
        """응답에서 에러 메시지 추출"""
        try:
            data = response.json()
            return data.get("detail", str(data))
        except Exception:
            return response.text[:200] if response.text else f"HTTP {response.status_code}"

    def close(self):
        """세션 종료"""
        self.session.close()
