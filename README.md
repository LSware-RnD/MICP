# 불확실성 보존형 Resolver 응답 모델 — 코드·데이터·실험 결과

논문 「이종 음악 식별체계 연계를 위한 불확실성 보존형 Resolver 응답 모델 설계」(Design of an Uncertainty-Preserving Resolver Response Model for Linking Heterogeneous Music Identification Systems)의 재현 자료다. 판정 규칙의 구현, 단위 시나리오 38개, 규모 실험 코드와 결과, MusicBrainz에서 수집한 원본 응답과 가공 데이터를 담고 있다.

| 항목 | 값 |
|---|---|
| 저장소 | <https://github.com/LSware-RnD/MICP> |
| 버전 | 1.0.0 (2026-12) |
| 논문 | "이종 음악 식별체계 연계를 위한 불확실성 보존형 Resolver 응답 모델 설계", 한국소프트웨어감정평가학회 논문지 (권·호·쪽은 게재 확정 후 기재) |
| 라이선스 | 코드 MIT, 데이터 CC0 1.0, 문서·결과 CC BY 4.0 ([라이선스](#라이선스)) |
| 문의 | [GitHub Issues](https://github.com/LSware-RnD/MICP/issues) |

**English summary.** Replication package for the paper above. It contains (1) a reference implementation of a resolver response model that keeps per-source claims and reports *lookup status*, *per-relation status*, *review notices* and one *summary status* instead of silently merging or over-flagging differences between sources; (2) 38 unit scenarios; (3) simulation experiments over 9,523 recording–work queries built from a MusicBrainz snapshot (2026-10-30), with all outputs; (4) the raw API responses and the collection script. Everything runs offline with the Python 3.12 standard library; only the figure needs matplotlib and numpy. See [Reproduce](#논문-결과-재현) for the commands.

## 목차

1. [무엇을 하는 코드인가](#무엇을-하는-코드인가)
2. [폴더 구성](#폴더-구성)
3. [실행 환경](#실행-환경)
4. [빠른 시작](#빠른-시작)
5. [논문 결과 재현](#논문-결과-재현)
6. [데이터](#데이터)
7. [파일 형식](#파일-형식)
8. [모의 변수와 실험 조건](#모의-변수와-실험-조건)
9. [한계와 유의사항](#한계와-유의사항)
10. [인용](#인용)
11. [라이선스](#라이선스)
12. [사사](#사사)

## 무엇을 하는 코드인가

녹음물과 저작물의 관계는 여러 기관이 따로 관리하므로, 같은 질의에 기관마다 다른 목록이 돌아올 수 있다. 이 코드는 여러 조회처의 응답을 모은 뒤, 값을 고르거나 지우지 않고 다음 다섯 가지를 구분해 돌려준다.

| 요소 | 내용 | 값 |
|---|---|---|
| S | 조회 처리 상태 | `complete` / `partial`(사유와 미처리 조회처 포함) |
| V | 관계별 상태 | `relation_conflict`(충돌) / `confirmed`(확인) / `single_source`(단일 출처) |
| A | 질의 단위 검토 알림 | `deferred`(유보), `divergent`(불일치) |
| T | 대표 상태 | 유보 > 충돌 > 불일치 > 미언급 > 확인 > 단일 출처 중 처음 성립하는 것 |
| C | 수집한 원 주장 | 조회처별 긍정, 명시적 부정, 완전성 선언, 원 주장 주체 |

판정 규칙은 네 개다.

1. **판정 대상 식별.** 녹음물, 대상 저작물, 적용 조건을 식별하지 못하면 판정하지 않고 유보한다.
2. **관계별 상태.** (a) 명시적 부정이 있거나 (b) 유효하고 범위가 질의와 같은 완전성 선언의 목록 밖에 있으면 충돌. (c) 그 밖에는 긍정한 원 주장 주체가 2곳 이상이면 확인, 1곳이면 단일 출처.
3. **불일치 알림.** 두 출처의 긍정 목록에 공통 관계가 하나도 없으면 불일치 알림을 붙인다. 충돌은 아니다.
4. **대표 상태.** 위 우선순위로 하나를 정한다. 관계별 상태와 알림은 그대로 함께 반환한다.

세 가지 원칙이 규칙 전체에 걸려 있다.

- 미언급은 부정이 아니다. 목록이 서로 다르다는 사실만으로는 충돌로 판정하지 않는다.
- 조회 완료(`complete`)는 목록이 완전하다는 선언이 아니다.
- 확인은 출처 간 일치를 뜻하며 사실 보장이 아니다.

규칙의 정확한 정의, 의사코드, 선언이 적용되지 않는 사유, 비교 방식의 정의는 [docs/ALGORITHM.md](docs/ALGORITHM.md)에 있다.

## 폴더 구성

```
resolver/                판정 규칙 구현 (패키지)
  core.py                  조회처·레지스트리·모의 네트워크, 분산 수집(S, F, C), Referral 종료
  rules.py                 규칙 1~4, 완전성 선언, 응답 변환
examples/quickstart.py   조회처 3곳, 질의 1개짜리 최소 예제
tests/                   단위 시나리오
  scenarios.py             경계 사례 S1~S10, 예외 사례 X1~X15 정의
  test_rules.py            unittest (38개 사례 전체 포함)
  report_unit.py           시나리오 실행 → 부록 A, 부록 C 생성
experiments/             규모 실험
  run_experiments.py       141개 실행 단위(조건 × 시드), 방식 11개 비교
  analyze.py               부록 B 표, 그림, 데이터 분포, 하위집단, 판정 비용
  compare_results.py       두 결과 폴더가 같은지 비교
  export_world.py          기관별 분배와 주입 기록을 파일로 내보내기
  supplementary.py         보조 검증: 메들리 분할, 기관 변경 뒤 경로 갱신
collection/
  collect_musicbrainz.py   MusicBrainz API 수집 / 수집 원본에서 기준 관계 재구성
data/
  raw/                     수집 원본: API 응답 187개(바이트 그대로)와 응답별 메타, 호출 기록
  processed/               가공 데이터: 기준 관계 그래프, 수집 대상 목록, 수집 요약
  processed/simulated/     기본 조건의 기관별 분배, 주입 기록 (시드 7~11)
results/
  scale/                   규모 실험 결과 (summary.csv, status.csv, 질의별 결과, 그림 등)
  unit/                    단위 시나리오 결과, 메시지 예시 (JSON)
  supplementary/           보조 검증 결과
appendix/                논문의 부록
  A_unit_scenarios.md      부록 A. 단위 시나리오 전체 (38개 사례)
  B_condition_results.md   부록 B. 조건별 실험 결과 (표 B-1 ~ B-12)
  C_message_examples.md    부록 C. 입력·출력 메시지 예시 (6개)
docs/ALGORITHM.md        알고리즘 설명
```

## 실행 환경

- Python 3.12 (표준 라이브러리만 사용). 논문의 결과는 Python 3.12.10, Windows 11, Intel i7-9700, 32GB에서 만들었다.
- 그림(`fig_results.png`)을 다시 그릴 때만 `matplotlib`과 `numpy`가 필요하다(`pip install -r requirements-figure.txt`). 없으면 그림만 건너뛴다. 그림의 한글 글꼴은 맑은 고딕, AppleGothic, 나눔고딕 순으로 찾는다.
- 실험과 시험은 네트워크를 쓰지 않는다. `run_experiments.py`는 실행 중 네트워크 연결을 막아 둔다.
- 모든 명령은 저장소 최상위 폴더에서 실행한다. `-X utf8`은 Windows에서 한글 출력을 위해 붙였다.

## 빠른 시작

```bash
git clone https://github.com/LSware-RnD/MICP.git
cd MICP
python -B -X utf8 examples/quickstart.py     # 조회처 3곳의 응답을 판정해 S, V, A, T, C 출력
python -B -X utf8 tests/test_rules.py        # 단위 시험 (38개 사례)
```

코드에서 직접 쓰려면:

```python
import random
from resolver import Net, Provider, Registry, World, declaration, paper_view, resolve

world = World()
p1, p2 = Provider('P1'), Provider('P2')
world.providers = {'P1': p1, 'P2': p2}
world.registry = Registry()
for p in (p1, p2):
    world.registry.register('ISRC', 'embodies', p)   # 녹음물 → 저작물 관계 조회
world.registry.register('ISRC', 'recording', p1)     # 녹음물 자원 조회

p1.recordings['R'] = 'https://p1.example/recordings/R'
p1.embodies['R'] = {'W1'}
p1.closed_lists['R'] = declaration('R')     # P1: "R에 대한 내 목록은 이것이 전부"
p2.embodies['R'] = {'W1', 'W2'}

response, _ = resolve(world, Net(random.Random(0), fail_rate=0.0), 'R', include_work_details=False)
print(paper_view(response))
# S = complete, V = {'W1': 'confirmed', 'W2': 'relation_conflict'}, A = [], T = 'relation_conflict'
```

수집한 주장만 가지고 판정하려면 `resolver.judge(claims, negatives, claimant_maps, subject, closed_lists)`를 쓴다.

## 논문 결과 재현

| 단계 | 명령 | 소요 | 결과물 |
|---|---|---|---|
| 1. 단위 시나리오 | `python -B -X utf8 tests/report_unit.py` | 1초 | `results/unit/`, `appendix/A_unit_scenarios.md`, `appendix/C_message_examples.md` |
| 2. 규모 실험 | `python -B -X utf8 experiments/run_experiments.py --out results/rerun` | 약 1분(프로세스 7개) | `results/rerun/summary.csv`, `status.csv`, `per_query_full.csv.gz`, `manifest.json` |
| 3. 동일성 확인 | `python -B -X utf8 experiments/compare_results.py results/scale results/rerun` | 수 초 | 세 파일이 수록된 결과와 같은지 출력 |
| 4. 보조 검증 | `python -B -X utf8 experiments/supplementary.py` | 1초 | `results/supplementary/` |
| 5. 표와 그림 | `python -B -X utf8 experiments/analyze.py` | 수 초 | `appendix/B_condition_results.md`, `results/scale/fig_results.png` 등 |

- 2단계에서 `--out`을 빼면 `results/scale`을 덮어쓴다. 프로세스 수는 `--workers`로, 일부 조건만 돌리려면 `--only E-negation`처럼 지정한다.
- 모의 사건은 시드와 요청 내용의 해시로 정하므로 실행 환경이나 프로세스 수가 달라도 결과가 같다. `status.csv`의 `seconds`(실행 시간)만 달라지며 비교에서 제외한다.
- 판정 비용(표 B-10)은 `python -B -X utf8 experiments/analyze.py --cost`로 다시 잰다. 시간은 실행 환경에 따라 달라지므로 수록한 `results/scale/cost.json`과 값이 다르게 나온다.

논문의 표·그림과 파일의 대응:

| 논문 | 파일 |
|---|---|
| 5.1절 데이터 구성(녹음물 14,898개, 질의 9,523개, 관계 속성) | `results/scale/distribution.json`, `data/processed/artist_coverage.csv` |
| 표 6 대표 단위 시나리오, 5.2절 | `appendix/A_unit_scenarios.md`, `results/unit/unit_scenarios.json` |
| 4.4절 응답 예시 | `appendix/C_message_examples.md`, `results/unit/message_examples.json` |
| 표 7 판정 방식과 반대 근거 조건별 결과 | `appendix/B_condition_results.md` 표 B-1 ~ B-5 |
| 그림 3 (a)~(d) | `results/scale/fig_results.png`, `.svg` |
| 5.2절 보조 검증(메들리 79건 분할, 기관 변경 뒤 경로 갱신) | 표 B-11, B-12, `results/supplementary/` |
| 5.3절 출처 수, 중복 전달 | 표 B-6 |
| 5.3절 장애율, 재조회 | 표 B-7 |
| 5.3절 민감도, 반복 시드 | 표 B-8, B-9 |
| 5.3절 K-pop·해외 질의 비교 | `results/scale/subgroups.csv` |
| 5.3절 판정 비용 | 표 B-10, `results/scale/cost.json` |

## 데이터

### 출처

[MusicBrainz](https://musicbrainz.org)의 공식 API(`ws/2`)에서 2026년 10월 30일(UTC)에 수집하였다. 요청은 187개이며 응답을 바이트 그대로 보관하였다.

| 구분 | 대상 | 수집 범위 |
|---|---|---|
| K-pop 11팀 | BTS, BLACKPINK, IU, TWICE, Red Velvet, EXO, SEVENTEEN, Stray Kids, NewJeans, aespa, SHINee | 전체 녹음물(팀당 상한 1,500개에 도달한 팀 없음) |
| 해외 4팀 | The Beatles, Taylor Swift, ABBA, Queen | 팀당 최대 3,000개(The Beatles, Queen은 상한에서 중단) |

결과: 녹음물 14,898개, 그중 저작물과 연결된 녹음물 9,523개(질의로 사용), 저작물 1,898개, 녹음물–저작물 관계 9,726개.

### 수집 방법

`collection/collect_musicbrainz.py`가 수집 규칙 전체다.

1. 팀마다 이름·유형·국가로 아티스트를 검색해 최고 점수 1건을 택한다(동점이면 중단).
2. `recording?artist=<MBID>&inc=work-rels+isrcs`를 100건씩 넘기며 상한까지 수집한다.
3. 녹음물–저작물 관계 중 유형이 performance(`a3005666-a872-32c3-ad06-98af558e99b0`)인 것만 남긴다.
4. 처음 14팀은 항상 수집하고, 예비 팀(Queen, Michael Jackson, Beyonce 순)은 연결된 녹음물이 7,500개에 못 미칠 때만 차례로 추가한다. 실제로는 Queen까지 수집하였다.
5. 요청 간격은 1.1초이고 응답은 URL의 SHA-256 앞 24자를 이름으로 저장한다.

### 수집 원본에서 가공 데이터 다시 만들기 (네트워크 불필요)

```bash
python -B -X utf8 collection/collect_musicbrainz.py
```

`data/raw/musicbrainz_api_cache/`의 응답만으로 기준 관계 그래프를 `data/rebuilt/`에 다시 만들고, 수록한 `data/processed/reference_graph.json`과 SHA-256이 같은지 출력한다(`11fdcfc2…be01bc`).

### 새로 수집하기

```bash
python -B -X utf8 collection/collect_musicbrainz.py --online --contact "you@example.org" \
    --cache data/raw/new_cache --out data/new_snapshot
```

- MusicBrainz는 API 클라이언트가 User-Agent에 연락처를 밝히도록 요구하므로 `--contact`가 필수다.
- MusicBrainz는 계속 편집되므로 새로 수집한 결과는 수록한 스냅숏과 다르다. 논문의 수치를 재현하려면 수록한 `data/processed/reference_graph.json`을 써야 한다.
- 대상 팀을 바꾸려면 스크립트의 `ARTISTS`를, 새 그래프로 실험하려면 `run_experiments.py`의 `GRAPH`를 바꾼다.

### 데이터의 성격

- 수집한 관계는 **검증된 ISRC–ISWC 연결이 아니다.** 판정 규칙을 검증하기 위한 기준 관계로만 사용하였다.
- 저작물 연결이 없는 녹음물 5,375개는 질의에서 제외하였다. 메타데이터가 없다는 것이 저작물이 없다는 뜻은 아니기 때문이다.
- 기관, 기관별 보유 목록, 잘못된 관계, 명시적 부정, 완전성 선언, 장애는 **모두 모의로 만든 것**이며 실제 기관의 데이터가 아니다.
- 연구과제에서 작성 중인 MICP 상세 설계 문서는 이 저장소에 포함하지 않는다.

## 파일 형식

### data/raw/

| 파일 | 내용 |
|---|---|
| `musicbrainz_api_cache/<키>.json` | API 응답 원본(JSON, 바이트 그대로) |
| `musicbrainz_api_cache/<키>.meta.json` | `url`, `retrieved_at_utc`, `http_status`, `sha256`(응답 본문), `cache_key` |
| `http_attempts.jsonl` | 네트워크 호출 기록 176건(성공 172, 503 응답 후 재시도 4). `url`, `started_at_utc`, `attempt`, `http_status`, 실패 시 `error`. 응답 187개 중 15개는 같은 날 한 시간 앞선 수집에서 받은 것을 다시 쓴 것이어서 이 기록에는 없고, 수집 시각은 각 응답의 메타 파일에 있다. |

### data/processed/

| 파일 | 내용 |
|---|---|
| `reference_graph.json` | `recordings`: 녹음물 MBID → `title`, `uri`, `isrcs`, `artist_labels`, `observed_work_mbids`(연결된 저작물), `medley_attribute`, `relations`(`work_mbid`, `attributes`). `works`: 저작물 MBID → MusicBrainz의 저작물 정보(`title`, `iswcs`, `type`, `language` 등) |
| `artists.json` | 팀별 `artist_mbid`, 검색식 `query`, 상한 `cap`, `retrieved`, `api_recording_count`, `catalogue_complete` |
| `artist_coverage.csv` | 팀별 녹음물 수, 저작물 연결 유무, 미연결 비율과 Wilson 95% 구간 |
| `collection_manifest.json` | 수집 건수, 수집 규칙의 값, 수집일 |
| `registry_change_cohort.json` | 기관 변경 보조 검증에 쓰는 녹음물 450개와 모의 기관 배정(A 180, B 180, 나중에 합류하는 C 90) |
| `simulated/allocation_baseline.csv.gz` | 기본 조건(시드 7~11)에서 각 (녹음물, 저작물)을 어느 모의 기관이 긍정·부정하는지. `in_reference`=0인 행이 주입한 잘못된 관계다. |
| `simulated/injections_baseline.csv` | 주입 기록: 질의, 뺀 관계 `removed_work_mbid`, 넣은 잘못된 관계 `wrong_work_mbid`, 바꾼 기관과 상대 기관, 각 기관의 부정 제공 여부, 보조 기관의 접근 제한 여부 |

`simulated/`의 두 파일은 실험의 입력이 아니다. 실험은 시드에서 같은 구성을 매번 다시 만들며(`make_world`), 이 파일은 구성을 코드 없이 확인하기 위한 것이다. 다른 조건의 구성은 `export_world.py`의 `cfg`를 바꾸어 내보낼 수 있다.

### results/scale/

**`summary.csv`** — 한 행이 (조건, 시드, 장애율, 방식) 하나다. 1,661행 = 151개 (조건·시드·장애율) × 방식 11개.

| 열 | 뜻 |
|---|---|
| `group`, `label` | 실험 묶음과 조건 이름([실험 조건](#모의-변수와-실험-조건)) |
| `seed`, `failure` | 시드, 기관 호출 장애율 p |
| `method` | 판정 방식 (docs/ALGORITHM.md 6절) |
| `n_sources` … `retry` | 모의 변수의 값 |
| `eligible_overlap` | 소유 기관과 보조 기관이 같은 관계를 함께 보유한 질의 수(주입 대상 모집단) |
| `queries`, `normal`, `injected` | 전체 질의, 오류를 주입하지 않은 질의, 주입한 질의 |
| `wrong_returned` | 잘못된 관계가 반환된 질의 |
| `unflagged_wrong` | **충돌 미표시 오답**: 잘못된 관계가 충돌 표시 없이 반환된 질의 |
| `silent_wrong` | **무알림 오답**: 그중 질의에 어떤 알림도 없는 질의 |
| `review` | **검토 대상**: 알림(충돌, partial, 불일치)이 하나 이상인 질의 |
| `bad_flagged`, `bad_returned` | 주입한 잘못된 관계에 충돌이 표시된 질의 / 그 관계가 반환된 질의 |
| `detected_both` | 주입으로 생긴 두 관계(뺀 관계, 넣은 관계)에 모두 충돌이 표시된 질의 |
| `alerted_injected` | 주입 질의 중 알림이 있는 질의 |
| `fp_conflict`, `fp_review` | **충돌 오탐**: 비주입 질의에 붙은 충돌 표시 / 비주입 질의 중 검토 대상 |
| `*_pct`, `*_pct_lo`, `*_pct_hi` | 비율(%)과 Wilson 95% 구간. 분모는 `queries`이되 `bad_flagged_pct`(**오답 표시율**), `detection_pct`, `alerted_injected_pct`는 `injected`, `fp_*_pct`는 `normal` |

**`status.csv`** — 제안 방식의 상태 분포. 한 행이 (조건, 시드, 장애율) 하나, 151행.

| 열 | 뜻 |
|---|---|
| `T_*` | 대표 상태별 질의 수 |
| `V_*` | 관계별 상태별 관계 수 |
| `review_conflict`, `review_partial_only`, `review_divergent_only` | 검토 대상의 원인(충돌 > partial > 불일치 순으로 하나에만 계수) |
| `review_partial_transient_only`, `review_partial_access_denied` | partial의 사유: 일시 장애만 / 접근 제한 포함 |
| `bad_status_*` | 반환된 잘못된 관계의 상태 |
| `V_confirmed_without_claimant_rule`, `bad_confirmed_without_claimant_rule` | 원 주장 주체가 아니라 조회처 수로 세었을 때의 확인 수 |
| `injected_restricted_C` | 주입 질의 중 보조 기관이 접근을 제한한 질의 |
| `retries`, `seconds` | 재조회 횟수, 실행 시간(초) |

**`per_query_full.csv.gz`** — 기본 조건, 시드 7, 장애율 0·10·30%에서 제안 방식의 질의별 결과(28,569행). `rid`(녹음물 MBID), `artists`, `injected`, `S`, `S_reasons`, `T`, `divergent`, `V_conflict`·`V_confirmed`·`V_single`(관계 수), `wrong_returned`, `wrong_unflagged`, `signal`(알림 유무).

**그 밖** — `manifest.json`(실행 환경, 입력과 코드의 SHA-256), `distribution.json`(데이터 구성), `subgroups.csv`(K-pop·해외·팀별 결과), `cost.json`(판정 비용), `fig_results.png`/`.svg`(그림 3).

### results/unit/, results/supplementary/

`unit_scenarios.json`은 시나리오별 입력, 기대 결과, 실제 결과, 일치 여부를, `message_examples.json`은 부록 C의 입력·출력 메시지 6개를 담는다.

`medley_split.csv`는 배치 방식별 불일치 알림과 충돌 건수를, `registry_change_summary.csv`는 선정 방식·단계별 도달 질의 수와 반환 관계 수를, `registry_change_recovery.csv`는 사건별 회복 단계 수를 담는다.

## 모의 변수와 실험 조건

기본값은 `run_experiments.py`의 `base_cfg`에 있다. 이 값들은 실제 기관의 측정값이 아니므로 기본값에서 하나씩 바꾸어 실행하였다.

| 변수 | 기본값 | 뜻 |
|---|---|---|
| `n_sources` | 2 | 한 질의에 응답하는 출처 수(소유 기관 1 + 보조 기관). 3 이상이면 보조 기관을 추가 |
| `owner_hold` | 0.85 | 소유 기관이 기준 관계를 보유할 확률. 소유 기관은 2곳이며 녹음물을 해시로 나누어 맡는다 |
| `other_hold` | 0.70 | 보조 기관이 기준 관계를 보유할 확률(추가 기관도 같은 값) |
| `deny` | 0.05 | 보조 기관이 접근을 제한하는 질의의 비율 |
| `inj` | 0.05 | 공동 보유 질의 중 한 기관이 관계 하나를 무관한 저작물로 바꾸는 비율 |
| `neg_mode` | `both` | 명시적 부정 제공: `both`, `changed_only`, `opposing_only`, `none`, `prob`(확률 `neg_prob`), `shared_error`(두 기관이 같은 잘못된 관계) |
| `declare` | `none` | 완전성 선언: `none`, `accurate`(목록이 기준과 같을 때만 선언), `naive`(보유 목록을 모두 선언) |
| `forwarder` | False | 소유 기관의 주장을 전달하는 조회처 추가 |
| `retry` | False | 일시 장애가 난 호출을 1회 재조회 |

| 묶음 (`group`) | 조건 (`label`) | 내용 |
|---|---|---|
| `E-repro` | `repro_inj0.05`, `repro_inj0.2` | 기본 조건. 시드 7은 장애율 0·10·30%, 시드 8~11은 0% |
| `E-negation` | `neg_changed_only`, `neg_opposing_only`, `neg_none`, `neg_shared_error`, `negprob_0.25`·`0.5`·`0.75` | 명시적 부정을 누가, 얼마나 제공하는가 |
| `E-declaration` | `decl_accurate_neg_none`·`neg_both`, `decl_naive_neg_none`·`neg_both` | 완전성 선언이 정확할 때와 무분별할 때 |
| `E-sources` | `sources_3`·`5`·`10`, `sources_<k>_fail`, `forwarder_neg_both`·`neg_none` | 출처 수, 출처 수별 장애, 중복 전달 |
| `E-sensitivity` | `owner_hold_*`, `other_hold_*`, `inj_*`, `deny_*` | 민감도 |
| `E-failure` | `fail_grid`, `retry_once` | 장애율 5·20%, 재조회 1회 |

시드는 7(주 시드)과 8~11(반복)이다. 반복 시드는 결과의 안정성을 보기 위한 것이며 표본을 합친 것이 아니다. Wilson 구간은 기술 통계로만 제시하였다.

## 한계와 유의사항

- **실제 기관과 연동하지 않았다.** 기관의 응답은 공개 스냅숏 하나를 나누어 만든 모의 응답이다. 실험 수치는 규칙이 어떤 조건에서 오답을 드러내고 어떤 조건에서 판단이 제한되는지를 보이는 것이지, 실제 환경의 성능 추정이 아니다.
- **비확률 표본이다.** 대상 팀은 다양한 관계 구조가 들어가도록 고른 것이므로 결과를 모집단 추정으로 해석하면 안 된다.
- **공동 오류는 탐지하지 못한다.** 두 기관이 같은 잘못된 관계를 긍정하면 확인으로 표시된다(`neg_shared_error`, 시나리오 X10).
- **명시적 부정이나 완전성 선언이 없으면 충돌로 표시하지 못한다.** 이때는 불일치와 partial 알림만 남는다(표 B-2).
- **부정확한 완전성 선언은 충돌 오탐을 만든다**(표 B-4).
- **추가 기관의 보유율은 보조 기관과 같은 값(70%)으로 고정하였다.** 출처 수 실험(표 B-6)은 기관마다 보유율이 다른 경우를 다루지 않는다.
- 판정 비용은 Resolver 내부의 판정만 잰 것이며 네트워크 지연과 기관 처리 비용은 포함하지 않는다.
- 잠정 연결 K, 기관 Adapter, 응답 서명과 선언 주체 인증, 계층적 조회처 탐색은 구현하지 않았다.
- 메시지 구조는 현재 구현의 것이며 확정된 규격이 아니다.

## 인용

이 자료를 쓰면 논문과 자료를 함께 인용해 주기 바란다.

```
"이종 음악 식별체계 연계를 위한 불확실성 보존형 Resolver 응답 모델 설계",
한국소프트웨어감정평가학회 논문지 (권·호·쪽은 게재 확정 후 기재).

"불확실성 보존형 Resolver 응답 모델: 코드, 데이터, 실험 결과" (버전 1.0.0), 2026.
https://github.com/LSware-RnD/MICP
```

기계가 읽을 수 있는 인용 정보는 [CITATION.cff](CITATION.cff)에 있다. MusicBrainz 데이터를 쓴 결과물에는 MusicBrainz를 출처로 밝혀 주기 바란다.

## 라이선스

| 대상 | 라이선스 |
|---|---|
| 코드 (`resolver/`, `experiments/`, `tests/`, `collection/`, `examples/`) | MIT — [LICENSE](LICENSE) |
| MusicBrainz에서 온 데이터 (`data/raw/`, `data/processed/`) | CC0 1.0 — MusicBrainz 핵심 데이터의 라이선스를 따른다 |
| 실험 결과, 부록, 문서 (`results/`, `appendix/`, `docs/`, `README.md`) | CC BY 4.0 |

자세한 내용은 [LICENSE-DATA.md](LICENSE-DATA.md)에 있다.

## 사사

본 연구는 문화체육관광부 및 한국콘텐츠진흥원 부설 한국문화기술기획평가원의 2026년도 글로벌 저작권 문제해결 사업으로 수행되었음 (과제명 : K-POP 창작자 저작권 보호를 위한 블록체인 및 AI 기반 음원 사용 이력 관리 기술 개발, 과제번호 : RS-2026-25520563, 기여율 : 100%)

## 버전 기록

| 버전 | 날짜 | 내용 |
|---|---|---|
| 1.0.0 | 2026-12-14 | 논문 수정본과 함께 최초 공개 |
