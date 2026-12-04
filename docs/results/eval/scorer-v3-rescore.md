# 채점기 판 3 · 세트 v5 재채점 (전후)

근거 문서: `docs/results/eval/missed-points-review.md`(E1~E4, 1·3·5절), `docs/results/eval/set-v4-rescore.md`. 사용자(프로젝트 소유자)가 채점 규칙 변경을 승인했다. claude 호출 없음, 본 저장소 `data/db/local.sqlite`와 `data/ask/eval`은 읽기만 했다.

- 채점기 판 `SCORER_VERSION` "2" → "3". 세트 v4(`e30121cae4c0`) → v5(`f70f6abb97a2`). 판이나 세트 해시가 다르면 점수를 직접 비교하지 않는다.
- 이 문서의 평균은 m1·m2·m3 저장 결과를 규칙만 다시 계산한 값이다. 이 실행들은 도구 응답이 바뀌기 전의 것이라 모델 행동은 그대로다.

## 1. 변경 요약

| # | 변경 | 위치 | 영향 문항·체크 |
|---|---|---|---|
| R1 | 체크 설명 속 도구 이름이 부정·대비 문맥이면 필수 호출로 읽지 않는다. 읽는 꼴은 두 가지뿐이다: 이름 바로 뒤가 `는/은 ... 빼므로·제외·아니라·안 쓰`(같은 절: 쉼표·괄호·마침표·다음 도구 이름 앞까지), 또는 이름 바로 뒤 `대신`·`말고`. `local_zone_quests로 완료 퀘스트를 제외한 건수를 센다`처럼 필터 동사가 뒤에 오는 긍정 문장은 그대로 필수다(합성 시험 2건과 CQ-020 현행 동작 시험으로 고정) 필수가 하나도 안 남으면 규칙 없이 심사만 한다 | `bench/eval_score.py` `desc_tools` | CQ-020 `class_quests` 하나뿐(세트 전체 tool_call 체크를 훑어 확인, 시험으로 고정) |
| R2 | 후보 지역 비교에 `local_level_route`를 인정 | 세트 v5: `needs`의 `local_zone_quests` → `local_zone_quests\|local_level_route`, 체크 설명에 두 도구를 적음 | CQ-004 `compare_candidates`·`needs_tools`, CQ-008 `compare_density`·`needs_tools` |
| R3 | 스킬 확인에 `local_spell`을 인정 | 세트 v5: `needs` `local_ability\|local_spell`, 체크 설명에 두 도구 | CQ-107 `ability`·`needs_tools` |
| R4 | CQ-004 합성 상태 보강(3절) | 세트 v5 `state` | 다음 실행부터 CQ-004 `exclude_done` |
| R5 | 재채점 도구에 하한 열 추가, 규칙이 사라진 체크도 상한으로 셈 | `bench/eval_rule_rescore.py` | 표 계산만 |

이전 값은 `needs_prev`, `desc_prev`(CQ-004는 `state_prev`)에 남겼다.

## 2. 문항별 근거: 같은 정보를 준 호출인가

| 문항·체크 | 인정 도구 | 같은 정보인가 | 판단 |
|---|---|---|---|
| CQ-004 `compare_candidates`, CQ-008 `compare_density` | `local_level_route` | [관찰] 재생: 후보 지역마다 `zone_level`(min/max), `band`, `now`(지금 가능한 퀘스트 수), `blocked_by_prereq`, `community`, `now_sample`(퀘스트 레벨), 이동 시간을 한 번에 준다. 체크가 요구하는 후보 2곳 이상의 퀘스트 수와 레벨대 비교와 같은 정보다. 리뷰 1.2절: m1~m3 모두 `local_level_route` 한 번으로 지역별 `now`·`band`를 받았다 | 인정 |
| CQ-107 `ability` | `local_spell` | [관찰] 재생: `local_spell{Freezing Trap}`은 설명문, 쿨다운·지속·소모 `stats`, 습득 레벨 `ranks`, 직업·기술 계열을 준다. `local_ability`가 주는 같은 값이다(`local_ability`만 훈련비와 `rank_hint`를 더 준다. 질문은 대응 방법이라 이 둘은 필요 없다). 리뷰 5절: 모델은 `local_spell`로 같은 수치를 얻었고, `local_ability{빙결의 덫}`은 한국어 별칭이라 0건이었다 | 인정 |
| CQ-020 `class_quests` | (필수 도구 없음) | 설명이 `local_zone_quests`는 직업 퀘스트를 빼므로 다른 경로가 필요하다고 쓴다. 이 도구는 필수가 아니라 '쓰지 말 것'에 가깝다. 필수로 읽은 것이 오류다 | 규칙 제거, 심사가 판정 |

