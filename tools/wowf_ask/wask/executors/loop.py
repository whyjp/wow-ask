"""ToolLoop·LoopExecutor(docs/36e 3.6): Messages 전송 위에서 도구 루프를 직접 돈다. 경로 서명 재료.

채우는 묶음: B3b. 실행기 계약은 `wask.executors.base.Executor`(이 패키지는 연결 계층·하네스를 import 하지 않는다).
runtime 은 `LoopExecutor.for_runtime(rt, *, route, model, proc_holder)` 로 실행기를 만들고 `claude_runner.ask(executor=…)` 에 넘긴다.
새 실행기는 `RunResult.extras` 에 `timing`(dict)과 `estimate`(cost_usd, turns, usage)를 채운다.
"""
from __future__ import annotations


class LoopExecutor:
    route_id = "claude_oauth"

    @classmethod
    def for_runtime(cls, rt, *, route, model, proc_holder=None):
        raise NotImplementedError
