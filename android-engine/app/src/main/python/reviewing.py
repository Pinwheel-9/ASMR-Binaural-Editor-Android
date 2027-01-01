"""검토: list.json 읽기와 넣고 뺀 것 → 구간 설정. 규칙은 PC판 review.py."""
import json
from pathlib import Path
import review, ear_ranges
def _read(d): return json.loads((Path(d)/'_preview'/'list.json').read_text('utf-8'))
def load(d, segs='', labels=''):
    data, segs, labels = _read(d), json.loads(segs or '{}'), json.loads(labels or '[]')
    for r in data['rows']: r.update(on=review.included(segs, r), k=review.label_of(labels, r))
    data['kinds'] = [dict(name=n, shown=review.shown(n), on=on) for n, on in review.CATEGORIES]
    return json.dumps(data, ensure_ascii=False)
def wave(d, who, a, b, bins=600):          # [a,b]초의 좌우 파형(0~255). 자료가 없으면 ''
    try:
        name = json.loads((Path(d)/'_preview'/'waves.json').read_text('utf-8'))[who]
        raw = (Path(d)/'_preview'/name).read_bytes()
    except (OSError, ValueError, KeyError): return ''
    cut = raw[int(a*20)*2:int(b*20)*2]
    n = len(cut) // 2
    if not n: return ''
    step = max(1, -(-n // bins))
    return ';'.join(','.join(str(max(cut[i*2+c:(i+step)*2:2])) for i in range(0, n, step)) for c in (0, 1))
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
def ranges(segs, off, on, duo, blow_on='', blow_off='', ears=''):          # 시간으로 직접 빼기·넣기 (PC판의 지울·남길 구간 칸)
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
    split = lambda raw: [s.strip() for s in raw.replace('~', '-').replace('\n', ',').split(',') if s.strip()]
    for raw, add, other in ((blow_on, 'blow_segments', 'blow_exclude'), (blow_off, 'blow_exclude', 'blow_segments')):
        for s in split(raw):
            try:
                a, b = review.parse([s])[0]
                if not a < b: raise ValueError
            except ValueError: raise ValueError(f'구간 형식을 확인해 주세요: {s} (예: 1:20-1:30)')
            segs[add] = text(review.join(review.parse(segs.get(add, [])) + [(a, b)]))
            segs[other] = text(review.cut(review.parse(segs.get(other, [])), a, b))
    new = split(ears)
    if new:
        ear_ranges.parse(new)                     # 형식이 틀리면 여기서 ValueError
        segs['ear_segments'] = segs.get('ear_segments', []) + new
    return json.dumps(segs, ensure_ascii=False)


def changed(d, segs, labels, changes):     # 검토에서 판정을 바꾼 행 → 학습 답(PC판 '검토 후 학습'). 4초 이상인 행만
    data = json.loads(load(d, segs, labels)); out = []
    for i, c in json.loads(changes).items():
        r, k = data['rows'][int(i)], c.get('k')
        if k not in review.NAMES[:11] or k == review.SKIP or r['b'] - r['a'] < 4: continue
        mid = (r['a'] + r['b']) / 2
        for path, start, dur in data['src'].get(r['who'], []):
            if start <= mid < start + dur and dur >= 6:
                key = path.split('/in/', 1)[-1]
                out.append(dict(key=key, file=key.rsplit('/', 1)[-1], start=round(min(max(mid - 3 - start, 0), dur - 6), 1), label=k))
                break
    return json.dumps(out, ensure_ascii=False)

def questions(d, segs='', labels=''):      # 학습 문제: 내가 바꾼 행, 애매한 행(최대 30), 확실한 행 조금(PC판 학습 창과 같은 생각)
    import random
    data, raw = json.loads(load(d, segs, labels)), _read(d)['rows']
    rows, asked = data['rows'], review.NAMES[:11]
    def doubt(r):
        p, s = r.get('p'), 0
        if p is not None: s = abs(float(review.RULE.get(r['k'], False)) - p)
        return max(s, .5) if '애매' in r.get('note', '') else s
    usable = [i for i, r in enumerate(rows) if r['k'] in asked and r['k'] != '미미후' and r['b'] - r['a'] >= 3]
    mine = [i for i, r in enumerate(rows) if r['k'] != raw[i]['k']]
    hard = sorted((i for i in usable if i not in mine and doubt(rows[i]) >= .3), key=lambda i: -doubt(rows[i]))[:30]
    rest = [i for i in usable if i not in mine and i not in hard]
    mix = random.Random(len(rows)).sample(rest, min(len(rest), max(5, (len(mine) + len(hard)) // 3)))
    out = []
    for i in mine + hard + mix:
        r = rows[i]; mid = (r['a'] + r['b']) / 2
        for path, start, dur in data['src'].get(r['who'], []):
            if start <= mid < start + dur and dur >= 6:
                local = round(min(max(mid - 3 - start, 0), dur - 6), 1)
                key = path.split('/in/', 1)[-1]
                out.append(dict(key=key, file=key.rsplit('/', 1)[-1], start=local, at=start + local, who=r['who'], kind=r['k']))
                break
    return json.dumps(dict(items=out, choices=[dict(name=n, shown=review.shown(n)) for n in asked]), ensure_ascii=False)
