#!/usr/bin/env python3
"""office/ 자료 검사기 — 커밋·푸시 전에 반드시 통과시킨다.

이 페이지는 공개 GitHub Pages 로 올라간다. 그래서 두 가지를 본다.

1) 형식: data.json 의 필수 항목과 값 모양이 화면(index.html)이 기대하는 대로인지
   - meta / backgrounds / members / revenueBoard / blog / routines / securityLog / links
   - 캐릭터 클릭 영역(hotspot)이 0~100% 안의 숫자인지
   - 배경 파일이 실제로 있는지, backgrounds 에 적힌 hotspots 의 멤버 id 가 실재하는지
   - 배경을 새로 추가할 때 빠뜨리기 쉬운 항목을 경고로 알려 준다

2) 개인정보: office/ 아래 텍스트 파일 전체(.html .json .md .js .css .txt .yml)에
   실명·연락처·이메일·주소·계좌·계정 아이디 같은 것이 들어갔는지

실행:  python3 check_data.py
통과하면 종료 코드 0, 실패하면 1 로 끝난다.
"""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data.json"

TEXT_SUFFIXES = {".html", ".json", ".md", ".js", ".css", ".txt", ".yml", ".yaml"}

REQUIRED_TOP = [
    "meta", "backgrounds", "members", "revenueBoard", "blog",
    "routines", "securityLog", "links",
]
REQUIRED_MEMBER = ["id", "name", "role", "color", "hotspot", "areas", "current"]
REQUIRED_BG = ["id", "name", "file"]
REQUIRED_CHANNEL = ["id", "name", "owner", "value", "badge", "tone", "metrics"]
TONES = ("sunset", "day", "night")
CHANNEL_TONES = ("up", "wait", "run", "zero", "neutral")
SPOT_KEYS = ("x", "y", "w", "h")

# ---------------------------------------------------------------- 개인정보
# 공개 페이지에 절대 들어가면 안 되는 것들 — 누구에게나 통하는 일반 패턴만 둔다.
# (이 파일도 저장소에 공개되므로 특정 이름·주소·아이디를 여기에 적지 않는다.
#  그런 항목은 저장소에 올리지 않는 check_private.json 에 적는다.)
FORBIDDEN = [
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "이메일 주소"),
    (re.compile(r"\b01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}\b"), "휴대폰 번호"),
    (re.compile(r"\b\d{6}[-]?[1-4]\d{6}\b"), "주민등록번호 형태"),
    (re.compile(r"\b\d{3}-\d{2}-\d{3,6}-\d{2,6}\b"), "계좌번호 형태"),
    (re.compile(r"(?i)password\s*[:=]|비밀번호\s*[:=]"), "비밀번호 표기"),
    (re.compile(r"\b[가-힣]{2,8}(로|길)\s?\d{1,4}(-\d{1,4})?\b"), "도로명 주소 형태"),
]

# 로컬 전용 금지어 목록 (저장소에 올리지 않는다: .gitignore)
PRIVATE = ROOT / "check_private.json"


