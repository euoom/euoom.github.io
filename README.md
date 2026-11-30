# euoom — Digital Garden

개발하면서 만든 것, 실험한 것, 실패한 것과 다시 생각하게 된 것을 기록하는 개인 기술 아카이브입니다.

## Publishing flow

공개 글의 원본은 Knowledge Base에 두고, 이 저장소에는 GitHub Pages에서 바로 서비스할 수 있는 정적 결과물을 생성합니다.

```text
knowledge-base/public/post/**/*.md
        ↓
scripts/sync-posts.py
        ↓
posts.json
post/<route>.json
post/<route>/index.html
feed.xml
sitemap.xml
robots.txt
        ↓
   GitHub Pages
```

## Publishing model

`knowledge-base/public/post/`가 글의 작성 원본입니다. 별도의 draft 단계를 두지 않고, 이 디렉터리에서 글을 작성하거나 수정하는 상태 자체를 초안으로 봅니다.

```text
public/post/에서 작성
        ↓
sync
        ↓
euoom.github.io에 정적 결과물 생성 (local staging)
        ↓
local preview
        ↓
commit + push
        ↓
GitHub Pages에 실제 공개
```

따라서 sync만 실행한 상태는 아직 웹에 공개된 것이 아니며, 사이트 저장소를 commit/push하는 시점을 publish 경계로 사용합니다.

## Sync

```bash
python3 scripts/sync-posts.py
```

기본 workspace 구조가 `workspace/knowledge-base`와 `workspace/repository/euoom.github.io`라면 별도 설정 없이 Knowledge Base의 `public/post`를 자동으로 찾습니다. 다른 위치를 사용할 때만 `KB_ROOT` 환경변수나 Git에서 제외되는 `scripts/config.json`의 `knowledge_base_root`로 Knowledge Base 루트를 지정합니다. `--source`는 특정 `public/post` 디렉터리를 일시적으로 직접 지정할 때 사용합니다.

```bash
# 기본 workspace 구조에서는 설정 불필요
python3 scripts/sync-posts.py

# Knowledge Base 위치를 override
KB_ROOT=/path/to/knowledge-base python3 scripts/sync-posts.py

# 또는 로컬 설정 파일 사용
cp scripts/config.example.json scripts/config.json

# 특정 공개 원본을 직접 override
python3 scripts/sync-posts.py --source /path/to/public/post
```

## 공개 원본 폴더와 URL 이전

```text
knowledge-base/public/post/
├── project/          # 프로젝트 소개·현재 상태·관련 글 진입점
├── research/         # 조사·실험·설계와 결론
└── periodic/
    └── weekly/       # 주간 회고
```

폴더는 글의 주된 기록 형식이다. 주간 회고가 리서치 역할을 함께 해도 복제하거나 억지로 분리하지 않는다. 주제·분석·독서·리서치 성격은 tags로 함께 표현하고 관련 글은 링크로 연결한다.

목록 분류는 폴더를 우선한다: project → 진행 중인 프로젝트, periodic/weekly → 주간 회고, research 및 그 외 유형 → 일반 노트. 기존 최상위 글은 태그·project_url 분류를 유지한다. 폴더 구조는 유형 경계이며 태그를 한 유형으로 제한하지 않는다.

경로 이동 시 이전 route를 frontmatter의 aliases 목록에 영구 보존한다. URL의 /post/ 접두어와 마지막 /는 제외한다.

```yaml
aliases: ["etf-portfolio-profiler-overview"]
```

`project/etf-portfolio-profiler-overview.md`의 정식 URL은 `/post/project/etf-portfolio-profiler-overview/`이다. 기존 `/post/etf-portfolio-profiler-overview/`에는 새 주소로 이동하는 HTML을 생성한다. GitHub Pages 정적 호스팅 방식으로 meta refresh·JS·링크를 제공하며 서버 HTTP 301은 아니다. JS 이동은 query와 fragment도 보존한다. 기존 JSON 주소도 새 route를 가진 데이터로 유지한다.

