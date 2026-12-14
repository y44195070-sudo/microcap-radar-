# Microcap Radar V3 · Phase 1

2026-12-14 · 설계 버전 1.0 · 운영 전환 금지

이 디렉터리는 독립 설계와 실행 가능한 계약 예시를 담는다. Python 3.11 이상에서 저장소 루트 기준으로 아래 명령을 실행한다. 네트워크, 인증 정보, 실제 투자 데이터가 필요 없다.

```sh
python -B -m unittest discover -s v3 -v
```

## 1. 경계와 배포 단위

- 편집 범위는 v3/다. V2·레거시 연구·기존 워크플로를 수정하지 않는다. V2 명단은 회귀 시험용 사본만 허용한다. 기존 점수, 고정 카드, fetch 변경 코드를 가져오지 않는다.
- 원자료와 계산 저장소는 비공개로 둔다. 공개 저장소에는 검토된 코드와 공개 가능한 요약만 둔다. 공개 전 자료별 보관·재배포 조건을 확인한다. 기존 Pages 배포는 건드리지 않는다.
- 초기 구현은 Python 표준 라이브러리와 SQLite, 정적 웹 페이지로 구성한다. 요청 때마다 외부 사이트를 읽지 않는다. 서버·결제·유료 AI 없이 재현 가능한 규칙을 우선한다.
- 공개 단위는 하나의 불변 스냅샷이다. 종목별 파일을 산발적으로 배포하지 않는다. 거래일·공개 시각·자료 관측 시각·실행 완료 시각을 구분한다. 세션은 미국 거래소 달력, 저장은 UTC, 표시는 미국 거래일과 KST를 쓴다.

## 2. 데이터 흐름과 저장 구조

1. discover가 Nasdaq Trader의 nasdaqlisted와 otherlisted에서 생성 시각, 테스트 여부, ETF를 확인한다. 보통주·ADR·클래스 여부를 별도 판별한다. 워런트·권리·유닛·우선주·펀드는 격리한다. OTC 이전은 상장주 순위에서 제외하고 과거 분석을 유지한다.
2. identity가 SEC ticker/exchange와 submissions를 대조한다. CIK는 발행인 키다. security_id는 발행인과 별도 영속 증권 키의 조합이다. 티커는 날짜별 별칭이다. 사명 변경, 티커 재사용, 복수 클래스, ADS 비율 변경은 증거가 없으면 자동 결합을 막는다.
3. collect가 원문 바이트와 조회 근거를 보관한다. 매일 EDGAR 일별 목록으로 변경 후보를 만들고 회사별 submissions와 분할 파일로 조정한다. 과거 파일을 재발견해도 원래 날짜를 오늘의 공개 시각으로 간주하지 않는다. 중단된 구간과 정정 공시는 별도 큐에서 재시도한다.
4. parse가 accession과 문서 단위로 구조화한다. 정규식 또는 XBRL이 불충분하면 미확인으로 남기고 근거 위치와 검토 사유를 기록한다. HTML·첨부·수정본 원문은 신뢰하지 않으며 화면에 직접 삽입하지 않는다.
5. derive가 수량·날짜·가격·통화·권리의 중복을 정리한다. rank는 검증된 입력만 읽는다. publish가 단일 스냅샷과 예상 화면표를 만들고 verify가 실제 응답과 DOM을 독립 검증한다.

