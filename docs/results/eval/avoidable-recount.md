# avoidable_remote 재집계 (세트 v2 → v3)

`m1-diagnosis.md`의 D 13문항과 C 중 재표기 13문항, 모두 26문항의 `expected_gap`을 `web`으로 바꿨다(`bench/eval_capability.json` version 3, 이전 값은 문항의 `gap_prev`). 채점기(`eval_speed.py`, 판 2)는 그대로이고 `web`은 `AVOIDABLE_GAPS`(none, data)에 없으므로 avoidable에서 빠진다. 세트 해시가 달라 새 실행의 `scores.json`은 옛 실행과 `≠`로 구분된다.

재집계는 `bench/eval_gap_compare.py`가 저장된 `scores.json` 행의 `remote_total`에 두 세트의 라벨만 바꿔 적용한다(claude 호출 없음). v2 열은 저장된 값과 모두 일치한다.

| 실행 | 문항 | 원격 쓴 문항 | avoidable(세트 v2) | avoidable(세트 v3) | 저장된 값 |
|---|---|---|---|---|---|
| m1-all | 156 | 79 | 48 | 22 | 48 |
| iter-03 | 156 | 87 | 51 | 27 | 51 |
| base-02 | 156 | 81 | 46 | 21 | 46 |

- iter-03과 base-02는 채점기 판 1, m1-all은 판 2다. avoidable은 `remote_total`과 라벨만 쓰므로 판 차이에 영향을 받지 않는다.
- v3 기준 m1-all avoidable 문항: 035, 037, 042, 043, 045, 046, 055, 060, 063, 073, 077, 080, 086, 099, 109, 115, 137, 139, 143, 145, 152, 156

## 바꾸지 않은 문항

- 보고서가 원격 유지가 합리라고 하면서도 라벨 변경을 지시하지 않은 문항: 055, 060, 115(data 유지), 079(both).
- 근거가 모호해 팀 리드 결정으로 그대로 둔 문항: 086(보고서 '유지/web'), 109(보고서 '채점 확인'). 근거가 모호한 라벨은 바꾸지 않는 방침.
- 075는 `web`으로 표기했고(`gap_prev`=data) 진단 보고서의 의견은 "문항 정리(needs 보강 또는 expected_gap 수정)"였다. 팀 리드 결정으로 표기를 유지한다.