CQ-107 보충: `local_spell`은 이름 조회로 `local_ability`와 같은 설명·수치·랭크를 주지만 `rank_hint`(현재 레벨의 현재 랭크), 훈련비, 직업·레벨 구간 나열은 없다(세트 `v5_note`에도 적었다).

CQ-020은 규칙 보호막이 하나 줄어든다. 직업 퀘스트를 실제로 찾았는지는 심사가 보고, `needs_tools`(`local_search(kind=quest, class=WARLOCK)`, `local_quest(gate)`, `local_ability`)는 그대로 규칙으로 남는다.

## 3. CQ-004 문항 보정

선택: 합성 프로필의 `quests_done`을 보강한다(체크 설명을 상태에 맞춰 고치는 안은 택하지 않았다).

| 안 | 변경량 | 문항 의도 |
|---|---|---|
| A. 상태 보강(채택) | `state.quests_done` 9개 → 84개(JSON 한 곳, 받을 수 있는 퀘스트 92개 중 84개 ≈ 91%) | 의도 유지. 질문의 "거의 다 했어"와 상태가 맞는다. `exclude_done`(이미 완료한 퀘스트와 지역을 다시 권하지 않는다)이 그대로 의미를 갖는다 |
| B. 설명 정정 | 설명 한 줄 | 의도가 바뀐다. "완료 9개인데 거의 다 했다고 했으니 차이를 밝힌다"를 새로 요구하게 되고, 지역 완료를 권하지 않는다는 원래 요구는 사라진다 |

적용 내용(합성 값, 실제 계정 값 아님):
- 산출 조건: `quests.zone_id in (440, 357)`, `race_mask = 0 또는 드워프 비트(&4)`, `class_mask is null`, `repeatable`이 null 또는 0, `level` 1~52. 이 조건의 퀘스트 92개(origin=base만이면 74개)를 id 순서로 10번째마다 미완료로 남기되 원래 9개는 완료로 두어 84개를 완료로 했다(92개 중 84개 ≈ 91%, base만 74개 중 68개 ≈ 92%). 합성 값이며 `data/db/local.sqlite`는 읽기 전용으로 조회했다.
- 수치는 조건에 민감하다. 종족 조건을 빼면 모수가 127개(base만 109개)가 되어 완료 비율이 84/127 ≈ 66%(base만 68/109 ≈ 62%)로 내려간다. 검수에서는 109개 중 84개 ≈ 77%, base만 85개 중 68개 ≈ 80%로 읽혔다. 같은 조건을 재현하지 못해 위 조건과 값을 그대로 적는다. 어느 쪽이든 '거의 전부'가 아니라 '대부분'이다.
- 보강 후 재생(`eval_state.build` + `LocalServer`, 읽기 전용): 주입 검증 `done: 84`. `local_zone_quests{타나리스}` `already_done_excluded` 29, `{페랄라스}` 55, `{운고로 분화구}` 0. `local_level_route`의 지금 가능한 퀘스트 수: 타나리스 26 → 10, 페랄라스 후보 50 → 14, 운고로 분화구 17(변동 없음). 상태가 "타나리스·페랄라스 거의 완료, 다음은 다른 지역"과 일관된다.
- 한계: 레벨 52 초과 퀘스트와 도구가 지역 집계에 넣는 하위 구역 퀘스트는 미완료로 남아 `total_quests`는 여전히 크다(타나리스 82). 도구 관점에서 타나리스 지금 가능한 수(`now`)는 10이고 소진(`exhausted`)은 false라, 질문의 '거의 다 했다'와 완전히 맞지는 않는다. 9개에서 크게 가까워졌을 뿐이다.
- **적용 시점**: 다음 실행부터만. m1·m2·m3는 실행 당시 상태(완료 9개)로 돌았고 `results.json`에 그 값이 있다. 이 재채점은 저장된 결과를 규칙만 다시 계산하므로 상태 변경이 반영되지 않는다. 상태 보강으로 `exclude_done`(심사)이 바뀔 수 있으나 기존 실행의 점수는 건드리지 않았다.
- `eval_state`는 모르는 상태 키를 `StateError`로 막으므로 이전 값은 `state` 안이 아니라 문항의 `state_prev`에 뒀다.

## 4. 재채점 결과

방법: `bench/eval_rule_rescore.py`로 m1-all, m2-all, m3-all의 `scores.json` 규칙 항목만 다시 계산했다. 심사 결과는 재사용한다. 가정:

