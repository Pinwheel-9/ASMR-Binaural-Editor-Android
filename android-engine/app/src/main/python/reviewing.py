"""검토: list.json 읽기와 넣고 뺀 것 → 구간 설정. 규칙은 PC판 review.py."""
import json
from pathlib import Path
import review
def _read(d): return json.loads((Path(d)/'_preview'/'list.json').read_text('utf-8'))
def load(d, segs='', labels=''):
    data, segs, labels = _read(d), json.loads(segs or '{}'), json.loads(labels or '[]')
    for r in data['rows']: r.update(on=review.included(segs, r), k=review.label_of(labels, r))
    data['kinds'] = [dict(name=n, shown=review.shown(n), on=on) for n, on in review.CATEGORIES]
    return json.dumps(data, ensure_ascii=False)
def apply(d, segs, labels, changes):     # changes: {행 번호: {"k": 판정, "on": 포함}} (바꾼 것만)
    rows, segs, labels = _read(d)['rows'], json.loads(segs or '{}'), json.loads(labels or '[]')
    for i, c in json.loads(changes).items():
        row = rows[int(i)]
        if 'k' in c:                       # 판정을 바꾸면 그 판정의 규칙대로 포함·미포함도 바뀜(PC판과 같음)
            if c['k'] == '미미후' and row['who'] != '원본': raise ValueError('CV 2명 작업에는 미미후를 따로 넣을 수 없습니다.')
            segs, labels = review.choose(segs, row, review.RULE[c['k']], c['k']), review.relabel(labels, row, c['k'])
        if 'on' in c and review.included(segs, row) != c['on']:
            kind = review.label_of(labels, row)
            if c['on'] and kind == '미미후' and row['who'] != '원본': kind = '손+미미나메'
            segs, labels = review.choose(segs, row, c['on'], kind), review.relabel(labels, row, kind)
    return json.dumps(dict(segs=segs, labels=labels), ensure_ascii=False)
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
