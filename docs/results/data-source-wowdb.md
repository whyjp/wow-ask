# 데이터 원천 조사: wowdb.wiki → azeroth.wiki (H1)

조사일 2026-12-03. 대상 클라이언트: WoW Forever 1.60.1.71139.
`https://wowdb.wiki/*`는 `https://azeroth.wiki/*`로 308 영구 이동한다(Cloudflare). MCP 엔드포인트도 `https://wowdb.wiki/api/mcp` → `https://azeroth.wiki/api/mcp`로 이동했다. [관찰]

## 1. 결론

**대량 가져오기(로컬 DB로 복제)는 금지로 판정하고, 가져오지 않는다.** 질문마다 개별 레코드를 조회하는 방식(현행 MCP 사용)만 허용된다.

| 방법 | 판정 | 핵심 근거 |
|---|---|---|
| MCP, `/api/forever/...`, `.md` 페이지를 순회해 전량 수집 | 금지 | Terms §4 "within their limits"와 운영자 skill의 "do not bulk crawl", robots `Disallow: /api/` |
| 수집 결과를 로컬 DB나 repo에 보관하거나 재배포 | 금지 | Terms §4 둘째 항(substantial part), §8(개인·비상업 이용 외 권리 없음) |
| 사용자 조건(출처와 오픈소스 라이선스를 명확히 표기) | 충족 불가 | MIT는 MCP·skill **코드**에만 적용된다. **데이터 라이선스는 없다** |
| 질문 단위 개별 조회(MCP나 레코드 data URL) | 허용 | 사이트가 직접 배포하는 MCP·skill의 의도된 용도 |

## 2. 조사한 URL과 결과

사이트 요청은 모두 순차로 보냈고, 요청 사이에 1초 이상 쉬었으며, 일반 브라우저 UA를 썼다. 총 약 22건이다. 개인정보는 넣지 않았다. `search`, `get_entity`, `list_entities`는 호출하지 않았다(3절 참고).

| URL | 결과 |
|---|---|
| `https://azeroth.wiki/robots.txt` | 200. `Allow: /`, `Disallow: /api/`(예외: `/api/forever/card/`, `/api/adventurers/`, `/api/forever/builds/*/card`), `/account` 계열 차단 |
| `https://azeroth.wiki/llms.txt` | 200, 41KB. `.md` 텍스트 페이지 안내, 종류별 URL 패턴, Privacy/Terms 링크 |
| `https://azeroth.wiki/terms.md` | 200. 이용 약관(Effective 22 October 2026) |
| `https://azeroth.wiki/privacy.md` | 200. "Assistant apps" 절(MCP 요청 처리와 로그 15일 보관) |
| `https://azeroth.wiki/about.md` | 404 |
| `https://azeroth.wiki/.well-known/security.txt` | 404 |
| `https://azeroth.wiki/sitemap.xml` + `/sitemap/0.xml`~`9.xml` | 200. 총 419,173 URL(10개 언어 포함) |
| `https://azeroth.wiki/forever.md` | 200. 도구 디렉터리. 데이터 출처 문구 없음 |
| `https://azeroth.wiki/api/mcp` `initialize`, `tools/list` | 200. `serverInfo` = `wowdb-mcp` 0.2.1, `instructions` 필드 없음, rate limit 헤더 없음 |
| GitHub `azeroth-db/*` | `wowdb-mcp`(MIT), `wowdb-skill`(MIT), `wowdb-search`(라이선스 없음), `azeroth-db.github.io`(라이선스 없음), `world-recorder`(라이선스 조회 결과 비어 있음, 확인 안 됨), `.github` |
| `axiom-studio/mcps` `servers/azeroth-db/wowdb-mcp/mcp.yaml` | 서드파티 MCP 카탈로그 항목. `auth: none` |

공식 데이터 덤프, 내보내기, 다운로드 링크는 찾지 못했다. [관찰]

## 3. 근거 인용 (원문)

1. Terms §4 Acceptable use:
   > "scrape, crawl, copy or download content from the Service in bulk, by automated or manual means, except through interfaces we publish for that purpose (such as sitemaps, feeds, documented APIs, this site's public JSON files and its assistant app) and within their limits"
2. Terms §4:
   > "reproduce, republish or redistribute the Service's content or database, in whole or in substantial part, except as the law permits"
3. Terms §8 Intellectual property:
   > "The Service's own text, design, software, tools and the selection and arrangement of its database belong to us or our licensors … Except for the personal, non-commercial use of the Service allowed by these Terms, no rights are granted to you."
4. 운영자 저장소 `azeroth-db/wowdb-skill` `SKILL.md`. 위 "interfaces … within their limits"에서 말하는 한도에 해당한다:
   > "Request only the records needed; do not bulk crawl. On HTTP 429, stop and report the rate limit."
5. `azeroth-db/wowdb-mcp` README:
   > "The package reads its own public API contracts. It does not import site source, store API payloads on disk or retain locale indexes between calls."
6. Terms §8. 게임 자산의 권리는 제3자에게 있다:
   > "Game names, text, images and other game material shown on the Service belong to their respective rights holders."

