# 조사한 문헌과 웹 자료

상위 문서: [`docs/17-ontology-cq.md`](../../17-ontology-cq.md). 조사일 2026-12-03.

확인 등급:
- `열람`: 그 페이지를 실제로 열어 서지 정보나 내용을 확인했다. 따로 적지 않으면 초록 수준이다.
- `간접`: 다른 페이지(연구실 소개, Crossref 메타데이터)로 서지만 확인했다.
- `미열람`: 검색 결과 목록에서만 봤다. 내용은 `[미검증]`이다.

요약은 원문 문장을 옮기지 않고 다시 쓴 것이다. "우리에게 유용한 점"은 대부분 우리 쪽 해석이다. 특히 CQ를 SQL로 옮기는 문헌은 찾지 못했다. 문헌이 다루는 대상은 1차 논리, SPARQL, SPARQL-OWL이고, SQL과 QA 에이전트로의 대응은 이 조사에서 덧붙인 것이다.

신뢰도(1절과 3절의 논문): 학회·학술지에 실린 것(발표처에 학회나 학술지 이름이 있는 것)은 높음, arXiv 번호만 적힌 사전 공개본은 중간, 확인 등급이 `간접`인 것은 서지만 믿고 내용 요약은 낮음으로 본다. 도구 저장소(M9, Q18)는 README에 적힌 기능 범위에서 높음이다. 2절은 표에 신뢰도 열이 있다.

재확인: `Keet & Khan 2024`, `Adaptive-RAG`, Warcraft Wiki `WoW_Forever` 세 건은 하위 조사와 별도로 한 번 더 열어 제목, 저자, 핵심 내용이 맞는지 봤다.

## 1. 역량 질문(CQ) 방법론