def load_private() -> list[tuple[re.Pattern[str], str]]:
    """check_private.json 이 있으면 목록을 합친다.

    형식: {"patterns": [{"label": "실명", "regex": "..."}, ...]}
    없으면 일반 패턴만으로 검사한다(그래도 위험한 값은 대부분 걸린다).
    """
    if not PRIVATE.exists():
        return []
    try:
        raw = json.loads(PRIVATE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        warnings.append(f"check_private.json 을 읽지 못했습니다: {exc}")
        return []
    out: list[tuple[re.Pattern[str], str]] = []
    for item in raw.get("patterns") or []:
        label = str(item.get("label") or "금지어")
        try:
            out.append((re.compile(str(item.get("regex") or "")), label))
        except re.error as exc:
            warnings.append(f"check_private.json: '{label}' 정규식 오류: {exc}")
    return out

errors: list[str] = []
warnings: list[str] = []


def iso(value) -> bool:
    raw = str(value or "").strip()
    if not raw:
        return False
    try:
        datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def num(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def check_spot(where: str, spot) -> None:
    if not isinstance(spot, dict):
        errors.append(f"{where}: hotspot 은 x·y·w·h 를 가진 객체여야 합니다")
        return
    for key in SPOT_KEYS:
        if not num(spot.get(key)):
            errors.append(f"{where}: hotspot.{key} 는 숫자여야 합니다 (현재 {spot.get(key)!r})")
            return
    if not (0 <= spot["x"] <= 100 and 0 <= spot["y"] <= 100):
        errors.append(f"{where}: hotspot.x·y 는 0~100 사이 백분율입니다 (현재 {spot['x']}, {spot['y']})")
    if spot["w"] <= 0 or spot["h"] <= 0:
        errors.append(f"{where}: hotspot.w·h 는 0보다 커야 합니다")
    if spot["x"] + spot["w"] > 101 or spot["y"] + spot["h"] > 101:
        warnings.append(f"{where}: hotspot 이 배경 밖으로 조금 나갑니다 (x+w={spot['x'] + spot['w']:.1f}, y+h={spot['y'] + spot['h']:.1f})")


def check_data() -> dict:
    if not DATA.exists():
        errors.append(f"data.json 파일이 없습니다 ({DATA})")
        return {}
    try:
        data = json.loads(DATA.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"data.json JSON 문법 오류: {exc}")
        return {}

    for key in REQUIRED_TOP:
        if key not in data:
            errors.append(f"data.json: '{key}' 항목이 없습니다")

    # ---- meta
    meta = data.get("meta") or {}
    if not str(meta.get("officeTitle", "")).strip():
        errors.append("data.json: meta.officeTitle 이 비었습니다")
    if not str(meta.get("officeSubtitle", "")).strip():
        warnings.append("data.json: meta.officeSubtitle 이 비었습니다 (상단 부제가 비게 됩니다)")
    if not iso(meta.get("updatedAt")):
        errors.append("data.json: meta.updatedAt 을 2026-12-02T19:35:00+09:00 형식으로 적어 주세요")
    if not str(meta.get("updatedBy", "")).strip():
        errors.append("data.json: meta.updatedBy 에 마지막으로 고친 이름을 적어 주세요")
    chips = meta.get("highlights")
    if not isinstance(chips, list) or not chips:
        errors.append("data.json: meta.highlights 는 1개 이상의 배열이어야 합니다 (3초 요약 칩)")
    else:
        for i, h in enumerate(chips):
            if not isinstance(h, dict) or not str(h.get("label", "")).strip() or not str(h.get("value", "")).strip():
                errors.append(f"data.json: meta.highlights[{i}] 에 label 과 value 가 필요합니다")

    # ---- members
    members = data.get("members")
    if not isinstance(members, list) or not members:
        errors.append("data.json: members 는 1명 이상의 배열이어야 합니다")
        members = []
    ids: set[str] = set()
    for i, m in enumerate(members):
        if not isinstance(m, dict):
            errors.append(f"data.json: members[{i}] 는 객체여야 합니다")
            continue
        mid = str(m.get("id", "?"))
        for key in REQUIRED_MEMBER:
            if key not in m:
                errors.append(f"data.json: members[{i}]({mid}): '{key}' 항목이 없습니다")
        if mid in ids:
            errors.append(f"data.json: members id '{mid}' 가 중복입니다")
        ids.add(mid)
        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(m.get("color", ""))):
            warnings.append(f"data.json: members[{i}]({mid}): color 는 #RRGGBB 형식이 좋습니다")
        if "hotspot" in m:
            check_spot(f"data.json: members[{i}]({mid})", m["hotspot"])

    # ---- backgrounds
    bgs = data.get("backgrounds")
    if not isinstance(bgs, list) or not bgs:
        errors.append("data.json: backgrounds 는 1개 이상의 배열이어야 합니다 (배경 전환 칩/탭)")
        bgs = []
    bg_ids: set[str] = set()
    default_bg = None
    for i, b in enumerate(bgs):
        if not isinstance(b, dict):
            errors.append(f"data.json: backgrounds[{i}] 는 객체여야 합니다")
            continue
        bid = str(b.get("id", "?"))
        for key in REQUIRED_BG:
            if not str(b.get(key, "")).strip():
                errors.append(f"data.json: backgrounds[{i}]({bid}): '{key}' 값이 비었습니다")
        if bid in bg_ids:
            errors.append(f"data.json: backgrounds id '{bid}' 가 중복입니다")
        bg_ids.add(bid)
        if b.get("tone") and b["tone"] not in TONES:
            warnings.append(f"data.json: backgrounds[{i}]({bid}): tone 은 {'·'.join(TONES)} 중 하나입니다 (현재 {b['tone']!r})")
        if not b.get("webp"):
            warnings.append(f"data.json: backgrounds[{i}]({bid}): webp 가 없어 png 를 그대 불러옵니다")
        for key in ("file", "webp"):
            rel = str(b.get(key) or "").strip()
            if not rel:
                continue
            p = ROOT / rel
            if not p.exists():
                errors.append(f"data.json: backgrounds[{i}]({bid}): {key} '{rel}' 파일이 office/ 안에 없습니다")
            elif key == "webp" and p.stat().st_size > 900_000:
                warnings.append(f"{rel}: {p.stat().st_size // 1024}KB 로 큽니다 (webp 품질을 낮춰 보세요)")
        spots = b.get("hotspots")
        if spots is None:
            warnings.append(f"data.json: backgrounds[{i}]({bid}): hotspots 가 없어 members 의 기본 좌표를 씁니다")
        elif not isinstance(spots, dict):
            errors.append(f"data.json: backgrounds[{i}]({bid}): hotspots 는 {{멤버id: {{x,y,w,h}}}} 객체여야 합니다")
        else:
            for mid, spot in spots.items():
                if ids and mid not in ids:
                    errors.append(f"data.json: backgrounds[{i}]({bid}): hotspots 의 '{mid}' 가 members 에 없습니다")
                check_spot(f"data.json: backgrounds[{i}]({bid}).hotspots.{mid}", spot)
        if b.get("default"):
            default_bg = bid
    if default_bg and bgs and isinstance(bgs[0], dict) and default_bg != bgs[0].get("id"):
        warnings.append("data.json: backgrounds 첫 항목이 기본 배경입니다 (default 표시와 순서를 맞춰 주세요)")

    # ---- revenueBoard
    rb = data.get("revenueBoard")
    if not isinstance(rb, dict):
        errors.append("data.json: revenueBoard 는 객체여야 합니다")
    else:
        if not iso(rb.get("asOf")):
            errors.append("data.json: revenueBoard.asOf 를 ISO 시각으로 적어 주세요")
        summary = rb.get("summary")
        if not isinstance(summary, list) or not summary:
            errors.append("data.json: revenueBoard.summary 는 1개 이상의 배열이어야 합니다")
        else:
            for i, s in enumerate(summary):
                if not isinstance(s, dict) or not str(s.get("label", "")).strip() or not str(s.get("value", "")).strip():
                    errors.append(f"data.json: revenueBoard.summary[{i}] 에 label 과 value 가 필요합니다")
        chans = rb.get("channels")
        if not isinstance(chans, list) or not chans:
            errors.append("data.json: revenueBoard.channels 는 1개 이상이어야 합니다")
            chans = []
        names = {str(m.get("name", "")) for m in members if isinstance(m, dict)}
        seen: set[str] = set()
        for i, c in enumerate(chans):
            if not isinstance(c, dict):
                errors.append(f"data.json: revenueBoard.channels[{i}] 는 객체여야 합니다")
                continue
            cid = str(c.get("id", "?"))
            for key in REQUIRED_CHANNEL:
                if not str(c.get(key, "")).strip():
                    errors.append(f"data.json: revenueBoard.channels[{i}]({cid}): '{key}' 값이 비었습니다")
            if c.get("tone") not in CHANNEL_TONES:
                errors.append(f"data.json: revenueBoard.channels[{i}]({cid}): tone 은 {'·'.join(CHANNEL_TONES)} 중 하나입니다 (현재 {c.get('tone')!r})")
            if cid in seen:
                errors.append(f"data.json: revenueBoard: id '{cid}' 가 중복입니다")
            seen.add(cid)
            if names and str(c.get("owner", "")) not in names:
                warnings.append(f"data.json: revenueBoard.channels[{i}]({cid}): owner '{c.get('owner')}' 가 members 의 이름과 다릅니다")
            metrics = c.get("metrics")
            if not isinstance(metrics, list) or not metrics:
                errors.append(f"data.json: revenueBoard.channels[{i}]({cid}): metrics 는 1개 이상의 배열이어야 합니다")
            else:
                for j, kv in enumerate(metrics):
                    if not isinstance(kv, dict) or not str(kv.get("k", "")).strip() or not str(kv.get("v", "")).strip():
                        errors.append(f"data.json: revenueBoard.channels[{i}]({cid}).metrics[{j}] 에 k 와 v 가 필요합니다")
            if c.get("tone") != "wait" and not re.search(r"\d", str(c.get("value", ""))):
                warnings.append(f"data.json: revenueBoard.channels[{i}]({cid}): value 에 금액 숫자가 없습니다")

    # ---- blog
    blog = data.get("blog")
    if not isinstance(blog, dict):
        errors.append("data.json: blog 는 객체여야 합니다")
    else:
        for part in ("day", "month"):
            blk = blog.get(part)
            if not isinstance(blk, dict):
                errors.append(f"data.json: blog.{part} 가 없습니다")
                continue
            for key in ("views", "visitors"):
                v = blk.get(key)
                if not isinstance(v, int) or isinstance(v, bool) or v < 0:
                    errors.append(f"data.json: blog.{part}.{key} 는 0 이상의 정수여야 합니다 (현재 {v!r})")
        posts = blog.get("topPosts")
        if not isinstance(posts, list) or not posts:
            warnings.append("data.json: blog.topPosts 가 비었습니다 (상위 글 목록이 비게 됩니다)")
        else:
            for i, p in enumerate(posts):
                if not isinstance(p, dict) or not str(p.get("title", "")).strip() or not num(p.get("views")):
                    errors.append(f"data.json: blog.topPosts[{i}] 에 title 과 views 숫자가 필요합니다")

    # ---- routines
    routines = data.get("routines")
    if not isinstance(routines, list):
        errors.append("data.json: routines 는 배열이어야 합니다")
        routines = []
    for i, r in enumerate(routines):
        if not isinstance(r, dict):
            errors.append(f"data.json: routines[{i}] 는 객체여야 합니다")
            continue
        for key in ("id", "when", "title", "detail"):
            if not str(r.get(key, "")).strip():
                errors.append(f"data.json: routines[{i}]: '{key}' 값이 비었습니다")

    # ---- securityLog
    log = data.get("securityLog")
    if not isinstance(log, list):
        errors.append("data.json: securityLog 는 배열이어야 합니다")
        log = []
    for i, r in enumerate(log):
        if not isinstance(r, dict):
            errors.append(f"data.json: securityLog[{i}] 는 객체여야 합니다")
            continue
        for key in ("time", "who", "action", "result"):
            if not str(r.get(key, "")).strip():
                errors.append(f"data.json: securityLog[{i}]: '{key}' 값이 비었습니다")

    # ---- links
    links = data.get("links")
    if not isinstance(links, dict) or not links:
        warnings.append("data.json: links 가 비었습니다 (푸터 링크가 비게 됩니다)")
    else:
        for key, link in links.items():
            if not isinstance(link, dict) or not str(link.get("url", "")).strip():
                errors.append(f"data.json: links.{key}.url 이 비었습니다")
            elif not re.match(r"^https?://", str(link["url"])):
                errors.append(f"data.json: links.{key}.url 은 http(s) 주소여야 합니다 (현재 '{link['url']}')")

    return data


def check_secrets() -> None:
    patterns = FORBIDDEN + load_private()
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        if any(part.startswith(".") for part in path.relative_to(ROOT).parts):
            continue
        if path.name == PRIVATE.name:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        rel = path.relative_to(ROOT)
        for pattern, label in patterns:
            for hit in pattern.finditer(text):
                line = text[: hit.start()].count("\n") + 1
                errors.append(f"{rel}:{line} 에 {label}(으)로 보이는 문자열이 있습니다 → '{hit.group(0)}'")


def main() -> int:
    data = check_data()
    check_secrets()
    for w in warnings:
        print(f"경고: {w}")
    if errors:
        print("\n검사 실패:")
        for e in errors:
            print(f"  - {e}")
        return 1
    n_members = len(data.get("members") or [])
    n_bg = len(data.get("backgrounds") or [])
    n_ch = len((data.get("revenueBoard") or {}).get("channels") or [])
    print(
        "office 검사 통과: data.json 형식 정상"
        f" (구성원 {n_members}명 · 배경 {n_bg}종 · 수익 채널 {n_ch}개), "
        "배경 파일 확인 완료, 개인정보 패턴 0건"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
