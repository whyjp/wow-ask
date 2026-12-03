# 세트 v4 재채점 (전후)

세트 v3 → v4: 채점 `needs`와 도구 호출 체크에 `local_list` 대안을 추가했다(CQ-003, 004, 024, 037, 077, 113, 138, 145, 150). 이전 값은 문항의 `needs_prev`, `desc_prev`에 남겼다. 채점기 판(`SCORER_VERSION`)과 `eval_score.py`는 그대로다(`needs`의 `|` 대안 표기와 설명 속 도구 이름 목록을 그대로 쓴다). 세트 해시만 바뀐다.

재채점은 저장된 `results.json`, `scores.json`에서 규칙 항목(`needs_tools`, 규칙에서 막힌 `tool_call`)만 다시 계산했다(claude 호출 없음, `bench/eval_rule_rescore.py`). 규칙이 실패에서 통과로 바뀐 `tool_call` 체크는 "설명의 나머지를 심사가 통과시킨다"고 보는 상한으로 셌다. 실제 값은 전과 상한 사이이며, 정확한 값은 심사를 다시 돌려야 나온다.

| 실행 | 평균 acc(전) | 평균 acc(상한) | 바뀐 문항 | 문항별(전 → 상한) |
|---|---|---|---|---|
| m1-all | 76.85 | 76.85 | 0 | - |
| m2-all | 78.44 | 79.33 | 5 | 024(47.06→50.59: needs_tools); 037(70.58→100.0: sources_listed, needs_tools); 077(44.85→80.15: poi, needs_tools); 113(64.71→100.0: zone_quests, needs_tools); 145(64.71→100.0: levels, needs_tools) |

m1-all은 `local_list` 도구가 없던 실행이라 바뀐 문항이 없다. m2-all의 평균 acc는 78.44에서 최대 79.33이 된다(상한). 024는 `needs_tools`만 통과하고 비교 체크는 그대로다.