| # | 제목 | 저자, 연도, 발표처 | URL | 한 줄 요약 | 우리에게 유용한 점 | 확인 |
|---|---|---|---|---|---|---|
| M1 | Methodology for the Design and Evaluation of Ontologies | Grüninger, Fox. 1995. IJCAI-95 워크숍 | https://eil.mie.utoronto.ca/theory/enterprise-modelling/entmethod | 동기 시나리오에서 비형식 CQ, 용어 정의, 형식 CQ, 공리로 가는 절차를 제시하고 형식 CQ에 답할 수 있는지로 온톨로지를 평가한다 | CQ마다 동기 시나리오, 비형식 문장, 형식(우리는 기대 도구 사슬) 세 가지를 함께 둔다 | 간접(저자 연구실의 방법 소개 페이지) |
| M2 | How to Write and Use the Ontology Requirements Specification Document | Suárez-Figueroa, Gómez-Pérez, Villazón-Terrazas. 2009. OTM 2009, LNCS 5871 | https://api.crossref.org/works/10.1007/978-3-642-05151-7_16 | NeOn 방법론에서 요구사항을 ORSD로 적는 지침이며 CQ가 기능 요구사항 역할을 한다 | CQ를 묶음과 우선순위로 관리한다. ORSD 세부 항목(목적, 범위, 사용자, 용어집)은 본문을 열지 못해 `[미검증]` | 간접(메타데이터만) |
| M3 | Towards Competency Question-Driven Ontology Authoring | Ren, Parvizi, Mellish, Pan, van Deemter, Stevens. 2014. ESWC 2014 | https://www.research.ed.ac.uk/en/publications/towards-competency-question-driven-ontology-authoring/ | 실제 CQ는 몇 가지 특징으로 갈리는 반복 패턴을 보이고, CQ마다 자동으로 점검할 수 있는 전제(언급한 것이 존재하고 서로 관계가 있다)가 따른다 | 답을 시험하기 전에 전제(표, 열, 조인 경로가 있는가)부터 점검한다. 커버리지 판정의 근거 | 열람 |
| M4 | Analysis of Ontology Competency Questions and their formalizations in SPARQL-OWL | Wiśniewski, Potoniec, Ławrynowicz, Keet. 2019. Journal of Web Semantics 59 | https://arxiv.org/abs/1811.09529 | CQ 234개와 질의를 짝지어 CQ 패턴 106개와 질의 서명 46개를 얻었고 둘의 대응은 다대다다 | 질문 모양 하나에 질의 모양이 여럿이므로 시험은 질의 문자열이 아니라 결과로 채점한다 | 열람 |
| M5 | CLaRO: a Data-driven CNL for Specifying Competency Questions | Keet, Mahlaza, Antia. 2019. arXiv 1907.07378 | https://arxiv.org/abs/1907.07378 | 핵심 템플릿 93개와 변형 41개로 처음 보는 CQ의 약 90%를 덮는 통제 언어 | 질문 템플릿으로 바꿔 말하기 시험 문항을 만든다 | 열람 |
| M6 | Test-Driven Development of ontologies (extended version) | Keet, Ławrynowicz. 2015. arXiv 1512.06211 | https://arxiv.org/abs/1512.06211 | 공리를 넣기 전에 쓰는 일반 시험 36종을 정의했다 | 시험을 먼저 쓰고 실패를 본 뒤 도구나 표를 추가한다. 시험 종류를 고정한다 | 열람 |
| M7 | Ontology Testing - Methodology and Tool | Blomqvist, Seil Sepour, Presutti. 2012. EKAW 2012 | https://api.crossref.org/works/10.1007/978-3-642-33876-2_20 | eXtreme Design의 시험 방법으로 CQ를 질의로 바꿔 시험 데이터에 돌린다 | "CQ + 고정 데이터 + 기대 결과" 시험 사례의 직접 모델 | 간접(메타데이터, 초록은 검색 요약) |
| M8 | LOT: An industrial oriented ontology engineering framework | Poveda-Villalón, Fernández-Izquierdo, Fernández-López, García-Castro. 2022. Engineering Applications of AI 111 | https://lot.linkeddata.es/ | 스프린트 단위 방법론으로 요구사항을 CQ 또는 진술문으로 쓰고 전문가가 검증한다 | 질문 형태 말고 진술 형태의 요구사항도 허용한다(예: "모든 답은 플레이어 진영 기준") | 열람 |
| M9 | Themis (온톨로지 시험 도구) | OEG-UPM | https://github.com/oeg-upm/Themis | 시험 표현식을 웹 앱이나 REST로 실행한다 | 시험을 선언형 표현으로 두는 방식 | 열람(저장소). 관련 논문은 미열람 |
| M10 | Discerning and Characterising Types of Competency Questions for Ontologies | Keet, Khan. 2024. arXiv 2412.13688 | https://arxiv.org/abs/2412.13688 | CQ를 목적에 따라 범위 지정, 검증, 기초, 관계, 메타속성 다섯 유형으로 나누고 주석된 CQ 438개 저장소를 제시한다 | 실행 가능한 시험이 되는 것은 검증 CQ뿐이다. 범위 지정 CQ는 범위 밖 질문 판정에 쓴다 | 열람(재확인함) |
| M11 | An Experiment in Retrofitting Competency Questions for Existing Ontologies | Alharbi, Tamma, Grasso, Payne. 2024. ACM SAC 2024, arXiv 2311.05662 | https://arxiv.org/abs/2311.05662 | 이미 있는 온톨로지의 트리플에서 LLM으로 CQ 후보를 만든다 | 우리처럼 스키마가 먼저 있는 경우의 방법. 집계, 다중 홉 질문이 잘 안 나온다는 한계가 우리 공백 유형과 겹친다 | 열람 |
| M12 | A Comparative Study of Competency Question Elicitation Methods from Ontology Requirements | Alharbi, Tamma, Payne, de Berardinis. 2025. arXiv 2507.02989 | https://arxiv.org/abs/2507.02989 | 같은 요구사항에서 사람, 패턴, LLM이 쓴 CQ를 비교했다. LLM CQ는 더 길고 읽기 어려우며 암묵 요구를 잘 못 잡는다 | LLM은 초안용으로 쓰고 사람이 다듬는다. 검토 기준 다섯 가지(수용성, 모호성, 관련성, 가독성, 복잡도) | 열람 |
| M13 | OntoChat: a Framework for Conversational Ontology Engineering using Language Models | Zhang 외. 2024. arXiv 2403.05921 | https://arxiv.org/abs/2403.05921 | 사용자 이야기에서 CQ를 뽑고 분석해 초기 시험까지 가는 대화형 작업 흐름 | CQ 수집 절차 참고 | 열람 |
| M14 | Large Language Models Assisting Ontology Evaluation | Lippolis 외. 2025. arXiv 2507.14552 | https://arxiv.org/abs/2507.14552 | LLM이 CQ가 모델링됐는지 판정하게 했더니 평균적인 사람 수준이었다 | LLM 판정은 보조로만 쓴다 | 열람 |
| M15 | Bench4KE: Benchmarking Automated Competency Question Generation | Lippolis 외. 2025. arXiv 2505.24554 | https://arxiv.org/abs/2505.24554 | CQ 생성 시스템을 기준 CQ와의 유사도로 비교하는 벤치마크 | 유사도 채점은 겉모습을 보상하므로 사람 검토와 함께 쓴다 | 열람 |
| M16 | Ontology Generation using Large Language Models | Lippolis 외. 2025. arXiv 2503.05388 | https://arxiv.org/abs/2503.05388 | CQ에서 온톨로지 초안을 만드는 프롬프트 기법 비교 | 참고 | 열람 |