| 테이블 | 기본 키와 핵심 열 | 보존 규칙 |
|---|---|---|
| issuer, security, alias | cik, security_id, venue + symbol + valid_from, valid_to, class, ADS ratio | 종료 구간을 보존하고 같은 시장의 겹치는 별칭을 차단 |
| capture | sha256 + request_id, URL, 요청 조건 해시, HTTP, retrieved_at, 라이선스 | 헤더·비밀값 제외, 같은 바이트의 재조회 이력 별도 기록 |
| filing, document | accession, accession + document_name, accepted_at, form, file_no, amendment_of | 색인·원문·첨부의 처리 상태를 각각 기록 |
| fact_revision | fact_id + revision, security_id, metric, value, unit, as_of, known_at, retrieved_at, source_id, locator, evidence_sha, status, supersedes | 추가 전용. 정정 전 시점 조회를 유지 |
| instrument, supply_event | instrument_id, underlying_lot_id, accession, 조건 원문, 수량·금액·상한·발효일 | 한 물량을 여러 등록서에 중복 계산하지 않음 |
| calculation | calc_id, formula_version, input_fact_ids, units, bounds, assumptions | 재계산 시 새 버전 생성 |
| release, coverage | release_id, cutoff, universe_hash, policy_hash, counts, last_success, errors | 실행별 누락 목록·근거·출처별 날짜 기록 |
| prediction, outcome | immutable prediction_id, horizon, model_version / prediction_id, observable_at | 경로와 권한 분리. 예측 프로세스에 결과 조회 권한 없음 |

## 3. 수집 정책

- SEC는 접수번호, 문서명, 본문 위치와 원문 SHA-256을 함께 저장한다. 연락처가 포함된 User-Agent를 실행 환경에서만 공급한다. 전체 워커 합계 초당 4회 이내로 시작한다. 429와 5xx는 지연 후 최대 3회, 403은 중단 후 원인 기록. 응답 형식과 본문 검사를 통과해야 성공이다.
- 일별 목록은 작업 대기열이다. 해당 날짜와 다른 filingDate도 감사 로그에 남긴다. 수집 시작 시 최근 5거래일을 겹쳐 읽고 매주 분할 목록과 재조정한다. 누락 날짜는 별도 백필한다. 접근 불가 원문을 ‘공시 없음’으로 처리하지 않는다.
- FINRA 공매 잔고는 공표된 결제일 파티션을 명시하고 페이지별 날짜, 건수, 중복, 개정 여부를 검사한다. 마지막 페이지와 완전성을 확인한다. 일별 공매 거래량은 별도 지표다. Reg SHO는 거래소별 해당 날짜 파일의 상태만 인정한다. 파일 누락은 미등재와 구분한다.
- 시세·분할·상장 상태·거래일은 유효 세션을 검증한다. 이전 시세는 날짜와 경고를 붙여 과거 탭에서만 노출한다. CTB·Borrow는 제공처, 관측 시각과 단위를 명시하고 유효 출처가 없으면 UNKNOWN이다.
- 반복 실행은 요청 종류, 발행인, 원문 식별자, 본문 해시, 파서 버전으로 중복을 차단한다. 수집 중 실패한 페이지가 있으면 해당 구간의 완료 시각을 전진시키지 않는다.

## 4. 시간과 증거

실운영 재생은 as_of ≤ known_at ≤ retrieved_at ≤ cutoff를 요구한다. 미래 일정은 발표된 사실의 기준 시각과 예정일을 따로 저장한다. 실제 성패를 일정 필드로 밀어 넣지 않는다. 과거 시점에 뒤늦게 확보한 자료는 별도 역사 재구성 영역에 두고 공개 시각이 입증된 경우에만 사용할 수 있다. 모의 재구성과 당시 실운영 성과를 합치지 않는다. 봉인된 평가 구간은 접근하지 않는다.

FACT는 근거 있는 관측, ESTIMATE는 공식·가정이 있는 계산, HYPOTHESIS는 반증 조건을 둔 서술, UNKNOWN은 값이 null이고 사유가 있는 상태다. 모순된 수치는 원문을 모두 보존하고 미해결로 표시한다. 공시를 수집한 날짜로 모든 지표의 기준일을 갱신하지 않는다.

## 5. 포렌식과 발굴

등록서 S-1/F-1/S-3/F-3, 수정본, EFFECT, 424B 계열, 계약 첨부, 8-K/6-K, 10-Q/K와 20-F 등의 연결은 file number, accession, 증권 종류와 원문 조건으로 확인한다. 등록·발행·행사·전환·재판매 허용·실제 매도는 서로 다른 상태다. 같은 기초 주식의 재판매 등록은 추가 발행으로 더하지 않는다. ATM·Shelf 잔액은 금액, 워런트는 수량·행사가·만기, 변동가는 전환 할인·하한·리셋과 시나리오별 범위를 저장한다.