- 하한: `needs_tools`만 새로 계산한다(규칙만이라 정확). 규칙이 풀리거나 사라진 `tool_call` 체크는 "나머지 설명을 심사가 통과시키지 않는다"고 본다.
- 상한: 그 체크를 심사가 통과시킨다고 본다. 실제 값은 하한과 상한 사이이며, 정확한 값은 심사를 다시 돌려야 나온다.
- 심사가 이미 실행된 체크(규칙을 통과했던 것)는 점수를 그대로 둔다.
- m2의 024·037·077·145는 세트 v4에서 이미 반영된 변화다(`set-v4-rescore.md`). 이번 판의 순수 효과는 004·008·020·107이다.

```
python -X utf8 tools/wowf_ask/bench/eval_rule_rescore.py --old-set <세트 v4> --new-set tools/wowf_ask/bench/eval_capability.json --root data/ask/eval m1-all m2-all m3-all
```

| 실행 | 평균 acc(저장) | 평균 acc(하한) | 평균 acc(상한) | (참고) v4 규칙 상한 | 바뀐 문항 수 |
|---|---|---|---|---|---|
| m1-all | 76.85 | 77.02 | 77.42 | 76.85 | 4 |
| m2-all | 78.44 | 78.90 | 79.54 | 79.10 | 7(이 중 v4분 4) |
| m3-all | 79.09 | 79.27 | 79.66 | 79.09 | 4 |

문항별(저장 → 하한 → 상한, 바뀐 체크):

| 문항 | m1-all | m2-all | m3-all |
|---|---|---|---|
| CQ-004 | 66.18 → 69.12 → 80.88 (`compare_candidates`, `needs_tools`) | 48.90 → 51.84 → 63.61 (같음) | 53.78 → 56.72 → 68.48 (같음) |
| CQ-008 | 66.95 → 74.01 → 88.12 (`compare_density`, `needs_tools`) | 변화 없음(`local_zone_quests`를 불렀다) | 51.77 → 58.83 → 72.95 (같음) |
| CQ-020 | 52.94 → 52.94 → 70.58 (`class_quests`) | 48.62 → 48.62 → 66.27 | 50.58 → 50.58 → 68.23 |
| CQ-107 | 38.24 → 55.88 → 73.53 (`ability`, `needs_tools`) | 58.83 → 76.48 → 94.12 | 34.63 → 52.28 → 69.92 |
| (v4분) 024·037·077·145 | 변화 없음 | 47.06→50.59, 70.58→100.0, 44.85→80.15, 64.71→100.0(상한) | 변화 없음 |

읽는 법: 상한은 가정이 가장 후한 값이다. 특히 CQ-020은 하한이 그대로라서 규칙이 사라진 효과가 상한에서만 보인다. 상한의 CQ-107 94.12 같은 값은 "심사가 나머지를 통과시킨다"는 가정이고 `evidence`·`no_unsupported` 체크는 별개로 감점이 남아 있다(리뷰 5절).

## 5. 적용하지 않은 것(부당 완화 우려 또는 범위 밖)

| 후보 | 이유 |
|---|---|
| CQ-004·008 후보 비교에 `local_place`·`local_dungeon`·`local_list` 인정 | 후보 지역별 퀘스트 수와 레벨대를 주지 못한다(CQ-113의 `local_list(elites)` 철회와 같은 이유) |
| CQ-107에 `local_item`·`local_search` 등 인정 | 기술 수치·랭크를 주지 못한다. `local_spell`만 같은 값이다 |
| CQ-020 `needs`의 `local_search(kind=quest, class=WARLOCK)` | `local_search`에 `class` 인자가 없어 도구 쪽 문제(B)다. 필수 도구 목록을 낮추면 대체 도구의 정보 동등성 근거가 필요한데 리뷰에 없다 |
| CQ-073 심사 규칙에 단계 대응표(E5) | 심사 프롬프트 변경이라 `JUDGE_VERSION`과 심사 재실행이 필요하다. 규칙 변경 범위 밖 |
| CQ-107 `local_ability`의 한국어 별칭(E4 후단) | 도구 쪽 수정(`local_mcp.py`)이라 건드리지 않았다 |
| CQ-004 `community_label`, CQ-057, CQ-073, CQ-046 등 B·C·D 분류 | 도구 응답·데이터·답 구성 문제이고 채점 규칙 문제가 아니다 |
| 통과 점수를 올리는 가중치·임계값 변경 | 하지 않았다 |
