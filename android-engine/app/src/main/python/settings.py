"""설정 화면이 쓰는 항목 목록과, 고른 설정 → build.py 설정 파일·실행 옵션. 값의 뜻과 변환은 PC판 gui.py 와 같음."""
import json, math
from pathlib import Path
from pc_settings import (TOP, SPECS, SECTIONS, FLAGS, FLAG_HELP, PRESETS, PRESET_NOTES, DEFAULT_PRESET, TOP_FLAGS)

# 음원 하나를 폰에서 만들 때 쓰지 않는 항목(좌우 CV 전용, PC 장치, 미리듣기)
HIDE = {"threads", "use_gpu", "sample_s", "split"}
FORMATS = ["m4a", "mp3", "ogg", "opus", "aac", "flac", "wav"]   # PC판과 같음(build_ffmpeg.sh)
KBPS = ["source", "320", "256", "192"]
CUSTOM = "커스텀"

def _show(key, v):
    return f"{20 * math.log10(v):.1f}" if key == "ceiling" else f"{v:g}"

def _shipped():
    return json.loads((Path(__file__).parent / "params.json").read_text("utf-8-sig"))

def _defaults():                    # PC판을 처음 켰을 때 화면에 채워지는 값
    d = _shipped()
    v = {k: _show(k, d.get(k, default)) for k, _, default, _ in SPECS}
    v.update({k: bool(d.get(k, default)) for k, _, default in FLAGS})
    return v

def _load(text):
    s = json.loads(text) if text else {}
    preset = s.get("preset") if s.get("preset") in PRESETS else DEFAULT_PRESET
    fmt = s.get("format") if s.get("format") in FORMATS else "m4a"
    kbps = s.get("kbps") if s.get("kbps") in KBPS else "source"
    known = _defaults()
    base = dict(known); base.update(PRESETS[preset])   # 프리셋과 같은 값은 고친 것으로 치지 않음
    return preset, fmt, kbps, {k: v for k, v in s.get("values", {}).items() if k in known and k not in HIDE and not _same(v, base[k])}

def _same(a, b):
    if isinstance(a, bool) or isinstance(b, bool): return bool(a) == bool(b)
    try: return abs(float(a) - float(b)) < 1e-6
    except (TypeError, ValueError): return a == b

def _convert(key, label, text):
    try:
        v = float(text)
        if not math.isfinite(v): raise ValueError
    except (TypeError, ValueError):
        raise ValueError(f"'{label}' 칸에는 숫자를 넣어 주세요.")
    if key == "ceiling": return 10 ** (min(v, 0) / 20)
    if v < 0 and (key == "seam_match_db" or not (key.endswith("_db") or key == "xfade_s")):
        raise ValueError(f"'{label}' 값은 0 이상이어야 합니다.")
    if key in ("asr_window_s", "asr_step_s", "scene_s") and v <= 0:
        raise ValueError(f"'{label}' 값은 0보다 커야 합니다.")
    if key in ("rest_s", "ear_rest_s", "rest_jitter_s", "scene_fade_s", "tail_silence_s", "blow_resume_s") and v > 600:
        raise ValueError(f"'{label}' 값은 600초 이하로 넣어 주세요.")
    if key == "brain_count" and v > 1000:
        raise ValueError(f"'{label}' 값은 1000 이하로 넣어 주세요.")
    if key in ("pair_window", "min_chars", "brain_count", "swap_count"): return int(v)
    return int(v) if v.is_integer() else v

def build(text):
    """설정 글자(JSON) → (설정 파일 내용, build.py 추가 옵션, 저장 형식, 보여 줄 이름)"""
    preset, fmt, kbps, own = _load(text)
    values = _defaults(); values.update(PRESETS[preset]); values.update(own)
    custom = bool(own)
    name = CUSTOM if custom else preset
    P = _shipped()
    for key, label, _, _ in SPECS:
        P[key] = _convert(key, label, values[key])
    for key, label in (("tempo", "빠르기"), ("sharp", "또렷함"), ("long", "이어짐"), ("bright", "높은 소리")):
        if not P[key + "_lo"] < P[key + "_hi"] <= 100:
            raise ValueError(f"'{label} 순위'는 '이 이상'이 '이 이하'보다 작고, 100을 넘지 않아야 합니다.")
    for k in TOP_FLAGS:
        P[k] = bool(values[k])
    P["gui"] = dict(preset=name, file_label="Custom" if custom else preset, preset_base=preset,
                    **{k: bool(values[k]) for k in ("keep_order", "trim", "match_level", "keep_quiet")})
    args = ["--format", fmt, "--kbps", kbps]
    args += [flag for key, flag in (("keep_order", "--keep-order"), ("trim", "--trim")) if values[key]]
    if not values["match_level"]: args.append("--no-match")
    return P, args, fmt, name

def check(text):
    try: build(text)
    except ValueError as e: return str(e)
    return ""

def schema(text):
    """설정 화면을 그리는 데 필요한 것과 지금 고른 값"""
    preset, fmt, kbps, own = _load(text)
    labels = {k: (label, help_) for k, label, _, help_ in SPECS}
    labels.update({k: (label, FLAG_HELP.get(k, "")) for k, label, _ in FLAGS})
    flags = {k for k, _, _ in FLAGS}
    item = lambda k: dict(key=k, label=labels[k][0], help=labels[k][1].replace("앱의 '학습' 창에서", "PC판 '학습' 창에서"), flag=k in flags, invert=k == "trim")
    groups = []
    for tab, sections in SECTIONS.items():
        parts = [dict(title=t, items=[item(k) for k in keys.split() if k in labels and k not in HIDE]) for t, keys in sections]
        parts = [p for p in parts if p["items"]]
        for p in parts:
            if p["title"] == "좌우 바꾸기": p["items"].append(item("match_level"))
        if parts: groups.append(dict(title=tab.replace("·GPU", ""), sections=parts))
    return json.dumps(dict(
        preset=preset, format=fmt, kbps=kbps, values=own, formats=FORMATS, bitrates=KBPS,
        presets=[dict(name=n, note=PRESET_NOTES.get(n, ""), values=v) for n, v in PRESETS.items()],
        defaults=_defaults(), top=[item(k) for k, *_ in TOP if k not in HIDE], groups=groups), ensure_ascii=False)
