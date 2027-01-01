"""검토: list.json 읽기와 넣고 뺀 것 → 구간 설정. 규칙은 PC판 review.py."""
import json
from pathlib import Path
import review
def _read(d): return json.loads((Path(d)/'_preview'/'list.json').read_text('utf-8'))
def load(d, segs=''):
    data, segs = _read(d), json.loads(segs or '{}')
    for r in data['rows']: r.update(on=review.included(segs, r), k=review.shown(r['k']))
    return json.dumps(data, ensure_ascii=False)
def apply(d, segs, changes):
    rows, segs = _read(d)['rows'], json.loads(segs or '{}')
    for i, on in json.loads(changes).items():
        row = rows[int(i)]
        if review.included(segs, row) == on: continue
        kind = '손+미미나메' if on and row['k'] == '미미후' and row['who'] != '원본' else row['k']
        segs = review.choose(segs, row, on, kind)
    return json.dumps(segs, ensure_ascii=False)
def ranges(segs, off, on, duo):          # 시간으로 직접 빼기·넣기 (PC판의 지울·남길 구간 칸)
    segs = json.loads(segs or '{}')
    text = lambda v: [f'{review.clock(a)}-{review.clock(b)}' for a, b in v]
    for raw, add, other in ((off, 'remove_segments', 'keep_segments'), (on, 'keep_segments', 'remove_segments')):
        for s in raw.replace('~', '-').replace('\n', ',').split(','):
            if not s.strip(): continue
            try:
                a, b = review.parse([s.strip()])[0]
                if not a < b: raise ValueError
            except ValueError: raise ValueError(f'구간 형식을 확인해 주세요: {s.strip()} (예: 1:20-2:05)')
            for side in (('_left', '_right') if duo else ('',)):
                segs[add+side] = text(review.join(review.parse(segs.get(add+side, [])) + [(a, b)]))
                segs[other+side] = text(review.cut(review.parse(segs.get(other+side, [])), a, b))
    return json.dumps(segs, ensure_ascii=False)
