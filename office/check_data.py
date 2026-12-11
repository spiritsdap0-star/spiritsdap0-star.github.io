#!/usr/bin/env python3
"""office/ 자료 검사기 — 커밋·푸시 전에 반드시 통과시킨다.

이 페이지는 공개 GitHub Pages 로 올라간다. 그래서 세 가지를 본다.

1) 형식: data.json 이 화면(index.html)이 기대하는 모양인지
   - meta / backgrounds / members / revenueBoard / blog / routines / links
   - 배경 파일 존재·가로세로 비율, 캐릭터 클릭 영역(hotspot) 0~100%
2) 수치 정합성: 화면이 서로 다른 숫자를 말하지 않는지
   - 받을 돈 = 애드포스트 + OGQ (totals·summary·channels 가 모두 같은가, 값은 파일에서 계산)
   - 11월 합계 = 7,386 + 4,500
   - 12월 확정 = 애드포스트 + 쿠팡 (예상은 합계에 들어가지 않았는가)
   - history 마지막 날 = blog.day.date, delta = day − prev
   - revenueBoard.asOf · blog.asOf ≥ confirmedAt (확정치를 읽은 시각보다 이르지 않은가)
3) 배포 일관성·개인정보
   - data.json·version.json·index.html 의 build 가 같은가
   - office/ 배경 파일이 미니앱 원본과 같은 해시인가
   - 실명·연락처·이메일·주소·계좌 같은 것이 없는가

실행:  python3 check_data.py
통과하면 종료 코드 0, 실패하면 1 로 끝난다.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data.json"
VERSION = ROOT / "version.json"
SITE = ROOT / "index.html"
MINI_DIR = ROOT.parent.parent / "mini-apps/pickle-office"
KEYRING = ROOT / "keyring-data.json"

TEXT_SUFFIXES = {".html", ".json", ".md", ".js", ".css", ".txt", ".yml", ".yaml"}

REQUIRED_TOP = ["meta", "backgrounds", "members", "revenueBoard", "blog", "routines", "links"]
# 키링 AI 가 직접 커밋하는 협업 상태 파일 (K가 없어도 화면은 하루만 그립니다)
REQUIRED_KEYRING_TOP = ["meta", "members", "tasks", "log"]
REQUIRED_KEYRING_MEMBER = ["id", "name", "role", "status", "updatedAt"]
KEYRING_TASK_STATUS = ("done", "working", "wait", "run", "todo", "blocked")
KEYRING_LOG_MAX = 40
REQUIRED_MEMBER = ["id", "name", "role", "color", "hotspot", "areas", "current"]
REQUIRED_BG = ["id", "name", "file"]
REQUIRED_CHANNEL = ["id", "name", "owner", "value", "badge", "tone", "metrics"]
TONES = ("sunset", "day", "night")
CHANNEL_TONES = ("up", "wait", "run", "zero", "neutral")
SPOT_KEYS = ("x", "y", "w", "h")

FORBIDDEN = [
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "이메일 주소"),
    (re.compile(r"\b01[016789][-.\s]?\d{3,4}[-.\s]?\d{4}\b"), "휴대폰 번호"),
    (re.compile(r"\b\d{6}[-]?[1-4]\d{6}\b"), "주민등록번호 형태"),
    (re.compile(r"\b\d{3}-\d{2}-\d{3,6}-\d{2,6}\b"), "계좌번호 형태"),
    (re.compile(r"(?i)password\s*[:=]|비밀번호\s*[:=]"), "비밀번호 표기"),
    (re.compile(r"\b[가-힣]{2,8}(로|길)\s?\d{1,4}(-\d{1,4})?\b"), "도로명 주소 형태"),
    (re.compile(r"drive\.google\.com/drive/(?:u/\d+/)?(?:folders|shared-drives)", re.IGNORECASE), "비공개 드라이브 폴더 주소"),
]

PRIVATE = ROOT / "check_private.json"
WORKSPACE = ROOT.parent.parent
STATS = WORKSPACE / "scheduled-actions/📊-혜담-블로그-통계-보고/state/daily_stats.json"
CMT = WORKSPACE / "documents/naver_blog_comment_history.json"
REPORT = ROOT / "keyring-blog-report.json"
errors: list[str] = []
warnings: list[str] = []


def load_private() -> list[tuple[re.Pattern[str], str]]:
    if not PRIVATE.exists():
        return []
    try:
        raw = json.loads(PRIVATE.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        warnings.append(f"check_private.json 을 읽지 못했습니다: {exc}")
        return []
    out = []
    for item in raw.get("patterns") or []:
        label = str(item.get("label") or "금지어")
        try:
            out.append((re.compile(str(item.get("regex") or "")), label))
        except re.error as exc:
            warnings.append(f"check_private.json: '{label}' 정규식 오류: {exc}")
    return out


def iso(value) -> bool:
    raw = str(value or "").strip()
    if not raw:
        return False
    try:
        datetime.fromisoformat(raw.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def dt(value) -> datetime | None:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None


def num(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def won(text) -> int | None:
    m = re.search(r"([\d,]+)\s*원", str(text or ""))
    return int(m.group(1).replace(",", "")) if m else None


def md5(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as fp:
        for chunk in iter(lambda: fp.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _int_or_none(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _load(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _profile_latest():
    """daily_stats.profile_checks 에서 가장 최근 비로그인 프로필 관측(이웃 수)."""
    stats = _load(STATS)
    if not isinstance(stats, dict):
        return None
    last = None
    for c in stats.get("profile_checks") or []:
        if not isinstance(c, dict):
            continue
        n = _int_or_none(c.get("blog_neighbors"))
        at = str(c.get("checked_at") or "")
        if n is None or not re.search(r"\d{4}-\d{2}-\d{2}", at):
            continue
        last = {"neighbors": n, "checked_at": at}
    return last


def _ai_latest():
    """keyring-blog-report.statsByDate 에서 가장 최근 AI 인용수 관측."""
    rep = _load(REPORT)
    if not isinstance(rep, dict):
        return None
    obs = []
    for d, v in (rep.get("statsByDate") or {}).items():
        a = v.get("ai_citation") if isinstance(v, dict) else None
        if isinstance(a, dict) and (a.get("month") or a.get("total")):
            obs.append((str(a.get("observed_at") or d), a))
    if not obs:
        return None
    obs.sort(key=lambda x: x[0])
    return obs[-1][1]


def _comment_total():
    """댓글 이력 + 키링 보고 commentsByDate 를 글 주소 기준으로 합친 건수."""
    cmt = _load(CMT)
    if not isinstance(cmt, dict):
        return None
    items = [x for x in (cmt.get("items") or []) if isinstance(x, dict)]
    urls = {str(x.get("post_url")) for x in items if x.get("post_url")}
    keys = {(str(x.get("date"))[:10], str(x.get("author_blog_id") or ""), str(x.get("post_title") or ""))
            for x in items}
    rep = _load(REPORT) or {}
    for d, block in (rep.get("commentsByDate") or {}).items():
        rows = block.get("items") if isinstance(block, dict) else block
        for x in rows or []:
            if not isinstance(x, dict) or not str(x.get("comment") or "").strip():
                continue
            u = str(x.get("post_url") or "").strip()
            if u and u in urls:
                continue
            key = (str(x.get("date") or d)[:10], str(x.get("author_blog_id") or ""), str(x.get("post_title") or ""))
            if key in keys:
                continue
            items.append(x)
            keys.add(key)
            if u:
                urls.add(u)
    return len(items)


def check_cross(data: dict) -> None:
    """파일 간 교차검증 — 화면 수치가 원본 관측(프로필·AI 인용수·댓글 이력)과 같은지.

    3차 검수에서 1-1~1-4 같은 불일치가 '검사 통과'로 배포된 뒤 추가했습니다.
    워크스페이스 원본이 없는 곳(키링 쪽 office-site 만 받은 경우)에서는 조용히 건너뜁니다.
    """
    blog = data.get("blog") or {}
    day = blog.get("day") or {}
    ai = blog.get("ai") or {}
    meta = data.get("meta") or {}
    if not STATS.exists() and not REPORT.exists() and not CMT.exists():
        return

    prof = _profile_latest()
    if prof:
        if day.get("neighbors") != prof["neighbors"]:
            errors.append(
                f"data.json: 블로그 이웃({day.get('neighbors')})이 최신 공개 프로필 관측({prof['neighbors']}명 · {prof['checked_at']})과 다릅니다"
                " — sync 를 다시 돌려 주세요")
        at = day.get("neighborCheckedAt")
        if not at:
            errors.append("data.json: blog.day.neighborCheckedAt (이웃 수를 확인한 시각)이 비었습니다")

    obs = _ai_latest()
    if obs:
        if str(ai.get("month")) != str(obs.get("month")):
            errors.append(f"data.json: AI 인용수 월({ai.get('month')})이 최신 관측({obs.get('month')} · {obs.get('observed_at')})과 다릅니다")
        if str(ai.get("cumulative")) != str(obs.get("total")):
            errors.append(f"data.json: AI 인용수 누적({ai.get('cumulative')})이 최신 관측({obs.get('total')})과 다릅니다")
        if not str(ai.get("observedAt", "")).strip():
            errors.append("data.json: blog.ai.observedAt (관측 시각)이 비었습니다")

    total = _comment_total()
    if total is not None and meta.get("commentTotal") != total:
        errors.append(
            f"data.json: 서로이웃 소통 누적({meta.get('commentTotal')})이 댓글 이력 + 키링 보고를 합친 건수({total})와 다릅니다")
    for c in meta.get("checked") or []:
        if not isinstance(c, dict) or not str(c.get("label") or "").strip() or not iso(c.get("at")):
            errors.append(f"data.json: meta.checked 항목에 label 과 ISO 시각(at)이 필요합니다 (현재 {c!r})")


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
    if "securityLog" in data:
        errors.append("data.json: securityLog 는 공개 페이지에 두지 않습니다 (내부 작업 기록은 워크스페이스에만)")

    # ---- meta
    meta = data.get("meta") or {}
    if not str(meta.get("officeTitle", "")).strip():
        errors.append("data.json: meta.officeTitle 이 비었습니다")
    if not iso(meta.get("updatedAt")):
        errors.append("data.json: meta.updatedAt 을 ISO 시각으로 적어 주세요")
    if not str(meta.get("updatedBy", "")).strip():
        errors.append("data.json: meta.updatedBy 가 비었습니다")
    if not str(meta.get("build", "")).strip():
        errors.append("data.json: meta.build 가 비었습니다 (scripts/sync_pickle_office.py 가 채웁니다)")
    if meta.get("asOf") and not iso(meta.get("asOf")):
        errors.append("data.json: meta.asOf 를 ISO 시각으로 적어 주세요 (통계 기준)")
    if meta.get("asOf") and not str(meta.get("asOfLabel", "")).strip():
        errors.append("data.json: meta.asOfLabel (통계 기준 설명)이 필요합니다")
    chips = meta.get("highlights")
    if not isinstance(chips, list) or len(chips) < 3:
        errors.append("data.json: meta.highlights 는 3개 이상이어야 합니다")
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
        errors.append("data.json: backgrounds 는 1개 이상이어야 합니다")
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
            warnings.append(f"data.json: backgrounds[{i}]({bid}): tone 은 {'·'.join(TONES)} 중 하나입니다")
        for key in ("file", "webp"):
            rel = str(b.get(key) or "").strip()
            if not rel:
                continue
            p = ROOT / rel
            if not p.exists():
                errors.append(f"data.json: backgrounds[{i}]({bid}): {key} '{rel}' 파일이 없습니다")
            elif key == "webp" and p.stat().st_size > 900_000:
                warnings.append(f"{rel}: {p.stat().st_size // 1024}KB 로 큽니다")
        w, h = b.get("width"), b.get("height")
        if not (num(w) and num(h) and w > 0 and h > 0):
            errors.append(f"data.json: backgrounds[{i}]({bid}): width·height 숫자가 필요합니다")
        else:
            m_aspect = re.fullmatch(r"\s*([\d.]+)\s*/\s*([\d.]+)\s*", str(b.get("aspect", "")))
            if not m_aspect:
                errors.append(f"data.json: backgrounds[{i}]({bid}): aspect 는 '1402 / 1088' 형식이어야 합니다")
            elif abs(float(m_aspect.group(1)) / float(m_aspect.group(2)) - w / h) > 0.005:
                errors.append(f"data.json: backgrounds[{i}]({bid}): aspect 와 width/height({w}x{h})가 다릅니다")
        spots = b.get("hotspots")
        if spots is None:
            warnings.append(f"data.json: backgrounds[{i}]({bid}): hotspots 가 없습니다")
        elif not isinstance(spots, dict):
            errors.append(f"data.json: backgrounds[{i}]({bid}): hotspots 는 객체여야 합니다")
        else:
            for mid, spot in spots.items():
                if ids and mid not in ids:
                    errors.append(f"data.json: backgrounds[{i}]({bid}): hotspots 의 '{mid}' 가 members 에 없습니다")
                check_spot(f"data.json: backgrounds[{i}]({bid}).hotspots.{mid}", spot)
        if b.get("default"):
            default_bg = bid
        # 미니앱 원본과 해시 비교 (워크스페이스에 미니앱이 있을 때만)
        src = MINI_DIR / str(b.get("webp") or b.get("file"))
        dst = ROOT / str(b.get("webp") or b.get("file"))
        if src.exists() and dst.exists() and md5(src) != md5(dst):
            errors.append(f"{dst.name}: 미니앱 원본과 해시가 다릅니다 (scripts/sync_pickle_office.py 로 다시 맞추세요)")
    if default_bg and bgs and isinstance(bgs[0], dict) and default_bg != bgs[0].get("id"):
        warnings.append("data.json: backgrounds 첫 항목이 기본 배경입니다 (default 표시와 순서를 맞춰 주세요)")

    # ---- revenueBoard
    rb = data.get("revenueBoard")
    if not isinstance(rb, dict):
        errors.append("data.json: revenueBoard 는 객체여야 합니다")
        return data
    if not iso(rb.get("asOf")):
        errors.append("data.json: revenueBoard.asOf 를 ISO 시각으로 적어 주세요")
    if not iso(rb.get("confirmedAt")):
        errors.append("data.json: revenueBoard.confirmedAt 를 ISO 시각으로 적어 주세요")
    confirmed = dt(rb.get("confirmedAt"))
    if confirmed and dt(rb.get("asOf")) and dt(rb.get("asOf")) < confirmed:
        errors.append("data.json: revenueBoard.asOf 가 확정치 확인 시각보다 이릅니다")

    totals = rb.get("totals")
    if not isinstance(totals, dict):
        errors.append("data.json: revenueBoard.totals 가 없습니다")
        totals = {}
    else:
        need = ["total", "adpost", "ogq", "novTotal", "novAdpost", "novOgq", "decConfirmed", "decAdpost", "decCoupang", "decExpectedOgq"]
        for k in need:
            if not num(totals.get(k)):
                errors.append(f"data.json: revenueBoard.totals.{k} 숫자가 필요합니다")
        if totals.get("total") != totals.get("adpost", 0) + totals.get("ogq", 0):
            errors.append(f"data.json: 받을 돈 합계가 채널 합과 다릅니다 ({totals.get('total')} ≠ {totals.get('adpost')} + {totals.get('ogq')})")
        if totals.get("novTotal") != totals.get("novAdpost", 0) + totals.get("novOgq", 0):
            errors.append("data.json: 11월 합계가 채널 합과 다릅니다")
        if totals.get("decConfirmed") != totals.get("decAdpost", 0) + totals.get("decCoupang", 0):
            errors.append("data.json: 12월 확정 합계가 채널 합과 다릅니다")
        if totals.get("decExpectedOgq") and totals.get("decConfirmed") == totals.get("decExpectedOgq"):
            errors.append("data.json: 예상치가 확정 합계에 섞였습니다")

    summary = rb.get("summary")
    if not isinstance(summary, list) or len(summary) < 4:
        errors.append("data.json: revenueBoard.summary 는 확정 3개 + 예상 1개(4개)여야 합니다")
    else:
        labels = [str(s.get("label", "")) for s in summary if isinstance(s, dict)]
        if not any("예상" in l for l in labels):
            errors.append("data.json: summary 에 예상 타일이 없습니다 (확정과 분리)")
        first = won(summary[0].get("value"))
        if first is not None and first != totals.get("total"):
            errors.append(f"data.json: summary[0] 값({first})이 totals.total({totals.get('total')})과 다릅니다")
        for i, s in enumerate(summary):
            if not isinstance(s, dict) or not str(s.get("label", "")).strip() or not str(s.get("value", "")).strip():
                errors.append(f"data.json: revenueBoard.summary[{i}] 에 label 과 value 가 필요합니다")

    chans = rb.get("channels")
    if not isinstance(chans, list) or not chans:
        errors.append("data.json: revenueBoard.channels 는 1개 이상이어야 합니다")
        chans = []
    names = {str(m.get("name", "")) for m in members if isinstance(m, dict)}
    seen: set[str] = set()
    chan_won: dict[str, int] = {}
    for i, c in enumerate(chans):
        if not isinstance(c, dict):
            errors.append(f"data.json: revenueBoard.channels[{i}] 는 객체여야 합니다")
            continue
        cid = str(c.get("id", "?"))
        for key in REQUIRED_CHANNEL:
            if not str(c.get(key, "")).strip():
                errors.append(f"data.json: revenueBoard.channels[{i}]({cid}): '{key}' 값이 비었습니다")
        if c.get("tone") not in CHANNEL_TONES:
            errors.append(f"data.json: revenueBoard.channels[{i}]({cid}): tone 값이 잘못됐습니다")
        if cid in seen:
            errors.append(f"data.json: revenueBoard: id '{cid}' 가 중복입니다")
        seen.add(cid)
        if names and str(c.get("owner", "")) not in names:
            warnings.append(f"data.json: revenueBoard.channels[{i}]({cid}): owner 가 members 이름과 다릅니다")
        metrics = c.get("metrics")
        if not isinstance(metrics, list) or not metrics:
            errors.append(f"data.json: revenueBoard.channels[{i}]({cid}): metrics 가 비었습니다")
        else:
            for j, kv in enumerate(metrics):
                if not isinstance(kv, dict) or not str(kv.get("k", "")).strip() or not str(kv.get("v", "")).strip():
                    errors.append(f"data.json: revenueBoard.channels[{i}]({cid}).metrics[{j}] 에 k 와 v 가 필요합니다")
        v = won(c.get("value"))
        if v is not None:
            chan_won[cid] = v
        if cid == "ogq":
            for kv in (metrics or []):
                if not isinstance(kv, dict) or kv.get("k") != "정산 가능":
                    continue
                text = str(kv.get("v") or "")
                total_v = won(text)
                parts = [int(x.replace(",", "")) for x in re.findall(r"\d+월\s*([\d,]+)", text)]
                if parts and total_v is not None:
                    part_sum = sum(parts)
                    if part_sum != total_v:
                        diff = abs(part_sum - total_v)
                        if "반올림" not in text:
                            errors.append(f"data.json: OGQ 내역 합({part_sum:,})과 표시 총액({total_v:,})이 {diff}원 다른데 사유가 없습니다")
                        else:
                            warnings.append(f"data.json: OGQ 내역 합 {part_sum:,}원 · 표시 총액 {total_v:,}원 — {diff}원 반올림 차이를 화면에 적었습니다")
    if chan_won.get("adpost") is not None and chan_won.get("adpost") != totals.get("adpost"):
        errors.append("data.json: 애드포스트 카드 값과 totals.adpost 가 다릅니다")
    if chan_won.get("ogq") is not None and chan_won.get("ogq") != totals.get("ogq"):
        errors.append("data.json: OGQ 카드 값과 totals.ogq 가 다릅니다")
    if chan_won.get("coupang") is not None and chan_won.get("coupang") != totals.get("decCoupang"):
        errors.append("data.json: 쿠팡 카드 값과 totals.decCoupang 이 다릅니다")

    # ---- blog
    blog = data.get("blog")
    if not isinstance(blog, dict):
        errors.append("data.json: blog 는 객체여야 합니다")
        return data
    if not iso(blog.get("asOf")):
        errors.append("data.json: blog.asOf 를 ISO 시각으로 적어 주세요")
    if confirmed and dt(blog.get("asOf")) and dt(blog.get("asOf")) < confirmed:
        errors.append("data.json: blog.asOf 가 확정치 확인 시각보다 이릅니다")
    day = blog.get("day") or {}
    prev = blog.get("prev") or {}
    for part in ("day", "month"):
        blk = blog.get(part) or {}
        for key in ("views", "visitors"):
            v = blk.get(key)
            if v is None and key == "visitors" and part == "day" and str(blk.get("visitorsNullReason") or "").strip():
                continue  # 순방문자는 화면에 없을 수 있다 — 사유가 있으면 미확인(null)을 허용한다
            if not isinstance(v, int) or isinstance(v, bool) or v < 0:
                errors.append(f"data.json: blog.{part}.{key} 는 0 이상의 정수여야 합니다 (현재 {v!r})")
    hist = blog.get("history")
    if not isinstance(hist, list) or not hist:
        errors.append("data.json: blog.history 가 비었습니다")
        hist = []
    else:
        dates = [str(h.get("d")) for h in hist if isinstance(h, dict)]
        if dates != sorted(dates):
            errors.append("data.json: blog.history 가 날짜 순서가 아닙니다")
        if day.get("date") and dates and dates[-1] != day.get("date"):
            errors.append(f"data.json: history 마지막 날짜({dates[-1]})와 blog.day.date({day.get('date')})가 다릅니다")
        last = hist[-1]
        if day.get("views") != last.get("v"):
            errors.append("data.json: blog.day.views 와 history 마지막 값이 다릅니다")
        delta = day.get("delta") or {}
        for k, a, b in (("views", "views", "views"), ("visitors", "visitors", "visitors"), ("likes", "likes", "likes"), ("comments", "comments", "comments")):
            if num(delta.get(k)) and num(day.get(a)) and num(prev.get(b)):
                if delta[k] != day[a] - prev[b]:
                    errors.append(f"data.json: blog.day.delta.{k} 가 day−prev 와 다릅니다")
    for key in ("neighbors", "neighborDelta"):
        if day.get(key) is not None and not num(day[key]):
            errors.append(f"data.json: blog.day.{key} 은 숫자 또는 null 이어야 합니다")
    if day.get("neighborDelta") and not str(day.get("neighborNote", "")).strip():
        errors.append("data.json: 이웃 증감이 있는데 산식 설명(neighborNote)이 없습니다")
    if day.get("neighbors") is None and not str(day.get("neighborNote", "")).strip():
        errors.append("data.json: 이웃 수를 미확인(null)으로 두었으면 설명(neighborNote)이 필요합니다")
    for key in ("likes", "comments"):
        if day.get(key) is not None and not num(day[key]):
            errors.append(f"data.json: blog.day.{key} 은 숫자 또는 null 이어야 합니다")
        if day.get(key) is None and key not in (day.get("missing") or []):
            errors.append(f"data.json: blog.day.{key} 가 null 이면 missing 목록에 '{key}' 를 적어 미확인 표시를 남겨야 합니다")
    month = blog.get("month") or {}
    if not str(month.get("range", "")).strip():
        errors.append("data.json: blog.month.range (월간 총계 기간)이 필요합니다")
    if not str(month.get("dailySumNote", "")).strip():
        errors.append("data.json: blog.month.dailySumNote (일별 합과 다른 이유)가 필요합니다")
    ai = blog.get("ai") or {}
    for key in ("cumulative", "month", "prior"):
        if not str(ai.get(key, "")).strip():
            errors.append(f"data.json: blog.ai.{key} 가 비었습니다")
    posts = blog.get("topPosts")
    if not isinstance(posts, list) or not posts:
        warnings.append("data.json: blog.topPosts 가 비었습니다")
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

    # ---- links
    links = data.get("links")
    if not isinstance(links, dict) or not links:
        warnings.append("data.json: links 가 비었습니다")
    else:
        for key, link in links.items():
            if not isinstance(link, dict) or not str(link.get("url", "")).strip():
                errors.append(f"data.json: links.{key}.url 이 비었습니다")
            elif not re.match(r"^https?://", str(link["url"])):
                errors.append(f"data.json: links.{key}.url 은 http(s) 주소여야 합니다")

    # ---- 배포 일관성
    if VERSION.exists():
        try:
            ver = json.loads(VERSION.read_text(encoding="utf-8"))
            if ver.get("build") != meta.get("build"):
                errors.append(f"version.json build({ver.get('build')})와 data.json build({meta.get('build')})가 다릅니다")
        except json.JSONDecodeError:
            errors.append("version.json 문법 오류")
    else:
        warnings.append("version.json 이 없습니다 (3분 확인용)")
    if SITE.exists():
        text = SITE.read_text(encoding="utf-8")
        m = re.search(r'<meta name="build" content="([^"]*)"', text)
        if not m:
            errors.append("index.html 에 build 표시가 없습니다")
        elif m.group(1) != meta.get("build"):
            errors.append(f"index.html build({m.group(1)})와 data.json build({meta.get('build')})가 다릅니다")
        m2 = re.search(r'const BUILD = "([^"]*)"', text)
        if not m2 or m2.group(1) != meta.get("build"):
            errors.append("index.html 스크립트의 BUILD 값이 data.json 과 다릅니다")
        if 'fetch("keyring-data.json' not in text and "keyring-data.json" not in text:
            errors.append("index.html 이 keyring-data.json 을 읽지 않습니다 (키링 자리 표시)")
    kr = check_keyring(
        {str(b.get("id")) for b in bgs if isinstance(b, dict)},
        {str(m.get("name")) for m in members if isinstance(m, dict)},
    )
    data["_keyring"] = kr
    check_cross(data)
    return data


def check_keyring(bg_ids: set[str], extra_owners: set[str] | None = None) -> dict:
    """keyring-data.json — 키링 AI 가 커밋하는 협업 상태 파일.

    형식은 키링이 처음 만든 모양(meta·members·tasks·log)을 그대로 쓴다.
    화면 표시용 항목(short·emoji·color·areas·hotspots 등)은 선택이고, 없으면 화면이 기본값으로 그린다.
    """
    if not KEYRING.exists():
        errors.append("keyring-data.json 파일이 없습니다 (키링 AI 협업 상태판)")
        return {}
    try:
        kr = json.loads(KEYRING.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        errors.append(f"keyring-data.json JSON 문법 오류: {exc}")
        return {}
    if not isinstance(kr, dict):
        errors.append("keyring-data.json 은 객체여야 합니다")
        return {}
    for key in REQUIRED_KEYRING_TOP:
        if key not in kr:
            errors.append(f"keyring-data.json: '{key}' 항목이 없습니다")

    meta = kr.get("meta") or {}
    if not str(meta.get("title", "")).strip():
        errors.append("keyring-data.json: meta.title 이 비었습니다")
    if not iso(meta.get("updatedAt")):
        errors.append("keyring-data.json: meta.updatedAt 을 ISO 시각으로 적어 주세요")
    else:
        updated = dt(meta["updatedAt"])
        if updated:
            if updated.tzinfo is None:
                updated = updated.replace(tzinfo=timezone(timedelta(hours=9)))
            if updated > datetime.now(timezone.utc) + timedelta(days=1):
                errors.append("keyring-data.json: meta.updatedAt 이 지금보다 하루 이상 앞섭니다")
    if not str(meta.get("updatedBy", "")).strip():
        errors.append("keyring-data.json: meta.updatedBy 가 비었습니다")
    if "schema" not in meta:
        warnings.append("keyring-data.json: meta.schema 표시가 없습니다")

    members = kr.get("members")
    ids: set[str] = set()
    if not isinstance(members, list) or not members:
        errors.append("keyring-data.json: members 는 1명 이상의 배열이어야 합니다")
        members = []
    for i, m in enumerate(members):
        if not isinstance(m, dict):
            errors.append(f"keyring-data.json: members[{i}] 는 객체여야 합니다")
            continue
        mid = str(m.get("id", "?"))
        for key in REQUIRED_KEYRING_MEMBER:
            if not str(m.get(key, "")).strip():
                errors.append(f"keyring-data.json: members[{i}]({mid}): '{key}' 값이 비었습니다")
        if mid in ids:
            errors.append(f"keyring-data.json: members id '{mid}' 가 중복입니다")
        ids.add(mid)
        if not iso(m.get("updatedAt")):
            errors.append(f"keyring-data.json: members[{i}]({mid}): updatedAt 을 ISO 시각으로 적어 주세요")
        if m.get("color") and not re.fullmatch(r"#[0-9A-Fa-f]{6}", str(m.get("color"))):
            warnings.append(f"keyring-data.json: members[{i}]({mid}): color 는 #RRGGBB 형식이 좋습니다")
        areas = m.get("areas")
        if areas is not None and not (isinstance(areas, list) and all(isinstance(a, str) for a in areas)):
            errors.append(f"keyring-data.json: members[{i}]({mid}): areas 는 글자 배열이어야 합니다")
        spots = m.get("hotspots")
        if spots is None:
            warnings.append(f"keyring-data.json: members[{i}]({mid}): hotspots 가 없어 기본 위치(하루 옆자리)로 그립니다")
        elif not isinstance(spots, dict):
            errors.append(f"keyring-data.json: members[{i}]({mid}): hotspots 는 객체여야 합니다")
        else:
            for bg_id, spot in spots.items():
                if bg_ids and bg_id not in bg_ids:
                    errors.append(f"keyring-data.json: hotspots 의 '{bg_id}' 가 backgrounds 에 없습니다")
                check_spot(f"keyring-data.json: members[{i}]({mid}).hotspots.{bg_id}", spot)
            if bg_ids:
                missing = sorted(bg_ids - set(spots.keys()))
                if missing:
                    warnings.append(f"keyring-data.json: {', '.join(missing)} 배경에 키링 hotspot 이 없어 기본 위치로 그립니다")
        cur = m.get("current")
        if cur is not None and not isinstance(cur, (str, list)):
            errors.append(f"keyring-data.json: members[{i}]({mid}): current 는 글 또는 배열이어야 합니다")

    tasks = kr.get("tasks")
    if not isinstance(tasks, list):
        errors.append("keyring-data.json: tasks 는 배열이어야 합니다")
        tasks = []
    owners = {str(m.get("name", "")) for m in members if isinstance(m, dict)} | set(extra_owners or ())
    for i, t in enumerate(tasks):
        if not isinstance(t, dict):
            errors.append(f"keyring-data.json: tasks[{i}] 는 객체여야 합니다")
            continue
        tid = str(t.get("id", "?"))
        for key in ("id", "title", "status", "owner"):
            if not str(t.get(key, "")).strip():
                errors.append(f"keyring-data.json: tasks[{i}]({tid}): '{key}' 값이 비었습니다")
        if str(t.get("status")) not in KEYRING_TASK_STATUS:
            errors.append(
                f"keyring-data.json: tasks[{i}]({tid}): status 는 {'·'.join(KEYRING_TASK_STATUS)} 중 하나여야 합니다"
                f" (현재 {t.get('status')!r})"
            )
        for key in ("startedAt", "doneAt"):
            if t.get(key) and not iso(t[key]):
                errors.append(f"keyring-data.json: tasks[{i}]({tid}): {key} 를 ISO 시각으로 적어 주세요")
        if owners and str(t.get("owner")) not in owners:
            warnings.append(f"keyring-data.json: tasks[{i}]({tid}): owner '{t.get('owner')}' 가 members 이름과 다릅니다")

    sv = kr.get("survey")
    if sv is not None:
        if not isinstance(sv, dict):
            errors.append("keyring-data.json: survey 는 객체여야 합니다")
        else:
            for key in ("participated", "totalRewardWon", "pendingWon", "settledWon", "settleableWon", "monthWon"):
                if sv.get(key) is not None and not num(sv.get(key)):
                    errors.append(f"keyring-data.json: survey.{key} 는 숫자여야 합니다")
            if sv.get("asOf") is not None and not iso(sv.get("asOf")):
                errors.append("keyring-data.json: survey.asOf 는 ISO 시각이어야 합니다")
            svm = sv.get("months")
            if svm is not None:
                if not isinstance(svm, list):
                    errors.append("keyring-data.json: survey.months 는 배열이어야 합니다")
                else:
                    for i, m in enumerate(svm):
                        if not isinstance(m, dict):
                            errors.append(f"keyring-data.json: survey.months[{i}] 는 객체여야 합니다")
                            continue
                        if not re.fullmatch(r"\d{4}-\d{2}", str(m.get("month") or "")):
                            errors.append(f"keyring-data.json: survey.months[{i}].month 는 'YYYY-MM' 형식이어야 합니다")
                        for key in ("participated", "pendingWon", "settledWon", "totalWon"):
                            if m.get(key) is not None and not num(m.get(key)):
                                errors.append(f"keyring-data.json: survey.months[{i}].{key} 는 숫자여야 합니다")
            svi = sv.get("items")
            if svi is not None:
                if not isinstance(svi, list):
                    errors.append("keyring-data.json: survey.items 는 배열이어야 합니다")
                else:
                    for i, x in enumerate(svi):
                        if not isinstance(x, dict) or not str(x.get("title") or x.get("date") or "").strip():
                            errors.append(f"keyring-data.json: survey.items[{i}] 에 title 또는 date 가 필요합니다")
                        elif x.get("rewardWon") is not None and not num(x.get("rewardWon")):
                            errors.append(f"keyring-data.json: survey.items[{i}].rewardWon 은 숫자여야 합니다")

    log = kr.get("log")
    if not isinstance(log, list):
        errors.append("keyring-data.json: log 는 배열이어야 합니다")
        log = []
    elif len(log) > KEYRING_LOG_MAX:
        warnings.append(f"keyring-data.json: log 가 {len(log)}건입니다 — 최근 {KEYRING_LOG_MAX}건만 남기는 편이 좋습니다")
    for i, x in enumerate(log):
        if not isinstance(x, dict):
            errors.append(f"keyring-data.json: log[{i}] 는 객체여야 합니다")
            continue
        if not iso(x.get("at")):
            errors.append(f"keyring-data.json: log[{i}]: at 을 ISO 시각으로 적어 주세요")
        for key in ("by", "text"):
            if not str(x.get(key, "")).strip():
                errors.append(f"keyring-data.json: log[{i}]: '{key}' 값이 비었습니다")

    # meta.updatedAt 은 members·log 의 가장 최근 기록과 같이 움직여야 한다(HARU_TO_KEYRING §18).
    try:
        base = dt(meta.get("updatedAt"))
        stamps = []
        for m in members:
            if isinstance(m, dict) and iso(m.get("updatedAt")):
                stamps.append((dt(m["updatedAt"]), f"members({m.get('id')}).updatedAt"))
        if log and isinstance(log[0], dict) and iso(log[0].get("at")):
            stamps.append((dt(log[0]["at"]), "log[0].at"))
        stamps = [(t, name) for t, name in stamps if t is not None]
        if base is not None and stamps:
            newest, name = max(stamps, key=lambda x: x[0])
            if (newest - base).total_seconds() > 60:
                errors.append(
                    f"keyring-data.json: meta.updatedAt({meta.get('updatedAt')})이 {name}({newest.isoformat()})보다 "
                    "이릅니다 — 정정 커밋 때 meta.updatedAt 도 함께 올려 주세요 (HARU_TO_KEYRING §18)")
    except (TypeError, ValueError):
        pass
    return kr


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
    tot = (data.get("revenueBoard") or {}).get("totals") or {}
    kr = data.get("_keyring") or {}
    km = (kr.get("members") or [{}])[0] if isinstance(kr.get("members"), list) and kr.get("members") else {}
    print(
        "office 검사 통과: 형식·수치·배포 일관성 정상"
        f" (배경 {len(data.get('backgrounds') or [])}종 · 수익 채널 {len((data.get('revenueBoard') or {}).get('channels') or [])}개 · "
        f"합계 {tot.get('total', 0):,}원 = {tot.get('adpost', 0):,} + {tot.get('ogq', 0):,}), 개인정보 패턴 0건"
    )
    if km:
        print(f"키링 상태 파일: {km.get('name', '키링')} · {km.get('status', '-')} · "
              f"업무 {len(kr.get('tasks') or [])}건 · 기록 {len(kr.get('log') or [])}건 · 개인정보 패턴 0건")
    return 0


if __name__ == "__main__":
    sys.exit(main())
