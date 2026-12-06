# 혜담의 피클 사무실

1인 사무실 대시보드입니다. 화면은 `office/` 안에 있고, GitHub Pages 로 `office/` 가 그대로 열립니다.

- 주소: `https://spiritsdap0-star.github.io/office/`
- 첫 화면(`index.html`)은 바로 `office/` 로 넘깁니다.

## 구성

| 파일 | 역할 |
| --- | --- |
| `office/index.html` | 사무실 화면 (배경 · 캐릭터 · 3초 요약 · 수익 보드 · 블로그 · 루틴 · 배경 설정) |
| `office/data.json` | 화면에 들어가는 모든 숫자와 글. 이 파일만 고치면 화면이 바뀝니다. |
| `office/keyring-data.json` | 키링 AI가 직접 커밋하는 협업 상태 파일(상태·업무·로그). 사무실 그림의 🔑 키링 자리와 업무 카드가 이 파일을 읽습니다. |
| `office/version.json` | 3분마다 확인하는 작은 판 표시. 화면 판과 다르면 새로고침 안내가 뜹니다. |
| `office/office-bg-*.webp` | 사무실 배경 4종 (미니앱 폴더의 원본과 같은 파일) |
| `office/check_data.py` | 커밋 전 형식·수치·배포 일관성·개인정보 검사기 |

배경은 4종이고, 빛 톤(노을·낮·밤)은 배경과 별개로 그림 위 왼쪽 아래 칩에서 바꿉니다.

## 사무실 고치기

보통은 손으로 고치지 않고 워크스페이스의 생성 스크립트를 씁니다.

```bash
python3 scripts/sync_pickle_office.py     # data.json 갱신 + 배경 복사 + 미니앱 데이터 생성 + 검사
python3 office/check_data.py              # 커밋 전 검사
```

스크립트가 읽는 원본은 `scheduled-actions/📊-혜담-블로그-통계-보고/state/daily_stats.json`,
`documents/naver_blog_comment_history.json`, `documents/dock_reports.json`,
`mini-apps/pickle-office/` 의 배경 파일입니다. `data.json` 은 이 스크립트가 숫자를 다시 써 넣는 단일 원본입니다.

손으로 고칠 때:

1. 수치·문구: `office/data.json` 을 고치고 `meta.updatedAt` · `meta.updatedBy` 를 갱신합니다.
   `meta.build` 는 스크립트가 채우므로 손대지 않습니다.
2. 배경 바꾸기: 미니앱 폴더(`mini-apps/pickle-office/`)에 그림을 넣고 `data.json` 의 `backgrounds` 배열에 항목을 추가한 뒤
   스크립트를 실행합니다(해시가 같은지 검사합니다).
   `width`·`height`·`aspect` 는 그림의 실제 크기와 비율, `hotspots` 의 `x`·`y` 는 캐릭터 왼쪽 위,
   `w`·`h` 는 크기이며 단위는 그림 대비 %입니다.
3. 사무실을 늘리기: `members` 배열에 객체를 하나 더 넣으면 캐릭터 칩과 클릭 영역이 함께 늘어납니다.

## 키링 AI 와 협업 (`keyring-data.json`)

키링 AI는 `office/keyring-data.json` 한 파일만 고쳐 커밋하면 됩니다. 사무실 화면은 `data.json`(하루)과
`keyring-data.json`(키링)을 함께 읽어, 그림 위 🔑 자리와 업무 카드에 그대로 보여 줍니다.

| 항목 | 쓰는 법 |
| --- | --- |
| `meta.updatedAt` · `meta.updatedBy` | 마지막으로 고친 시각과 사람(`키링` / `하루`) |
| `members[0].status` `current` `updatedAt` | 지금 상태. `status`는 `working`·`waiting` 등, `current`는 글 한 줄 또는 업무 배열 |
| `tasks[]` | `id`·`title`·`status`(`done`·`working`·`wait`·`run`·`todo`·`blocked`)·`owner`·`note`. `done`은 최근 완료로도 보입니다 |
| `log[]` | `at`(ISO 시각)·`by`·`text`. 최근 4건이 카드에 나옵니다 |
| (선택) `short`·`emoji`·`color`·`colorDark`·`mood`·`statusLabel`·`areas` | 화면 표시용. 없으면 🔑·금색·기본 문구로 그립니다 |
| (선택) `hotspots.{배경 id}` | 사무실 그림 위 키링 자리. `x`·`y`는 왼쪽 위, `w`·`h`는 크기(그림 대비 %). 없으면 하루 옆자리로 그립니다 |

키링이 이 파일을 자기 형식으로 다시 써도 화면은 기본값으로 그려집니다. 커밋 전에 `python3 office/check_data.py`를
돌리면 형식·좌표·개인정보를 확인할 수 있습니다. 협업용 Google Drive 폴더 주소는 공개 저장소에 넣지 않고
미니앱 안쪽 바로가기에만 둡니다.

## 개인정보

이 저장소는 **공개**입니다. `data.json` · `index.html` 에 실명, 연락처, 이메일, 집 주소, 계좌번호,
직장명을 넣지 않습니다. 닉네임과 요약 수치만 담고, 커밋 전에 검사를 돌립니다.
내부 작업 기록(배포 경로·검사 로그)은 공개 페이지에 올리지 않고 워크스페이스에만 둡니다.

```bash
python3 office/check_data.py
```

검사기가 통과하면 형식이 정상이고, 수치 합(62,307 = 49,472 + 12,835)과 기준 시각,
화면 판·자료 판의 build, 배경 이미지 해시가 모두 맞으며 개인정보 패턴이 0건이라는 뜻입니다.
`office/check_private.json`(이름·주소 같은 구체적 금지어)은 저장소에 올리지 않습니다.
