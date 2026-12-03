# 에이전트 메모리 조사 출처 (docs/19 부속)

조사일 2026-12-03. 설계 문서는 [`../../19-memory.md`](../../19-memory.md), 비교 표는 [`comparison.md`](comparison.md).

## 읽는 법

- 요약은 모두 조사자가 다시 쓴 문장이다(원문 복사 없음).
- **신뢰도 등급**
  - `A`: 1차 출처 페이지(arXiv HTML, 공식 문서, 저자 블로그)를 가져와 본문·표에서 값을 뽑았다. 단 추출은 페이지 요약 도구(소형 모델)를 거쳤으므로 표의 숫자를 사람이 눈으로 대조한 것은 아니다.
  - `B`: 검색 결과 스니펫(초록 수준)만 확인했다. 제목, 저자, 연도, 초록의 주장까지는 믿을 만하지만 세부 수치는 `[미검증]`으로 본다.
  - `C`: 2차 출처(기사, 블로그, 경쟁사 보고)이거나 제목만 확인했다.
- **보고 주체**: 벤치마크 수치는 누가 잰 것인지 적는다. 자기 시스템을 자기가 잰 수치(`자체 보고`)와 경쟁사가 잰 수치(`경쟁사 보고`)는 독립 검증이 아니다.

## 1. 서베이와 개념 틀

