"""검토 목록. 원본 전체를 짧은 행으로 나눠 판정(세부 항목)과 반영 여부를 적음. gui.py 와 build.py 가 같이 씀.
여기 위쪽 절반(구간 계산)은 numpy 없이 돌고, rows() 만 numpy 를 씀."""

import functools

# (판정, 살림 True / 지움 False). '미미후'는 겹치지 않고 바람 불기로 따로 넣음
CATEGORIES = [("손+미미나메", True), ("손만", False), ("뇌 핥기·키스", False), ("말소리", False),
              ("미미나메만", True), ("모르겠음", False), ("미미후", True), ("귀 맞춤 키스", True),
              ("귀 만지기+말", False), ("복수 사운드", True), ("건너뜀", False), ("노래·음악", False), ("무음", False)]
RULE = dict(CATEGORIES)

# 저장값 "모르겠음" = 복수 사운드(지움). 예전 답과 맞도록 값은 그대로 둠
SKIP = "건너뜀"                  # 모르겠음 (건너뜀): 배우지 않음. 프로그램이 분류하지 못한 행도 이것
def shown(name):                # 화면에 보이는 이름
    return {"모르겠음": "복수 사운드 (지움)", SKIP: "모르겠음 (건너뜀)"}.get(name, name)
NAMES = [c for c, _ in CATEGORIES]
ROW_S = 20                    # 한 행의 가장 긴 길이(초)
SIDES = {"왼쪽": "_left", "오른쪽": "_right"}


def seconds(t):
    v = 0.0
    for p in t.split(":"):
        v = v*60 + float(p)
    return v


def clock(t):
    t = round(t, 1)
    return f"{int(t//60)}:{t % 60:04.1f}"


@functools.lru_cache(maxsize=4096)       # 검토 목록은 행마다 같은 구간을 다시 읽음
def _span(s):
    a, _, b = s.partition("-")
    return seconds(a.strip()), seconds(b.strip())


def parse(texts):
    return [_span(s) for s in texts]


@functools.lru_cache(maxsize=64)
def _joined(texts):
    return tuple(join(parse(texts)))


def join(spans):
    out = []
    for s, e in sorted(spans):
        if out and s <= out[-1][1] + 0.05:
            out[-1][1] = max(out[-1][1], e)
        else:
            out.append([s, e])
    return [tuple(v) for v in out]


def cut(spans, a, b):
    return [v for s, e in spans for v in ((s, min(e, a)), (max(s, b), e)) if v[1] - v[0] > 0.05]


def covered(spans, a, b):          # [a,b] 중앙 spans 에 든 비율
    return sum(max(0.0, min(e, b) - max(s, a)) for s, e in join(spans)) / max(b - a, 1e-9)


def included(segs, row):
    """지금 구간 칸에 적힌 내용까지 반영한 '포함' 여부(아직 다시 만들기 전에도 바로 보이게)"""
    side, a, b = SIDES.get(row["who"], ""), row["a"], row["b"]
    def have(key):                       # covered() 와 같은 계산. 합쳐 둔 구간을 다시 씀
        spans = _joined(tuple(segs.get(key, [])))
        return sum(max(0.0, min(e, b) - max(s, a)) for s, e in spans) / max(b - a, 1e-9) > 0.5
    if have("remove_segments" + side) or (row["k"] == "미미후" and have("blow_exclude")):
        return False
    if have("keep_segments" + side) or have("blow_segments"):
        return True
    return row["on"]


def choose(segs, row, on, kind):
    """row 를 포함(on)/미포함으로 바꾼 구간 칸. kind: 그 행의 판정"""
    side, a, b = SIDES.get(row["who"], ""), row["a"], row["b"]
    keys = ("keep_segments" + side, "remove_segments" + side, "blow_exclude", "blow_segments")
    spans = {k: cut(parse(segs.get(k, [])), a, b) for k in keys}
    # 프로그램 판정 그대로로 되돌리면 적어 둔 것만 지움. 직접 정해 만든 행(set)과 미미후는 다시 적어야 유지됨
    auto = on == row["on"] and not row.get("set") and kind != "미미후"
    if not auto and on:
        spans["blow_segments" if kind == "미미후" else "keep_segments" + side].append((a, b))
    elif not auto:
        spans["remove_segments" + side].append((a, b))
        if kind == "미미후":
            spans["blow_exclude"].append((a, b))
    out = dict(segs)
    for k in keys:
        out[k] = [f"{clock(s)}-{clock(e)}" for s, e in join(spans[k])]
    return out


def label_of(labels, row):
    """직접 고른 판정이 있으면 그것, 없으면 프로그램 판정"""
    for a, b, kind, who in labels:
        if who == row["who"] and covered([(a, b)], row["a"], row["b"]) > 0.5:
            return kind
    return row["k"]


def relabel(labels, row, kind):
    out = []
    for a, b, k, who in labels:
        if who != row["who"]:
            out.append([a, b, k, who])
        else:
            out += [[s, e, k, who] for s, e in cut([(a, b)], row["a"], row["b"])]
    return out + [[row["a"], row["b"], kind, row["who"]]]