미열람(인용하지 않음): Bezerra 외 2013 "Evaluating Ontologies with Competency Questions", Rebboud 외 2024 "Can LLMs generate competency questions?", Keet & Khan "On the Roles of Competency Questions in Ontology Engineering"(EKAW 2024), NeOn-GPT 원 논문.

## 2. 게임과 와우 도메인

| # | 제목 | 소유자, 연도 | URL | 한 줄 요약 | 우리에게 유용한 점 | 신뢰도 | 확인 |
|---|---|---|---|---|---|---|---|
| D1 | WoWDBDefs | wowdev, 진행 중 | https://github.com/wowdev/WoWDBDefs | 클라이언트 DB2 표의 열 정의와 외래 키를 빌드별로 적은 저장소 | 클라이언트 쪽 스키마와 조인 그래프. `QuestV2.dbd`에 1.60 빌드 줄이 있어 포에버를 덮는다 | 높음 | 열람 |
| D2 | wago.tools DB2 | Wago | https://wago.tools/db2 | DB2 열람과 CSV 내보내기 | 이번 조사에서는 403이라 표 목록을 보지 못했다. 우리가 실제로 받은 표 45개는 `docs/14` 11절이 근거다 | 높음 | 미열람 |
| D3 | Wowhead Classic 아이템 | Wowhead | https://www.wowhead.com/classic/items | 품질, 부위, 아이템 레벨, 착용 레벨, 진영, 직업, 출처 필터 | 필터 축이 곧 제약 추출 슬롯 후보다 | 높음 | 부분 열람(상위 메뉴는 못 봄) |
| D4 | Wowhead Classic 가이드 | Wowhead | https://www.wowhead.com/classic/guides | 가이드 분류: 애드온, 최적 장비, 직업, 던전, 골드, 레벨업, 전문기술, PvP, 공격대, 평판, 퀘스트 | 의도 분류의 상위 범주로 쓸 수 있다 | 높음 | 열람 |
| D5 | Wowhead Forever | Wowhead | https://www.wowhead.com/forever | 포에버 전용 구역이 있다 | 웹 탐색 우선순위 후보 | 높음 | 열람(내용은 거의 못 봄) |
| D6 | Warcraft Wiki: WoW Forever | warcraft.wiki.gg 커뮤니티 | https://warcraft.wiki.gg/wiki/WoW_Forever | 포에버는 2026-11-04에 나온 독립 판본으로 최고 레벨 60 고정, 신규 종족 Skyborne, 신규 지역(하이잘 산, Riverglades, Shen'dralas, Zephras Isle), 유산과 야영 체계, 바뀐 탈것 비용(40레벨 90골드, 60레벨 900골드), 공격대 개방 12월 9일을 적고 있다 | 판본 사실의 1차 참고처. 로컬 DB에 없는 "판본 사실" 범주의 근거 | 중상 | 열람(재확인함, 앞 10만 자) |
| D7 | Patch 1.60.1 API 변경 노트 | warcraft.wiki.gg | https://warcraft.wiki.gg/wiki/Patch_1.60.1/API_changes/notes | 포에버 클라이언트가 본섭 계열 UI와 API를 쓰고 비밀 값 같은 제한이 적용된다고 적는다 | 게임 API로 읽을 수 있는 범위의 한계 | 중상 | 열람 |
| D8 | Warcraft Wiki 분류 트리 | warcraft.wiki.gg | https://warcraft.wiki.gg/wiki/Category:World_of_Warcraft | 하위 분류 71개(Classic, Forever, Quests, Objects, Item sets, classes 등) | 개체 클래스 목록 대조용 | 중상 | 열람 |
| D9 | Warcraft Wiki: Classic, Season of Discovery | warcraft.wiki.gg | https://warcraft.wiki.gg/wiki/World_of_Warcraft:_Classic , https://warcraft.wiki.gg/wiki/Season_of_Discovery | 판본마다 단계 일정, 최고 레벨, 룬, 공격대 규모, 아이템 수치가 다르다 | 판본 차원에 넣을 속성 목록 | 중상 | 열람 |
| D10 | Questie와 QuestieDB 키 정의 | Questie 팀 | https://github.com/Questie/Questie , https://raw.githubusercontent.com/Questie/Questie/master/.types/QuestieDB/Meta.t.lua | 퀘스트, NPC, 오브젝트, 아이템의 키 이름 목록. 포에버를 지원한다 | 우리가 안 가져온 키가 보인다: `requiredSkill`, `requiredMinRep`, `reputationReward`, `questFlags`, `exclusiveTo`, `breadcrumbs`, `waypoints`. 공백 일부를 같은 원천에서 메울 후보 | 높음 | 열람 |
| D11 | AzerothCore world DB | AzerothCore | https://www.azerothcore.org/wiki/database-world | 관계형 표 색인(quest_template, creature_template, npc_vendor, trainer_spell, 전리품 표 계열 등) | 관계 설계의 참고(교관이 가르치는 기술, 상인 판매 목록 같은 관계). 대상이 3.3.5a라 값은 쓰지 않는다 | 중상 | 열람 |
| D12 | CMaNGOS classic-db | CMaNGOS | https://github.com/cmangos/classic-db | 1.12 콘텐츠 DB | 참고만(README만 열람) | 중 | 열람(README) |
| D13 | Towards an Ontological Language for Game Analysis | Zagal, Mateas, Fernández-Vara, Hochhalter, Lichti. 2005. DiGRA | https://dl.digra.org/index.php/dl/article/view/136 | Game Ontology Project: 인터페이스, 규칙, 목표, 개체, 개체 조작의 개념 위계 | 상위 어휘 참고 | 높음 | 열람 |
| D14 | The Video Game Ontology | OEG-UPM, 2013~2014 | https://oeg-upm.github.io/vocabUpdates/site/ontologies/purl.orgnetvgo.html | 업적, 캐릭터, 플레이 관계 정도의 얇은 RDF 어휘 | MMO 데이터에는 얇지만 RDF 패턴 참고 | 중 | 열람 |
| D15 | MineDojo | Fan 외. 2022. arXiv 2206.08853 | https://arxiv.org/abs/2206.08853 | 영상, 위키, 포럼으로 만든 마인크래프트 지식 기반 | 위키와 커뮤니티 자료를 함께 쓰는 선례 | 높음 | 열람 |
| D16 | From Entity-Centric to Goal-Oriented Graphs | Leung, Wang, Shen. 2025. arXiv 2505.18607 | https://arxiv.org/abs/2505.18607 | 목표 노드와 선행 조건 간선으로 만든 그래프가 절차형 게임 질문에서 개체 중심 그래프보다 낫다 | 연퀘, 입장 조건, "어떻게 얻어" 질문은 선행 관계 중심으로 모델링한다(`chains`, `pre_quest_*`) | 높음 | 열람(초록) |
| D17 | Taming the Untamed (MH-MMKG) | Wang 외. 2025. arXiv 2506.17589 | https://arxiv.org/abs/2506.17589 | 몬스터 헌터 지식 그래프와 다중 에이전트 검색 | 게임 지식 그래프 검색 설계 참고 | 높음 | 열람(초록) |
| D18 | ChronoPlay | He 외. 2025. arXiv 2510.18455 | https://arxiv.org/abs/2510.18455 | 패치 변화와 플레이어 관심 변화를 함께 추적하는 게임 RAG 벤치마크 | 변동성(`volatility`)과 판본 열의 근거. 평가 세트도 패치마다 갱신해야 한다 | 높음 | 열람(초록) |
| D19 | 인벤 와우 클래식 게시판 | 인벤 | https://www.inven.co.kr/board/wow/5417 | 첫 페이지 70글 중 19개쯤이 질문 말머리 | 실제 질문 유형 관찰(서버 선택, 애드온, 기본 조작이 많다) | 중 | 열람(첫 페이지) |
| D20 | Blizzard WoW Classic 일반 토론 포럼 | Blizzard | https://us.forums.blizzard.com/en/wow/c/wow-classic/wow-classic-general-discussion/197 | 대부분 의견 글이고 30개 중 5개쯤이 질문 | 질문 유형 관찰 | 중 | 열람(첫 페이지) |
| D21 | 포에버 베타 패치 노트 글 | Blizzard 포럼 | https://us.forums.blizzard.com/en/wow/t/wow-classic-forever-beta-patch-notes/2360696 | 베타 변경 사항 | 판본 사실 참고 | 높음 | 열람 |

