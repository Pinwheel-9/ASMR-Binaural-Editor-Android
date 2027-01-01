"""폰에서 판정 학습(numpy만). PC판 training/train.py 의 결정 숲 + 선형 판정과 같은 형식으로 wave_model.npz 를 만듦."""
import functools, hashlib, json, shutil, subprocess
from pathlib import Path
import numpy as np
import detect, ear, engine, wavefeat

HERE = Path(__file__).resolve().parent
KEEP = ('mimi', 'blow', 'kiss', 'multi')
WORDS = (('복수 사운드', 'multi'), ('귀 만지기+말', 'speech'), ('귀 맞춤 키스', 'kiss'), ('손+미미나메', 'mimi'), ('손 + 미미나메', 'mimi'), ('미미나메만', 'mimi'),
         ('미미후', 'blow'), ('말소리', 'speech'), ('뇌 핥기', 'brain'), ('모르겠음', 'mix'), ('손만', 'hand'), ('키스', 'brain'))

def label(sound): return next((c for w, c in WORDS if w in sound), None)      # None = 배우지 않음
def cached(mine, key): return Path(mine) / (hashlib.md5(key.encode()).hexdigest() + '.npz')

@functools.lru_cache(maxsize=1)
def tagger_of(models): return detect.tagger_for(models, 2, 'cpu', 527)

def extract(path, key, start, mine, work, ffmpeg, models):
    """답 하나의 6초에서 특징을 뽑아 저장. 원본이 없어져도 다시 학습할 수 있음"""
    engine.setup(work, ffmpeg, models)
    def pcm(sr):
        raw = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-ss', str(start), '-t', '6', '-i', path, '-vn', '-f', 'f32le', '-ac', '2', '-ar', str(sr), '-'],
                             capture_output=True, check=True).stdout
        x = np.zeros((6 * sr, 2), np.float32); y = np.frombuffer(raw, np.float32).reshape(-1, 2)[:6 * sr]; x[:len(y)] = y
        return x
    x48, x16 = pcm(48000), pcm(16000)
    tagger = tagger_of(str(models))
    def ced(seg):
        v = np.zeros(527, np.float32)
        for c in (0, 1):
            s = np.ascontiguousarray(seg[:, c])
            if 10*np.log10((s.astype(np.float64)**2).mean() + 1e-12) <= -50: continue
            st = tagger.create_stream(); st.accept_waveform(16000, s*min(30, 0.3/(np.abs(s).max() + 1e-9)))
            for e in tagger.compute(st): v[e.index] = max(v[e.index], e.prob)
        return v
    F = np.array([wavefeat.features(x48[t*48000:(t + 4)*48000]) for t in (0, 1, 2)], np.float32)
    V = np.array([ced(x16[t*16000:(t + 4)*16000]) for t in (0, 1, 2)], np.float32)
    D = [ear.diff(x48[t*48000:(t + 4)*48000]) for t in (0, 1, 2)]
    Path(mine).mkdir(parents=True, exist_ok=True)
    np.savez_compressed(cached(mine, key), F=F, V=V, D=np.zeros((0, 1)) if any(d is None for d in D) else np.array(D))

def tree(F, Y, rng, k):
    """extra-trees 하나: 항목마다 문턱을 무작위로 뽑고 지니가 가장 좋은 것. 잎은 양쪽 2개 이상"""
    nodes, todo = [[-1, -1, -2, -2.0, None]], [(0, np.arange(len(F)))]
    while todo:
        n, i = todo.pop(); total = Y[i].sum(0); nodes[n][4] = total / total.sum()
        if len(i) < 4 or np.count_nonzero(total) < 2: continue
        X = F[i]; lo, hi = X.min(0), X.max(0)
        f = rng.permutation(np.flatnonzero(hi > lo))[:k]
        if not len(f): continue
        t = (lo[f] + rng.random(len(f)) * (hi[f] - lo[f])).astype(np.float32)
        go = X[:, f] <= t; count = go.sum(0)
        left = go.T.astype(np.float64) @ Y[i]; right = total - left
        score = (left**2).sum(1)/np.maximum(left.sum(1), 1e-12) + (right**2).sum(1)/np.maximum(right.sum(1), 1e-12)
        score[(count < 2) | (len(i) - count < 2)] = -1
        b = int(score.argmax())
        if score[b] < 0: continue
        a = len(nodes); nodes += [[-1, -1, -2, -2.0, None], [-1, -1, -2, -2.0, None]]
        nodes[n][:4] = a, a + 1, int(f[b]), float(t[b])
        todo += [(a, i[go[:, b]]), (a + 1, i[~go[:, b]])]
    return nodes