# ---------------------------------------------------------------- 목록 만들기(build.py)
def rows(x, sr, who, marks, cls=None):
    """x: 원본(48kHz 스테레오). marks: 이름 → [(시작초, 끝초)]. cls: (종류 이름들, 초마다 확률) 또는 None.
    marks 의 이름: used(결과에 들어감) short(짧아서 버림) unused(빠르기·길이 맞춤에서 빠짐) blow(바람) placed(실제로 넣은 바람)
    music talk silent center manual hand spare hold check, blow_note: [(시작, 끝, 까닭)]"""
    import numpy as np
    H = sr//10
    n = len(x)//H
    if n == 0:
        return []
    power = np.empty((n, 2))
    for i in range(0, n, 600):
        v = np.asarray(x[i*H:min(n, i + 600)*H], np.float64)
        power[i:i + 600] = (v.reshape(-1, H, 2)**2).mean(1)

    def mask(name):
        m = np.zeros(n, bool)
        for s, e, *_ in marks.get(name, []):
            m[max(0, int(round(s*10))):max(0, int(round(e*10)))] = True
        return m
    M = {k: mask(k) for k in ("used", "short", "unused", "blow", "placed", "music", "talk", "silent", "center", "manual", "hand", "spare")}
    # 앞에 적은 것이 이김
    order = [("used", "lick"), ("manual", "manual"), ("music", "music"), ("talk", "talk"), ("silent", "silent"),
             ("center", "center"), ("hand", "hand"), ("short", "short"), ("unused", "unused")]
    keys = np.full(n, "other", dtype="<U8")
    for name, tag in reversed(order):
        keys[M[name]] = tag
    keys[M["used"] & M["spare"]] = "spare"
    keys[M["blow"]] = "blow"

    runs, start = [], 0                          # [시작칸, 끝칸, 이름]
    for i in range(1, n + 1):
        if i == n or keys[i] != keys[start]:
            runs.append([start, i, str(keys[start])])
            start = i
    merged = []
    for a, b, k in runs:                          # 1초 안 되는 토막은 앞 행에 붙임
        if merged and (merged[-1][2] == k or (b - a < 10 and k != "blow" and merged[-1][2] != "blow")):
            merged[-1][1] = b
        else:
            merged.append([a, b, k])
    i = 0
    while i < len(merged):                        # 남은 토막(맨 앞, 바람 바로 뒤)은 옆 행에 붙임
        a, b, k = merged[i]
        if b - a >= 10 or k == "blow" or len(merged) == 1:
            i += 1
            continue
        after = i + 1 < len(merged) and (merged[i + 1][2] != "blow" or i == 0)
        if after:
            merged[i + 1][0] = a
        else:
            merged[i - 1][1] = b
        del merged[i]

    total = power.sum(1)
    pieces = []
    for a, b, k in merged:
        while b - a > ROW_S*10 and k != "blow":   # 긴 것은 조용한 곳에서 나눔
            lo, hi = a + ROW_S*6, min(a + ROW_S*10, b - 30)
            c = lo + int(np.argmin(total[lo:hi]))
            pieces.append((a, c, k))
            a = c
        pieces.append((a, b, k))

    db = lambda p: 10*np.log10(p + 1e-12)
    names, P = cls if cls else ([], None)
    out = []
    for a, b, k in pieces:
        s, e = a/10, b/10
        level = db(power[a:b].mean(0))
        prob = {}
        if P is not None and len(P):
            v = P[int(s):max(int(s) + 1, int(np.ceil(e)))]
            v = v[v.sum(1) > 0]
            if len(v):
                prob = dict(zip(names, v.mean(0)))
        top = max(prob, key=prob.get) if prob else ""
        keep_p = sum(prob.get(c, 0) for c in ("mimi", "blow", "kiss", "multi"))

        def lick():                              # 살리는 소리의 세부 항목
            if top == "kiss":
                return "귀 맞춤 키스"
            if top == "multi":
                return "복수 사운드"
            both = level.min() > -45 and level.max() - level.min() < 20     # 반대쪽 귀에도 소리(손)
            return "손+미미나메" if both else "미미나메만"

        on, note = k in ("lick", "spare"), []
        if k == "blow":
            kind, on = "미미후", bool(M["placed"][a:b].mean() > 0.3)
            if not on:
                why = [w for p, q, w in marks.get("blow_note", []) if min(q, e) - max(p, s) > (e - s)/2]
                note.append(why[0] if why else "넣지 않음")
        elif k == "spare":
            kind = "복수 사운드"
        elif k == "music":
            kind = "노래·음악"
        elif k == "talk":
            kind = "귀 만지기+말" if prob.get("hand", 0) >= 0.3 else "말소리"
        elif k == "silent":
            kind = "무음"
        elif k == "center":
            kind = "뇌 핥기·키스"
        elif k == "hand":
            kind = "손만"
        elif k in ("lick", "short", "unused"):
            kind = lick()
            if k == "short":
                note.append("짧아서 버림")
            elif k == "unused":
                note.append("빠르기·길이·조용한 틈 맞춤에서 빠짐")
            elif prob and keep_p < 0.5:
                note.append("애매")
        else:
            if level.max() < -50:
                kind = "무음"
            else:
                kind = {"speech": "말소리", "hand": "손만", "brain": "뇌 핥기·키스", "mix": "모르겠음"}.get(top, SKIP)
                if keep_p > 0.7 and e - s >= 3:
                    note.append("애매(핥기일 수 있음)")
        if k == "manual":
            note.append("직접 지움")
        if any(min(q, e) - max(p, s) > 0.5 for p, q in marks.get("hold", [])):
            note.append("대화인지 애매")
        if not on and k != "blow" and any(min(q, e) - max(p, s) > 0.5 for p, q in marks.get("check", [])):
            note.append("대화는 안 잡힘")
        out.append(dict(a=round(s, 1), b=round(e, 1), k=kind, on=on, note=", ".join(note), who=who,
                        **(dict(p=round(float(keep_p), 2)) if prob else {})))
    return out
