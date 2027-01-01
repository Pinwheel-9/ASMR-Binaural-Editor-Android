"""개선39: 48kHz 스테레오 4초 창의 파형 특징(learned.py 가 씀). 귀 순서에 상관없게 '톡톡거림이 많은 귀(A) / 적은 귀(B)'로 정렬."""
import numpy as np
SR, N, H = 48000, 2048, 512
SIZE = 237                                # features() 의 길이
W = np.hanning(N).astype(np.float32)
F = np.fft.rfftfreq(N, 1/SR)
EDGES = [20, 100, 200, 400, 800, 1500, 2500, 4000, 6000, 9000, 12000, 16000, 20000]
BANDS = [(F >= a) & (F < b) for a, b in zip(EDGES, EDGES[1:])]

def stft(y):
    return np.fft.rfft(np.lib.stride_tricks.sliding_window_view(y, N)[::H]*W, axis=1)

def onsets(y):
    """2~12kHz 5ms 포락선의 톡톡거림: 횟수/초, 크기, 간격의 고른 정도, 날카로움"""
    S = np.fft.rfft(y); f = np.fft.rfftfreq(len(y), 1/SR); S[(f < 2000) | (f > 12000)] = 0
    h = SR//200; z = np.fft.irfft(S, len(y))
    e = 10*np.log10((z[:len(z)//h*h].reshape(-1, h)**2).mean(1) + 1e-14)
    base = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(e, 10, 'reflect'), 21), 1)
    d = e - base
    out = []
    for th in (6, 9, 15):
        hit = (d > th) & (e > -75); on = np.flatnonzero(hit & ~np.r_[False, hit[:-1]])
        out.append(len(on)/(len(y)/SR))
        if th == 9:
            gap = np.diff(on)
            out += [float(np.median(gap))*.005 if len(gap) else 4.0, float(gap.std()/(gap.mean()+1e-9)) if len(gap) > 1 else 0,
                    float(np.median(d[on])) if len(on) else 0, float(np.median(e[hit])) if hit.any() else -120.0]
    q = np.percentile(e, [10, 50, 90, 99])
    return out + [q[1]-q[0], q[2]-q[1], q[3]-q[2]]

def channel(y):
    X = stft(y); P = np.abs(X)**2 + 1e-12
    tot = P.sum(1); lv = 10*np.log10(tot); loud = lv > np.percentile(lv, 95) - 30
    band = np.stack([P[:, b].sum(1) for b in BANDS], 1)
    lb = 10*np.log10(band); ratio = lb - lv[:, None]
    cen = (P*F).sum(1)/tot
    flat = np.exp(np.log(P[:, 4:680]).mean(1))/P[:, 4:680].mean(1)
    flux = np.r_[0, np.maximum(0, np.diff(lb, axis=0)).mean(1)]
    # 목소리 높이(80~500Hz 주기성): 말·신음은 높음
    A = np.fft.irfft(np.where((F < 2000) & (F > 60), P, 0), N)
    win = np.fft.irfft(np.abs(np.fft.rfft(W, N*1))**2, N)
    r = A[:, 96:600]/(A[:, :1]+1e-20)/np.maximum(win[96:600]/win[0], .2)
    voice = np.clip(r.max(1), 0, 1.5); pitch = SR/(r.argmax(1)+96)
    v = voice[loud] if loud.any() else voice
    # 포락선의 느린 흔들림(문지름 0.5~3Hz, 핥기 3~10Hz)
    env = lv - lv.mean(); E = np.abs(np.fft.rfft(env, 4096))**2; fm = np.fft.rfftfreq(4096, H/SR)
    mod = [E[(fm >= a) & (fm < b)].sum()/(E[(fm >= .25) & (fm < 30)].sum()+1e-9) for a, b in ((.25, 1.5), (1.5, 3.5), (3.5, 7), (7, 14), (14, 30))]
    k = onsets(y)
    f = [10*np.log10((y.astype(np.float64)**2).mean()+1e-12), np.percentile(lv, 90)-np.percentile(lv, 10), np.std(np.diff(lv)),
         np.median(cen[loud]), np.percentile(cen[loud], 90)-np.percentile(cen[loud], 10),
         np.median(flat[loud]), np.percentile(flat[loud], 90), flux.mean(), flux.std(),
         np.median(v), np.percentile(v, 90), (v > .6).mean(), np.median(pitch[loud]) if loud.any() else 0]
    f += list(np.median(ratio[loud], 0)) + list(np.percentile(ratio[loud], 90, 0) - np.percentile(ratio[loud], 10, 0))
    return np.array(f + mod + k, np.float64), X

def features(x):
    """x: (4초, 2) float32 48k"""
    return features_and_diff(x)[0]

def features_and_diff(x):
    """features 와 귀 판정(ear.py)의 '왼쪽 특징 − 오른쪽 특징'을 한 번의 계산으로"""
    (a, Xa), (b, Xb) = (channel(np.asarray(x[:, c], np.float32)) for c in (0, 1))
    diff = np.nan_to_num(a - b).astype(np.float32)
    K = len(a) - 12       # onsets 의 시작(횟수 th=6, 9, ...)
    if b[K+1] > a[K+1] or (b[K+1] == a[K+1] and b[0] > a[0]): a, b, Xa, Xb = b, a, Xb, Xa
    # 두 귀 사이: 한 소리(뇌 핥기)인지 따로 나는지, 새어 들림
    Pa, Pb, C = np.abs(Xa)**2, np.abs(Xb)**2, Xa*np.conj(Xb)
    coh = []
    for m in BANDS[1:11]:
        c = C[:, m]; pa, pb = Pa[:, m], Pb[:, m]
        coh.append(np.median(np.abs(c.sum(1))/np.sqrt(pa.sum(1)*pb.sum(1)+1e-20)))
        tc = np.abs(c.sum(0))**2/(pa.sum(0)*pb.sum(0)+1e-20); coh.append(float((tc*(pa.sum(0))).sum()/(pa.sum()+1e-20)))
    u, v = x[:, 0].astype(np.float64), x[:, 1].astype(np.float64); n = len(u)
    r = np.fft.irfft(np.fft.rfft(u, 2*n)*np.conj(np.fft.rfft(v, 2*n)), 2*n)
    lag = np.r_[r[-72:], r[:73]]; corr = np.abs(lag).max()/np.sqrt((u*u).sum()*(v*v).sum()+1e-20)
    ea, eb = 10*np.log10(Pa.sum(1)+1e-12), 10*np.log10(Pb.sum(1)+1e-12)
    ec = np.corrcoef(ea, eb)[0, 1]
    d = ea - eb
    st = [corr, abs(int(np.abs(lag).argmax())-72)/72, ec, a[0]-b[0], abs(a[0]-b[0]), np.median(np.abs(d)), np.std(d), (d > 6).mean(), (d < -6).mean()]
    return np.r_[a, b, a-b, (a+b)/2, st, coh].astype(np.float32), diff
