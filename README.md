# 혜담의 피클 사무실

1인 사무실 대시보드입니다. 화면은 `office/` 안에 있고, GitHub Pages 로 `office/` 가 그대로 열립니다.

- 주소: `https://spiritsdap0-star.github.io/office/`
- 첫 화면(`index.html`)은 바로 `office/` 로 넘깁니다.

## 구성

| 파일 | 역할 |
| --- | --- |
| `office/index.html` | 사무실 화면 (배경 · 캐릭터 · 3초 요약 · 수익 보드 · 블로그 · 루틴 · 로그 · 배경 설정) |
| `office/data.json` | 화면에 들어가는 모든 숫자와 글. 이 파일만 고치면 화면이 바뀝니다. |
| `office/office-bg-d.png` / `.webp` | 사무실 배경 그림 (webp 를 먼저 불러옵니다) |
| `office/check_data.py` | 커밋 전 형식·개인정보 검사기 |

## 사무실 고치기

1. 수치·문구: `office/data.json` 을 고치고 `meta.updatedAt` · `meta.updatedBy` 를 갱신합니다.
2. 배경 바꾸기: `office/` 에 그림을 올리고 `data.json` 의 `backgrounds` 배열에 항목을 추가합니다.
   `hotspots` 의 `x`·`y` 는 캐릭터 왼쪽 위, `w`·`h` 는 크기이며 단위는 그림 대비 %입니다.
   화면의 `⌗ 영역` 칩을 켜면 클릭 영역이 빨간 박스로 보여 좌표를 맞추기 쉽습니다.
3. 사무실을 늘리기: `members` 배열에 객체를 하나 더 넣으면 캐릭터 칩과 클릭 영역이 함께 늘어납니다.

## 개인정보

이 저장소는 **공개**입니다. `data.json` · `index.html` 에 실명, 연락처, 이메일, 집 주소, 계좌번호,
직장명을 넣지 않습니다. 닉네임과 요약 수치만 담고, 커밋 전에 검사를 돌립니다.

```bash
python3 office/check_data.py
```

검사기가 통과하면 형식이 정상이고 개인정보 패턴이 0건이라는 뜻입니다.
`office/check_private.json`(이름·주소 같은 구체적 금지어)은 저장소에 올리지 않습니다.
