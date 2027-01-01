"""사용자가 듣고 고른 정답으로 학습한 판정. learned.json 은 학습한 값."""
import json, os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import detect, wavefeat

def spans(vec_file, name, thr):
    """vec_file: detect 가 저장한 2초 간격 4초 창의 소리 분류값(N x 527). name: 'blow'(미미후) 또는 'hand'(손만).
    6초 창의 확률이 thr 이상이면 가운데 4초를 그 소리로 본다. [(시작초, 끝초)]"""
    model = Path(__file__).resolve().parent / 'learned.json'
    if not vec_file.exists() or not model.exists(): return []
    m = json.loads(model.read_text('utf-8'))[name]
    V = np.load(vec_file).astype(np.float64)
    if len(V) < 2: return []
    X = np.sqrt((V[:-1] + V[1:]) / 2)                       # i번째 = 2i초부터 6초
    z = (X - np.array(m['mean'])) / np.array(m['scale']) @ np.array(m['coef']) + m['bias']
    p = 1 / (1 + np.exp(-z))
    out = []
    for i in np.where((p >= thr) & (V[:-1].sum(1) > 0) & (V[1:].sum(1) > 0))[0]:
        s, e = 2.0*i + 1, 2.0*i + 5
        if out and s <= out[-1][1]: out[-1] = (out[-1][0], e)
        else: out.append((s, e))
    return out


def _proba(m, F, V):
    """wave_model.npz: 파형 특징의 결정 숲과, 파형 특징+소리 분류값의 선형 판정을 반씩 섞음"""
    Ft = F.astype(np.float32)
    left, right, feat, thr, val = (m[k] for k in ('left', 'right', 'feature', 'threshold', 'value'))
    node = np.repeat(m['roots'][None, :], len(F), 0)            # (창, 나무)
    row = np.arange(len(F))[:, None]
    while True:
        inner = left[node] >= 0
        if not inner.any(): break
        go = Ft[row, np.maximum(feat[node], 0)] <= thr[node]
        node = np.where(inner, np.where(go, left[node], right[node]), node)
    a = val[node].mean(1)
    z = np.clip((np.c_[F, V] - m['mean']) / m['scale'], -6, 6) @ m['coef'].T + m['bias']
    z = np.exp(z - z.max(1, keepdims=True))
    return (a + z / z.sum(1, keepdims=True)) / 2

def multi_spans(vec_file):
    """복수 사운드(미미나메 + 아주 작고 짧은 속삭임 + 미미나메)로 보이는 [(시작초, 끝초)].
    keep_curve 가 저장한 파형 특징을 씀. 답이 모자라 학습한 값이 없으면 빈 목록"""
    model = Path(__file__).resolve().parent / 'wave_model.npz'
    cache = vec_file.with_name(vec_file.name.replace('.vec.npy', '.wave.npy'))
    if not model.exists() or not cache.exists() or not vec_file.exists(): return []
    m = dict(np.load(model))
    if 'multi_coef' not in m: return []
    V = np.sqrt(np.load(vec_file).astype(np.float64)); F = np.load(cache).astype(np.float64)
    n = min(len(V), len(F)); ok = np.isfinite(F[:n]).all(1)
    z = np.clip((np.c_[F[:n][ok], V[:n][ok]] - m['multi_mean']) / m['multi_scale'], -6, 6) @ m['multi_coef'] + m['multi_bias']
    out = []
    for i in np.flatnonzero(ok)[1 / (1 + np.exp(-z)) >= m['multi_thr']]:     # i번째 = 2i초부터 4초
        s, e = 2.0*int(i), 2.0*int(i) + 4
        if out and s <= out[-1][1]: out[-1] = (out[-1][0], e)
        else: out.append((s, e))
    return out