- O/S는 클래스별 최신 근거와 이후 실제 발행·소각·병합을 연결한다. 유통량은 중복 보유자, 매각 제한, 공개 시차가 정리된 범위만 추정한다. 달러 기준 public float를 주식 수로 읽지 않는다.
- Short Float는 같은 시점과 클래스·분할 기준으로 맞춘 공매 잔고와 유통량이 있을 때만 계산한다. 현금 런웨이는 사용 가능 현금과 동일 통화의 기간별 영업현금 유출을 이용한다. 분모가 유효하지 않으면 산출하지 않는다.
- 상장 통지, 이의신청, 연장, 역분할 권한·결의·효력일은 별도 사건이다. 계약 체결과 종결, 임상 일정과 발표, 예상 유입액과 실제 입금도 구분한다.
- 초기 발굴은 시총이 검증된 3억 달러 이하를 설정값으로 제안한다. 미확인은 별도 큐에 둔다. 저유통, 공급 제약, 공매 압력, 임박 일정은 독립 필터다. 점수 정책 승인과 과거 검증 전에는 확률·종합 순위를 제공하지 않는다. 누락 데이터로 점수를 올리지 않는다.

## 6. 화면과 배포

홈·랭킹·발굴·상세는 동일 release_id와 증거를 읽는다. 상세에는 요약, 반증, 기준일, 공급 시간표와 원문 링크를 둔다. 구조 점수와 검증된 모델 확률은 분리한다. 필수 지표가 오래되면 순위에서 격리하고 데이터 공백 탭에 이유를 표시한다.

초기에는 수동 실행만 허용한다. 이후 단일 작성자와 실행 잠금을 두고 후보 생성 → 로컬 검사 → 미리보기 검증 → 원자적 포인터 전환 → 공개 URL 및 브라우저 확인 순으로 진행한다. 후보마다 예상 종목 집합을 별도 고정한다. 배포 전 실패 시 기존 포인터를 유지하고 전환 후 실패 시 이전 검증본으로 되돌린 뒤 다시 검사한다. 취소·부분 성공·커밋 성공은 배포 성공과 구분한다.

## 7. 구현 경계와 다음 단계

contracts.py는 일부 계량 필드, 가상 증권 ID, 조회 시각, 출처 형태, FINRA 결제일, 스냅샷 결정성, 관찰된 화면 셀 비교만 검증한다. 현재 SI 검사는 결제일 일치만 보며 공표일 검증은 수집기의 책임이다. 해시 문자열은 실제 원문 바이트와 별도로 대조해야 한다. 화면 테스트는 합성 관측값이다. 브라우저 실행, 실제 저장, 유효기간, 파생값 계보, 공급 계산, 시세 수집, 자동 롤백은 구현되지 않았다.

Phase 2 첫 통과 조건은 비공개 후보 저장소에서 목록 대조, 이력 분할 합산, 원문 해시 대조, 무변경 재실행, 누락 페이지와 형식 오류의 차단을 재현하는 것이다. Phase 3은 공시 표본과 수동 정답 비교, Phase 4는 중복·누락·미래정보 검사를 통과한 필터와 점수, Phase 5는 실제 모바일 화면, Phase 6은 배포 후 검증과 복구, Phase 7은 과거 재생과 모의 운영을 맡는다. 연구 통합은 이후 별도 승인된 기준으로 처리한다.

참고 문서 · [SEC API](https://www.sec.gov/search-filings/edgar-application-programming-interfaces) · [SEC 접근 지침](https://www.sec.gov/search-filings/edgar-search-assistance/accessing-edgar-data) · [Nasdaq 목록](https://www.nasdaqtrader.com/Trader.aspx?id=SymbolDirDefs) · [FINRA API](https://developer.finra.org/docs) · [FINRA 일정](https://www.finra.org/filing-reporting/regulatory-filing-systems/short-interest)