판단:
- MCP와 공개 JSON은 약관이 말하는 "interfaces we publish"에 해당한다. 다만 운영자 문서가 그 한도를 "필요한 레코드만, 대량 크롤 금지"로 정했으므로 전량 순회는 한도를 벗어난다.
- 수집 방법과 상관없이 §4 둘째 항과 §8이 DB 전체나 상당 부분의 복제를 막는다.
- MIT 라이선스는 `wowdb-mcp`와 `wowdb-skill`의 코드에만 붙어 있다. 데이터에는 CC나 ODbL 같은 개방 라이선스가 없다. 그래서 갓존슨처럼 "출처 + 오픈소스 라이선스"를 표기하는 조건이 성립하지 않는다.

## 4. 데이터 출처 (사이트가 밝힌 것)

- 사이트는 Blizzard DB2, Questie 등을 출처로 **명시하지 않는다**. [관찰]
- 사이트가 밝힌 출처는 플레이어 애드온 **World Recorder** 업로드다. 약관 §6에 "Game observations you upload may be checked, combined with other players' observations, corrected and published as part of the database"라고 되어 있다. 경매가도 "players' World Recorder scans"에서 나온다(`llms.txt`). [관찰]
- 게임 텍스트와 이미지의 권리는 "respective rights holders"(Blizzard)에 있다. [관찰]
- 내부에서 DB2를 추출하는지는 알 수 없다. [미검증]

## 5. 규모와 구조 (문서 기반, 미샘플)

허용 조건을 충족하지 못했으므로 `search`, `get_entity`, `list_entities` 샘플은 호출하지 않았다. 아래 내용은 `tools/list` 스키마, `wowdb-mcp` README, `wowdb-skill` `SKILL.md`, 사이트맵에서 가져왔다.

### 5.1 사이트맵 기준 영어 `/forever/*` URL 수 [관찰]

이 수치는 레코드 수가 아니라 URL 수다. 인덱스와 하위 페이지가 섞여 있고, MCP `kind`와 1:1로 대응하지 않는다.

| 경로 | URL 수 | MCP kind 대응(추정) |
|---|---:|---|
| `/forever/items` | 16,849 | item |
| `/forever/map` | 10,434 | giver(위치 페이지) |
| `/forever/quests` | 6,944 | quest |
| `/forever/professions` | 2,134 | recipe(전문기술 하위 경로) |
| `/forever/creatures` | 1,776 | (kind 없음) |
| `/forever/spells` | 1,425 | spell |
| `/forever/abilities` | 633 | ability(클래스별 기술서, 랭크 포함) |
| `/forever/talents` | 476 | talent |
| `/forever/rares` | 361 | — |
| `/forever/item-sets` | 305 | — |
| `/forever/dungeons` | 228 | dungeon |
| `/forever/enchants` | 191 | enchant |
| `/forever/achievements` | 178 | achievement |
| `/forever/guides` | 82 | guide |
| `/forever/factions` | 57 | faction |
| `/forever/camping` | 40 | camp |
| `/forever/races` | 11 | race |
| `/forever/legacy` | 1 (플래너) | legacy (개수 미확인) |

영어 합계는 약 42,000 URL이고, 10개 언어 전체는 419,173 URL이다.

### 5.2 API/MCP 구조 [관찰: 문서 / 미검증: 실제 응답]

- MCP 도구: `search(query, kind?, locale?, offset, limit≤48)`, `get_entity(path, field?(JSON pointer), offset, limit≤48)`, `list_entities(kind, locale?, offset, limit≤48)`. `list_entities`는 `kind`가 필수다. 빈 인자에서 `rpc error`가 난 원인이 이것이다.
- kind enum: item, recipe, ability, spell, enchant, talent, legacy, race, quest, giver, camp, dungeon, achievement, faction, guide.
- locale enum: enUS, deDE, esES, esMX, frFR, koKR, ptBR, ruRU, zhCN, zhTW. README에 따르면 **현지화 조회(koKR 포함)는 preview만 반환**한다("English field labels, shortened relationship lists or missing text"). 전체 레코드는 영어로만 받을 수 있다. 현지화 guide는 조회 API가 없다.
- 응답 `representation`은 `full-record` 또는 `preview`다. 배열은 48행 단위로 나뉘고, `pagination.field`와 `nextOffset`으로 이어서 받는다.
- 공개 JSON(SKILL.md 기준):
  - `/api/forever`: 영어 디렉터리. `entries[]`마다 `name`, `page`, `data` 경로가 있다.
  - `/api/forever/search`: 검색 색인. `rows`가 종류별 튜플이고, 0=식별자, 1=이름, 2=페이지 경로, 5=게임 query id(있을 때), 7=요약 facts다.
  - 레코드 data URL: 예를 들어 `/api/forever/items/empty-vial`. 응답 필드는 `title`, `canonical`, `data`다.
