"""
POS Agent - 메인 진입점 (프로덕션)
포스 단말기 매출 데이터를 ERP 서버로 전송하는 백그라운드 에이전트

사용법:
    python main.py --activate A3F7XK      매장 등록 (최초 1회)
    python main.py --fetch-menu           ERP 메뉴 목록 조회
    python main.py                        스케줄러 모드 (매일 지정 시간)
    python main.py --now                  즉시 실행 (오늘 날짜)
    python main.py --now --date 2026-02-19  특정 날짜 실행
    python main.py --now --force          이미 전송한 날짜도 강제 재전송
    python main.py --check                연결 및 설정 테스트
    python main.py --retry                실패 큐 재전송
    python main.py --status               동기화 상태 조회
    python main.py --config path/config.yaml  설정 파일 지정
"""

import argparse
import random
import signal
import sys
import os
import time
import traceback
from datetime import datetime

# 프로젝트 루트를 path에 추가 (어디서 실행하든 동작)
PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import schedule

from agent.config import load_config, save_config, AgentConfig
from agent.logger import setup_logger
from agent.reader.csv_reader import CSVReader
from agent.reader.base import BaseReader
from agent.transformer import transform_sales, validate_payload
from agent.api_client import APIClient
from agent.sync_history import SyncHistory
from agent.validator import validate_config, print_validation_report
from agent.safety import apply_all_safety_limits


# 글로벌 상태
_running = True
_VERSION = "2.0.0"
_lock_file = None