canonical·RSS link·sitemap은 새 주소를 사용한다. RSS guid는 첫 alias 기준으로 보존하여 기존 구독 항목의 정체성을 유지한다. 여러 번 이동하면 aliases 첫 항목은 그대로 두고 직전 route를 추가한다. 별칭은 정식 경로나 다른 글의 별칭과 겹칠 수 없으며 전체 경로를 검증한 뒤 출력한다.

선택 미리보기는 `{"posts": ["project/etf-portfolio-profiler-overview"]}`처럼 상대 경로를 사용한다. 기존 slug도 aliases로 새 경로에 대응한다. 선택 미리보기에서도 선택한 글의 이전 주소가 유지된다.

## Frontmatter

```yaml
---
title: "글 제목"
date: "2026-09-27"
tags: ["Architecture", "AI"]
summary: "목록과 메타데이터에 표시할 짧은 설명"
icon: "✦"
featured: true
project_url: "https://example.com/"
---
```

파일명은 기본 slug가 되며 `lowercase-kebab-case.md` 형식을 사용합니다. 하위 디렉터리도 같은 형식을 사용하며 `public/post` 아래 상대 경로가 그대로 URL route가 됩니다. 예를 들어 `public/post/research/foo.md`는 `/post/research/foo/`로 생성됩니다. `project_url`은 선택 사항입니다.

## Local preview

`file://`로 직접 열면 `fetch()`가 제한될 수 있으므로 간단한 HTTP 서버를 사용합니다.

```bash
python3 -m http.server 8000
```

그 다음 브라우저에서 `http://localhost:8000/`을 엽니다.

## Validation

```bash
node --check app.js
node --check post.js
python3 -B scripts/sync-posts.py
python3 -m json.tool posts.json >/dev/null
git diff --check
```

## 공개 기록 달력과 프로젝트 풀이

메인 달력은 일요일 시작이며 토요일 오른쪽 끝 회고 열에 ISO 주차 번호를 표시한다. 회고 주차 번호는 행 안의 월요일 기준이다. 일요일 시작의 화면 행과 ISO 주차(월~일)는 범위가 다르다. 공개 글이 있는 날짜만 마우스·키보드·터치로 목록 팝업을 열 수 있다. 주간회고는 게시 날짜에서 제외하고 `weeks`에 지정한 주차 번호·행을 강조한다. 빈 날짜·빈 주차에는 팝업이 없다. 월 이동과 이번 달 복귀를 지원한다.

```yaml
# 주간회고: 대상 주차를 게시일과 구분한다. 여러 주에 걸친 회고도 가능하다.
weeks: ["2026-W38", "2026-W39"]
```

주간회고의 weeks는 필수이며 게시일 date에서 자동 추정하지 않는다. 제목과 파일명은 주제 중심으로 작성하고 주차 번호를 넣지 않는다. 대상 기간이 여러 주면 weeks에 복수 지정한다. year-Wweek 형식과 실제 존재하는 주차인지 검증한다. 달력은 공개 posts.json만 사용하며 비공개 학습 기록을 조회하지 않는다.

`public/post/project/pe-study.md`는 프로젝트 진입점, 그 하위 `project/pe-study/<slug>.md`는 개별 학습 글이다. 하위 글은 Project 태그가 있어도 메인의 프로젝트 카드로 분류하지 않고 기술 노트에 표시한다. 다음 속성으로 공개 풀이 기록을 구성한다.

```yaml
kind: solution
question_id: database-index
attempt: 1
topics: [데이터베이스, 성능]
activity_date: "2026-11-01"
date: "2026-11-02"
```

activity_date는 실제 답안 작성일이며 달력 기준이다. 없으면 date를 사용한다. 재풀이는 같은 question_id에 attempt를 올린 별도 기록으로 남긴다. 공개 기록에 나타난 고유 question_id 수, 고유 (question_id, attempt>1) 수, 주제별 고유 문제 수를 집계한다. topics가 여러 개여도 문제 수는 중복 계산하지 않는다. 집계는 공개된 기록만 대상으로 하며 누락된 개인 학습량을 추정하지 않는다.

