# RRF+DB for multi-database table retrieval

**다중 데이터베이스 환경의 테이블 검색을 위한 DB별 최고 순위 기반 역순위 결합**

RRF+DB shares the best table rank in each database with every table in that database. This repository reproduces Tables 2–5 from saved lexical and semantic ranks. It also checks the database splits, question counts, and the six paired comparisons in Table 2.

## 실행 방법

Python 3.12 환경에서 저장소의 최상위 폴더로 이동해 실행한다.

```shell
python -m pip install -r requirements.txt
python -B reproduce.py
```

기본 명령은 파일 검증, DB 배정과 문항 수 대조, 검색 순위 결합, 표 2~5 집계, 신뢰구간과 Holm 보정 순서로 진행한다. 의존성 설치 후에는 네트워크나 GPU가 필요 없다. 성공하면 마지막 줄에 `All requested checks passed.`가 나온다.

- `python -B reproduce.py --quick`은 저장된 문항별 성패를 사용해 집계와 검정만 빠르게 확인한다.
- `python -B reproduce.py --inputs INPUT_FOLDER`는 [원자료 목록](selection/sources.csv)에 명시된 36개 파일을 추가로 읽어 DB 선정과 문항 추출을 처음부터 검증한다. 필요한 파일 이름과 추출 구간은 [자료 선정 절차](selection/README.md)에 정리했다.
- [결합 함수](fusion/fusion.py)의 `fuse(L, S, owner)`는 문항별 단어 순위와 의미 순위, 각 표의 소속 DB를 입력받는다. 순위는 1부터 시작하며, 반환값은 결합 점수가 높은 순서로 나열한 0부터 시작하는 열 번호다.

## 무엇을 측정했는가

한 질문에 필요한 표가 상위 다섯 자리에 모두 들어가면 성공으로 센다. 각 DB 안에서 성공한 문항의 비율을 구한 뒤 DB에 같은 비중을 주어 평균한다. Spider와 BIRD를 합칠 때는 각 출처의 평균을 절반씩 반영한다. 정답 표가 6개 이상인 문항도 실패로 포함한다.

| 의미 검색기 | 분리 카탈로그 All@5 차이 | 통합 카탈로그 All@5 차이 |
|---|---:|---:|
| BGE-small | +9.65%p | +11.00%p |
| E5-small | +9.42%p | +10.42%p |
| BGE-large | +8.53%p | +9.67%p |

차이는 DB 순위 결합에서 개발 자료로 상수를 정한 일반 RRF의 성능을 뺀 값이다. Spider와 BIRD의 같은 9,272문항을 여섯 조건으로 평가했다. 복수 표 질문에서 17.24~20.56%p 높았고 단일 표 질문에서는 3.33~5.46%p 낮았다. 전체 비교 여섯 건에 Holm 보정을 적용했다. [검정 결과](holm.csv)와 [검정 코드](holm.py)를 함께 제공한다.

방법을 고정한 뒤 별도로 평가한 SynSQL 91개 DB에서는 BGE-small의 All@5가 41.54%에서 60.70%로 올랐다. 반올림 전 차이는 19.15%p다. Spider·BIRD 통합 개발 자료에서 고른 계수 (5, 4)를 사용한 가중합은 63.29%였다. 이 검증은 표 2의 여섯 비교에 포함하지 않았다.

## 파일 안내

| 파일 | 확인할 수 있는 내용 |
|---|---|
| [선정 절차](selection/README.md)와 [문항 기록](selection/questions.csv) | 검토한 57,076개 문항의 채택 여부와 DB 배정 및 제외 근거 |
| [결합과 순위 자료](fusion/README.md) | 네 카탈로그의 입력 순위, 정답 표 위치, 개발 점수와 LR-4 계수 |
| [문항별 결과](fusion/outcomes.csv) | 서로 다른 21,838문항을 조건별로 평가한 68,198행 |
| [표 2](fusion/table2.csv)와 [표 3](fusion/table3.csv) | 검색기·카탈로그별 차이와 DB 안팎에서 발생한 실패 횟수 |
| [표 4](fusion/table4.csv)와 [표 5](fusion/table5.csv) | DB 묶음과의 유형별 비교 및 SynSQL 검증 |
| [파일 검증 목록](checksums.csv) | 각 배포 파일의 SHA-256 |

## 재현 범위와 원자료

평가용 검색 순위에서 결합과 통계 계산을 다시 수행한다. 개발 자료의 점수와 학습한 회귀 계수는 고정했다. 검색기 추론, 인코더 학습, 회귀 계수 재학습과 최종 SQL 실행은 이 재현 절차에 포함되지 않는다.

[자료별 원본 링크와 버전](selection/sources.csv)을 확인할 수 있다. 공개 벤치마크에서 유래한 DB·표 식별자와 정답 표 위치, 계산된 순위와 성패를 포함한다. 질문 원문, SQL문, DB 내용과 모델 가중치는 배포하지 않는다. 원자료를 사용하거나 재배포할 때는 각 제공처의 이용 조건을 확인한다.