def class_curve(x, vec_file, sr=48000):
    """keep_curve 가 저장한 파형 특징이 있을 때, 1초마다 종류별 확률 (종류 이름들, 초 x 종류). 없으면 None.
    검토 목록의 세부 판정에만 씀"""
    model = Path(__file__).resolve().parent / 'wave_model.npz'
    cache = vec_file.with_name(vec_file.name.replace('.vec.npy', '.wave.npy'))
    if not model.exists() or not cache.exists() or not vec_file.exists(): return None
    m = dict(np.load(model))
    V = np.sqrt(np.load(vec_file).astype(np.float64)); F = np.load(cache).astype(np.float64)
    n = min(len(V), len(F)); ok = np.isfinite(F[:n]).all(1)
    p = np.zeros((n, len(m['classes'])))
    if ok.any(): p[ok] = _proba(m, F[:n][ok], V[:n][ok])
    out, cnt = np.zeros((len(x) // sr, p.shape[1])), np.zeros(len(x) // sr)
    for i in np.flatnonzero(ok):
        out[2*i:2*i + 4] += p[i]; cnt[2*i:2*i + 4] += 1
    return [str(c) for c in m['classes']], out / np.maximum(cnt, 1)[:, None]

def keep_curve(x, vec_file, sr=48000, progress=None):
    """원본(48kHz 스테레오)의 1초마다 '살릴 소리(미미나메·미미후)' 확률. 모델이나 분류값이 없으면 None"""
    model = Path(__file__).resolve().parent / 'wave_model.npz'
    if sr != wavefeat.SR or not vec_file.exists() or not model.exists(): return None
    V = np.sqrt(np.load(vec_file).astype(np.float64))
    n = min(len(V), len(x) // (2*sr) - 1)
    if n < 1: return None
    cache = vec_file.with_name(vec_file.name.replace('.vec.npy', '.wave.npy'))
    F = detect.load_npy(cache) if cache.exists() else None
    if F is None or len(F) < n:
        total = max(n, len(x) // (2*sr) - 1)                # 귀 판정(ear.py)이 쓰는 창 수
        F = np.full((total, wavefeat.SIZE), np.nan, np.float32)
        def one(i):                                         # 2초 간격 4초 창
            seg = np.asarray(x[2*i*sr:(2*i + 4)*sr], np.float32)
            if 10*np.log10((seg.astype(np.float64)**2).mean(0).max() + 1e-12) <= -55: return None
            return wavefeat.features_and_diff(seg)
        D, workers = None, max(1, min(8, os.cpu_count() or 1))
        with ThreadPoolExecutor(workers) as pool:
            for a in range(0, total, workers*8):
                if progress: progress(a/total)
                for i, r in enumerate(pool.map(one, range(a, min(total, a + workers*8))), a):
                    if r is None: continue
                    if D is None: D = np.zeros((total, len(r[1])), np.float32)
                    F[i], D[i] = r
        F = F[:n]
        detect.save_npy(cache, F)
        # 귀 판정이 같은 계산을 다시 하지 않게 함께 저장(무음 창은 0)
        detect.save_npy(vec_file.with_name(vec_file.name.replace('.vec.npy', '.ear.npy')),
                (np.zeros((total, 1), np.float32) if D is None else D)[:max(0, len(x) // (2*sr) - 1)])
    F = F[:n].astype(np.float64); ok = np.isfinite(F).all(1)
    m = dict(np.load(model))
    p = np.zeros(n)
    if ok.any():
        P = _proba(m, F[ok], V[:n][ok])
        p[ok] = P[:, [i for i, c in enumerate(m['classes']) if c in ('mimi', 'blow', 'kiss', 'multi')]].sum(1)
    out, cnt = np.zeros(len(x) // sr), np.zeros(len(x) // sr)
    for i in range(n):
        out[2*i:2*i + 4] += p[i]; cnt[2*i:2*i + 4] += 1
    last = out[cnt > 0][-1] / cnt[cnt > 0][-1]
    return np.where(cnt > 0, out / np.maximum(cnt, 1), last)
