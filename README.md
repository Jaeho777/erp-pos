# POS Agent 📊

포스(POS) 단말기의 로컬 매출 데이터를 **ERP 웹 서버로 자동 전송**하는 백그라운드 에이전트

## 빠른 시작

```bash
# 의존성 설치
pip install -r requirements.txt

# 연결 테스트
python main.py --check

# 즉시 실행 (오늘 날짜)
python main.py --now

# 특정 날짜 실행
python main.py --now --date 2026-02-19

# 스케줄러 모드 (매일 22:00 자동 실행)
python main.py
```

## 설정

`config.yaml`에서 설정:

| 항목 | 설명 | 예시 |
|------|------|------|
| `api.base_url` | ERP 서버 주소 | `http://localhost:8000` |
| `reader.type` | 데이터 소스 | `csv` 또는 `access` |
| `schedule.time` | 실행 시간 | `22:00` |
| `menu_mapping` | 메뉴명 변환 | `{"POS명": "ERP명"}` |

## 데이터 소스

### CSV 모드 (개발/테스트)
`data/` 폴더에 CSV 파일 배치:
```
data/sales_20260219.csv
```

CSV 형식:
```csv
메뉴명,수량
아메리카노,45
카페라떼,30
```

### Access DB 모드 (POS 연동)
`config.yaml`에서 DB 경로와 쿼리 설정

## 테스트

```bash
python -m pytest tests/ -v
```

## 아키텍처

```
POS 프로그램 (로컬) → POS Agent → ERP Backend API → Firestore
```

플러그인 패턴으로 데이터 리더를 교체할 수 있어, POS 프로그램 변경 시 리더만 수정하면 됩니다.
