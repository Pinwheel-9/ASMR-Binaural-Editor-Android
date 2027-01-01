"""'귀 직접 지정' 칸의 글을 읽음. 화면(gui.py)과 처리(build.py)가 같이 씀.
예: 0:00-2:35 R / 2:35-5:00 왼쪽 / 시작 ~ 2분 35초 R / 13분 31초 ~ 끝까지 오른쪽 / 5:00-5:20 둘 다"""
import re

_T = r'(?:\d+(?::\d+){1,2}(?:\.\d+)?|(?:\d+\s*분)(?:\s*\d+(?:\.\d+)?\s*초)?|\d+(?:\.\d+)?\s*초?|시작|처음|끝(?:까지)?|start|end|最初|开头|末尾|结尾|結尾)'
_LINE = re.compile(rf'\s*({_T})\s*(?:부터)?\s*[~\-–〜]\s*({_T})\s*(?:까지)?\s*(?:은|는|:)?\s*(L|R|왼쪽|오른쪽|왼|오|좌|우|둘\s*다|양쪽|B)\s*(?:귀)?\s*', re.I)
END = 10**7

def _sec(t):
    if t.lower() in ('시작', '처음', 'start', '最初', '开头'): return 0.0
    if t.startswith('끝') or t.lower() in ('end', '末尾', '结尾', '結尾'): return float(END)
    m = re.fullmatch(r'(\d+)\s*분(?:\s*(\d+(?:\.\d+)?)\s*초)?', t)
    if m: return int(m[1])*60 + float(m[2] or 0)
    v = 0.0
    for p in t.rstrip('초 ').split(':'): v = v*60 + float(p)
    return v

def parse(lines):
    """[(시작초, 끝초, 'L' | 'R' | 'B')]. 읽지 못한 줄은 ValueError"""
    out = []
    for line in lines:
        m = _LINE.fullmatch(line)
        if not m or _sec(m[2]) <= _sec(m[1]):
            raise ValueError(f"'귀 직접 지정' 형식을 확인해 주세요: {line}\n예: 0:00-2:35 R, 2:35-5:00 L")
        side = m[3].upper()
        out.append((_sec(m[1]), _sec(m[2]), 'L' if side in ('L', '왼쪽', '왼', '좌') else 'R' if side in ('R', '오른쪽', '오', '우') else 'B'))
    return out
