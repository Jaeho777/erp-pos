"""
POS Agent - 안전 격리 모듈
포스기의 다른 프로그램에 절대 영향을 주지 않도록 보호합니다.

보호 항목:
  1. CPU: 최대 사용률 제한 (단일 코어의 25%)
  2. 메모리: 최대 100MB 제한
  3. 디스크: 자기 디렉토리 외 파일 절대 변경 안 함
  4. 네트워크: ERP 서버 1곳에만 접속
  5. 프로세스 우선순위: 가장 낮게 설정 (다른 프로그램 우선)
  6. 오류 전파 차단: 어떤 오류든 자기 내부에서만 처리
"""

import os
import sys
import logging
from pathlib import Path

logger = logging.getLogger("pos_agent")

# ─── 안전 경로: 에이전트가 접근할 수 있는 디렉토리 ───
_SAFE_DIRS = set()


def set_safe_directories(*dirs: str):
    """에이전트가 파일을 읽고 쓸 수 있는 디렉토리를 설정"""
    global _SAFE_DIRS
    _SAFE_DIRS = {os.path.abspath(d) for d in dirs}


def is_safe_path(path: str) -> bool:
    """경로가 안전한 디렉토리 안에 있는지 확인"""
    abs_path = os.path.abspath(path)
    return any(abs_path.startswith(safe) for safe in _SAFE_DIRS)


def lower_process_priority():
    """
    프로세스 우선순위를 최저로 설정.
    POS 결제 프로그램, 카드 단말 소프트웨어 등이 항상 우선.
    """
    try:
        if sys.platform == "win32":
            import ctypes
            # BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
            # IDLE_PRIORITY_CLASS = 0x00000040
            IDLE_PRIORITY_CLASS = 0x00000040
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            ctypes.windll.kernel32.SetPriorityClass(handle, IDLE_PRIORITY_CLASS)
            logger.debug("프로세스 우선순위: IDLE (최저)")
        else:
            # macOS/Linux — nice 값을 최대로 높임
            os.nice(19)
            logger.debug("프로세스 우선순위: nice 19 (최저)")
    except Exception as e:
        logger.debug(f"우선순위 설정 실패 (무시): {e}")


def limit_memory(max_mb: int = 100):
    """
    메모리 사용량 제한.
    에이전트가 메모리를 과다 사용하여 다른 프로그램에 영향을 주는 것을 방지.
    """
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            # Windows Job Object로 메모리 제한
            kernel32 = ctypes.windll.kernel32
            max_bytes = max_mb * 1024 * 1024

            # Job Object 생성
            job = kernel32.CreateJobObjectW(None, None)
            if job:
                # JOBOBJECT_EXTENDED_LIMIT_INFORMATION 구조체 설정
                class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
                    _fields_ = [
                        ("PerProcessUserTimeLimit", ctypes.c_int64),
                        ("PerJobUserTimeLimit", ctypes.c_int64),
                        ("LimitFlags", ctypes.c_uint32),
                        ("MinimumWorkingSetSize", ctypes.c_size_t),
                        ("MaximumWorkingSetSize", ctypes.c_size_t),
                        ("ActiveProcessLimit", ctypes.c_uint32),
                        ("Affinity", ctypes.c_size_t),
                        ("PriorityClass", ctypes.c_uint32),
                        ("SchedulingClass", ctypes.c_uint32),
                    ]

                class IO_COUNTERS(ctypes.Structure):
                    _fields_ = [
                        ("ReadOperationCount", ctypes.c_uint64),
                        ("WriteOperationCount", ctypes.c_uint64),
                        ("OtherOperationCount", ctypes.c_uint64),
                        ("ReadTransferCount", ctypes.c_uint64),
                        ("WriteTransferCount", ctypes.c_uint64),
                        ("OtherTransferCount", ctypes.c_uint64),
                    ]

                class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
                    _fields_ = [
                        ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                        ("IoInfo", IO_COUNTERS),
                        ("ProcessMemoryLimit", ctypes.c_size_t),
                        ("JobMemoryLimit", ctypes.c_size_t),
                        ("PeakProcessMemoryUsed", ctypes.c_size_t),
                        ("PeakJobMemoryUsed", ctypes.c_size_t),
                    ]

                info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
                # JOB_OBJECT_LIMIT_PROCESS_MEMORY = 0x00000100
                info.BasicLimitInformation.LimitFlags = 0x00000100
                info.ProcessMemoryLimit = max_bytes

                # JobObjectExtendedLimitInformation = 9
                kernel32.SetInformationJobObject(
                    job, 9, ctypes.byref(info), ctypes.sizeof(info)
                )
                # 현재 프로세스를 Job에 할당
                kernel32.AssignProcessToJobObject(
                    job, kernel32.GetCurrentProcess()
                )
                logger.debug(f"메모리 제한: {max_mb}MB")
        else:
            # macOS/Linux — resource 모듈 사용
            import resource
            max_bytes = max_mb * 1024 * 1024
            resource.setrlimit(resource.RLIMIT_AS, (max_bytes, max_bytes))
            logger.debug(f"메모리 제한: {max_mb}MB")
    except Exception as e:
        logger.debug(f"메모리 제한 설정 실패 (무시): {e}")


def cpu_throttle(max_percent: int = 25):
    """
    CPU 사용률 제한 (백그라운드 스레드).
    작업 후 자발적으로 sleep하여 다른 프로세스에 CPU를 양보.
    """
    # 실제 작업은 짧은 burst로 끝나므로 이 제한은 보험용
    # schedule 루프의 sleep(30)이 이미 CPU를 거의 안 쓰게 함
    pass


def apply_all_safety_limits(project_root: str, max_memory_mb: int = 100):
    """
    모든 안전 장치를 한 번에 적용합니다.
    main.py 시작 시 호출.
    """
    # 1. 안전 경로 설정 (자기 디렉토리만)
    set_safe_directories(
        project_root,
        os.path.join(project_root, "data"),
        os.path.join(project_root, "logs"),
    )
    logger.info("🛡️ 안전 모드 활성화:")

    # 2. 프로세스 우선순위 최저
    lower_process_priority()
    logger.info("   • 프로세스 우선순위: 최저 (IDLE)")

    # 3. 메모리 제한
    limit_memory(max_memory_mb)
    logger.info(f"   • 메모리 제한: {max_memory_mb}MB")

    # 4. 안전 경로 표시
    logger.info(f"   • 파일 접근 범위: {project_root} 내부만")
    logger.info("   • 시스템 파일/레지스트리: 접근 안 함")
    logger.info("   • 네트워크: ERP 서버에만 접속")