def linear(Z, Y, sw, C=0.01, steps=1500):
    """L2 로지스틱 회귀(여러 종류), 가속 경사법. 절편은 벌점 없음"""
    Z = np.c_[Z, np.ones(len(Z))]; v = np.ones(Z.shape[1])
    for _ in range(30): v = Z.T @ (sw * (Z @ v)); v /= np.linalg.norm(v)
    rate = 1 / (C * 0.5 * np.linalg.norm(np.sqrt(sw) * (Z @ v))**2 * 1.05 + 1)
    W = P = np.zeros((Z.shape[1], Y.shape[1])); t = 1.0
    for i in range(steps):
        s = Z @ P; s = np.exp(s - s.max(1, keepdims=True)); s /= s.sum(1, keepdims=True)
        g = C * (Z.T @ (sw[:, None] * (s - Y))); g[:-1] += P[:-1]
        new = P - rate * g
        if (g * (new - W)).sum() > 0: t = 1.0          # 지나치면 가속을 새로 시작
        if i % 25 == 24 and np.abs(new - W).max() < 2e-5: return new[:-1].T, new[-1]
        u = (1 + (1 + 4*t*t)**0.5) / 2; P = new + (t - 1)/u * (new - W); W, t = new, u
    return W[:-1].T, W[-1]