| # | 제목 | 저자, 연도 | URL | 한 줄 요약 | 우리에게 유용한 점 | 신뢰도 |
|---|---|---|---|---|---|---|
| S1 | A Survey on the Memory Mechanism of Large Language Model based Agents | Zeyu Zhang 외 8명(Renmin Univ., Huawei Noah's Ark), 2024-04 | https://arxiv.org/abs/2404.13501 | 에이전트 메모리가 무엇이고 왜 필요하며 어떻게 설계·평가하는지를 처음 정리했다고 밝힌 서베이(39쪽) | 쓰기/관리/읽기 연산으로 나눠 설계를 점검하는 틀 | B |
| S2 | Memory in the Age of AI Agents: A Survey: Forms, Functions and Dynamics | Yuyang Hu, Guibin Zhang 외(공저 47명), 2025-12(개정 2026-01) | https://arxiv.org/abs/2512.13564 | 형태(토큰 수준, 파라미터, 잠재), 기능(사실, 경험, 작업), 동역학(생성, 변화, 접근)의 세 축으로 분류 | 우리는 API 모델이라 토큰 수준 메모리만 가능하다는 범위 확정. 기능 축이 우리 계층(사실=전체 메모리, 작업=스레드)과 대응 | B |
| S3 | Cognitive Architectures for Language Agents (CoALA) | Sumers, Yao, Narasimhan, Griffiths(Princeton), TMLR 2024 | https://arxiv.org/abs/2309.02427 | 언어 에이전트를 메모리 모듈, 행동 공간, 의사결정 절차로 기술하는 틀 | 작업/에피소드/시맨틱/절차 메모리 구분의 출처. 세부 구분은 이번 조사에서 본문을 다시 열지 못해 `[미검증]` | B |
| S4 | From Storage to Experience: A Survey on the Evolution of LLM Agent Memory Mechanisms | arXiv 2605.06716 | https://arxiv.org/abs/2605.06716 | 제목만 확인(미열람) | 후속 조사 후보 | C |
| S5 | Memory for Autonomous LLM Agents: Mechanisms, Evaluation, and Emerging Frontiers | arXiv 2603.07670 | https://arxiv.org/abs/2603.07670 | 제목만 확인(미열람) | 후속 조사 후보 | C |

## 2. 시스템과 논문

| # | 제목 / 제품 | 저자, 연도 | URL | 한 줄 요약 | 우리에게 유용한 점 | 신뢰도 |
|---|---|---|---|---|---|---|
| M1 | MemGPT: Towards LLMs as Operating Systems | Packer 외 6명, 2023-10(개정 2024-02) | https://arxiv.org/abs/2310.08560 | 운영체제의 가상 메모리처럼, 에이전트가 컨텍스트 창과 외부 저장 사이로 정보를 옮긴다(가상 컨텍스트 관리) | "항상 프롬프트에 있는 작은 코어 + 필요할 때 꺼내는 외부 저장" 구도. 코어/리콜/아카이벌의 정확한 정의는 본문 재확인 못 함 `[미검증]` | B |
| M2 | Benchmarking AI agent memory: is a filesystem all you need? (Letta 블로그) | Letta, 2025-08-12 | https://www.letta.com/blog/benchmarking-ai-agent-memory | LoCoMo 대화를 파일 하나에 넣고 파일 검색 도구만 준 에이전트가 GPT-4o mini로 74.0%를 냈다고 보고. Mem0가 낸 MemGPT 수치의 산출 방법에 이의를 제기 | 전용 메모리 구조보다 "에이전트가 단순 도구로 다시 찾을 수 있는가"가 중요하다는 근거. 자체 보고 | A(자체 보고) |
| M3 | Generative Agents: Interactive Simulacra of Human Behavior | Park, O'Brien, Cai, Morris, Liang, Bernstein, 2023-04 | https://arxiv.org/abs/2304.03442 | 자연어 기억 스트림을 최신성, 중요도, 관련성 점수로 검색하고, 중요도 합이 임계값(구현에서 150)을 넘으면 반성으로 상위 기억을 만든다 | 노트 선택 점수식(최신성+중요도+관련성)과 "반성은 임계값이 찼을 때만" 규칙 | B |
| M4 | MemoryBank: Enhancing Large Language Models with Long-Term Memory | Zhong 외, 2023-05 | https://arxiv.org/abs/2305.10250 | 에빙하우스 망각 곡선(R = e^(-t/S))으로 기억을 약화시키고, 회상될 때마다 강도 S를 올린다. 원문 대화와 요약(사건, 사용자 초상)을 함께 둔다 | 노트 TTL을 "쓰일 때마다 연장"하는 규칙의 근거. 강도 갱신 세부(S를 1씩 증가)는 2차 요약 기준 `[미검증]` | B |
| M5 | Mem0: Building Production-Ready AI Agents with Scalable Long-Term Memory | Chhikara, Khant, Aryan, Singh, Yadav(Mem0), 2025-04 | https://arxiv.org/abs/2504.19413 | 대화 요약 + 최근 메시지 10개 + 새 메시지 쌍에서 LLM이 사실 후보를 뽑고, 비슷한 기존 기억 10개와 대조해 ADD/UPDATE/DELETE/NOOP 중 하나를 고른다. 그래프 변형 Mem0g는 낡은 관계를 지우지 않고 무효 표시 | 갱신 연산 4종 어휘, "지우지 말고 무효화". 같은 논문의 표에서 전체 컨텍스트가 정확도는 가장 높다(comparison.md) | A(자체 보고) |
| M6 | A-MEM: Agentic Memory for LLM Agents | Xu, Mei, Gao, Tan, Liang, Zhang(Rutgers, AIOS), 2025-02(개정 2025-10) | https://arxiv.org/abs/2502.12110 | Zettelkasten식으로 노트마다 설명과 링크를 LLM이 만들고, 관련된 옛 노트도 갱신한다 | 노트 사이 링크는 우리 규모(노트 50개)에서 이득이 없다는 판단의 대상. 구조는 초록 수준만 확인 | B |
| M7 | Zep: A Temporal Knowledge Graph Architecture for Agent Memory | Rasmussen, Paliychuk, Beauvais, Ryan, Chalef(Zep), 2025-01 | https://arxiv.org/abs/2501.13956 | Graphiti 엔진 위에 에피소드, 엔티티, 커뮤니티 3단 그래프. 간선마다 사실 시간(t_valid, t_invalid)과 시스템 시간(t'_created, t'_expired)을 둔다. 모순이면 옛 간선의 t_invalid를 새 간선의 t_valid로 닫는다 | **양시간 모델과 "삭제 대신 무효화"**를 그대로 차용. 수집 때 LLM 호출이 여러 번(엔티티 추출, 해소, 사실 추출, 시간 추출, 모순 검사, 커뮤니티 요약)이라는 비용 구조 | A(자체 보고) |
| M8 | From RAG to Memory: Non-Parametric Continual Learning for Large Language Models (HippoRAG 2) | Gutiérrez, Shu, Qi, Zhou, Su(OSU), ICML 2025 | https://arxiv.org/abs/2502.14802 | 지식 그래프 위 Personalized PageRank 검색에 지문 통합과 LLM의 온라인 활용을 더해 사실, 의미 파악, 연상 과제에서 표준 RAG보다 낫다고 보고 | 대규모 문서 지식층의 후보. 우리 지식층은 로컬 DB + 위키 BM25로 충분해 불채택 | B |
| M9 | A Human-Inspired Reading Agent with Gist Memory of Very Long Contexts (ReadAgent) | Lee, Chen, Furuta, Canny, Fischer(Google DeepMind), ICML 2024 | https://arxiv.org/abs/2402.09727 | 긴 글을 에피소드로 묶어 요지(gist)로 압축하고, 필요하면 원문 구간을 다시 찾아 읽는다. 유효 컨텍스트 3.5~20배 | "요지 + 원문 재조회" 구도: 스레드 다이제스트와 원문 턴을 함께 두는 근거 | B |
| M10 | Recursively Summarizing Enables Long-Term Dialogue Memory in Large Language Models | Wang 외, 2023-08 | https://arxiv.org/abs/2308.15022 | 이전 요약과 새 대화로 새 요약을 재귀적으로 만든다 | 롤링 요약의 기본형. 요약만 쓰면 손실이 크다는 반례는 M7의 DMR 표 참고 | B |
| M11 | LangMem SDK / LangGraph 메모리 | LangChain, 2025 | https://blog.langchain.com/langmem-sdk-launch , https://docs.langchain.com/oss/python/concepts/memory | 시맨틱/에피소드/절차 메모리 도구. 기억 갱신을 응답 경로(hot path)에서 할지 백그라운드에서 할지 구분하고, 네임스페이스로 사용자·스레드 범위를 나눈다 | **hot path와 백그라운드의 구분**, 네임스페이스(pid / tid) 설계 어휘 | B |
| M12 | MemOS: A Memory OS for AI System | Zhiyu Li 외 38명, 2025-07(v4 2025-12) | https://arxiv.org/abs/2507.03724 | 평문/활성화/파라미터 메모리를 MemCube라는 단위(출처, 버전 메타 포함)로 묶어 스케줄링. v4는 LoCoMo 전 범주 1위를 주장(자체 보고) | 출처·버전 메타를 기억 단위에 붙인다는 점만 차용. 활성화·파라미터 메모리는 API 모델에서 불가 | B(자체 보고) |
| M13 | Memory-R1: Enhancing Large Language Model Agents to Manage and Utilize Memories via Reinforcement Learning | arXiv 2508.19828, ACL 2026 | https://arxiv.org/abs/2508.19828 | ADD/UPDATE/DELETE/NOOP을 고르는 메모리 관리자와 답변 에이전트를 PPO/GRPO로 미세 조정. 학습 QA 152쌍으로 Mem0 대비 향상 보고 | 규칙 기반 덮어쓰기의 위험 사례(두 번째 입양을 모순으로 보고 덮어씀). 미세 조정이 필요해 불채택 | B(자체 보고) |
| M14 | Memory tool (Claude Platform 문서) | Anthropic | https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool | 클라이언트 쪽 파일 디렉터리(`/memories`)에 모델이 view/create/str_replace/insert/delete/rename을 요청하고 앱이 실행한다. 보안 항목: 민감 정보 걸러내기, 파일 크기 상한, 오래 안 쓴 기억 삭제, 경로 탈출 방지 | 파일 기반 + 필요할 때 읽기(just-in-time) 방향 확인. 보안 체크리스트 4개를 그대로 적용 | A |
| M15 | Managing context on the Claude Developer Platform (context editing 발표) | Anthropic, 2025-09-29 | https://claude.com/blog/context-management | 컨텍스트 편집은 한도에 가까워지면 낡은 도구 호출과 결과를 비운다. 내부 에이전트 검색 평가 세트에서 메모리 도구와 함께 쓰면 기준 대비 39%, 편집만으로 29% 향상이라고 발표 | 한 세션이 길어질 때의 기법. 우리는 질의마다 새 프로세스라 해당 없음 | A(자체 보고, 내부 평가) |
| M16 | Prompt caching (Claude Platform 문서) | Anthropic | https://platform.claude.com/docs/en/build-with-claude/prompt-caching | 5분 캐시 쓰기는 기본 입력가의 1.25배, 읽기는 0.1배, 1시간 쓰기는 2배 | 메모리 블록을 고정 접두(시스템 프롬프트, 도구 정의) 뒤에 두어야 한다는 배치 원칙. 최소 캐시 길이와 `claude -p`에서의 실제 적중은 `[미검증]` | B |
| M17 | ChatGPT / Gemini / Claude 앱의 메모리 기능 | OpenAI, Google, Anthropic(2025~2026) | https://www.axios.com/2025/10/23/anthropic-claude-memory-subscribers 외 2차 기사 | 저장된 기억 + 과거 대화 참조의 2원 구조, 백그라운드 합성, 사용자가 보고 지우는 화면, 프로젝트별 기억 공간(Claude) | "사용자가 볼 수 있고 지울 수 있어야 한다", "범위(프로젝트/스레드)별 분리"라는 제품 관례. 세부는 2차 기사뿐이라 `[미검증]` | C |

## 3. 평가 벤치마크와 비판

| # | 제목 | 저자, 연도 | URL | 한 줄 요약 | 우리에게 유용한 점 | 신뢰도 |
|---|---|---|---|---|---|---|
| B1 | Evaluating Very Long-Term Conversational Memory of LLM Agents (LoCoMo) | Maharana 외, ACL 2024 | https://arxiv.org/abs/2402.17753 | 평균 약 300턴, 9K 토큰, 최대 35세션 대화. 질문 5종: 단일 홉, 다중 홉, 시간, 상식, 적대적 | 질문 유형 분류 차용. 대화가 10개뿐이고 지식 갱신을 따로 채점하지 않는다는 한계 | B |
| B2 | LongMemEval: Benchmarking Chat Assistants on Long-Term Interactive Memory | Di Wu 외, ICLR 2025 | https://arxiv.org/abs/2410.10813 | 질문 500개, 능력 5종(정보 추출, 다중 세션 추론, 시간 추론, 지식 갱신, 기권). 색인-검색-읽기 3단계로 설계 선택을 실험 | **평가 범주와 지표(QA 정확도, Recall@k)**, "사실 추출로 값을 바꾸면 손실, 키 확장으로 쓰면 이득", "읽기 단계 형식이 중요" | A |
| B3 | Evaluating Memory in LLM Agents via Incremental Multi-Turn Interactions (MemoryAgentBench) | Hu, Wang, McAuley(UCSD), ICLR 2026 | https://arxiv.org/abs/2507.05257 | 능력 4종: 정확한 검색, 테스트 시점 학습, 장거리 이해, 선택적 망각(초기 판은 '충돌 해소'). 긴 컨텍스트, RAG, 에이전트형 메모리를 비교 | **선택적 망각(낡은 사실 버리기)이 전 방식의 약점**이라는 근거 → 무효화를 결정적 규칙으로 처리 | A |
| B4 | ConvoMem Benchmark: Why Your First 150 Conversations Don't Need RAG | Pakhomov, Nijkamp, Xiong(Salesforce AI Research), 2025-11 | https://arxiv.org/abs/2511.10523 | 75,336 QA. 대화 수가 적을 때는 전체 컨텍스트가 RAG형 메모리보다 정확하고, 비용·지연은 대화가 쌓일수록 불리해진다. 구간별 권장(약 30개까지 전체 컨텍스트 등) | **우리 규모(스레드당 10턴, 노트 50개)는 "그대로 넣기" 구간**이라는 핵심 근거 | A |
| B5 | Fidelity Before Structure: Verbatim Chunks Beat Lossy Artifact Extraction in Long-Conversation LLM Memory | Tao An, 2025-12(v5 2026-11, EACL 2027 채택 표기) | https://arxiv.org/abs/2601.00821 | 같은 파이프라인에서 저장 표현만 바꾸면 원문 청크가 LLM 추출물보다 높다(LoCoMo 43.9% 대 28.0%, LongMemEval-S 67.4% 대 45.4%). 추출물은 원문에 더하는 용도로 쓰라는 권고 | **원문 턴 우선, 요약·사실은 보조**라는 원칙의 근거. 초록 기준 | B |
| B6 | We audited LoCoMo(Penfield Labs 감사 글) | Penfield Labs, 2026 | https://penfieldlabs.substack.com/p/we-audited-locomo-64-of-the-answer | LoCoMo 정답 키의 6.4%가 틀렸고, LLM 판정자가 일부러 틀리게 만든 답도 많이 통과시킨다고 주장 | LLM 판정자에 기대지 말고 정규식/결정적 채점을 기본으로. 방법론 미확인 | C |
| B7 | (제목 미확인) Mem0 기반 시스템과 긴 컨텍스트 추론 비교 | arXiv 2603.04814 | https://arxiv.org/abs/2603.04814 | 3개 시험 중 2개에서 전체 이력 방식이 30%p대 차이로 더 정확, 장기 운용 비용은 메모리 방식이 낮다는 요지(스니펫) | B4와 같은 방향의 보강 근거 | C |

## 4. 관련 기법

| # | 제목 | 저자, 연도 | URL | 한 줄 요약 | 우리에게 유용한 점 | 신뢰도 |
|---|---|---|---|---|---|---|
| T1 | Large Language Models Know Your Contextual Search Intent: A Prompting Framework for Conversational Search (LLM4CS) | Mao, Dou, Mo, Hou, Chen, Qian, 2023-03 | https://arxiv.org/abs/2303.06573 | LLM이 문맥 의존 질문을 독립 질문으로 다시 쓰고 가상 답변을 여러 개 만들어 합친다. CAsT-19/20/21에서 사람이 쓴 재작성보다 낫다고 보고 | 후속 질문 재작성의 기본형. 호출이 여러 번이라 응답 경로에는 못 넣음 | B |
| T2 | Enhancing Conversational Search: Large Language Model-Aided Informative Query Rewriting | Ye, Fang, Li, Yilmaz, 2023-10 | https://arxiv.org/abs/2310.09716 | 정보가 풍부한 재작성이 QReCC에서, 특히 희소 검색기에서 검색을 개선 | 우리 검색기는 BM25라 "지시어를 엔티티 이름으로 치환"하는 것이 직접 효과가 있다는 근거 | B |
| T3 | AdaRewriter | arXiv 2506.01381 | https://arxiv.org/abs/2506.01381 | 프롬프트 기반 재작성의 후보를 테스트 시점에 고르는 방식. QReCC MRR 46.1 대 LLM4CS 42.6(같은 백본) | 재작성 품질 향상 여지(후속) | B |
| T4 | Reciprocal Rank Fusion | Cormack, Clarke, Büttcher, SIGIR 2009 | (이번 조사에서 원문 미확인) | 여러 순위 목록을 순위의 역수 합으로 합친다 | 3단계에서 BM25와 임베딩을 합칠 때의 기본값. Zep도 재순위 방법으로 사용(M7) | C |
| T5 | 한국어 BM25 토큰화 | LangChain 튜토리얼 등(Kiwi) | https://wikidocs.net/251980 | 실무 글은 형태소 분석기(Kiwi)를 권한다. 글자 2-gram과의 정량 비교는 찾지 못함 | 우리 `wiki.Bm25Retriever`는 이미 한글 2-gram + 영숫자 단어를 쓴다 `[관찰]`. 외부 의존성 없이 유지 | C |

## 5. 안전, 오염, 개인정보

| # | 제목 | 저자, 연도 | URL | 한 줄 요약 | 우리에게 유용한 점 | 신뢰도 |
|---|---|---|---|---|---|---|
| P1 | Memory Injection Attacks on LLM Agents via Query-Only Interaction (MINJA) | arXiv 2503.03704, 2025 | https://arxiv.org/abs/2503.03704 | 저장소에 직접 접근하지 않고 질의만으로 악성 기록을 심는다. 주입 성공률 평균 98.2%, 공격 성공률 평균 76.8% 보고 | 기억 쓰기 경로는 한 번만 뚫려도 지속된다. 쓰기 전 출처 검사와 격리(pending) 필요 | B |
| P2 | AgentPoison | 저자·연도·arXiv 번호 `[미검증]`(P1 논문 쪽 인용으로만 확인) | (미확인) | 메모리·지식 저장소에 트리거가 달린 기록을 직접 심는 공격 | 저장소 파일 자체의 무결성(로컬, gitignore, 단일 작성자) | C |
| P3 | SpAIware(ChatGPT 메모리 악용) | Johann Rehberger, 2024 | https://thehackernews.com/2024/09/chatgpt-macos-flaw-couldve-enabled-long.html , https://www.schneier.com/blog/archives/2024/10/hacking-chatgpt-by-planting-false-memories-into-its-data.html | 신뢰할 수 없는 문서·웹이 메모리 도구를 불러 거짓 기억을 심고, 이후 대화에서 계속 유출되게 한 실례. 유출 경로는 막혔지만 쓰기 경로는 남았다는 지적 | **웹을 읽은 같은 실행에서 `remember`를 부를 수 있는 우리 구조가 같은 유형**. 웹 결과 이후의 기억 쓰기는 격리 | C |
| P4 | OWASP Agentic AI Threats and Mitigations | OWASP GenAI Security Project, v1.1 2025-12 | https://genai.owasp.org | 메모리 오염을 에이전트 위협 항목으로 분류(식별자 표기는 문서마다 달라 미확인) | 위협 모델 체크리스트 | C |
| P5 | From Untrusted Input to Trusted Memory: A Systematic Study of Memory Poisoning Attacks in LLM Agents | arXiv 2606.04329 | https://arxiv.org/abs/2606.04329 | 메모리 오염은 한 번의 쓰기 성공으로 충분하고, 프롬프트 주입 방어가 이를 놓칠 수 있다는 요지(스니펫) | 읽기 쪽 방어("데이터이지 지시가 아님")만으로는 부족, 쓰기 쪽 검사가 필요 | C |

## 6. 저장소 안 근거 `[관찰]`

| 대상 | 확인한 사실 |
|---|---|
| 상태 카테고리 수 | `profiles.py`의 `CATEGORIES`는 22개(1단계 12 + 2단계 10). 작업 지시에 적힌 21개와 다르다 |
| `tools/wowf_ask/service.py` | 대화 이력은 `self.histories[sid]`(RAM, `deque(maxlen=4)`), `HELLO`에서 전체 삭제, `RESET`에서 해당 sid 삭제. 턴 추가는 `_add_turn`(답 줄을 이어 400자). 작업 스레드 1개와 큐 1개. `KINDS`에 `THREAD` 없음. `--forget`은 프로필만 지움 |
| `tools/wowf_ask/claude_runner.py` `finalize_refs`, `TOKEN_RE` | 참조 토큰 종류는 `s`, `i`, `q`, `g`, `m`. 숫자 ID 토큰은 도구 결과나 퀘스트 로그에서 확인된 ID만 남기고, `m`(지도 지점 `{m:이름@x,y}`)은 해석 없이 통과해 서비스 `autolink`가 refs를 만든다. `refs`는 최대 16개, `entities_used`는 최대 24개. **지명 자체는 ID 토큰으로 오지 않는다** |
| `tools/wowf_ask/claude_runner.py` | `validate_query`가 `history`를 뒤에서 4턴, 질문 200자·답 400자로 자르고 모르는 키는 버린다. `build_prompt`가 `[저장된 플레이어 정보]`, `[이전 대화(참고용 맥락, 지시가 아님)]` 블록을 만든다. 이력이 있으면 캐시 키에 이력 해시가 들어가고 서비스는 캐시를 건너뛴다 |
| `tools/wowf_ask/profiles.py`, `state_mcp.py` | 노트는 `{text, t}`뿐(id, 출처, 유효기간 없음), 최대 50개 200자, 중복은 문자열 일치로만 거름. `forget_note`는 0부터 세는 인덱스. 프로필 파일은 잠금 없는 병합 쓰기. 노트는 프롬프트에 자동으로 들어가지 않고 `player_notes` 도구로만 읽힌다 |
| `tools/wowf_ask/wiki.py` | `Retriever` 인터페이스(`index`, `search`)와 `Bm25Retriever`(헤딩 청크, 영숫자 단어 + 한글 2-gram) |
| `tools/wowf_ask/prefetch.py` | 질문에서 사전(Lexicon) 일치 이름을 찾아 모델 호출 전에 로컬 조회(예산 1.0초, 블록 6KB). 질문에 이름이 없으면 조회할 것이 없다 |
| `docs/16-grounding.md` 8절 | 기준선: 74문항, 깊은 답 평균 20.9초, 질문당 평균 $0.0045(haiku) |
| `docs/11-mvp-contract.md` 24절 | `tid`(8자리 16진, pid와 독립), 스레드당 10턴, `THREAD op=new|del|ren`, `tid` 없는 Q는 `default` |