- 문서에 나온 필드:
  - item: `sellPrice`(copper), `uses`, `recipes[].materials`, `recipes[].result`, vendor `observed.price`
  - ability: `ranks[]`(랭크 텍스트, 요구 레벨, 툴팁, `level` null 가능)
  - talent: 클래스 응답 안의 `talents`
  - 레벨 60 초과 항목은 제외된다.
- 아이콘 fileID, 품질, 레코드별 응답 크기, 특성 트리 좌표, guide 본문 크기는 **확인하지 않았다**. [미검증]

## 6. 추출 계획 (운영자가 서면으로 허가할 때만 적용하는 조건부 안)

현재는 실행하지 않는다. 허가를 받으면 다음과 같이 진행한다.
- 경로: `/api/forever` 디렉터리 1건 → 레코드별 data URL을 순차 조회한다. MCP를 거치면 래핑 오버헤드가 붙으므로 data URL이 낫다.
- 요청 수: 영어 레코드 약 3만~4.2만 건에 배열 페이징 추가분이 더해진다. [추정]
- 소요 시간: 1 req/s로 약 9~12시간. 429가 오면 중단하고 `Retry-After`를 따른다.
- 저장 크기: 레코드당 JSON 2~10KB로 잡으면 원본 100~400MB, SQLite 정규화 후 50~150MB. [미검증 추정]
- 한국어 이름은 preview라서 별도로 약 4만 건을 더 요청해야 하고, 내용도 불완전하다.

### 필드 매핑표 (후보, 허가 시)

| wowdb kind | 로컬 SQLite 테이블 후보 | 주요 컬럼 |
|---|---|---|
| item | `item` (기존 확장) | id, name, quality, icon, description, sell_price, item_level, req_level |
| recipe | `recipe`, `recipe_material` | profession, skill, result_item_id, (item_id, count) |
| ability / spell | `ability`, `ability_rank` | class, school, rank, req_level, tooltip |
| talent | `talent` | class, tree, tier, column, max_rank, rank_text |
| enchant | `enchant` | slot, effect, recipe link |
| achievement / faction / race | 각 동명 테이블 | name, description, faction side |
| dungeon | `dungeon`, `dungeon_boss` | level range, boss order, loot |
| camp / legacy | `camp_feature`, `legacy_perk` | profession, tier, materials, cooldown |
| guide | `guide` | slug, title, body_md |

### 출처 표기 문구 초안 (허가를 받았을 때만 사용)

> 이 데이터의 일부는 Azeroth DB(https://azeroth.wiki, 구 wowdb.wiki)에서 운영자 허가(일자, 범위 기재)를 받아 가져왔다. 데이터베이스의 선택과 배열에 대한 권리는 Azeroth DB에 있다. 게임 명칭, 텍스트, 이미지는 Blizzard Entertainment의 자산이다. 이 데이터는 개방 라이선스로 제공되지 않으며 재배포하지 않는다.

## 7. 대안 (가져오지 않는 상태에서 지연 줄이기)

1. **운영자에게 문의**: `admin@wowdb.wiki`로 덤프 제공이나 로컬 캐시 허가, 데이터 라이선스를 문의한다. 답을 받은 뒤 6절을 실행할지 다시 판단한다.
2. **호출 단계 줄이기(개별 조회)**: MCP `search` → `get_entity`의 2단계 대신, 이름을 이미 아는 경우에는 레코드 data URL(`/api/forever/<kind>/<slug>`)이나 `.md` 페이지를 1회 조회한다. 질문 단위의 개별 조회라서 운영자 skill이 안내하는 방식과 같다.
3. **세션 내 메모이제이션**: 같은 질문 처리 안에서 같은 레코드를 다시 요청하지 않는다. 디스크에 남는 장기 캐시는 복제로 간주될 수 있으므로 피한다.
4. **다른 원천**: 기술, 주문, 특성, 아이템 품질과 아이콘은 클라이언트 자체 데이터(설치 폴더, 애드온 API 덤프)나 개방 라이선스 프로젝트에서 확보하는 방안을 다른 조사(H2 등)와 비교한다.

## 8. 위험

1. **약관 위반과 접근 차단**: 전량 순회는 §4에 걸린다. 위반하면 Cloudflare나 사이트에서 IP가 차단될 수 있고, 그러면 현행 MCP 개별 조회까지 잃는다.
2. **재배포 위험**: `.gitignore`가 `data/db/`를 제외하고 있어서 [관찰] 실수로 커밋될 위험은 낮다. 하지만 로컬 DB를 만드는 것 자체가 §4의 "copy … in bulk"에 해당한다. 문서(`docs/`)에 wowdb 수치를 대량으로 옮겨 적는 것도 "substantial part" 재게시로 볼 소지가 있다.
3. **약관 변경 가능성과 UA 전제**: 약관 발효일은 2026-10-22로 최근이다. §15에 따라 언제든 바뀔 수 있다. 또 현행 클라이언트가 "브라우저풍 User-Agent"를 전제하고 있는데, 이 부분이 §4의 "circumvent … access controls"로 읽힐 소지가 있다. [미검증: 이번 조사에서는 일반 UA로 200 응답을 받았고, 비브라우저 UA는 시험하지 않았다]
