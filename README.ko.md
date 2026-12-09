# a2ui-blockkit (한국어)

[A2UI v1.0](https://a2ui.org/specification/v1.0-a2ui/)(Agent-to-UI) 화면을 Slack Block Kit으로
그리고, 사용자가 누르고 입력한 것을 다시 에이전트에게 돌려주는 Python 라이브러리입니다. 특정
에이전트 프레임워크에 묶이지 않습니다. Slack 클라이언트, 화면 저장소, 에이전트로 이벤트를 넘길
통로(sink)만 넣으면 됩니다. 표준 라이브러리만 쓰고 Python 3.11 이상에서 돕니다.

자세한 내용은 [README.md](README.md)에 있습니다.

## 무엇을 하나

- **Block Kit의 블록과 요소를 전부** A2UI로 쓸 수 있습니다. 카드, 캐러셀, 실제로 나란히 놓이는
  레이아웃, 컨테이너, 데이터 테이블, 차트, 플랜과 태스크 카드(스트리밍), 리치 텍스트, 알림,
  피드백 버튼, 모든 종류의 선택 메뉴, 파일 입력, 워크플로 버튼, 계정 연결(auth provider)까지.
- **양방향**: 버튼, 표의 행 버튼, 피드백, 선택값과 입력값이 A2UI `action` 이벤트로 돌아옵니다.
- **정직한 대체**: Slack이 한 화면에서만 지원하는 블록(alert는 모달, data table은 메시지 등)은
  다른 화면에서 기본 블록으로 바꿔 그립니다. Slack이 거부하면 기본 블록만으로 한 번 다시 그립니다.

Slack은 A2UI를 공식 지원하지 않습니다. Slack이 에이전트용으로 내놓은 것은 새 Block Kit 블록
(plan, task card, card, carousel, data table, data visualization, context actions)이고, 이
라이브러리는 A2UI를 그 블록에 연결합니다. 연결마다 Block Kit 공식 문서 주소를 달아 두었습니다.

## 설치

PyPI에는 올리지 않았습니다. GitHub에서 설치합니다.

```bash
pip install "a2ui-blockkit @ git+https://github.com/kimjisub/a2ui-blockkit"
pip install "a2ui-blockkit[bolt] @ git+https://github.com/kimjisub/a2ui-blockkit"   # slack_bolt 연결 포함
```

```python
from a2ui_blockkit import SurfaceManager, Session, MemoryStore
from a2ui_blockkit.slack import SlackSdkClient

manager = SurfaceManager(SlackSdkClient(app.client), store=MemoryStore(), sink=my_sink)
await manager.render(Session.slack(channel, thread_ts, user_id), messages)
# slack_bolt: a2ui_blockkit.bolt.attach(app, manager)
```

## 카탈로그

| 카탈로그 id | 내용 |
|---|---|
| `https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json` | A2UI 기본 카탈로그 18개 컴포넌트. 기본 Block Kit으로 그립니다. |
| `https://github.com/kimjisub/a2ui-blockkit/catalogs/slack/v1/catalog.json` | **Slack 카탈로그**: 기본 컴포넌트 전부 + Slack 전용 컴포넌트. 이 id를 쓰면 새 블록으로 그립니다. |
| `https://a2ui-project.github.io/composer/catalogs/slack/v1` | Slack 카탈로그의 별칭. A2UI Composer Slack 예제의 모양(Table `header`, MarketSnapshot, v0.9 표기)을 받습니다. |

Slack 카탈로그에서는 기본 `Card`가 내용이 맞으면 `card` 블록이 되고, `Row`는 `layout` 블록이
되어 실제로 나란히 놓입니다(`weight`는 열 너비, `justify`는 가로 정렬).

## 지원 범위 요약

블록 23종, 요소 13종, 구성 객체 8종, 스트리밍을 합친 45개 항목 중 37개 완전 지원, 7개 부분 지원,
1개 미지원입니다.

- 부분 지원: Alert(Slack이 모달에서만 지원), Auth provider(모달과 App Home만, URL을 쓰려면 앱
  manifest의 `features.user_connections` 필요), Layout(구형 클라이언트용 `fallback` 배열을 보내지
  않음, 모바일은 세로로 쌓임), Video(앱에 `links.embed:write`와 unfurl 도메인 필요), Rich-text 입력(모달과 App
  Home에서만, 메시지에서는 Slack이 거부하므로 여러 줄 텍스트 입력으로 대신), Workflow button(Workflow
  Builder 링크 트리거 `https://slack.com/shortcuts/Ft…/…`만, 다른 URL은 링크 버튼으로 대신,
  에이전트에게 이벤트가 가지 않음), 스트리밍(가짜
  클라이언트로만 검증).
- 미지원: File 블록. Slack 문서에 따르면 앱이 직접 넣을 수 없는 블록이라 링크 한 줄로 대신합니다.

블록별 표는 [README.md의 Block Kit coverage](README.md#block-kit-coverage)에 있습니다.

## 에이전트가 실제로 쓰게 하려면

1. **언제 카드를 보낼지를 시스템 프롬프트에 넣습니다.** `agent_guidance(compact=True)`(3,500자
   이하)가 그 용도입니다. 선택·승인, 여러 값을 받는 입력, 비교·표·차트, 여러 단계의 진행 상황,
   알림이면 카드, 사실·설명·대화·한 번의 예/아니오 질문이면 글로 답하라는 내용입니다.
2. **도구를 늘 보이게 둡니다.** 도구 검색(지연 로딩)을 쓰는 호스트는 모델이 찾기 전까지 도구를
   숨기는데, 카드가 가능하다는 걸 모르는 모델은 찾지 않습니다. 숨겨질 수밖에 없다면 시스템
   프롬프트에 도구 이름과 부르는 법을 적습니다. 도구 설명의 첫 문장은 목록에 첫 문장만 보이는
   경우를 생각해 "Post interactive Slack cards: buttons, forms, tables, charts."로 시작합니다.
3. **전체 안내는 필요할 때 줍니다.** `a2ui_capabilities`가 언제 쓰고 언제 쓰지 말지의 표, 작성
   요령, 예제 네 개(승인 카드, 비교 표와 차트, 여러 칸짜리 입력 양식, 진행 플랜)를 돌려줍니다.
   예제는 모두 테스트에서 실제로 그려 보고 한도를 검사합니다.

Hermes Agent에서는 [hermes-a2ui-slack](https://github.com/kimjisub/hermes-a2ui-slack)이 이
안내를 Slack 세션의 시스템 프롬프트 섹션으로 넣습니다. MCP 예제(`examples/mcp_server.py`)는 서버
`instructions`로 넣습니다.

## 검증 상태

모든 컴포넌트에 기대 출력(golden JSON)이 있고 Slack 문서의 한도 검사(`lint_blocks`)를 통과합니다.
클릭 흐름은 가짜 Slack 클라이언트로 시험합니다. 테스트는 실제 Slack API를 부르지 않습니다.

실제 Slack 수락 검사는 `scripts/live_post_goldens.py`가 합니다. 메시지 golden 전부(`modal_*` 제외)를
`chat.postMessage`로 실제 채널에 올리고 결과를 `results.json`에 남깁니다. 2026-12-09에 0.1.0
golden 29개를 올렸을 때 26개가 받아들여져 데스크톱에서 그대로 그려졌고, 거부된 3개(메시지 안의
`rich_text_input`, 가짜 워크플로 트리거 URL, Slack이 내려받지 못한 이미지)를 0.1.1에서 고쳤습니다.
Slack이 거부하면 `response_metadata`의 json-pointer가 가리키는 요소만 바꿔 한 번 다시 보내고(이미지는
대체 텍스트, 워크플로 버튼은 링크 버튼), 그래도 안 되면 보수적인 블록으로 다시 그립니다. 모달, App
Home, 버튼·입력 왕복, 스트리밍은 아직 가짜 클라이언트로만 검증했습니다.

## 라이선스

MIT. 함께 들어 있는 A2UI 파일은 Apache-2.0입니다(`src/a2ui_blockkit/_vendor/README.md`).
