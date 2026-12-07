"""Codex CLI 실행기(docs/36e 4.3, 36b 6.2). 허용 밖 도구 이벤트는 isolation_violation. 경로 서명 재료.

채우는 묶음: B5. 실행기 계약은 `wask.executors.base.Executor`(이 패키지는 연결 계층·하네스를 import 하지 않는다).
runtime 은 `CodexCliExecutor.for_runtime(rt, *, route, model, proc_holder)` 로 실행기를 만들고 `claude_runner.ask(executor=…)` 에 넘긴다.
새 실행기는 `RunResult.extras` 에 `timing`(dict)과 `estimate`(cost_usd, turns, usage)를 채운다.
"""
from __future__ import annotations


class CodexCliExecutor:
    route_id = "codex_cli"

    @classmethod
    def for_runtime(cls, rt, *, route, model, proc_holder=None):
        raise NotImplementedError