찾지 못한 것: 와우 전용 QA 데이터셋이나 지식 그래프 논문. r/classicwow 질문 스레드는 가져오기가 막혀 검색 요약만 봤다(`[미검증]`). `_forever_` 설치 폴더 이름을 적은 외부 자료는 찾지 못했다(이 PC에서는 `[관찰]`, `CLAUDE.md`).

## 3. KBQA와 질문 분석

| # | 제목 | 저자, 연도, 발표처 | URL | 한 줄 요약 | 우리에게 적용할 패턴 | 확인 |
|---|---|---|---|---|---|---|
| Q1 | The Web as a Knowledge-base for Answering Complex Questions | Talmor, Berant. NAACL 2018 | https://arxiv.org/abs/1803.06643 | 복잡한 질문을 단순 질문의 연쇄로 쪼개 답하고 합친다 | 연결 표지로 합성 유형을 추정해 하위 질문 수를 정한다 | 열람 |
| Q2 | Beyond I.I.D.: Three Levels of Generalization for Question Answering on Knowledge Bases | Gu 외. WWW 2021 | https://arxiv.org/abs/2011.07743 | 일반화를 본 분포, 새 조합, 새 스키마 요소의 세 수준으로 나눠 평가한다 | 평가 세트를 "본 패턴 / 새 조합 / 새 개체 종류"로 층화한다 | 열람 |
| Q3 | KQA Pro | Cao 외. ACL 2022 | https://aclanthology.org/2022.acl-long.422/ | 질문 유형 8종(이름 조회, 계수, 속성 조회, 관계, 여럿 중 선택, 둘 중 선택, 검증, 한정어)과 추론 기술(다중 홉, 비교, 논리)을 프로그램과 함께 제공한다 | 의도 라벨 초안. 라벨마다 도구 템플릿을 대응시킨다 | 열람(본문 포함) |
| Q4 | A Survey on Complex Knowledge Base Question Answering | Lan 외. IJCAI 2021 | https://arxiv.org/abs/2105.11644 | 의미 파싱 계열과 정보 검색 계열로 나눠 정리 | "구조화 조회로 갈 질문"과 "검색으로 갈 질문"의 상위 분기 | 열람 |
| Q5 | CREPE: Open-Domain Question Answering with False Presuppositions | Yu 외. 2022. arXiv 2211.17257 | https://arxiv.org/abs/2211.17257 | 실제 포럼 질문의 4분의 1쯤이 거짓 전제를 담고, 모델은 전제 검증에서 막힌다 | 전제를 (개체, 속성, 값)으로 뽑아 DB에 먼저 대조한다. 닫힌 DB라 검색 병목이 없다 | 열람 |
| Q6 | (QA)^2: Question Answering with Questionable Assumptions | Kim 외. ACL 2023 | https://arxiv.org/abs/2212.10003 | 거짓이거나 검증할 수 없는 가정을 담은 질문 평가 | 전제 상태를 참, 거짓, 검증 불가 세 값으로 둔다 | 열람 |
| Q7 | AmbigQA | Min 외. EMNLP 2020 | https://arxiv.org/abs/2004.10645 | 모호한 질문에 가능한 답을 모두 찾고 해석별로 질문을 다시 쓴다 | 후보가 적으면 해석별로 모두 답하고 많으면 되묻는다 | 열람 |
| Q8 | Adaptive-RAG | Jeong, Baek, Cho, Hwang, Park. NAACL 2024 | https://arxiv.org/abs/2403.14403 | 작은 분류기가 질문 복잡도를 예측해 검색 없음, 한 번, 반복 중 하나로 보낸다 | 복잡도 등급으로 도구 예산과 경로를 정한다. 라벨은 실행 로그에서 자동으로 만든다 | 열람(재확인함) |
| Q9 | Decomposed Prompting | Khot 외. ICLR 2023 | https://arxiv.org/abs/2210.02406 | 과제를 하위 과제로 나눠 각각 전용 처리기에 맡긴다 | 조회형 하위 질문은 템플릿으로, 판단형만 모델로 | 열람 |
| Q10 | Query Rewriting for Retrieval-Augmented Large Language Models | Ma 외. EMNLP 2023 | https://arxiv.org/abs/2305.14283 | 검색 앞에 질의 재작성 단계를 둔다 | 사용자 표현을 정식 이름과 스키마 용어로 정규화해 넘긴다 | 열람 |
| Q11 | ReAct | Yao 외. ICLR 2023 | https://arxiv.org/abs/2210.03629 | 추론과 도구 행동을 번갈아 낸다 | 현재 에이전트 루프의 기준선 | 열람 |
| Q12 | ReWOO | Xu 외. 2023. arXiv 2305.18323 | https://arxiv.org/abs/2305.18323 | 계획과 관찰을 분리해 토큰을 줄이고 도구 실패에 견딘다 | 확정 가능한 조회를 먼저 실행해 첫 프롬프트에 넣는다(선조회) | 열람 |
| Q13 | DIN-SQL | Pourreza, Rafiei. NeurIPS 2023 | https://arxiv.org/html/2304.11015 | 스키마 연결, 난이도 분류와 분해, 등급별 생성, 자기 교정의 네 모듈 | 우리 파이프라인과 가장 가까운 원형 | 열람(본문 일부) |
| Q14 | BIRD | Li 외. NeurIPS 2023 | https://arxiv.org/abs/2305.03111 | 지저분한 값과 외부 지식이 필요한 text-to-SQL 벤치마크 | 열 연결보다 값 연결이 중요하다. DB의 실제 이름으로 사전을 만든다 | 열람 |
| Q15 | The Death of Schema Linking? | Maamari 외. 2024. arXiv 2408.07702 | https://arxiv.org/abs/2408.07702 | 스키마가 문맥에 들어가면 가지치기 없이도 잘 동작한다는 주장 | 반대 근거. 도구 목록을 줄이기보다 연결 결과를 덧붙인다 | 열람 |
| Q16 | BERT for Joint Intent Classification and Slot Filling | Chen, Zhuo, Wang. 2019. arXiv 1902.10909 | https://arxiv.org/abs/1902.10909 | 의도 분류와 슬롯 채우기를 한 모델로 함께 학습 | 분석 출력을 {의도, 슬롯} 한 구조로 정의한다 | 열람 |
| Q17 | Scalable Zero-shot Entity Linking with Dense Entity Retrieval | Wu 외. EMNLP 2020 | https://arxiv.org/abs/1911.03814 | 후보 생성과 재순위의 2단계 개체 연결 | 사전으로 후보를 뽑고, 후보가 여럿일 때만 재순위한다 | 열람 |
| Q18 | kiwipiepy / Kiwi | bab2min | https://github.com/bab2min/kiwipiepy | 한국어 형태소 분석기. 사용자 사전, 띄어쓰기 교정, 오타 교정을 지원한다 | 조사 분리와 띄어쓰기 교정의 대안. 외부 의존성이 생기므로 1차에서는 쓰지 않는다 | 열람(README) |

