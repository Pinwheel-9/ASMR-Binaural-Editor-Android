"""어느 귀가 미미나메인지 학습한 판정(개선60). 4초 창의 귀별 파형 특징 차이(왼−오른)를 선형으로 판정.
절편이 없어서 좌우를 바꾸면 답도 정확히 바뀜. numpy 만 씀. 학습 자료: training/data/ear.npz"""
from pathlib import Path
import numpy as np
import detect, wavefeat

SR = wavefeat.SR
HERE = Path(__file__).resolve().parent
MODEL, DATA = HERE/'ear_model.npz', HERE/'training'/'data'/'ear.npz'
C = 0.003                     # 작을수록 조심스럽게 학습
STAY = 0.97                   # 2초 뒤에도 같은 귀일 가능성(귀는 자주 바뀌지 않음)
SURE = 0.8                    # 이만큼 확실할 때만 톡톡거림 규칙이 고른 귀를 바꿈

def diff(seg):
    """seg: (4초, 2) → 왼쪽 특징 − 오른쪽 특징. 둘 다 거의 무음이면 None"""
    seg = np.asarray(seg, np.float32)
    if 10*np.log10((seg.astype(np.float64)**2).mean(0).max() + 1e-12) <= -55: return None
    a, b = (wavefeat.channel(seg[:, c])[0] for c in (0, 1))
    return np.nan_to_num(a - b).astype(np.float32)

def windows(x, cache=None):
    """2초 간격 4초 창의 특징 차이. 무음 창은 모두 0(= 반반)"""
    n = max(0, len(x)//(2*SR) - 1)
    if cache is not None and cache.exists():
        D = detect.load_npy(cache)
        if D is not None and len(D) == n: return D
    D = None
    for i in range(n):
        d = diff(x[2*i*SR:(2*i + 4)*SR])
        if d is not None:
            if D is None: D = np.zeros((n, len(d)), np.float32)
            D[i] = d
    if D is None: D = np.zeros((n, 1), np.float32)
    if cache is not None: detect.save_npy(cache, D)
    return D

def proba(m, D):              # 왼쪽일 확률
    if D.shape[1] != len(m['w']): return np.full(len(D), 0.5)
    return 1/(1 + np.exp(-np.clip(np.clip(D/m['scale'], -6, 6) @ m['w'], -30, 30)))

def smooth(p):                # 앞뒤 창을 함께 보고 잠깐 튀는 판정을 없앰(앞으로·뒤로 훑기)
    if not len(p): return p
    e = np.c_[np.clip(p, .05, .95), 1 - np.clip(p, .05, .95)]**0.5      # 창이 겹치므로 약하게
    T = np.array([[STAY, 1 - STAY], [1 - STAY, STAY]])
    f, b = np.zeros_like(e), np.ones_like(e)
    f[0] = e[0]/e[0].sum()
    for i in range(1, len(e)):
        v = (f[i-1] @ T)*e[i]; f[i] = v/v.sum()
    for i in range(len(e) - 2, -1, -1):
        v = T @ (e[i+1]*b[i+1]); b[i] = v/v.sum()
    g = f*b
    return g[:, 0]/g.sum(1)

def curve(x, vec_file):
    """1초마다 '미미나메가 왼쪽 귀일 가능성'. 학습한 값이 없으면 None"""
    if not MODEL.exists(): return None
    m = dict(np.load(MODEL))
    cache = vec_file.with_name(vec_file.name.replace('.vec.npy', '.ear.npy'))
    D = windows(x, cache)
    if not len(D): return None
    p = smooth(proba(m, D))
    out, cnt = np.zeros(len(x)//SR), np.zeros(len(x)//SR)
    for i, v in enumerate(p): out[2*i:2*i + 4] += v; cnt[2*i:2*i + 4] += 1
    return np.where(cnt > 0, out/np.maximum(cnt, 1), p[-1])

def fit(X, y, w):
    """좌우를 뒤집은 짝까지 넣은 로지스틱 회귀(뉴턴법)"""
    X, y, w = np.r_[X, -X], np.r_[y, 1 - y], np.r_[w, w]
    scale = np.maximum(X.std(0), 1e-6); Z = np.clip(X/scale, -6, 6); coef = np.zeros(X.shape[1])
    loss = lambda c: C*(w*(np.logaddexp(0, Z @ c) - y*(Z @ c))).sum() + .5*c @ c
    for _ in range(100):
        p = 1/(1 + np.exp(-np.clip(Z @ coef, -30, 30)))
        g = C*Z.T @ (w*(p - y)) + coef
        H = C*(Z*(w*p*(1 - p))[:, None]).T @ Z + np.eye(len(coef))
        step = np.linalg.solve(H, g); t, now = 1.0, loss(coef)
        while loss(coef - t*step) > now and t > 1e-4: t /= 2
        coef -= t*step
        if np.abs(step).max() < 1e-6: break
    return dict(w=coef, scale=scale)

def load_data():
    if not DATA.exists(): return None, np.zeros(0), np.zeros(0), np.zeros(0, str)
    d = np.load(DATA)
    return d['X'], d['y'], d['w'], d['g']

def add(rows):
    """rows: [(묶음 이름, 창 특징 차이들(n x d), 1=왼쪽 / 0=오른쪽 / None=지움)]. 같은 이름은 새 답으로 바꿈"""
    X, y, w, g = load_data()
    for name, D, side in rows:
        keep = g != name
        if X is not None: X, y, w, g = X[keep], y[keep], w[keep], g[keep]
        if side is None: continue
        D = D[np.abs(D).sum(1) > 0]
        if not len(D): continue
        X = D if X is None or not len(X) else np.r_[X, D]
        y, w, g = np.r_[y, [side]*len(D)], np.r_[w, [1/len(D)]*len(D)], np.r_[g, [name]*len(D)]
    np.savez_compressed(DATA, X=X, y=y, w=w, g=g)

def train():
    X, y, w, g = load_data()
    if X is None or len(X) < 20: return 0
    np.savez_compressed(MODEL, **fit(X.astype(np.float64), y.astype(np.float64), w))
    return len(X)