def model(F, V, lab, w, trees=300, step=lambda *a: None):
    """F: 파형 특징, V: 소리 분류값(제곱근 전). wave_model.npz 에 저장할 값"""
    F = np.nan_to_num(F.astype(np.float32)); X = np.c_[F.astype(np.float64), np.sqrt(V.astype(np.float64))]
    classes = sorted(set(lab)); y = np.array([classes.index(c) for c in lab]); sw = w.astype(np.float64).copy()
    for c in range(len(classes)): sw[y == c] *= (w.sum()/len(classes)/max(w[y == c].sum(), 1e-9))**0.5
    onehot = np.eye(len(classes))[y]; rng = np.random.RandomState(0); T = []
    for i in range(trees):
        if i % 10 == 0: step(i * 85 // trees)
        T.append(tree(F, onehot * sw[:, None], rng, max(1, int(0.1 * F.shape[1]))))
    step(86)
    mean, scale = X.mean(0), X.std(0); scale[scale == 0] = 1
    coef, bias = linear(np.clip((X - mean)/scale, -6, 6), onehot, sw)
    off = np.cumsum([0] + [len(t) for t in T])
    child = lambda j: np.array([-1 if n[j] < 0 else n[j] + o for t, o in zip(T, off) for n in t], np.int32)
    col = lambda j, kind: np.array([n[j] for t in T for n in t], kind)
    return dict(classes=np.array(classes), roots=off[:-1].astype(np.int32), left=child(0), right=child(1), feature=col(2, np.int16), threshold=col(3, np.float32),
                value=col(4, np.float32), mean=mean.astype(np.float32), scale=scale.astype(np.float32), coef=coef.astype(np.float32), bias=bias.astype(np.float32))

def multi(F, V, lab, w, fil, row, step=lambda *a: None):
    """복수 사운드 대 말소리 판정(PC판 multi_detector). 답이 모자라거나 구분이 약하면 빈 dict"""
    X = np.c_[np.nan_to_num(F.astype(np.float64)), np.sqrt(V.astype(np.float64))]
    pos, neg = lab == 'multi', (lab == 'speech') | (lab == 'mix')
    if len(set(row[pos])) < 15 or len(set(fil[pos])) < 2 or not neg.any(): return {}
    idx = pos | neg
    def fit(tr):
        mean, scale = X[tr].mean(0), X[tr].std(0); scale[scale == 0] = 1
        y = pos[tr].astype(int); sw = w[tr] * (len(y) / (2 * np.maximum(np.bincount(y, minlength=2), 1)))[y]
        coef, bias = linear(np.clip((X[tr] - mean) / scale, -6, 6), np.eye(2)[y], sw, C=0.005, steps=600)   # 두 종류 소프트맥스 C/2 = 시그모이드 C
        return mean, scale, coef[1] - coef[0], bias[1] - bias[0]
    def prob(m, i): return 1 / (1 + np.exp(-(np.clip((X[i] - m[0]) / m[1], -6, 6) @ m[2] + m[3])))
    p, groups = np.zeros(len(lab)), np.unique(fil[idx])
    for n, g in enumerate(groups):
        step(87 + 7 * n // len(groups))
        te = idx & (fil == g); p[te] = prob(fit(idx & (fil != g)), te)
    best = {r: p[idx & (row == r)].max() for r in np.unique(row[idx])}
    said = np.sort([best[r] for r in np.unique(row[neg])])[::-1]; want = np.array([best[r] for r in np.unique(row[pos])])
    thr = max(0.5, float(said[int(len(said) * 0.03)]) + 1e-4)
    if (want >= thr).mean() < 0.5: return {}
    mean, scale, coef, bias = fit(idx)
    return dict(multi_mean=mean.astype(np.float32), multi_scale=scale.astype(np.float32), multi_coef=coef.astype(np.float32),
                multi_bias=np.float32(bias), multi_thr=np.float32(thr))

def train(answers, mine, out, cb=None):
    """answers: Learn.export 글. 돌려주는 값: 반영한 답 수"""
    def step(p):
        if cb is not None: engine.wait(cb); cb.check(); cb.step(f'{p} 판정 학습 중')
    base = np.load(HERE/'train_base.npz'); M = json.loads((HERE/'train_base.json').read_text('utf-8'))
    F, V = [base['F']], [base['V']]
    lab = ['mix' if m['label'] == 'unknown' else m['label'] for m in M]; w = [m['weight'] for m in M]; ears, used = [], 0
    fil = [m['file'] for m in M]; row = [m['row'] for m in M]
    for a in json.loads(answers):
        key = f"{a['file']}@{a['start']}"; c = label(a['label']); f = cached(mine, f"{a['file']}@{float(a['start'])}")
        if c is None or not f.exists(): continue
        d = np.load(f); F.append(d['F']); V.append(d['V']); lab += [c]*3; w += [1/3]*3; used += 1
        fil += [a['file']]*3; row += [-used]*3
        side = {'왼쪽': 1, '오른쪽': 0}.get(a.get('ear'))
        if len(d['D']) and (side is not None or a.get('ear') == '둘 다'): ears.append((key, d['D'], side))
    if not used: raise ValueError('학습에 넣을 답이 없습니다. 문제를 다시 풀어 주세요.')
    F, V, w = np.concatenate(F), np.concatenate(V), np.array(w)
    made = model(F, V, lab, w, step=step)
    made.update(multi(F, V, np.array(lab), w, np.array(fil), np.array(row), step))
    step(95); out = Path(out); out.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(out/'wave_model.tmp.npz', **made); (out/'wave_model.tmp.npz').replace(out/'wave_model.npz')
    if ears:
        before = ear.DATA, ear.MODEL
        ear.DATA, ear.MODEL = out/'ear_data.npz', out/'ear_model.npz'
        try: shutil.copyfile(HERE/'ear_base.npz', ear.DATA); ear.add(ears); ear.train()
        finally: ear.DATA, ear.MODEL = before
    return used