def acquire_lock():
    """단일 인스턴스 보장 — 이미 실행 중이면 종료"""
    global _lock_file
    lock_path = os.path.join(PROJECT_ROOT, "data", ".agent.lock")
    os.makedirs(os.path.dirname(lock_path), exist_ok=True)
    try:
        _lock_file = open(lock_path, "w")
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(_lock_file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(_lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        _lock_file.write(str(os.getpid()))
        _lock_file.flush()
        return True
    except (IOError, OSError):
        return False


def release_lock():
    """락 해제"""
    global _lock_file
    if _lock_file:
        try:
            _lock_file.close()
            lock_path = os.path.join(PROJECT_ROOT, "data", ".agent.lock")
            if os.path.exists(lock_path):
                os.remove(lock_path)
        except OSError:
            pass


def create_reader(config: AgentConfig) -> BaseReader:
    """설정에 따라 적절한 리더 생성"""
    reader_type = config.reader.type.lower()

    if reader_type == "csv":
        csv_cfg = config.reader.csv
        # CSV 디렉토리를 절대경로로 해석
        csv_dir = csv_cfg.directory
        if not os.path.isabs(csv_dir):
            csv_dir = os.path.join(PROJECT_ROOT, csv_dir)
        os.makedirs(csv_dir, exist_ok=True)
        return CSVReader(
            directory=csv_dir,
            file_pattern=csv_cfg.file_pattern,
            encoding=csv_cfg.encoding,
            delimiter=csv_cfg.delimiter,
            columns=csv_cfg.columns,
        )
    elif reader_type == "access":
        from agent.reader.access_reader import AccessReader
        acc_cfg = config.reader.access
        return AccessReader(
            db_path=acc_cfg.db_path,
            query=acc_cfg.query,
            columns=acc_cfg.columns,
        )
    else:
        raise ValueError(
            f"지원하지 않는 리더 타입: '{reader_type}'\n"
            f"config.yaml의 reader.type을 'csv' 또는 'access'로 설정하세요."
        )


def create_api_client(config: AgentConfig) -> APIClient:
    """설정에 따라 API 클라이언트 생성 (Bearer 인증 포함)"""
    return APIClient(
        base_url=config.api.base_url,
        endpoint=config.api.endpoint,
        api_key=config.store.api_key,
        timeout=config.api.timeout,
        max_retries=config.api.max_retries,
        retry_delay=config.api.retry_delay,
    )


def run_sync(config: AgentConfig, date_str: str, logger, history: SyncHistory, force: bool = False) -> bool:
    """
    매출 데이터 동기화 1회 실행.
    
    1. 중복 체크 (이미 전송했으면 스킵)
    2. POS 데이터 읽기
    3. ERP 포맷으로 변환 + 검증
    4. API로 전송
    5. 이력 기록
    """
    logger.info(f"{'='*50}")
    logger.info(f"📊 매출 데이터 동기화 시작: {date_str}")
    logger.info(f"{'='*50}")

    # 0. 중복 체크
    if not force and history.is_already_synced(date_str):
        logger.info(f"⏭️  {date_str} 이미 전송됨 (--force로 강제 재전송 가능)")
        return True

    # 1. 리더 생성
    try:
        reader = create_reader(config)
        logger.info(f"📂 데이터 소스: {config.reader.type}")
    except ImportError as e:
        logger.error(f"필요한 패키지 미설치: {e}")
        return False
    except Exception as e:
        logger.error(f"리더 생성 실패: {e}")
        return False

    # 2. 데이터 읽기
    try:
        items = reader.read_sales(date_str)
        if not items:
            logger.warning(f"⚠️ {date_str} 매출 데이터가 없습니다 (0건).")
            return False
        logger.info(f"📋 읽은 데이터: {len(items)}개 항목")
        for item in items:
            logger.info(f"   • {item.menu}: {item.quantity}개")
    except FileNotFoundError as e:
        logger.error(f"📁 데이터 파일 없음: {e}")
        return False
    except ValueError as e:
        logger.error(f"📄 데이터 파싱 오류: {e}")
        return False
    except Exception as e:
        logger.error(f"데이터 읽기 실패: {e}")
        logger.debug(traceback.format_exc())
        return False

    # 3. 변환 + 검증
    try:
        payload = transform_sales(
            items=items,
            date_str=date_str,
            menu_mapping=config.menu_mapping,
        )
    except Exception as e:
        logger.error(f"데이터 변환 실패: {e}")
        return False

    errors = validate_payload(payload)
    if errors:
        for err in errors:
            logger.error(f"검증 오류: {err}")
        return False

    total_qty = sum(m["quantity"] for m in payload["sales_by_menu"])
    menu_count = len(payload["sales_by_menu"])
    logger.info(f"🔄 변환 완료: {menu_count}개 메뉴, 총 {total_qty}개 판매")

    # 4. API 전송
    client = create_api_client(config)

    try:
        # --force인 경우 기존 데이터 삭제 후 재전송
        # (ERP 서버는 같은 날짜 중복 시 400 에러를 반환하므로)
        if force:
            client.delete_daily_sales(date_str)

        result = client.send_daily_sales(payload)

        if result["success"]:
            logger.info(f"✅ 전송 완료! ({date_str})")
            # 이력 기록
            history.mark_synced(date_str, menu_count, total_qty)
            # 실패 큐에서 제거 (재전송 성공)
            history.remove_from_failed_queue(date_str)
            return True
        else:
            error_msg = result.get("error", "알 수 없는 오류")
            logger.error(f"❌ 전송 실패: {error_msg}")
            # 실패 큐에 저장 (나중에 재전송)
            history.add_to_failed_queue(payload, error_msg)
            return False
    except Exception as e:
        logger.error(f"전송 중 예외: {e}")
        logger.debug(traceback.format_exc())
        history.add_to_failed_queue(payload, str(e))
        return False
    finally:
        client.close()


def retry_failed(config: AgentConfig, logger, history: SyncHistory) -> int:
    """실패 큐의 데이터 재전송. 성공 수 반환."""
    failed = history.get_failed_queue()
    if not failed:
        logger.info("✅ 실패 큐가 비어있습니다. 재전송할 데이터 없음.")
        return 0

    logger.info(f"🔄 실패 큐 재전송: {len(failed)}건")
    success_count = 0

    client = create_api_client(config)

    try:
        for item in failed[:]:  # 복사본으로 순회
            payload = item.get("payload", {})
            date_str = payload.get("date", "?")
            retry_count = item.get("retry_count", 0)

            # 최대 10회 재시도 제한
            if retry_count >= 10:
                logger.warning(f"⚠️ {date_str}: 재시도 10회 초과. 수동 처리 필요.")
                continue

            logger.info(f"   재전송: {date_str} (시도 #{retry_count + 1})")
            result = client.send_daily_sales(payload)

            if result["success"]:
                total_qty = sum(m["quantity"] for m in payload.get("sales_by_menu", []))
                menu_count = len(payload.get("sales_by_menu", []))
                history.mark_synced(date_str, menu_count, total_qty)
                history.remove_from_failed_queue(date_str)
                logger.info(f"   ✅ {date_str} 재전송 성공!")
                success_count += 1
            else:
                history.increment_retry_count(date_str)
                logger.warning(f"   ❌ {date_str} 재전송 실패: {result.get('error')}")
    finally:
        client.close()

    logger.info(f"🔄 재전송 결과: {success_count}/{len(failed)} 성공")
    return success_count


def show_status(config: AgentConfig, history: SyncHistory):
    """동기화 상태 출력"""
    print(f"\n📊 POS Agent v{_VERSION} 상태")
    print(f"{'='*50}")
    print(f"   매장: {config.store.store_name or '(미등록)'}")
    print(f"   API: {config.api.url}")
    print(f"   리더: {config.reader.type}")
    print(f"   스케줄: 매일 {config.schedule.time}")
    print(f"   등록 상태: {'✅ 등록됨' if config.store.is_registered else '❌ 미등록'}")

    synced = history.get_synced_dates()
    failed = history.get_failed_queue()

    print(f"\n✅ 전송 완료: {len(synced)}건")
    if synced:
        for date, info in sorted(synced.items(), reverse=True)[:5]:
            print(f"   • {date}: {info.get('menu_count', '?')}개 메뉴, "
                  f"{info.get('total_quantity', '?')}개 판매 "
                  f"({info.get('synced_at', '')[:16]})")
        if len(synced) > 5:
            print(f"   ... 외 {len(synced) - 5}건")

    print(f"\n❌ 전송 실패 큐: {len(failed)}건")
    if failed:
        for item in failed:
            payload = item.get("payload", {})
            print(f"   • {payload.get('date', '?')}: "
                  f"재시도 {item.get('retry_count', 0)}회 "
                  f"({item.get('error', '')[:50]})")

    print()


def do_activate(config: AgentConfig, registration_code: str, config_path: str):
    """매장 활성화 (등록 코드 → API 키 교환)"""
    print(f"\n🔑 매장 활성화")
    print(f"{'='*50}")
    print(f"   등록 코드: {registration_code}")
    print(f"   ERP 서버: {config.api.base_url}")
    print()

    client = APIClient(base_url=config.api.base_url)
    result = client.activate(registration_code)
    client.close()

    if result["success"]:
        # config에 저장
        config.store.store_id = result["store_id"]
        config.store.api_key = result["api_key"]
        config.store.store_name = result.get("store_name", "")
        save_config(config, config_path)

        print(f"✅ 매장 활성화 성공!")
        print(f"   매장명: {config.store.store_name}")
        print(f"   매장 ID: {config.store.store_id}")
        print(f"   API 키: {config.store.api_key[:8]}...{'*' * 8}")
        print(f"\n   설정이 config.yaml에 자동 저장되었습니다.")
        return True
    else:
        print(f"❌ 활성화 실패: {result.get('error', '알 수 없는 오류')}")
        print(f"   등록 코드를 확인하고 다시 시도하세요.")
        return False


def do_fetch_menu(config: AgentConfig):
    """ERP 메뉴 목록 조회"""
    print(f"\n📋 ERP 메뉴 목록 조회")
    print(f"{'='*50}")

    if not config.store.is_registered:
        print("❌ 매장이 등록되지 않았습니다. --activate로 먼저 등록하세요.")
        return

    client = create_api_client(config)
    result = client.get_recipe_costs()
    client.close()

    if result["success"]:
        menus = result["menus"]
        print(f"✅ 등록된 메뉴: {len(menus)}개\n")
        for menu in menus:
            name = menu.get("menu_name", menu.get("name", "?"))
            price = menu.get("selling_price", menu.get("price", "?"))
            print(f"   • {name} — {price:,}원" if isinstance(price, (int, float)) else f"   • {name}")
        print(f"\n💡 POS 메뉴명이 위 이름과 다르면 config.yaml의 menu_mapping에 매핑을 추가하세요:")
        print(f'   menu_mapping:')
        print(f'     "POS메뉴명": "ERP메뉴명"')
    else:
        print(f"❌ 메뉴 조회 실패: {result.get('error', '알 수 없는 오류')}")


def scheduled_job(config: AgentConfig, logger, history: SyncHistory):
    """스케줄 작업 (랜덤 지연 포함)"""
    # 동시 접속 분산: 0~N분 랜덤 대기
    delay_minutes = config.schedule.random_delay_minutes
    if delay_minutes > 0:
        delay_seconds = random.randint(0, delay_minutes * 60)
        delay_display = f"{delay_seconds // 60}분 {delay_seconds % 60}초"
        logger.info(f"⏳ 동시 접속 분산: {delay_display} 대기 중...")
        time.sleep(delay_seconds)

    today = datetime.now().strftime("%Y-%m-%d")

    # 먼저 실패 큐 재전송
    retry_failed(config, logger, history)

    # 오늘 매출 전송
    run_sync(config, today, logger, history)


def signal_handler(signum, frame):
    """종료 시그널 핸들러"""
    global _running
    _running = False


def main():
    parser = argparse.ArgumentParser(
        description=f"POS Agent v{_VERSION} - 포스 매출 데이터 ERP 전송 에이전트",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
예시:
  python main.py --activate A3F7XK      매장 등록 (최초 1회)
  python main.py --fetch-menu           ERP 메뉴 목록 조회
  python main.py                        스케줄러 모드 (매일 지정 시간)
  python main.py --now                  즉시 실행 (오늘 날짜)
  python main.py --now --date 2026-02-19  특정 날짜 실행
  python main.py --now --force          이미 전송한 날짜도 강제 재전송
  python main.py --check                연결 및 설정 테스트
  python main.py --retry                실패 큐 재전송
  python main.py --status               동기화 상태 조회
        """,
    )
    parser.add_argument("--config", type=str, default=None, help="설정 파일 경로")
    parser.add_argument("--activate", type=str, metavar="CODE", help="등록 코드로 매장 활성화")
    parser.add_argument("--fetch-menu", action="store_true", help="ERP 메뉴 목록 조회")
    parser.add_argument("--now", action="store_true", help="즉시 1회 실행")
    parser.add_argument("--date", type=str, default=None, help="동기화 날짜 (YYYY-MM-DD)")
    parser.add_argument("--force", action="store_true", help="이미 전송된 날짜도 강제 재전송")
    parser.add_argument("--check", action="store_true", help="연결 및 설정 테스트")
    parser.add_argument("--retry", action="store_true", help="실패 큐 재전송")
    parser.add_argument("--status", action="store_true", help="동기화 상태 조회")
    parser.add_argument("--version", action="version", version=f"POS Agent v{_VERSION}")

    args = parser.parse_args()

    # 설정 로드
    config_path = args.config
    if config_path is None:
        config_path = os.path.join(PROJECT_ROOT, "config.yaml")

    try:
        config = load_config(config_path)
    except Exception as e:
        print(f"❌ 설정 파일 로드 실패: {e}")
        print(f"   설정 파일 경로: {config_path}")
        sys.exit(1)

    # 로거 설정
    log_dir = config.logging.directory
    if not os.path.isabs(log_dir):
        log_dir = os.path.join(PROJECT_ROOT, log_dir)

    logger = setup_logger(
        level=config.logging.level,
        log_dir=log_dir,
        max_days=config.logging.max_days,
    )

    # ─── 안전 격리 적용 (다른 프로그램 보호) ───
    apply_all_safety_limits(PROJECT_ROOT, max_memory_mb=100)

    # ─── 매장 활성화 모드 (등록 불요) ───
    if args.activate:
        success = do_activate(config, args.activate, config_path)
        sys.exit(0 if success else 1)

    # ─── 메뉴 조회 모드 ───
    if args.fetch_menu:
        do_fetch_menu(config)
        return

    # 동기화 이력
    data_dir = config.reader.csv.directory if config.reader.type == "csv" else os.path.join(PROJECT_ROOT, "data")
    if not os.path.isabs(data_dir):
        data_dir = os.path.join(PROJECT_ROOT, data_dir)
    history = SyncHistory(data_dir=data_dir)

    # ─── 상태 조회 모드 ───
    if args.status:
        show_status(config, history)
        return

    # ─── 설정 검증 (모든 모드에서) ───
    is_valid, errors, warnings = validate_config(config)

    if not is_valid:
        print("\n❌ 설정 오류 (반드시 수정 필요):")
        for err in errors:
            print(f"   • {err}")
        if warnings:
            print("\n⚠️  설정 경고:")
            for warn in warnings:
                print(f"   • {warn}")
        sys.exit(1)

    if warnings:
        for warn in warnings:
            logger.warning(warn)

    # ─── 연결 테스트 모드 ───
    if args.check:
        print(f"\n🔍 POS Agent v{_VERSION} 연결 테스트")
        print(f"{'='*50}")
        print(f"   매장: {config.store.store_name or '(미등록)'}")
        print(f"   등록 상태: {'✅ 등록됨' if config.store.is_registered else '❌ 미등록 (--activate 필요)'}")

        # 설정 검증 출력
        print_validation_report(config)

        # 데이터 소스 테스트
        try:
            reader = create_reader(config)
            if reader.test_connection():
                print("✅ 데이터 소스 연결 OK")
                if hasattr(reader, "list_available_dates"):
                    dates = reader.list_available_dates()
                    if dates:
                        print(f"   사용 가능한 날짜: {', '.join(dates[:5])}")
            else:
                print("⚠️  데이터 소스 연결 실패 (파일/DB 확인)")
        except Exception as e:
            print(f"❌ 데이터 소스 에러: {e}")

        # API 서버 테스트
        client = create_api_client(config)
        if client.health_check():
            print(f"✅ ERP API 서버 연결 OK: {config.api.base_url}")
        else:
            print(f"⚠️  ERP API 서버 연결 실패: {config.api.base_url}")
        client.close()

        print()
        return

    # ─── 등록 확인 ───
    if not config.store.is_registered:
        print("\n❌ 매장이 등록되지 않았습니다.")
        print("   먼저 등록 코드로 활성화하세요:")
        print(f"   python main.py --activate <등록코드>")
        sys.exit(1)

    logger.info(f"🚀 POS Agent v{_VERSION} 시작")
    logger.info(f"   매장: {config.store.store_name}")
    logger.info(f"   API: {config.api.url}")
    logger.info(f"   리더: {config.reader.type}")
    logger.info(f"   스케줄: 매일 {config.schedule.time} (±{config.schedule.random_delay_minutes}분)")

    # ─── 동시 실행 방지 ───
    if not acquire_lock():
        logger.error("❌ POS Agent가 이미 실행 중입니다. 중복 실행을 방지합니다.")
        print("❌ POS Agent가 이미 실행 중입니다.")
        sys.exit(1)

    # ─── 실패 큐 재전송 모드 ───
    if args.retry:
        retry_failed(config, logger, history)
        release_lock()
        return

    # ─── 즉시 실행 모드 ───
    if args.now:
        date_str = args.date or datetime.now().strftime("%Y-%m-%d")
        # 날짜 형식 검증
        try:
            datetime.strptime(date_str, "%Y-%m-%d")
        except ValueError:
            print(f"❌ 날짜 형식이 올바르지 않습니다: '{date_str}' (YYYY-MM-DD 필요)")
            sys.exit(1)
        success = run_sync(config, date_str, logger, history, force=args.force)
        release_lock()
        sys.exit(0 if success else 1)

    # ─── 스케줄러 모드 ───
    global _running
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)

    # 시작 시 즉시 실행
    if config.schedule.run_on_start:
        logger.info("⏰ run_on_start=true → 즉시 1회 실행")
        scheduled_job(config, logger, history)

    # 매일 지정 시간 실행
    schedule.every().day.at(config.schedule.time).do(
        scheduled_job, config=config, logger=logger, history=history
    )

    logger.info(f"⏰ 스케줄러 대기 중: 매일 {config.schedule.time}에 실행 (±{config.schedule.random_delay_minutes}분)")
    logger.info("   (Ctrl+C로 종료)")

    while _running:
        try:
            schedule.run_pending()
            time.sleep(30)  # 30초마다 체크
        except Exception as e:
            logger.error(f"스케줄러 오류: {e}")
            logger.debug(traceback.format_exc())
            time.sleep(60)

    logger.info("👋 POS Agent 종료")
    release_lock()


if __name__ == "__main__":
    main()