열었지만 목록에서 뺀 것: Self-Ask(arXiv 2210.03350), FalseQA(arXiv 2307.02394), RAT-SQL(arXiv 1911.04942), RouteLLM(arXiv 2406.18665). 열지 않은 것: LC-QuAD 2.0, HotpotQA, ClariQ, Least-to-Most, IRCoT, Self-RAG, Toolformer, ToolLLM, RESDSQL, CHESS, MeCab-ko, 자모 분해 퍼지 매칭. 이 문서들은 `docs/17`에서 근거로 쓰지 않았다.

## 4. 저장소 안 자료(1차 근거)

| 자료 | 쓴 내용 |
|---|---|
| `docs/11-mvp-contract.md` 17~22절 | 상태 카테고리, 게임 API 한계, 위치 플레이북, 진행 단계와 확인된 사실 |
| `docs/14-local-db.md` | 스키마, 판본, 진영·종족·직업 필터, 도구 목록 |
| `docs/16-grounding.md` | 기준선 지표, 실패 사례 8건(8.2절), 한국어 처리 규칙 |
| `docs/results/data-source-matrix.md`, `data-source-wowdb.md` | wowdb 종류 15개, 원천별 이용 조건 |
| `tools/wowf_ask/claude_runner.py`, `local_mcp.py`, `grounding.py`, `autolink.py`, `progress.py`, `profiles.py` | 프롬프트 구조, 도구 인자, 사전과 조사 처리, 상태 카테고리 22개 |
| `tools/wowf_ask/eval_grounding/questions.json` | 평가 74문항 |
| `data/db/local.sqlite`(읽기 전용), `data/ask/api/catalog.json`(읽기 전용) | 표별 건수, API 함수군 건수 |