프로젝트 소개 본문의 `[project-archive]`는 해당 프로젝트의 공개 기록만 사용한 현황·달력·주제·최근 기록 영역으로 변환된다. 현재 정보관리기술사 소개에 적용했다. 이미지 원본 및 사적 학습 기록을 자동 공개하지 않는다.

검증:

```bash
node scripts/test_calendar.cjs
python3 -m unittest discover -s scripts -p test_sync_posts.py -v
```

달력 상단 연월을 누르면 12개월 선택 패널이 열린다. 패널의 연도를 누르면 10년 단위 연도 선택으로 전환하며, 연도를 고른 뒤 월을 선택하면 해당 달로 이동한다. 방향키로 선택 항목 이동, Enter로 선택, Escape 및 바깥 클릭으로 닫기를 지원한다. 메인과 프로젝트 달력에서 동일하게 동작한다.

현재 월 복귀는 상단 별도 버튼 대신 월·연도 선택 패널 하단의 `현재로 돌아가기`로 제공한다.

메인 달력의 큰 제목은 표시 중인 연월이다. `public/post/periodic/monthly/YYYY-MM.md`에 `kind: plan`, `month: "YYYY-MM"`을 지정한 공개 월간 계획이 있으면 큰 제목이 해당 글로 연결된다. 계획이 없는 달은 제목만 표시한다. 월간 계획은 일반 글 카드와 날짜 팝업에 중복 표시하지 않으며, 공개 원본·RSS·사이트맵에서는 정식 글로 관리한다. 같은 달의 계획이 중복되면 변환 오류다. 브라우저에서 직접 편집하는 방식이 아니라 원본 마크다운을 작성하고 프리뷰로 확인한다.

월간 계획 파일이 있어도 제목·주석·빈 체크박스만 있는 경우 has_plan=false로 처리하여 큰 월 제목에 링크를 붙이지 않는다. 실제 본문이 작성되면 링크·강조색·배경을 표시한다.


프로젝트 소개 글(kind: project)은 메인 날짜 달력에서 제외하고, 카드·상세에는 프로젝트 기간과 상태를 표시한다. 개별 풀이·활동 글은 달력에 유지한다.

```yaml
project_source: "정보관리기술사"
```

이 필드는 지식베이스 `project/<이름>.md`의 기간·상태를 명시적으로 연결한다. 변환기는 frontmatter의 기간/시작일/종료일/상태만 읽고 내부 본문이나 다른 속성을 출력하지 않는다. 공개 원본에 기간·상태를 중복 작성하지 않는다. 시작일은 소개 글의 게시일에서 추정하지 않으며 원본이 없으면 기간 미등록으로 표시한다. `--project-root`로 프로젝트 원본 경로를 지정할 수 있고, 프리뷰·게시 도구는 실제 지식베이스 원본을 명시적으로 전달한다. watch는 연결된 원본 변경도 감지한다.


## 주간 시간 예산 비커

월간 계획의 frontmatter에서 weekly_budget을 지정하고 본문에 `[weekly-budget]`를 넣으면 비커와 표를 같은 데이터로 생성한다.

```yaml
weekly_budget:
  capacity: 20
  items:
    - label: 개인 프로젝트
      hours: 10
    - label: 기술사 학습·리뷰
      hours: 5
```

시간이 큰 항목부터 아래에 쌓으며 높이는 capacity 대비 비율이다. 총 배정이 capacity보다 작으면 빈 공간을 남기고 초과·음수·비수치·중복 항목은 오류다. 액체 층 또는 색상 버튼의 마우스·키보드·터치 선택으로 항목과 시간·비중을 확인한다. 게이지는 수행률이 아닌 배정 예산을 나타낸다.
