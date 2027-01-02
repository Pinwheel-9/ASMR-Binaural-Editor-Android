"""detect → 말/중앙 제거 → 좌우 겹치기 → 인코딩. gui.py 가 호출한다."""
import argparse, contextlib, csv, gc, hashlib, json, os, random, re, shutil, struct, subprocess, sys, tempfile, time, uuid, wave, weakref, zlib
from pathlib import Path
import numpy as np
import i18n, migrate
import detect, learned, ear, ear_ranges, music, review, limits, space

HERE = Path(__file__).resolve().parent
SR = 48000
F = SR // 20                      # 50ms
D = dict(head_drop_s=0.6, hysteresis_db=6, xfade_s=3.0, blow_on=True, blow_left_first=True, blow_min_s=3, blow_merge_s=2, blow_gap_min_s=7, blow_gap_max_s=13,
         keep_long_s=120, blow_per_spot=0, blow_after_s=120, blow_first_s=10, blow_pre_s=0, blow_resume_s=3, blow_lick_fade_s=3, blow_fade_s=0.5, blow_gain_db=0, blow_seed=1, seam_guard_s=3.0, speech_rule='sound', drop_center=True, drop_center_db=10, both_corr=0.25, both_talk_pad_s=1.0, both_talk_gap_s=8, both_min_s=4, both_gap_s=5, hand_thr=0.9, blow_thr=0.7, blow_range_db=10, both_file_ratio=0.3, both_single_max=0.1, drop_center_min_s=2, fadein_s=3, min_lick_s=5, end_fade_s=81,
         trim_fade_s=3.6, hard_fade_s=7.2, tail_silence_s=5, ceiling=0.708, sample_s=240,
         pair_window=3, pair_stay=3, pair_unit_s=0,
         lick_only=True, music_on=True, blow_side_db=8, lick_clicks=4, lick_join_s=8, wave_on=True, wave_lo=0.25, wave_hi=0.5, multi_on=True, ear_on=True, out_gain_db=0,
         seam_match_db=6, seam_match_s=5, seam_fade_s=1.0,
         quiet_edges=False, quiet_edge_db=15, quiet_edge_max_s=5, quiet_in_max_s=5,
         rate_min=0, rate_max=0, rest_s=0, scene_s=25,
         tempo_lo=0, tempo_hi=100, sharp_lo=0, sharp_hi=100, long_lo=0, long_hi=100, bright_lo=0, bright_hi=100, pick_min=30,
         ear_rest_s=0, scene_fade_s=5, min_scene_s=0, min_scene_jitter_s=0, rest_jitter_s=0, music_edge_min=0, keep_quiet=False, keep_quiet_db=12, keep_quiet_max_s=60,
         swap_count=0, swap_fade_s=5, lick_alternate=False, fill_short=False, fill_xfade_s=2,
         brain_on=False, brain_move_s=5, brain_hold_s=10, brain_jitter_s=0, brain_center_s=0, brain_width=100, brain_count=0,
         keep_flow=False, flow_gap_s=5, flow_pause_s=1.0,
         flow_talk_pause=False, flow_talk_finish=False, flow_bridge_s=0)

_last = [None]
def progress(pct, msg):           # gui.py 가 '@@' 줄을 읽어 진행 막대를 움직임
    cur = (int(pct), msg)
    if cur != _last[0]: _last[0] = cur; print(f'@@{cur[0]} {msg}', flush=True)

def mmss(t):
    t = round(float(t), 1); return f'{int(t//60)}:{t%60:04.1f}'
def sec(s):
    v = 0.0
    for p in s.split(':'): v = v * 60 + float(p)
    return v
def check_ranges(P):              # 'm:ss-m:ss' 칸: 형식이 틀렸거나 끝이 시작보다 앞이면 멈춤(거꾸로 적으면 그 부분이 두 번 들어감)
    for key in ('keep_segments', 'remove_segments', 'blow_exclude', 'blow_segments',
                'keep_segments_left', 'keep_segments_right', 'remove_segments_left', 'remove_segments_right'):
        for s in P.get(key, []):
            try:
                a, b = map(sec, s.split('-'))
            except ValueError:
                a, b = 1, 0
            if a > b: sys.exit(f'지울 구간 형식을 확인해 주세요: {s}')
# 긴 음성 배열은 램에 여유가 있으면 램에, 없으면 임시 파일(np.memmap)에 둠. 값과 계산은 같음.
# 게임 등이 쓸 램은 남겨 두고, 램에 두는 만큼 디스크에 쓰는 양이 줄어듦
SPILL_DIR = None                  # main 이 out/_cache 로 정함. None 이면 지금까지처럼 메모리에
TEMP_ROOT = None                  # 임시 파일 위치(고른 곳, 없으면 저장할 폴더의 _cache). 설정이 '램'이어도 씀
SPILL_MIN = 2 << 20               # 이보다 작은 배열은 메모리에
RAM_USE = 0.3                     # 여유가 있을 때 배열에 쓰는 램 한도(전체 램의 비율)
RAM_KEEP = (3 << 30, 0.25)        # 남겨 둘 램: 3GiB 와 전체의 25% 중 큰 쪽
_held = [0]                       # 지금 램에 둔 큰 배열의 바이트
MIX = False                       # 설정이 '자동'일 때만 램과 파일을 섞어 씀

def spare(n):                     # n 바이트를 파일 대신 램에 둬도 되는지
    total, free = space.ram()
    return MIX and bool(total) and _held[0] + n <= total*RAM_USE and free - n >= max(RAM_KEEP[0], total*RAM_KEEP[1])

def held(a):                      # 배열이 없어질 때까지 한도에서 뺌
    n = a.nbytes; _held[0] += n
    weakref.finalize(a, lambda: _held.__setitem__(0, _held[0] - n))
    return a

def short_lived(path, flags):     # 윈도우: 곧 지울 파일은 램이 되면 디스크에 쓰지 않게 알림
    return os.open(path, flags | getattr(os, 'O_SHORT_LIVED', 0), 0o600)

def spill_file():                 # 닫으면 지워지는 임시 파일
    if os.name != 'nt': return tempfile.TemporaryFile(dir=SPILL_DIR, prefix='_spill_')
    flags = os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_BINARY | os.O_TEMPORARY
    return os.fdopen(short_lived(os.path.join(SPILL_DIR, f'_spill_{uuid.uuid4().hex}'), flags), 'r+b')

def big(shape):                   # np.zeros(shape, np.float32)
    n = int(np.prod(shape))*4
    if SPILL_DIR and n >= SPILL_MIN:
        if spare(n):
            try: return held(np.zeros(shape, np.float32))
            except MemoryError: pass
        try:
            with spill_file() as f:     # 다 쓰거나 프로그램이 끝나면 저절로 지워짐
                return np.asarray(np.memmap(f, np.float32, 'w+', shape=shape))
        except OSError:
            pass                  # 파일을 못 만들면(디스크 부족 등) 메모리를 씀
    return np.zeros(shape, np.float32)

def big_copy(a):                  # np.array(a, np.float32)
    out = big(a.shape); out[...] = a
    return out

def big_cat(parts):               # np.concatenate (float32)
    out, i = big((sum(map(len, parts)),) + parts[0].shape[1:]), 0
    for v in parts: out[i:i+len(v)] = v; i += len(v)
    return out

def padded(v, n):                 # v 를 n 길이로 자르거나 뒤를 무음으로 채움
    out = big((n, 2)); m = min(len(v), n); out[:m] = v[:m]
    return out

def frames(a):                    # 50ms 블록별 채널 dB
    n = len(a) // F
    if n == 0: return np.full((1, 2), -120.0)
    out = np.empty((n,) + a.shape[1:])
    for i in range(0, n, 400):    # 20초씩 한꺼번에(블록마다 detect.db 를 부르면 다시 만들기가 눈에 띄게 느림)
        v = np.asarray(a[i*F:min(n, i+400)*F], np.float64).reshape((-1, F) + a.shape[1:])
        out[i:i+len(v)] = 10*np.log10((v**2).mean(1) + 1e-12)
    return out
def quiet(a, lo, hi):             # [lo,hi) 샘플 범위에서 가장 조용한 지점
    lo, hi = max(0, int(lo)), min(len(a), int(hi))
    c = range(lo, max(lo + 1, hi - F), F)
    return min(c, key=lambda i: float((a[i:i+F] ** 2).mean()))

def scenes(x, s, e, P):           # 좌우 판정(히스테리시스)
    lv = frames(x[s:e]); d = lv[:, 0] - lv[:, 1]
    d = np.convolve(d, np.ones(10) / 10, 'same') if len(d) >= 10 else d
    state, side = 'L' if d.mean() > 0 else 'R', []
    for v in d:
        if v > P['hysteresis_db']: state = 'L'
        elif v < -P['hysteresis_db']: state = 'R'
        side.append(state)
    cuts = [0]
    for i in range(1, len(side)):
        if side[i] != side[i-1] and i * F - cuts[-1] >= SR:
            if P.get('quiet_edges'):
                lo = max(cuts[-1], i*F - 12*SR); c = gap_cut(x[s+lo:s+min(e - s, i*F + 12*SR)], i*F - lo, 3*SR//2, 3*SR//2, P)
                if c is None: continue
                c += lo
            else: c = quiet(x[s:e], i*F - 1.5*SR, i*F + 1.5*SR)
            if c - cuts[-1] >= SR and e - s - c >= SR: cuts.append(c)
    cuts.append(e - s)
    return [(s+a, s+b) for a, b in zip(cuts, cuts[1:])]

def trim_span(p):                 # 앞뒤의 빈 소리(-50dB 이하)를 뺀 범위. 소리가 없으면 None
    on = np.nonzero(frames(p).max(1) > -50)[0]
    return (max(0, on[0]-4)*F, min(len(p), (on[-1]+5)*F)) if len(on) else None

def edge_db(a):                    # 소리 나는 부분의 평균 세기(큰 쪽 귀)
    lv = frames(a).max(1); lv = lv[lv > -50]
    return float(10*np.log10(np.mean(10**(lv/10)))) if len(lv) else None

def match_edges(tail, head, z, limit):  # z=겹치거나 페이드하는 길이. 그동안은 보정을 유지하고 바깥에서 서서히 풂
    a, b = edge_db(tail[:len(tail)-z]), edge_db(head[z:])
    if a is None or b is None: return
    half = max(-limit, min(limit, a - b))/2
    ramp = lambda x, y: np.linspace(x, y, len(tail) - z, dtype=np.float32)
    gain = lambda db: np.float32(10)**(db.astype(np.float32)/20)[:, None]
    tail *= gain(np.r_[ramp(0, -half), np.full(z, -half)])
    head *= gain(np.r_[np.full(z, half), ramp(half, 0)])

def levels(a):                     # 50ms 블록 세기(dB). 두 채널이면 큰 쪽
    n = len(a)//F; v = np.empty(n)
    for i in range(0, n, 200):     # 10초씩: 긴 트랙 전체를 float64 로 한 번에 올리지 않음
        m = min(200, n - i)
        v[i:i+m] = (np.asarray(a[i*F:(i+m)*F], np.float64)**2).reshape(m, F, -1).mean(1).max(1)
    return 10*np.log10(v + 1e-14)

def quiet_len(a, P):               # 앞과 뒤에 이어지는 조용한 길이(샘플)
    lv = levels(a)
    if not (lv > -50).any(): return 0, 0
    loud = np.nonzero(lv >= np.median(lv[lv > -50]) - P['quiet_edge_db'])[0]
    return (int(loud[0])*F, int(len(lv) - 1 - loud[-1])*F) if len(loud) else (0, 0)

GAP_STEPS = ((0, 4), (3, 4), (3, 2), (5, 2))   # (조용하다고 볼 차이를 줄이는 dB, 최소 길이(50ms 칸)). 뚜렷한 틈부터 찾음

def gap_at(lv, ref, p, back, fwd, P, edge='mid'):
    """lv(50ms dB)의 p 칸에서 앞 back·뒤 fwd 칸 안의 조용한 틈을 골라 자를 칸을 돌려줌. 없으면 None
    edge: 'start'=소리가 시작하는 쪽(틈의 뒤 1.5초 안), 'end'=소리가 끝나는 쪽(틈의 앞 1.5초 안), 'mid'=p 에서 가장 가까운 곳"""
    base = P['quiet_edge_db']
    for drop, least in GAP_STEPS:
        best = None
        for x, y in detect.runs(lv < ref - max(base - drop, min(base, 8))):
            x, y = int(x), int(y)
            if y - x < least: continue
            a, b = x + 1, y - 1                          # 틈의 맨 가장자리는 피함
            if edge == 'start': a = max(a, y - 30)
            elif edge == 'end': b = min(b, x + 30)
            c = min(max(p, a), b)
            if p - back <= c <= p + fwd and (best is None or abs(c - p) < abs(best - p)): best = c
        if best is not None: return best
    return None

def gap_cut(audio, p, back, fwd, P, side=None):
    """샘플 위치 p 근처의 조용한 틈(샘플 위치). back·fwd: 앞·뒤로 처음 찾는 범위(샘플, None=끝까지, 0=그쪽은 안 봄).
    없으면 범위를 2배·4배·끝까지 넓히고, 그래도 없으면 None"""
    lv = levels(audio[:, 'LR'.index(side)] if side in ('L', 'R') else audio)
    if not (lv > -50).any(): return p
    ref, at = float(np.median(lv[lv > -50])), min(p//F, len(lv))
    for k in (1, 2, 4, None):
        reach = [len(lv) if v is None or (v and k is None) else v*(k or 1)//F for v in (back, fwd)]
        c = gap_at(lv, ref, at, *reach, P)
        if c is not None: return c*F
    return None

def quiet_edges(x, parts_, ears, hard, P, keep=(), dropped=None):
    """조각의 시작/끝을 조용한 틈으로 옮김. hard=넘어가면 안 되는 구간(초). 조각 밖으로는 quiet_edge_max_s 까지만,
    안쪽으로는 quiet_in_max_s 까지만 자름. 그 안에 틈이 없으면 그 범위에서 가장 작은 곳에서 자름(soft 에 담음).
    quiet_in_max_s=0 이면 틈이 나올 때까지 찾고, 앞뒤를 다 틈에 둘 수 없는 조각은 뺌(dropped 에 담음).
    keep(직접 남기라고 한 구간, 초)에 걸친 조각은 빼지 않고 원래 위치를 씀"""
    R, parts_ = int(P['quiet_edge_max_s']*SR), sorted(parts_)
    out, new, end, total, lost, soft = [], {}, 0, 0, [], []
    hard = [(int(s*SR), int(e*SR)) for s, e in hard]
    for n, (i, j, apart) in enumerate(parts_):
        ear = ears.get((i, j))
        lv = levels(x[i:j, 1 if ear == 'R' else 0]) if ear else np.empty(0)
        if not (lv > -50).any():
            out.append((i, j, apart)); end = j
            if ear: new[i, j] = ear
            continue
        ref = float(np.median(lv[lv > -50]))
        nxt = parts_[n+1][0] if n+1 < len(parts_) else len(x)
        lo = min(i, max([i - R, end, 0] + [e for s, e in hard if e <= i]))
        hi = max(j, min([j + R, nxt, len(x)] + [s for s, e in hard if s >= j]))
        a = levels(x[lo:hi, 1 if ear == 'R' else 0])
        at_i, at_j = min((i - lo)//F, len(a)), min((j - lo)//F, len(a))
        def find(edge):
            for k in (1, 2, 4, None):                    # 안쪽 5초 → 10 → 20 → 조각 끝까지(값은 설정의 배수)
                near, far = R//F, at_j - at_i if k is None else k*R//F
                c = (gap_at(a, ref, at_i, near, far, P, edge) if edge == 'start' else
                     gap_at(a, ref, at_j, far, near, P, edge))
                if c is not None: return lo + c*F
        ni, nj = find('start'), find('end')
        total += 2
        most = min(int(P.get('quiet_in_max_s', 5)*SR), (j - i)//2)      # 안쪽으로 잘라낼 수 있는 한도
        if most > 0:
            c = 1 if ear == 'R' else 0; one = x[:, c:c+1]     # 복사하지 않고 한 귀만 봄(x[:, [c]] 는 원본 전체를 램에 복사함)
            if ni is None or ni - i > most: ni = quiet(one, i, i + most); soft.append(ni)
            if nj is None or j - nj > most: nj = quiet(one, j - most, j); soft.append(nj)
        if ni is None or nj is None or nj - ni < SR:
            if not any(i < b*SR and j > a_*SR for a_, b in keep):
                lost.append((i, j, ear)); end = j
                continue
            ni = i if ni is None else ni; nj = j if nj is None else nj
            if nj - ni < SR: ni, nj = i, j
        out.append((ni, nj, apart)); new[ni, nj] = ear; end = nj
    print(f'조각 {total//2}개의 시작·끝을 조용한 틈에 맞춤')
    if soft:
        print(f"{P.get('quiet_in_max_s', 5):g}초 안에 틈이 없어 가장 작은 곳에서 자른 경계 {len(soft)}곳: "
              + ', '.join(mmss(v/SR) for v in soft))
    long_ = [(i, j, ear) for i, j, ear in lost if j - i > P['min_lick_s']*SR]
    if long_:
        print(f'조용한 틈이 없어 자르지 못해 뺀 조각 {len(long_)}개 {sum(j - i for i, j, _ in long_)/SR:.0f}초: '
              + ', '.join(f'{mmss(i/SR)}-{mmss(j/SR)}({ear})' for i, j, ear in long_))
    if dropped is not None: dropped += lost
    return out, new

FLOW_FADE_OUT, FLOW_FADE_IN = 3.0, 1.5   # 초: 원본 템포에서 잘린 자리 앞·뒤의 페이드

def join(parts, P, trim=True, seams=None, places=None, smooth=False, xfades=None):
    # xfade_s > 0: 등전력 크로스페이드, 0: 맞붙임, < 0: 그만큼 사이를 띄움. seams=이음새 위치, places=각 조각 0번 샘플의 결과 위치
    n = int(P['xfade_s'] * SR)
    out = big((sum(map(len, parts)) + max(0, -n)*len(parts), 2)); pos = 0; last = 0
    hush = 0                        # 바로 앞 조각 끝의 조용한 길이
    for i, p in enumerate(parts):
        loop = xfades[i] if xfades else 0
        if trim:
            span = trim_span(p)
            if span is None:               # 소리가 전혀 없는 조각은 넣지 않음
                if places is not None: places.append(None)
                continue
            p = p[span[0]:span[1]]
        n_ = max(n, int(loop*SR)) if loop else n
        k = min(n_, pos, len(p)//2, last//2) if n_ > 0 else n_ if trim and pos else 0
        p = big_copy(p)
        q = quiet_len(p, P) if smooth and P.get('quiet_edges') else None
        if q and k > 0 and not loop and not P.get('flow_cross'): k = min(k, max(SR//5, min(hush, q[0])))
        f = min(int(P.get('seam_fade_s', 1.0)*SR), last//2, len(p)//2) if k <= 0 and trim and pos else 0
        z = k if k > 0 else f
        ft, fh = (min(f, max(SR//5, hush)), min(f, max(SR//5, q[0]))) if q else (f, f)
        if q: hush = q[1]
        if k < 0:                    # 사이를 띄우는 자리는 소리 도중이어도 갑자기 끝난 것처럼 들리지 않게 길게 서서히
            ft, fh = (min(int(v*SR), last//2, len(p)//2) for v in (FLOW_FADE_OUT, FLOW_FADE_IN))
        if smooth and pos and P.get('seam_match_db', 0):     # 겹치든 안 겹치든 보정
            m = min(int(P['seam_match_s']*SR), last//2 - z, len(p)//2 - z)
            if m > 0: match_edges(out[pos-z-m:pos], p[:z+m], z, P['seam_match_db'])
        if k > 0:
            t = np.linspace(0, np.pi/2, k, dtype=np.float32)[:, None]
            out[pos-k:pos] *= np.cos(t); p[:k] *= np.sin(t)
        elif f:                            # 안 겹칠 때: 앞은 서서히 작아지고 뒤는 서서히 커짐
            ramp = lambda m: np.sin(np.linspace(0, np.pi/2, m, dtype=np.float32))[:, None]
            out[pos-ft:pos] *= ramp(ft)[::-1]; p[:fh] *= ramp(fh)
        if pos and seams is not None: seams.append(pos - k)
        if places is not None: places.append(pos - k - (span[0] if trim else 0))
        out[pos-k:pos-k+len(p)] += p; pos += len(p) - k; last = len(p)
    return out[:pos]

def squeeze(a, P, t0=0.0, log=None, least=2.0, left=0.5):   # least 초 이상 무음은 left 초(앞뒤 절반씩)만. log 에 (원본시작, 원본끝)
    quietf = frames(a).max(1) < -50
    # 크로스페이드로 겹치는 길이의 절반을 양쪽에 더 남겨야 결과 무음이 정확히 0.5초가 됨
    P = dict(P, xfade_s=0.2)     # 무음 줄이기는 짧게 겹침(긴 겹침은 구절 사이에만)
    m = int(left*SR)//2 + int(P['xfade_s'] * SR)//2
    drop = [(i*F + m, j*F - m) for i, j in detect.runs(quietf) if j - i >= least*SR/F and (j - i)*F > 2*m]
    if not drop: return a
    pts = [0] + [v for r in drop for v in r] + [len(a)]
    if log is not None: log += [(t0 + s/SR, t0 + e/SR) for s, e in drop]
    return join([a[pts[i]:pts[i+1]] for i in range(0, len(pts), 2)], P, trim=False)

def stitch(seq, P, seams=None):   # 원본에서 바로 이어져 있던 구절은 자르지 않은 것처럼 그대로 붙임
    groups, prev = [], None
    for q in seq:
        if prev is not None and contiguous(prev, q): groups[-1].append(q)
        else: groups.append([q])
        prev = q
    places, at = [], []
    out = join([g[0]['audio'] if len(g) == 1 else big_cat([q['audio'] for q in g]) for g in groups],
               P, seams=seams, places=places, smooth=True, xfades=[float(P.get('fill_xfade_s', 2)) if g[0].get('loop') else 0 for g in groups])
    for g, start in zip(groups, places):      # 구절별 결과 위치(초)
        for q in g:
            at.append(None if start is None else max(0, start)/SR)
            if start is not None: start += len(q['audio'])
    return out, at

def contiguous(a, b): return a['uid'] == b['uid'] and a['e0'] == b['s0']

def origin(piece, n):             # 구절 안의 샘플 위치 → 원본 시각(줄인 무음 길이를 되돌림)
    t = piece['t'] + n/SR
    for s, e in piece.get('cuts', ()):
        if t > s: t += e - s
    return t

def phrases(piece):               # 8~30초 구절
    a, side = piece['audio'], piece['side']
    if piece.get('long'): return [dict(piece, t_end=origin(piece, len(a)), s0=0, e0=len(a))]   # 긴 핥기는 통째로
    lv = frames(a)[:, 0 if side == 'L' else 1]
    out, start = [], 0
    for i, j in detect.runs(lv < lv.mean() - 12):
        c = (i + j) // 2 * F
        if j - i >= 4 and c - start >= 8*SR and len(a) - c >= 8*SR:
            out.append((start, c)); start = c
    out.append((start, len(a)))
    return [dict(piece, audio=a[s:e], t=origin(piece, s), t_end=origin(piece, e), s0=s, e0=e) for s, e in out]

def feature(p):
    lv = frames(p['audio'])[:, 0 if p['side'] == 'L' else 1]; lv = lv[lv > -50]
    if len(lv) < 3: return -50.0, 0.1
    d = lv - np.convolve(lv, np.ones(20)/20, 'same')[:len(lv)]
    peaks = ((d[1:-1] > 0) & (d[1:-1] > d[:-2]) & (d[1:-1] >= d[2:])).sum()
    return float(lv.mean()), max(0.1, peaks / (len(lv) / 20))

def pair(L, R, P):
    L, R = list(L), list(R); ol, orr, log, over = [], [], [], 0
    while L and R:
        best = None
        for limit in (300, 1e12):
            for i, a in enumerate(L[:40]):
                for j, b in enumerate(R[:40]):
                    gap = abs(a['t'] - b['t'])
                    if gap > limit: continue
                    la, lb = len(a['audio']), len(b['audio'])
                    cost = (abs(a['f'][0]-b['f'][0]) + abs(a['f'][1]-b['f'][1])/max(a['f'][1], b['f'][1])*10
                            + abs(la-lb)/max(la, lb)*10 + gap/60*0.5)
                    if best is None or cost < best[0]: best = (cost, i, j, gap)
            if best: break
        _, i, j, gap = best; over += gap > 300
        a, b = L.pop(i), R.pop(j)
        n = min(len(a['audio']), len(b['audio']))
        long = a if len(a['audio']) > n else b
        cut_at = n
        if len(long['audio']) > n:
            if P.get('quiet_edges'):
                c = gap_cut(long['audio'], n, 4*SR, 4*SR, P, long.get('side'))
                cut_at = c if c and c >= SR else len(long['audio'])
            else: n = cut_at = quiet(long['audio'], n - 4*SR, n) or n
        for p, pool, idx, out in ((a, L, i, ol), (b, R, j, orr)):
            m = cut_at if P.get('quiet_edges') and p is long else n
            out.append(p['audio'][:m]); rest = p['audio'][m:]
            if len(rest) < SR//2: continue
            if len(rest) < 8*SR and pool:      # 남은 조각은 다음 구절 앞에 붙임
                k = min(idx, len(pool)-1)
                pool[k] = dict(pool[k], audio=join([rest, pool[k]['audio']], P))
            else:
                q = dict(p, audio=rest, t=p['t'] + m/SR); q['f'] = feature(q); pool.insert(idx, q)
        log.append((a['t'], b['t'], n/SR))
    wrap = lambda seq: [dict(audio=v, uid=object(), s0=0, e0=len(v)) for v in seq]
    return wrap(ol + [p['audio'] for p in L]), wrap(orr + [p['audio'] for p in R]), log, over

def pair_near(L, R, P):
    """가까운 구절끼리만 짝짓기. 구절을 자르지 않고, 뒤처진 귀에 앞의 pair_window 개 중
    반대쪽에서 같은 시간에 들리는 구절과 가장 비슷한 것을 이어 붙인다."""
    W = max(1, int(P.get('pair_window', 3)))
    pool, done, pos, skip = [list(L), list(R)], [[], []], [0, 0], [0, 0]
    log, over = [], 0
    stay = float(P.get('pair_stay', 3))   # 바로 다음 구절이 아니면 붙는 벌점(dB 상당)
    order = {id(q): i for p in pool for i, q in enumerate(p)}
    last = [-1, -1]
    xf, guard = int(P['xfade_s']*SR), int(float(P.get('seam_guard_s', 1.0))*SR)
    prev = [None, None]; plen = [0, 0]; ends = [[], []]       # 각 귀에서 구절이 끝나는 위치(= 다음 이음새 자리)
    hushed = {}
    def hush(c):                  # join 과 같은 방식으로 잰 앞뒤 조용한 길이
        if id(c) not in hushed:
            span = trim_span(c['audio'])
            hushed[id(c)] = quiet_len(c['audio'][span[0]:span[1]], P) if span else (0, 0)
        return hushed[id(c)]
    def placed(s, c):             # join 이 만들 실제 (시작, 길이, 새 이음새인지)
        if prev[s] is not None and contiguous(prev[s], c): return pos[s], len(c['audio']), False
        span = trim_span(c['audio'])
        if span is None: return pos[s], 0, False
        k = min(xf, pos[s], (span[1]-span[0])//2, plen[s]//2) if xf > 0 else xf if pos[s] else 0
        if k > 0 and P.get('quiet_edges') and prev[s] is not None: k = min(k, max(SR//5, min(hush(prev[s])[1], hush(c)[0])))
        return pos[s] - k, span[1] - span[0], pos[s] > 0
    def clash(s, c):              # 이 구절을 고르면 그 끝이 반대쪽 구절 끝과 같은 순간이 되는지
        at, ln, _ = placed(s, c)
        return bool(guard) and any(abs(at + ln - max(xf, 0) - v) < guard for v in ends[1-s])
    while pool[0] or pool[1]:
        s = min((i for i in (0, 1) if pool[i]), key=lambda i: (pos[i], i))
        def near(c):              # 겹치게 될 반대쪽 구절들
            a, b = pos[s], pos[s] + len(c['audio'])
            return [(min(b, en) - max(a, st), q) for st, en, q in done[1-s] if min(b, en) > max(a, st)]
        def cost(c):
            n = near(c)
            v = sum(ov * (abs(c['f'][0]-q['f'][0]) + abs(c['f'][1]-q['f'][1])/max(c['f'][1], q['f'][1])*10
                          + abs(c['t']-q['t'])/60*0.5) for ov, q in n) / sum(ov for ov, q in n) if n else 0
            return v + (stay if clash(s, c) else 0)       # 반대쪽 이음새와 같은 순간이면 벌점
        # 앞 구절이 계속 밀리면 먼저 씀(원래 순서에서 멀어지지 않게)
        k = 0 if skip[s] >= W-1 else min(range(min(W, len(pool[s]))), key=lambda i: (
            cost(pool[s][i]) + (stay if order[id(pool[s][i])] != last[s] + 1 else 0), i))
        skip[s] = skip[s] + 1 if k else 0
        c = pool[s].pop(k); n = near(c); last[s] = order[id(c)]
        if n:
            q = max(n, key=lambda v: v[0])[1]
            l, r = (c, q) if s == 0 else (q, c)
            log.append((l['t'], r['t'], len(c['audio'])/SR)); over += abs(l['t'] - r['t']) > 300
        at, ln, new = placed(s, c)
        if ln: prev[s] = c; plen[s] = ln; ends[s].append(at + ln - max(xf, 0))
        done[s].append((at, at + ln, c)); pos[s] = at + ln
    return [q for _, _, q in done[0]], [q for _, _, q in done[1]], log, over

def wave_shape(p):              # 파형의 모양: (음량 dB, 초당 핥는 횟수, 높은 소리의 비율 dB)
    x = p['audio'][:, 'LR'.index(p['side'])]
    times, on = strokes(x)
    lv = frames(p['audio'])[:, 'LR'.index(p['side'])]; lv = lv[lv > -50]
    spec = np.zeros(1025)
    for i in range(0, max(1, len(x) - 2048), 2048):
        v = x[i:i+2048]; spec += np.abs(np.fft.rfft(v*np.hanning(len(v)), 2048))**2
    cut = int(4000*2048/SR)
    return (float(lv.mean()) if len(lv) else -50.0, len(times)/max(1.0, on.sum()*0.01),
            float(10*np.log10((spec[cut:].sum() + 1e-12)/(spec[:cut].sum() + 1e-12))))

def pair_units(seq, P):          # 원본에서 이어지는 구절을 pair_unit_s 이상이 되게 묶음(통째로 두던 긴 핥기도 나눔)
    need, out = P['pair_unit_s']*SR, []
    for p in seq:
        for q in phrases(dict(p, long=False)):
            q = dict(q, long=False, s0=q['s0'] + p.get('base', 0), e0=q['e0'] + p.get('base', 0))
            if out and len(out[-1]['audio']) < need and contiguous(out[-1], q):
                out[-1] = dict(out[-1], audio=big_cat([out[-1]['audio'], q['audio']]), e0=q['e0'], t_end=q['t_end'])
            else: out.append(q)
    return out

def pair_similar(L, R, P):
    """양쪽 귀에 같은 때 비슷한 파형이 나오게 맞춤. 모든 조각을 비슷한 것끼리 이어지게 한 줄로 세운 뒤,
    줄의 순서대로 뒤처진 귀에 하나씩 줌(그 귀의 조각이 아니면 좌우를 뒤집음). 그래서 같은 때 두 귀에는
    줄에서 이웃한 조각이 남. 좌우 이음새가 seam_guard_s 안에 몰리지 않는 조각을 가까운 순서에서 먼저 고름."""
    every = list(L) + list(R)
    if not every: return [], [], [], 0
    shape = np.array([wave_shape(q) for q in every])
    shape = (shape - shape.mean(0))/np.maximum(shape.std(0), [1.0, 0.2, 1.0])
    left, chain = set(range(len(every))), [int(np.argmin(shape.sum(1)))]     # 가장 느리고 작고 먹먹한 것부터
    left.remove(chain[0])
    while left:
        k = min(left, key=lambda i: (float(np.abs(shape[i] - shape[chain[-1]]).mean()), i))
        chain.append(k); left.remove(k)
    done, pos, seams, log, over = [[], []], [0, 0], [[], []], [], 0
    guard, xf = int(float(P.get('seam_guard_s', 0))*SR), max(0, int(P['xfade_s']*SR))
    while chain:
        s = min((0, 1), key=lambda i: (pos[i], i))
        def room(k):              # 이 조각을 붙였을 때 반대쪽 이음새와 가장 가까운 거리
            end = pos[s] + len(every[chain[k]]['audio']) - xf
            return min([abs(end - v) for v in seams[1-s]] + [guard])
        near = range(min(6, len(chain)))
        k = next((i for i in near if room(i) >= guard), None)
        if k is None: k = max(near, key=lambda i: (room(i), -i))
        c = every[chain.pop(k)]
        if c['side'] != 'LR'[s]:
            c = dict(c, side='LR'[s], audio=c['audio'][:, ::-1], swapped=not c.get('swapped'), uid=(c['uid'], 'flip'))
        joined = done[s] and contiguous(done[s][-1][2], c)
        if joined: seams[s] = seams[s][:-1]
        at = pos[s] - (xf if done[s] and not joined else 0)
        other = [(min(at + len(c['audio']), en) - max(at, st), q) for st, en, q in done[1-s] if min(at + len(c['audio']), en) > max(at, st)]
        if other:
            q = max(other, key=lambda v: v[0])[1]; l, r = (c, q) if s == 0 else (q, c)
            log.append((l['t'], r['t'], len(c['audio'])/SR)); over += abs(l['t'] - r['t']) > 300
        pos[s] = at + len(c['audio']); done[s].append((at, pos[s], c)); seams[s].append(pos[s] - xf)
    return [q for _, _, q in done[0]], [q for _, _, q in done[1]], log, over

def level(pieces):                # 소리가 나는 부분의 평균 음량(dB). 무음은 빼고 귀 쪽 채널만
    lv = np.concatenate([frames(p['audio'])[:, 0 if p['side'] == 'L' else 1] for p in pieces])
    lv = lv[lv > -50]
    return float(10*np.log10(np.mean(10**(lv/10)))) if len(lv) else -50.0

def match_level(pieces):          # 좌우 CV 평균 음량을 두 값의 중앙으로 맞춤
    group = {s: [p for p in pieces if p['side'] == s] for s in 'LR'}
    if not all(group.values()): return
    before = {s: level(group[s]) for s in 'LR'}
    target = (before['L'] + before['R']) / 2
    for s in 'LR':
        g = np.float32(10**((target - before[s])/20))
        for p in group[s]: p['audio'] = np.multiply(p['audio'], g, out=big(p['audio'].shape))
    print(f"CV 평균 음량  왼쪽 {before['L']:.1f}dB ({target-before['L']:+.1f}) / 오른쪽 {before['R']:.1f}dB ({target-before['R']:+.1f})")

def strokes(x, detail=None):     # 한 번 핥을 때마다 소리가 솟는 시각(초)과 소리가 나는 10ms 칸. x 는 한쪽 귀
    N, H = 1024, SR//100
    if len(x) < N + 2*H: return np.zeros(0), np.zeros(0, bool)
    edge = np.unique((np.geomspace(200, 12000, 25)*N/SR).astype(int))
    view = np.lib.stride_tricks.sliding_window_view(x, N)[::H]
    win = np.hanning(N).astype(np.float32)
    band = np.concatenate([10*np.log10(np.add.reduceat(np.abs(np.fft.rfft(view[i:i+3000]*win, axis=1))[:, :edge[-1]]**2,
                           edge[:-1], axis=1)/N**2 + 1e-12) for i in range(0, len(view), 3000)])   # 나눠서(메모리)
    loud = band.max(1); top = np.percentile(loud, 95); on = loud > max(-85, top - 30)
    on = np.convolve(on, np.ones(101), 'same') > 0          # 핥는 사이의 짧은 틈(0.5초 안)은 시간에 넣음
    if detail is not None:       # 핥는 방식을 잴 때 쓰는 10ms 마다의 전체·높은 소리(4kHz 이상) 크기
        power = 10**(band/10)
        detail['all'] = power.sum(1); detail['high'] = power[:, edge[:-1]*SR/N >= 4000].sum(1)
    band = np.maximum(band, max(-85, top - 45))
    d = np.r_[0, 0, np.maximum(0, band[2:] - band[:-2]).mean(1)]          # 대역마다 새로 커진 만큼
    d = np.convolve(d, [.25, .5, .25], 'same')
    if detail is not None: detail['rise'] = d
    around = lambda k: np.lib.stride_tricks.sliding_window_view(np.pad(d, k, mode='edge'), 2*k+1)
    at = np.nonzero((d >= around(6).max(1)) & (d > np.median(around(50), 1)*1.6 + 0.6))[0]
    if len(at):                  # 주변 3초의 큰 솟음에 비해 아주 작은 것은 세지 않음
        at = np.array([j for j in at if d[j] >= 0.35*np.percentile(d[at[(at >= j-300) & (at <= j+300)]], 85)], int)
    if len(at): at = at[np.r_[True, np.diff(at) > 10]]
    return at*0.01, on

def tempo(p, half=3):            # 1초마다의 (앞뒤 3초 안에서 초당 핥는 횟수). 핥는 소리가 아니면(숨·정적) nan
    a = p['audio']
    x = a.mean(1) if p['side'] == 'B' else a[:, 'LR'.index(p['side'])]
    hit, on = strokes(np.asarray(x, np.float32))
    n = int(np.ceil(len(a)/SR)); out = np.full(n, np.nan)
    for i in range(n):
        lo, hi = max(0, i + .5 - half), min(len(a)/SR, i + .5 + half)
        live = on[int(lo*100):int(hi*100)].sum()*0.01
        k = np.searchsorted(hit, hi) - np.searchsorted(hit, lo)
        if live >= 0.3*(hi - lo) and k >= 0.6*live: out[i] = k/live
    return out

SHAPES = (('tempo', '빠르기'), ('sharp', '또렷함'), ('long', '이어짐'), ('bright', '높은 소리'))

def shaped(P):                   # 순위 조건을 건 '핥는 방식' 항목
    return [k for k, _ in SHAPES if P[k+'_lo'] > 0 or P[k+'_hi'] < 100]

def measures(p, half=3):         # 1초마다의 (앞뒤 3초) 빠르기·또렷함·이어짐·높은 소리. 핥는 소리가 아니면 nan
    a = p['audio']
    x = a.mean(1) if p['side'] == 'B' else a[:, 'LR'.index(p['side'])]
    rate = tempo(p, half); v = {k: np.full(len(rate), np.nan) for k, _ in SHAPES}; v['tempo'] = rate
    if np.isnan(rate).all(): return v
    info = {}; hit, on = strokes(np.asarray(x, np.float32), info)
    level = 10*np.log10(info['all'] + 1e-12); at = np.round(hit*100).astype(int)
    for i in np.nonzero(~np.isnan(rate))[0]:
        lo, hi = max(0, int((i + .5 - half)*100)), min(len(level), int((i + .5 + half)*100))
        live = on[lo:hi]; l = level[lo:hi][live]; h = at[(at >= lo) & (at < hi)]
        if not len(l) or not len(h): continue
        v['sharp'][i] = np.median(info['rise'][h])                 # 소리가 솟는 정도(톡톡·쪽쪽)
        v['long'][i] = np.mean(l >= np.percentile(l, 90) - 10)     # 큰 소리가 이어지는 비율(길게 쓸기)
        v['bright'][i] = info['high'][lo:hi][live].sum() / (info['all'][lo:hi][live].sum() + 1e-20)
    return v

def cut_scenes(piece, lo=8, hi=16, P=None):   # 고르기 좋게 8~16초 장면으로. 조용한 틈에서 자름(틈이 없으면 더 길게 둠)
    a = piece['audio']; lv = np.convolve(frames(a).max(1), np.ones(5)/5, 'same')
    cuts = [0]
    while len(a) - cuts[-1] > hi*SR:
        i = (cuts[-1] + lo*SR) // F; j = max(i + 1, min(cuts[-1] + hi*SR, len(a) - lo*SR) // F)
        best = (i + int(np.argmin(lv[i:j]))) * F
        if P and P.get('quiet_edges'):
            side = piece.get('side')
            c = gap_cut(a[:j*F], best, best - i*F, j*F - best, P, side)
            if c is None or c <= cuts[-1] + lo*SR//2:        # 이 범위에 틈이 없으면 더 뒤에서
                c = gap_cut(a, j*F, 0, 4*SR, P, side)
            if c is None or c <= cuts[-1] or len(a) - c < SR: break
            best = c
        cuts.append(best)
    out = []
    for s, e in zip(cuts, cuts[1:] + [len(a)]):
        q = dict(piece, audio=a[s:e], t=origin(piece, s), base=piece.get('base', 0) + s, long=False)
        q['cuts'] = [(x, y) for x, y in piece.get('cuts', ()) if origin(piece, s) <= x < origin(piece, e)]
        out.append(q)
    return out

def regions(v, lo, hi, gap=3, least=8, quiet=False):   # 1초별 빠르기에서 조건에 맞는 이어진 구간(초)
    ok = (v >= lo) & (v <= hi)
    hit = ok.copy()
    if quiet: ok = ok | np.isnan(v)      # 조용한 곳(빠르기를 잴 수 없는 곳)은 구간을 끊지 않음
    runs = []
    for i in np.nonzero(ok)[0]:
        if runs and i - runs[-1][1] <= gap: runs[-1][1] = i + 1
        else: runs.append([i, i + 1])
    return [(s, e) for s, e in runs if e - s >= min(least, len(v)) and (not quiet or hit[s:e].sum() >= min(4, len(v)))]

FLOW_PAUSE, FLOW_BOUT, FLOW_SKIP, FLOW_BRIDGE, FLOW_RUN, FLOW_CHUNK = 2.5, 10, 8, 20, 15, 8
# 초: 핥기를 멈춘 것으로 보는 틈, 덩어리 최소, 지운 소리·좌우 전환을 건너도 같은 핥기로 보는 틈, 사이에 끼면 살리는 길이, 남는 최소 길이, 지운 곳 사이에 낀 토막의 최소 길이

def bouts(p):                    # 원본 템포: CV 가 핥기를 멈춘 곳(FLOW_PAUSE 초 넘게 핥는 소리가 없음)에서만 나눈 (시작, 끝, 첫 핥기, 마지막 핥기) 샘플
    a = p['audio']
    x = a.mean(1) if p['side'] == 'B' else a[:, 'LR'.index(p['side'])]
    hit, _ = strokes(np.asarray(x, np.float32))
    cuts = [0]
    for s, e in zip(hit[:-1], hit[1:]):
        if e - s <= FLOW_PAUSE: continue
        c = quiet(a, int((s + 0.5)*SR), int((e - 0.3)*SR))
        if c - cuts[-1] >= FLOW_BOUT*SR and len(a) - c >= FLOW_BOUT*SR: cuts.append(c)
    out = []
    for s, e in zip(cuts, cuts[1:] + [len(a)]):
        h = hit[(hit*SR >= s) & (hit*SR < e)]
        out.append((s, e, int(h[0]*SR) if len(h) else None, int(h[-1]*SR) if len(h) else None))
    return out

def flow_pick(pieces, P, lo, hi):    # 원본 템포의 빠르기·방식 고르기: 핥기를 멈추기 전까지를 통째로 고름(핥는 도중에는 자르지 않음)
    use = shaped(P); hi = hi or 99.0
    items = []                       # 덩어리: 조각, 시작, 끝, 1초별 값
    for side in 'LRB':
        g = [p for p in pieces if p['side'] == side]
        if not g: continue
        ms = [measures(p) if use else {'tempo': tempo(p)} for p in g]
        pool = {k: np.sort(v[~np.isnan(v)]) for k in use for v in [np.concatenate([m[k] for m in ms])]}
        for p, m in zip(g, ms):
            rank = {k: np.where(np.isnan(m[k]), np.nan, np.searchsorted(pool[k], m[k])*100/max(1, len(pool[k]) - 1)) for k in use}
            for s, e, first, last in bouts(p):
                i = slice(s//SR, max(s//SR + 1, int(np.ceil(e/SR))))
                live = ~np.isnan(m['tempo'][i])
                items.append(dict(p=p, s=s, e=e, first=first, last=last, on=False,
                                  v=dict({'tempo': m['tempo'][i][live]}, **{'rank_' + k: rank[k][i][live] for k in use})))
    at = lambda it, k: it['p'].get('base', 0) + it[k]
    items.sort(key=lambda it: (str(id(it['p']['uid'])), at(it, 's')))
    chains, heard = [], None         # 핥기 한 번: 짧게 지운 소리나 좌우 전환으로 나뉜 것은 한 묶음
    for it in items:
        q = chains[-1][-1] if chains else None
        if (q and q['p'] is not it['p'] and q['p']['uid'] == it['p']['uid'] and heard is not None
                and (at(it, 'first') if it['first'] is not None else at(it, 's')) - heard <= FLOW_SKIP*SR):
            chains[-1].append(it)
        else:
            chains.append([it]); heard = None
        if it['last'] is not None: heard = at(it, 'last')
    stats = []
    for c in chains:
        v = {k: np.concatenate([it['v'][k] for it in c]) for k in c[0]['v']}
        stats.append(None if len(v['tempo']) < 4 else {k: np.median(x) for k, x in v.items()})
    size = lambda v: sum(it['e'] - it['s'] for it in v)
    wanted = lambda c: any(it['p'].get('wanted') for it in c)
    total = sum(len(p['audio']) for p in pieces)
    need = total*min(100, P['pick_min'])/100 if use else min(120*SR, 0.15*total)
    a, b, wide = lo, hi, 0
    while True:                      # 조건에 맞는 핥기가 너무 적으면 조금씩 넓힘
        on = [wanted(c) or (v is not None and a <= v['tempo'] <= b
              and all(P[k+'_lo'] - wide <= v['rank_' + k] <= P[k+'_hi'] + wide for k in use)) for c, v in zip(chains, stats)]
        if sum(size(c) for c, y in zip(chains, on) if y) >= need or (a <= 0 and b >= 99 and (not use or wide >= 100)): break
        a, b = max(0, a - 0.25), min(99, b + 0.25) if b < 20 else 99
        wide += 5
    if use and wide: print(f"주의: 양쪽 귀에는 원하는 방식인 곳이 적어 순위 범위를 {wide:g}씩 넓힘")
    if (a, b) != (lo, hi) and (lo > 0 or hi < 99):
        print("주의: 양쪽 귀에는 원하는 빠르기인 곳이 적어 범위를 넓힘: "
              + (f"초당 {b:g}번 이하" if lo <= 0 else f"초당 {a:g}번 이상" if hi >= 99 else f"초당 {a:g}~{b:g}번"))
    near = lambda x, y: x[-1]['p']['uid'] == y[0]['p']['uid'] and at(y[0], 's') - at(x[-1], 'e') <= FLOW_SKIP*SR
    picked = [n for n, y in enumerate(on) if y]
    for i, j in zip(picked, picked[1:]):         # 고른 곳 사이의 짧은 핥기는 살려서 끊지 않음
        if sum(size(c) for c in chains[i+1:j]) <= FLOW_BRIDGE*SR and all(near(chains[n], chains[n+1]) for n in range(i, j)):
            on[i+1:j] = [True]*(j - i - 1)
    runs = []                        # 원본에서 이어지는 고른 핥기
    for n, c in enumerate(chains):
        if not on[n]: continue
        if runs and n and on[n-1] and near(chains[n-1], c): runs[-1] += c
        else: runs.append(list(c))
    out = []
    for run in runs:
        if size(run) < FLOW_RUN*SR and not wanted(run): continue
        merged = []
        for it in run:
            if merged and merged[-1][0] is it['p']: merged[-1][2] = it['e']
            else: merged.append([it['p'], it['s'], it['e']])
        bits = []                    # 지운 곳 사이에 낀 아주 짧은 토막은 빼서, 틈이 잇달아 생기지 않게
        for p, i, j in merged:
            i_ = p.get('base', 0) + i
            if bits and bits[-1][-1][0]['uid'] == p['uid'] and bits[-1][-1][0].get('base', 0) + bits[-1][-1][2] == i_: bits[-1].append((p, i, j))
            else: bits.append([(p, i, j)])
        for p, i, j in (v for bit in bits if wanted(run) or sum(e - s for _, s, e in bit) >= FLOW_CHUNK*SR for v in bit):
            q = dict(p, audio=p['audio'][i:j], t=origin(p, i), base=p.get('base', 0) + i, long=p.get('long') and i == 0 and j == len(p['audio']))
            q['cuts'] = [(x, y) for x, y in p.get('cuts', ()) if origin(p, i) <= x < origin(p, j)]
            out.append(q)
    for side, name in (('L', '왼쪽'), ('R', '오른쪽'), ('B', '양쪽')):
        total = sum(len(p['audio']) for p in pieces if p['side'] == side)
        if not total: continue
        v = np.concatenate([tempo(p) for p in pieces if p['side'] == side]); v = v[~np.isnan(v)]
        med = np.median(v) if len(v) else 0
        kept = sum(len(p['audio']) for p in out if p['side'] == side)
        print(f"{name} 귀: {mmss(total/SR)} 중 {mmss(kept/SR)} 남김 (이 녹음의 보통 빠르기 초당 {med:.1f}번)")
    return sorted(out, key=lambda p: (p['side'], p['t']))

def pick_regions(pieces, P):     # 빠르기(rate_min~max)와 핥는 방식 순위가 맞는 곳을 장면 안에서 구간으로 남김. 속도는 바꾸지 않음
    lo, hi = float(P['rate_min']), float(P['rate_max'])
    use = shaped(P)
    if lo <= 0 and hi <= 0 and not use: return list(pieces)
    if P.get('keep_flow'): return flow_pick(pieces, P, lo, hi)
    hi = hi or 99.0
    out = []
    for side, name in (('L', '왼쪽'), ('R', '오른쪽'), ('B', '양쪽')):
        g = [p for p in pieces if p['side'] == side]
        if not g: continue
        ms = [measures(p) if use else {'tempo': tempo(p)} for p in g]
        vs = [m['tempo'] for m in ms]
        all_ = np.concatenate(vs); all_ = all_[~np.isnan(all_)]
        total = sum(len(p['audio']) for p in g)/SR
        pool = {k: np.sort(v[~np.isnan(v)]) for k in use for v in [np.concatenate([m[k] for m in ms])]}
        rank = [{k: np.where(np.isnan(m[k]), np.nan, np.searchsorted(pool[k], m[k])*100/max(1, len(pool[k]) - 1))
                 for k in use} for m in ms]          # 이 음원의 이 귀 안에서 몇 번째인지(0~100)
        need = total*min(100, P['pick_min'])/100 if use else min(120, 0.15*total)
        a, b, wide = lo, hi, 0
        def fit(v, r):           # 1초마다 조건에 맞으면 1, 아니면 0, 핥는 소리가 아니면 nan
            ok = (v >= a) & (v <= b)
            for k in use: ok &= (r[k] >= P[k+'_lo'] - wide) & (r[k] <= P[k+'_hi'] + wide)
            return np.where(np.isnan(v), np.nan, ok.astype(float))
        while True:              # 조건에 맞는 곳이 너무 적으면 조금씩 넓힘
            found = [[(0, len(v))] if p.get('wanted') else regions(fit(v, r), 1, 1, quiet=P.get('keep_quiet', False))
                     for p, v, r in zip(g, vs, rank)]
            if sum(e - s for f in found for s, e in f) >= need or (a <= 0 and b >= 99 and (not use or wide >= 100)): break
            a, b = max(0, a - 0.25), min(99, b + 0.25) if b < 20 else 99
            wide += 5
        if use and wide: print(f"주의: {name} 귀에는 원하는 방식인 곳이 적어 순위 범위를 {wide:g}씩 넓힘")
        if (a, b) != (lo, hi) and (lo > 0 or hi < 99):
            print(f"주의: {name} 귀에는 원하는 빠르기인 곳이 적어 범위를 넓힘: "
                  + (f"초당 {b:g}번 이하" if lo <= 0 else f"초당 {a:g}번 이상" if hi >= 99 else f"초당 {a:g}~{b:g}번"))
        kept = 0
        for p, f in zip(g, found):
            lv = np.convolve(frames(p['audio']).max(1), np.ones(5)/5, 'same')
            def calm_at(t):             # 경계는 조용한 틈에서 자름
                if P.get('quiet_edges'):
                    at = int(t*SR)
                    c = gap_cut(p['audio'], at, SR, SR, P, p['side'])
                    if c is not None: return c
                    # 쉬는 틈이 없는 녹음: 조각 끝까지 두면 프리셋의 빠르기·방식 조건이 사라지므로 앞뒤 1초의 가장 작은 곳에서 자름
                    c = 'LR'.index(p['side']) if p['side'] != 'B' else 0
                    x = p['audio'] if p['side'] == 'B' else p['audio'][:, c:c+1]
                    return quiet(x, at - SR, at + SR)
                i, j = max(0, int((t-1)*SR)//F), min(len(lv), int((t+1)*SR)//F)
                return (i + int(np.argmin(lv[i:j])))*F if j > i else int(t*SR)
            spans_ = [(0 if s <= 0 else calm_at(s),
                       len(p['audio']) if e*SR >= len(p['audio']) - SR else calm_at(e)) for s, e in f]
            for i, j in union(spans_):      # 틈까지 넓어져 겹치면 하나로(같은 소리가 두 번 나가지 않게)
                if j - i < min(4*SR, len(p['audio'])): continue
                q = dict(p, audio=p['audio'][i:j], t=origin(p, i), base=p.get('base', 0) + i, long=p.get('long') and i == 0 and j == len(p['audio']))
                q['cuts'] = [(x, y) for x, y in p.get('cuts', ()) if origin(p, i) <= x < origin(p, j)]
                out.append(q); kept += j - i
        med = np.median(all_) if len(all_) else 0
        print(f"{name} 귀: {mmss(total)} 중 {mmss(kept/SR)} 남김 (이 녹음의 보통 빠르기 초당 {med:.1f}번)")
    return sorted(out, key=lambda p: (p['side'], p['t']))

def arrange_rests(tl, tr, both, blows, P):
    """잠자기용: 양쪽 귀가 같이 소리를 내고 같이 쉼. scene_s 만큼 들려주고 rest_s 만큼 조용.
    미미후는 쉬는 자리에 한쪽 귀씩 넣음"""
    T = max(8, P['scene_s'])*SR; rest = int(P['rest_s']*SR)
    fade_ = min(2.0, max(0.3, P['rest_s']*0.8))
    def blocks(seq):
        out = []
        for q in seq:
            if out and sum(len(v['audio']) for v in out[-1]) + len(q['audio']) <= 1.2*T: out[-1].append(q)
            else: out.append([q])
        return out
    when = lambda a, b: min((v[0]['t'] for v in (a, b) if not v[0].get('loop')), default=a[0]['t'])   # 다시 쓴 조각의 원본 시각은 순서에 쓰지 않음
    items = [(when(a, b), a, b) for a, b in zip(blocks(tl), blocks(tr))]
    items = sorted(items + [(b[0]['t'], b, None) for b in blocks(both)], key=lambda v: v[0])
    rng = random.Random(int(P['blow_seed'])); lo, hi = sorted((P['blow_gap_min_s'], P['blow_gap_max_s']))
    blows = sorted(blows, key=lambda b: b[0]); wait = rng.uniform(lo, hi); last = 0
    parts, rows_, spots, pos, side_ = [], [], [], 0, 0 if P['blow_left_first'] else 1
    shake, jit = float(P['rest_jitter_s']), random.Random(int(P['blow_seed']) + 1)
    made = []
    for _, a, b in items:
        got = [stitch(v, P) for v in (a, b) if v is not None]
        n = min(len(o) for o, _ in got) + (2*SR if len(got) > 1 else 0)     # 한쪽만 길게 남지 않게
        cut_ = []
        for (o, at), side in zip(got, ('L', 'R') if b is not None else ('B',)):
            m = min(len(o), n)
            if len(o) > n and P.get('quiet_edges'):
                c = gap_cut(o, n, 4*SR, 0, P, side) or gap_cut(o, n, 0, 4*SR, P, side)
                m = c or len(o)
            cut_.append((o[:m], at))
        made.append((cut_, n, max(len(o) for o, _ in cut_)))
    needs, run, short = scene_needs(P), 0, []      # 마지막 쉼 뒤로 이어진 길이가 모자라면 쉬지 않음
    need = next(needs)
    for _, _, size in made:
        run += size; short.append(run < need)
        if run >= need: run, need = 0, next(needs)
    join_ = [s or (k == len(made) - 2 and short[k+1]) for k, s in enumerate(short)]   # 이 장면 뒤에 쉬지 않음
    for k, ((_, a, b), (got, n, size)) in enumerate(zip(items, made)):
        block = np.zeros((size, 2), np.float32)
        for (o, at), seq, side in zip(got, (a, b), ('L', 'R') if b is not None else ('양쪽',)):
            _ramp(o, 0.05 if k and join_[k-1] else fade_, 0.05 if join_[k] else fade_); block[:len(o)] += o
            for q, t in zip(seq, at):
                if t is None or int(t*SR) >= len(o): continue
                rows_.append((side, q, pos/SR + t, min(len(q['audio']), len(o) - int(t*SR))/SR))
        parts.append(block); pos += len(block)
        if k == len(items) - 1: break
        if join_[k]: continue
        if shake > 0: rest = int(max(0.0, P['rest_s'] + jit.uniform(-shake, shake))*SR)
        if blows and (pos - last)/SR >= wait:
            t, v = blows.pop(0)
            v = np.array(v, np.float32) * 10**(P['blow_gain_db']/20)
            if int((v[:, 1]**2).sum() > (v[:, 0]**2).sum()) != side_: v = v[:, ::-1].copy()
            _ramp(v, P['blow_fade_s'], P['blow_fade_s'])
            gap = np.zeros((rest//2, 2), np.float32)
            parts += [gap, v, gap]
            spots.append((pos + len(gap), pos + len(gap) + len(v), side_, t))
            pos += 2*len(gap) + len(v); last = pos; side_ = 1 - side_; wait = rng.uniform(lo, hi)
        else:
            parts.append(np.zeros((rest, 2), np.float32)); pos += rest
    mix = big_cat(parts)
    print(f"쉬는 자리 {len(items) - 1}곳 (소리 {P['scene_s']:g}초 안팎마다 {P['rest_s']:g}초), 그 자리에 넣은 미미후 {len(spots)}개")
    return mix, rows_, spots

def flow_join(licks, gap):        # 원본 템포: gap 초 이하로 떨어진 핥기 사이를 앞 핥기에 붙임(그 사이의 지울 소리는 따로 빠짐)
    out = []
    for s, e, ear_ in sorted(licks):
        if out and s - out[-1][1] <= gap:
            a_, b, k = out[-1]
            if k == ear_: out[-1] = (a_, max(b, e), k); continue
            out[-1] = (a_, max(a_, s), k)
        out.append((s, e, ear_))
    return out

def valley(x, lo, hi, near):     # 원본 템포: [lo,hi]초에서 핥는 소리 사이의 잦아든 곳 중 near 에 가장 가까운 시각
    lo, hi = max(0.0, lo), min(len(x)/SR, hi)
    v = np.asarray(x[int(lo*SR):int(hi*SR)], np.float64)
    H = SR//100; n = len(v)//H - 1
    if n < 1: return near
    e = (v[:(n+1)*H]**2).reshape(n+1, H, 2).mean(1).max(1)
    db = 10*np.log10((e[:-1] + e[1:])/2 + 1e-14)          # 20ms 창, 10ms 간격
    floor, top = db.min(), np.percentile(db, 95)
    t = lo + (np.flatnonzero(db <= floor + 0.2*(top - floor)) + 1)*H/SR
    return float(t[np.argmin(np.abs(t - near))])

def snap_out(x, spans, reach=1.5):     # 지울 구간을 바깥으로 넓혀, 핥는 소리 도중이 아니라 사이에서 자름(지울 소리는 더 남지 않음)
    dur = len(x)/SR; out = []
    for s, e in union(spans):
        a_ = valley(x, s - 0.1 - reach, s - 0.1, s - 0.1) + 0.1 if s > 0.2 else s
        b = valley(x, e + 0.1, e + 0.1 + reach, e + 0.1) - 0.1 if e < dur - 0.2 else e
        out.append((min(a_, s), max(b, e)))
    return union(out)

FLOW_TALK_PAD, FLOW_SNAP_TALK = (0.3, 0.7), 0.6        # 초: 원본 템포에서 말 앞·뒤 여유, 말 경계를 넓히는 한도
FLOW_QUIET_DB, FLOW_QUIET_MIN, FLOW_QUIET_JOIN = 14, 0.3, 0.6   # 핥기가 쉬는 곳: 평소보다 이만큼 작은 곳, 최소 길이, 이보다 짧은 소리는 무시
FLOW_BACK, FLOW_EXTEND, FLOW_TAIL = 15, 10, 0.5       # 초: 말 앞에서 쉬는 곳을 찾는 범위, 말이 섞여도 늘리는 한도, 쉬기 시작한 뒤 남기는 길이
FLOW_ASIDE = 6                   # 초: 이보다 짧은 말이고 바로 다시 핥으면 '말이 섞여도 남기기'에서 통째로 둠
FLOW_BLOW_MAX, FLOW_BLOW_THR = 1.5, 0.1               # 이보다 짧은 중앙 소리가 바람 판정에 걸리면 남김

def lick_pauses(v, ref=None):    # 한쪽 귀 v 에서 핥기가 쉬는 구간 [(시작초, 끝초)]
    H = SR//50; n = len(v)//H
    if n < 5: return []
    db = 10*np.log10((np.asarray(v[:n*H], np.float64)**2).reshape(n, H).mean(1) + 1e-14)
    if ref is None: ref = np.percentile(db, 80)
    out = []
    for i, j in detect.runs(db < ref - FLOW_QUIET_DB):
        s, e = int(i)*H/SR, int(j)*H/SR
        if out and s - out[-1][1] < FLOW_QUIET_JOIN: out[-1][1] = e
        else: out.append([s, e])
    return [(s, e) for s, e in out if e - s >= FLOW_QUIET_MIN]

def flow_talk(x, rm, speech, hard, P, kept):   # 말 앞의 자르는 위치를 옮김. '끝날 때까지'로 남길 말은 kept 에 적고 고르기가 끝난 뒤 채움
    finish, pause = P.get('flow_talk_finish'), P.get('flow_talk_pause')
    if not (finish or pause): return rm
    dur, moved = len(x)/SR, 0
    rm = union(rm)
    for a, b in union(speech):
        hit = next(((s, e) for s, e in rm if s <= a + 0.05 < e), None)
        if not hit or hit[0] <= 0 or a - hit[0] > 5: continue      # 말보다 훨씬 앞에서 이미 잘린 곳은 그대로
        L = hit[0]
        before = max([0.0] + [e for s, e in rm if e < L])          # 앞의 지운 곳
        lo = max(before, L - FLOW_BACK)
        if L - lo < 1: continue
        seg = x[int(lo*SR):int(min(dur, a + FLOW_EXTEND + 1)*SR)]
        head = np.asarray(seg[:int((L - lo)*SR)], np.float64)
        c = int((head**2).sum(0).argmax())                         # 핥고 있던 귀
        db = 10*np.log10((head[:len(head)//960*960, c]**2).reshape(-1, 960).mean(1) + 1e-14)
        found = [(lo + s, lo + e) for s, e in lick_pauses(seg[:, c], np.percentile(db, 80))]
        if finish and b - a <= FLOW_ASIDE and hit[1] - L <= FLOW_ASIDE + 4:     # 핥다가 한마디 하고 바로 다시 핥는 곳
            after = x[int(hit[1]*SR):int(min(dur, hit[1] + 6)*SR), c]
            if len(after) > 3*SR and len(strokes(np.asarray(after, np.float32))[0]) >= len(after)/SR:
                kept += [(s, e, False) for s, e in subtract([hit], hard)]; continue      # 앞뒤가 모두 고른 핥기일 때만 채움
        if finish:      # 핥기가 끝날 때까지(말이 섞여도)
            ends = [s for s, e in found if e > L + 0.1 and s < a + FLOW_EXTEND]
            new = max(L, ends[0] + FLOW_TAIL) if ends else min(a + FLOW_EXTEND, b)
        else:           # 말하기 전에 핥기가 마지막으로 쉬는 곳
            ends = [s for s, e in found if s < a - 0.2 and s > before + FLOW_CHUNK]
            new = min(L, ends[-1] + FLOW_TAIL) if ends else L
        if new < L - 0.05: rm = union(rm + [(new, a)]); moved += 1
        elif new > L + 0.05: kept += [(s, e, True) for s, e in subtract([(L, new)], hard)]       # 앞 핥기 끝에 붙임
    if moved: print(f"말 앞에서 자르는 위치를 옮김: {moved}곳")
    kept[:] = [(s, e, ext, min([dur] + [u for u, _ in rm if u >= e - 0.05 and u > s + 0.5])) for s, e, ext in kept]     # 마지막 값: 다음 지운 곳(넘어가지 않음)
    return rm

def flow_refill(pieces):    # '말이 섞여도 남기기': 말 때문에 끝난 핥기를 말 뒤까지 이어 핥기가 쉴 때까지 남김. 고르기는 바꾸지 않고 덧붙이기만 함
    todo = sorted(pieces, key=lambda p: (id(p.get('talk', (None,))[0]), p['side'], p['t']))
    out, filled, i = [], 0, 0
    while i < len(todo):
        q = todo[i]; i += 1
        x, kept = q.get('talk') or (None, ())
        used = set()
        while x is not None:
            end = origin(q, len(q['audio']))
            k = next((k for k in kept if k not in used and abs(k[0] - end) <= 1.5 and k[1] > end), None)
            if k is None: break
            used.add(k)
            s, e, ext, limit = k
            p = todo[i] if i < len(todo) else None
            if p is not None and not (p.get('talk', (None,))[0] is x and p['side'] == q['side'] and p['t'] > end): p = None
            if ext: stop = e
            else:                       # 말이 끝난 뒤 핥기가 처음 쉬는 곳까지
                c = 'LR'.index(q['side']) if q['side'] != 'B' else 0
                tail = np.asarray(q['audio'][-10*SR:, c], np.float64)
                ref = np.percentile(10*np.log10((tail[:len(tail)//960*960].reshape(-1, 960)**2).mean(1) + 1e-14), 80)
                seg = x[int(e*SR):int(min(limit, e + FLOW_EXTEND)*SR), c]
                rest_ = [a for a, _ in lick_pauses(seg, ref) if a > 0.5]
                stop = e + (rest_[0] + FLOW_TAIL if rest_ else len(seg)/SR)
            join_ = p is not None and p['t'] - stop <= 1.5 and p['t'] <= limit + 1.5
            if join_: stop = p['t']
            a, b = int(end*SR), int(stop*SR)
            if b <= a: break
            add = [q['audio'], np.array(x[a:b], np.float32)] + ([p['audio']] if join_ else [])
            q = dict(q, audio=big_cat(add), cuts=list(q.get('cuts', ())) + (list(p.get('cuts', ())) if join_ else []), long=False)
            filled += 1
            if join_: i += 1
            else: break
        out.append(q)
    if filled: print(f"핥는 중에 섞인 말은 그대로 둠: {filled}곳")
    return sorted(out, key=lambda p: (p['side'], p['t']))

def lick_sound(v):               # 이어 붙일 조각을 고를 때 견주는 것: (크기 dB, 초당 핥는 횟수, 높은 소리 dB)
    hit, _ = strokes(np.asarray(v, np.float32))
    S = np.abs(np.fft.rfft(np.asarray(v, np.float64)))**2; f = np.fft.rfftfreq(len(v), 1/SR)
    return (10*np.log10((np.asarray(v, np.float64)**2).mean() + 1e-14), len(hit)*SR/len(v),
            10*np.log10(S[f >= 4000].sum()/(S.sum() + 1e-20) + 1e-12))

def flow_bridge(pieces, pool, P):   # 핥는 도중에 끊기는 끝에, 지금 소리 나는 방향과 같은 핥기 중 '자연스럽게 쉬는 데까지'를 이어 붙임
    need = float(P['flow_bridge_s'])
    if need <= 0: return pieces
    def blocks(v):                 # 0.1초마다 왼쪽·오른쪽 에너지
        H = SR//10; n = len(v)//H
        return (np.asarray(v[:n*H], np.float64).reshape(n, H, 2)**2).sum(1)
    def side_db(e):                # 좌우 차이(dB, +는 왼쪽)
        s = e.sum(0) + 1e-14
        return 10*np.log10(s[0]/s[1])
    def start_same_way(v, want):   # 끝에서 거꾸로 0.5초씩, 들리는 곳의 방향이 want 와 같은 동안의 시작 위치(샘플)
        e = blocks(v)
        w = [(max(0, i - 5), e[max(0, i - 5):i]) for i in range(len(e), 0, -5)]
        top = max(x.sum() for _, x in w)
        start = len(v)
        for i, x in w:
            if x.sum() >= top*0.04:      # 14dB 넘게 작은 곳(쉬는 곳)은 방향을 따지지 않음
                d = side_db(x)
                if abs(d - want) > 6 or (abs(want) >= 3 and d*want < 0): break
            start = i*(SR//10)
        return start
    used = {}
    for p in pieces: used.setdefault(p['uid'], []).append((p.get('base', 0), p.get('base', 0) + len(p['audio'])))
    starts = {(p['uid'], p.get('base', 0)) for p in pieces}
    donors = []                  # (채널, 조각, 시작, 끝): 쉬는 곳에서 끝나는 핥기
    for q in pool:
        for c in (0, 1):
            before = 0.0
            for s, e in lick_pauses(q['audio'][:, c]):
                end = min(len(q['audio']), int((s + FLOW_TAIL)*SR))
                begin = max(int(before*SR), end - int(need*SR))
                if end - begin >= 2*SR: donors.append((c, q, begin, end))
                before = e
    feats, taken, out, joined = {}, [], [], 0
    free = lambda q, i, j, ranges: all(not (u == q['uid'] and q.get('base', 0) + i < b and q.get('base', 0) + j > a) for u, a, b in ranges)
    every = [(u, a, b) for u, v in used.items() for a, b in v]
    for p in pieces:
        a = p['audio']; n = len(a)
        if (p['uid'], p.get('base', 0) + n) in starts or n < 4*SR:     # 원본에서 바로 이어지거나 너무 짧음
            out.append(p); continue
        way = side_db(blocks(a[n - SR//2:]))     # 끝 0.5초에 소리가 나는 방향(조각의 L/R 이름표가 아니라 실제 소리)
        c = 0 if way >= 0 else 1
        tail = a[max(0, n - 20*SR):, c]
        if any(e >= len(tail)/SR - 0.6 for s, e in lick_pauses(tail)):   # 이미 쉬면서 끝남
            out.append(p); continue
        want = lick_sound(a[n - 2*SR:, c])
        near = taken + [(p['uid'], p.get('base', 0) + n - 60*SR, p.get('base', 0) + n)]
        same = []                 # 방향이 맞는 뒤쪽만 씀(2초 넘게 남을 때)
        for _, q, i, j in (d for d in donors if d[0] == c):
            i += start_same_way(q['audio'][i:j], way)
            if j - i >= 2*SR and free(q, i, j, near): same.append((c, q, i, j))
        def gap(d):
            key = (id(d[1]), d[2], c)
            if key not in feats: feats[key] = lick_sound(d[1]['audio'][d[2]:d[2] + 2*SR, c])
            v = feats[key]
            return abs(v[0] - want[0])/4 + abs(v[1] - want[1]) + abs(v[2] - want[2])/6
        pick = [d for d in same if free(d[1], d[2], d[3], every)] or same    # 안 쓴 곳 먼저
        if not pick: out.append(p); continue     # 방향이 맞는 핥기가 없으면 붙이지 않음
        best = min(pick, key=gap); _, q, i, j = best
        add = np.array(q['audio'][i:j], np.float32)
        add *= 10**(float(np.clip(want[0] - feats[(id(q), i, c)][0], -3, 3))/20)
        k = min(int(0.8*SR), len(add)//2, n//2)
        t = np.linspace(0, np.pi/2, k, dtype=np.float32)[:, None]
        mid = a[n - k:]*np.cos(t) + add[:k]*np.sin(t)
        end = min(SR, len(add) - k)
        if end > 0: add[-end:] *= np.linspace(1, 0, end, dtype=np.float32)[:, None]
        out.append(dict(p, audio=big_cat([a[:n - k], mid, add[k:]]), long=False))
        taken.append((q['uid'], q.get('base', 0) + i, q.get('base', 0) + j)); joined += 1
    if joined: print(f"끊기는 끝에 같은 귀 핥기를 이어 붙임: {joined}곳")
    return out

def snap_swaps(x, licks):     # 남기는 귀가 바뀌는 시각도 소리 사이로 옮김
    out = list(sorted(licks))
    for i in range(1, len(out)):
        (s0, e0, k0), (s1, e1, k1) = out[i-1], out[i]
        if k0 != k1 and abs(s1 - e0) < 0.01:
            t = valley(x, max(s0 + 0.3, s1 - 0.5), min(e1 - 0.3, s1 + 0.5), s1)
            out[i-1], out[i] = (s0, t, k0), (t, e1, k1)
    return out

def clear_center(x, least=0.6, side_db=4):   # 확실한 중앙 소리(뇌 핥기·키스): 좌우가 거의 같은 한 소리. 짧아도 찾음
    out = []
    for i in range(0, len(x) - SR + 1, SR//4):     # 1초 창, 0.25초 간격
        a, b = (np.asarray(x[i:i+SR, c], np.float64) for c in (0, 1))
        a, b = a - a.mean(), b - b.mean(); pa, pb = (a*a).sum(), (b*b).sum()
        if max(pa, pb) < SR*10**(-4.5) or abs(10*np.log10((pa + 1e-14)/(pb + 1e-14))) >= side_db: continue
        r = np.fft.irfft(np.fft.rfft(a, 2*SR) * np.conj(np.fft.rfft(b, 2*SR)), 2*SR)     # 좌우 상관(±1ms)
        if max(np.abs(r[:49]).max(), np.abs(r[-48:]).max()) >= least*np.sqrt(pa*pb): out.append((i/SR + 0.25, i/SR + 0.75))
    return union(out)

def hush_spans(x):     # 1초 이상 완전히 조용한 구간(-50dB 이하, squeeze 와 같은 기준)
    lv = np.concatenate([frames(x[i:i + 60*SR]).max(1) for i in range(0, len(x), 60*SR)])
    return [(i*F/SR, j*F/SR) for i, j in detect.runs(lv < -50) if (j - i)*F >= SR]

def carve(spans, hush):     # 지울 구간에서 무음을 뺌. 그 때문에 남은 2초 미만 부스러기는 버림
    return [v for v in subtract(spans, hush) if v in spans or v[1] - v[0] >= 2]

def keep_quiet_gaps(x, licks, P):   # 핥기 사이의 조용한 곳은 빼지 않고 앞 핥기에 붙임
    out, added = [], 0.0
    for s, e, ear in sorted(licks):
        if out:
            a, b, k = out[-1]
            if 0 < s - b <= P['keep_quiet_max_s']:
                ref = levels(x[int(a*SR):int(b*SR), 'LR'.index(k)][:, None]); ref = ref[ref > -50]
                gap = levels(x[int(b*SR):int(s*SR)])
                if len(ref) and len(gap) and np.percentile(gap, 90) <= np.median(ref) - P['keep_quiet_db']:
                    added += s - b; b = s; out[-1] = (a, b, k)
            if k == ear and s - b <= 0.01: out[-1] = (a, max(b, e), k); continue
        out.append((s, e, ear))
    print(f'핥기 사이의 조용한 곳 {added:.0f}초를 남김')
    return out

def ear_scenes(seq, P):            # 한쪽 귀의 구절들 → 원본에서 이어지는 것끼리 묶은 장면
    groups = []
    for q in seq:
        if groups and (contiguous(groups[-1][-1], q) or -0.5 <= q['t'] - groups[-1][-1]['t_end'] < 2): groups[-1].append(q)
        else: groups.append([q])
    out = []
    for g in groups:
        audio, at = stitch(g, P)
        if len(audio): out.append(dict(audio=audio, t=g[0]['t'], members=list(zip(g, at)), flip=False))
    return out

def scene_needs(P):              # 장면마다 새로 뽑는 최소 장면 길이(샘플). min_scene_s ± min_scene_jitter_s
    base, jit = float(P['min_scene_s']), float(P.get('min_scene_jitter_s', 0))
    rng = random.Random(int(P['blow_seed']) + 2)     # 바람·쉬는 시간의 난수와 따로
    while True:
        yield max(0.0, base + (rng.uniform(-jit, jit) if jit > 0 else 0.0))*SR

def merge_short(scenes, P):      # min_scene_s 보다 짧은 장면은 쉬지 않고 다음 장면과 이음(맨 끝의 짧은 것은 앞 장면에). 순서·내용은 그대로
    if P['min_scene_s'] <= 0 or len(scenes) < 2: return scenes
    needs = scene_needs(P); need = next(needs)
    groups = [[scenes[0]]]
    for v in scenes[1:]:
        if sum(len(w['audio']) for w in groups[-1]) < need: groups[-1].append(v)
        else: groups.append([v]); need = next(needs)
    least = max(0.0, P['min_scene_s'] - P.get('min_scene_jitter_s', 0))*SR    # 끝 장면은 범위의 가장 짧은 값까지 따로 둠
    if len(groups) > 1 and sum(len(w['audio']) for w in groups[-1]) < least:
        tail = groups.pop(); groups[-1] += tail
    return [join_scenes(g, P) for g in groups]

def join_scenes(g, P):           # 여러 장면을 쉬지 않는 한 장면으로
        if len(g) == 1: return g[0]
        parts, lead = [], []
        for i, v in enumerate(g):           # 이어지는 자리의 빈 소리는 덜어 냄(사이가 뜨지 않게)
            span = trim_span(v['audio']) or (0, len(v['audio']))
            lo, hi = span[0] if i else 0, span[1] if i < len(g)-1 else len(v['audio'])
            parts.append(v['audio'][lo:hi]); lead.append(lo)
        places = []
        audio = join(parts, dict(P, xfade_s=P['xfade_s'] if P['xfade_s'] > 0 else 0.3), trim=False, places=places,
                     xfades=[float(P.get('fill_xfade_s', 2)) if v['members'][0][0].get('loop') else 0 for v in g])
        members = [(dict(q, swapped=bool(q.get('swapped')) != v['flip']), None if t is None else max(0.0, at/SR + t - lo/SR))
                   for v, at, lo in zip(g, places, lead) for q, t in v['members']]
        return dict(audio=audio, t=g[0]['t'], members=members, flip=False)

def split_longest(S, k, d, P):   # 옮길 만한 장면이 없을 때: 가장 긴 장면을 조용한 곳에서 둘로 나눔(뒤쪽이 분량 차이의 절반)
    want = max(d//2, 8*SR)
    cand = [v for v in S[k] if not v['flip'] and len(v['audio']) >= want + 8*SR]
    if not cand: return False
    v = max(cand, key=lambda v: len(v['audio']))
    new = []
    for g in split_scenes([q for q, _ in v['members']], 2, [len(v['audio']) - want, want]):
        audio, at = stitch(g, P)
        if len(audio): new.append(dict(audio=audio, t=g[0]['t'], members=list(zip(g, at)), flip=False))
    if len(new) < 2 or max(len(w['audio']) for w in new) > len(v['audio']) - 4*SR: return False
    i = next(i for i, w in enumerate(S[k]) if w is v)
    S[k][i:i+1] = new
    return True

def even_scenes(S, rest=0.0, P=None):     # 좌우 분량이 많이 다르면 장면을 반대쪽 귀로 (순서는 원본 시각대로). 긴 장면은 P 가 있으면 나눠서
    moved = []
    while True:
        total = [sum(len(v['audio']) + int(rest*SR) for v in s) for s in S]   # 쉬는 시간까지 친 길이
        k = int(total[1] > total[0]); d = total[k] - total[1-k]
        cand = [v for v in S[k] if len(v['audio']) < d and not v['flip']]
        if d < 15*SR: return moved
        if not cand:
            if P is None or not split_longest(S, k, d, P): return moved
            continue
        v = min(cand, key=lambda v: abs(len(v['audio']) - d/2))
        S[k] = [w for w in S[k] if w is not v]
        v['audio'] = v['audio'][:, ::-1]; v['flip'] = True
        S[1-k] = sorted(S[1-k] + [v], key=lambda w: w['t'])
        moved.append(f"{mmss(v['t'])} ({len(v['audio'])/SR:.0f}초) {'LR'[k]}→{'LR'[1-k]}")

def arrange_ears(tl, tr, blows, P, even=True, forced=()):   # forced: 직접 고른 바람의 원본 시각(긴 장면 조건 없이 넣음)
    """귀마다 따로 흘러감: 한쪽 장면이 끝나면 그 귀만 ear_rest_s 쉬고 다음 장면. 반대쪽 귀는 그대로 이어짐.
    양쪽이 우연히 같은 때 끝나면 한쪽의 다음 장면을 조금 늦추거나 순서를 골라 피함. 미미후는 쉬는 귀에 넣음"""
    fade_s = max(0.05, float(P['scene_fade_s'])); rest = float(P['ear_rest_s']); D_ = rest + fade_s; near = rest + fade_s*0.6      # near: 끝이 이보다 가까우면 둘 다 작아짐
    apart_ = max(near, float(P.get('seam_guard_s', 0)))     # 한쪽이 끊긴 뒤 반대쪽이 끊기기까지 적어도 이만큼(이어 붙이기보다 먼저)
    S = [ear_scenes(tl, P), ear_scenes(tr, P)]
    if even: print('반대쪽 귀로 옮긴 장면:', ', '.join(even_scenes(S, rest, P)) or '없음')
    if P['min_scene_s'] > 0:
        had = len(S[0]) + len(S[1]); S = [merge_short(s, P) for s in S]
        jit = P.get('min_scene_jitter_s', 0)
        print(f"{P['min_scene_s']:g}초" + (f"(±{jit:g}초)" if jit else '') + f"보다 짧은 장면은 쉬지 않고 이음: 장면 {had}개 → {len(S[0]) + len(S[1])}개")
    window = 1 if P['keep_order'] else max(1, int(P['pair_window']))
    rng = random.Random(int(P['blow_seed'])); lo, hi = sorted((P['blow_gap_min_s'], P['blow_gap_max_s']))
    blows = sorted(blows, key=lambda b: b[0]); wait, last = rng.uniform(lo, hi), 0.0
    after = P['blow_after_s']
    after = after if any(len(v['audio']) >= after*SR for s in S for v in s) else 0
    side_ = 0 if P['blow_left_first'] else 1
    total = sum(len(v['audio']) for s in S for v in s) + int((len(S[0]) + len(S[1]))*3*D_*SR) + sum(len(b) for _, b in blows)
    track = [big((total, 2)) for _ in range(2)]
    end, ends, size = [None, None], [[], []], [0.0, 0.0]
    rows_, spots, close, count, placed = [], [], 0, [0, 0], []
    pre, resume, lick_fade = float(P['blow_pre_s']), float(P['blow_resume_s']), float(P['blow_lick_fade_s'])
    first = 0.0 if P['blow_after_s'] else float(P['blow_first_s'])          # 긴 핥기 조건이 있으면 첫 바람 시각은 안 씀
    per = max(1, int(P['blow_per_spot'])) if P['blow_after_s'] else 1      # 한 번 쉴 때 잇달아 넣는 바람 수
    tails = [None, None]                                                   # 그 귀 마지막 장면의 끝(작아지기 전, 작아진 뒤)
    shake, jit = float(P['rest_jitter_s']), random.Random(int(P['blow_seed']) + 1)     # 바람 간격의 난수와 따로
    while S[0] or S[1]:
        k = min((i for i in (0, 1) if S[i]), key=lambda i: (end[i] or 0, i))
        p, blow = end[k], None
        r = max(0.0, rest + jit.uniform(-shake, shake)) if shake > 0 else rest
        gap = r if p is not None else 0.0
        ready = next((j for j, (t, _) in enumerate(blows) if t in forced or size[k] >= after), None)
        taken = []                       # 이번에 꺼낸 바람(다시 잴 때 되돌림)
        if (ready is not None and p is not None and p >= first and k == side_ and p - last >= wait and S[1-k]):
            while ready is not None and len(taken) < per:
                taken.append((ready, blows.pop(ready)))
                ready = next((j for j, (t, _) in enumerate(blows) if t in forced or size[k] >= after), None)
            blow, off = [], pre          # (바람 시각, 소리, 핥기가 끝난 뒤 몇 초)
            for _, (t, raw) in taken:
                v = np.array(raw, np.float32) * 10**(P['blow_gain_db']/20)
                if int((v[:, 1]**2).sum() > (v[:, 0]**2).sum()) != k: v = v[:, ::-1].copy()
                _ramp(v, P['blow_fade_s'], P['blow_fade_s'])
                blow.append((t, v, off)); off += len(v)/SR + 0.5
            gap = max(r, off - 0.5 + resume)
        others = ends[1-k]
        def heard(e):              # 새 장면이 e에 끝날 때 따져야 할 반대쪽 끝: 잘려 나가 들리지 않는 끝은 뺌
            if S[1-k] or not others: return others      # 반대쪽에 장면이 남아 있으면 결과 끝을 아직 모름
            if e >= others[-1]: return []               # 이 장면의 끝이 잘려 나감
            return others[:-1] if len(S[k]) == 1 else others   # 이 끝이 결과의 끝이 되고 반대쪽 끝이 잘려 나감
        def free(extra, n):        # 양쪽이 같이 작아지는 때가 없는지
            st = (p or 0) + gap + extra
            if any(abs(st + n - o) < apart_ for o in heard(st + n)): return False
            return p is None or not any(p - near < o < st + fade_s*0.6 for o in others)
        late_ = min(2*D_, float(P.get('guard_wait_s', 3)))     # 간격을 맞추려고 더 늦추는 한도(초). 넘게 필요하면 쉬지 않고 이음
        pick = next(((i, x/2) for x in range(int(2*late_) + 1) for i in range(min(window, len(S[k])))
                     if free(x/2, len(S[k][i]['audio'])/SR)), None)
        if pick is None and len(S[k]) > 1:     # 간격을 못 지키면 여기서 쉬지 않고 다음 장면까지 이어서 다시 잼
            for at_, item in reversed(taken): blows.insert(at_, item)
            S[k][:2] = [join_scenes(S[k][:2], P)]
            continue
        if pick is None:           # 다 못 피하면 양쪽 끝이 가장 멀어지는 만큼만 늦춤
            n0 = len(S[k][0]['audio'])/SR
            tail_ = lambda x: (p or 0) + gap + x + n0
            gapd = lambda x: min([abs(tail_(x) - o) for o in heard(tail_(x))] + [apart_])
            pick = (0, max((x/2 for x in range(int(2*late_) + 1)), key=lambda x: (gapd(x), -x))); close += bool(heard(tail_(pick[1])))
        i, extra = pick
        v = S[k].pop(i); o = big_copy(v['audio']); n = len(o)
        start = (p or 0) + gap + extra
        at = int(start*SR)
        if at + n > len(track[k]):
            track = [padded(u, at + n + 60*SR) for u in track]
        m = min(int(fade_s*SR), n//3)          # 직선으로 천천히 작아지고 커짐
        mh = min(int(lick_fade*SR), n//3) if blow else m      # 바람 뒤에 들어올 때
        if mh: o[:mh] *= np.linspace(0, 1, mh, dtype=np.float32)[:, None]
        if blow and tails[k]:                  # 바람 앞에서 빠지는 시간을 바람 설정값으로 다시 맞춤
            stop_, raw_, faded = tails[k]
            z = min(int(lick_fade*SR), len(raw_))
            new = raw_.copy()
            if z: new[-z:] *= np.linspace(1, 0, z, dtype=np.float32)[:, None]
            track[k][stop_-len(new):stop_] += new - faded
        span_ = min(n, max(m, n//3))
        raw_tail = o[n-span_:].copy()
        if m: o[-m:] *= np.linspace(1, 0, m, dtype=np.float32)[:, None]
        tails[k] = (at + n, raw_tail, o[n-span_:].copy())
        track[k][at:at+n] += o
        placed.append((k, at, v))
        if blow:
            for t, v_, off in blow:
                bs = int((p + off + extra)*SR)
                track[k][bs:bs+len(v_)] += v_
                spots.append((bs, bs + len(v_), k, t)); last = (bs + len(v_))/SR
            side_ = 1 - side_; wait = rng.uniform(lo, hi)
        for q, t in v['members']:
            if t is None: continue
            rows_.append(('LR'[k], dict(q, swapped=bool(q.get('swapped')) != v['flip']), start + t, len(q['audio'])/SR))
        end[k] = start + n/SR; ends[k].append(end[k]); size[k] = n/SR; count[k] += 1
    for t, _ in blows:
        if t in forced: print(f'직접 고른 미미후 {mmss(t)}: 넣을 쉬는 자리가 없어 뺌')
    done = [e for e in end if e is not None]
    if not done: sys.exit('넣을 장면이 없습니다.')
    n = int(min(done)*SR); longest = int(max(done)*SR)
    stop = [n, n]
    for k, u in enumerate(track):
        if P.get('quiet_edges'):          # 긴 쪽 귀는 마지막 조용한 틈에서 끝냄(그 뒤 그 귀는 조용함)
            if end[k] is not None and int(end[k]*SR) > n:
                c = gap_cut(u[:n], n, 5*SR, 0, P, 'LR'[k])
                lim_ = float(P.get('quiet_in_max_s', 5))     # '틈을 찾아 안쪽으로 자르는 한도'(0 = 한도 없음)
                if c is not None and (lim_ > 0 or P.get('fill_short')) and n - c > lim_*SR:
                    c = None              # 틈이 멀리 있으면 거기까지 되돌아갈 때 그 귀가 비므로 끝까지 두고 줄임
                    m = min(int(fade_s*SR), n)
                    if m: u[n-m:n] *= np.linspace(1, 0, m, dtype=np.float32)[:, None]
                if c is not None:
                    stop[k] = c; m = min(SR//5, c)
                    u[c-m:c] *= np.linspace(1, 0, m, dtype=np.float32)[:, None]; u[c:] = 0
                    print(f"{'왼쪽' if k == 0 else '오른쪽'} 귀는 끝에서 {(n - c)/SR:.1f}초 앞의 조용한 틈에서 마침")
        else:
            m = min(int(fade_s*SR), n)
            if longest > n and m: u[n-m:n] *= np.linspace(1, 0, m, dtype=np.float32)[:, None]
    if P['lick_only'] and P['min_lick_s'] > 0:      # 끝에서 잘려 조금만 들리게 되는 장면은 통째로 뺌
        for k, at, v in placed:
            if not at < stop[k] < at + len(v['audio']) or any(q.get('wanted') for q, _ in v['members']): continue
            heard, whole = (lick_time(a, 'LR'[k], P) for a in (v['audio'][:stop[k] - at], v['audio']))
            if heard <= P['min_lick_s'] < whole:       # 잘리는 바람에 짧아진 장면만
                print(f"{'왼쪽' if k == 0 else '오른쪽'} 귀 끝 장면({mmss(v['t'])})은 {(stop[k] - at)/SR:.1f}초만 들리게 되어 뺌")
                track[k][at:] = 0; stop[k] = at
    on = [frames(u[:n]).max(1) > -50 for u in track]
    quiet_both = max((0.05*(j - i) for i, j in detect.runs(~on[0] & ~on[1])), default=0.0)
    if longest > n: print(f'긴 쪽 귀의 끝 {(longest - n)/SR:.1f}초 자름')
    print(f'귀마다 따로: 장면 왼쪽 {count[0]}개 / 오른쪽 {count[1]}개, 장면 뒤 그 귀만 {rest:g}초 쉼, 페이드 {fade_s:g}초')
    print(f'양쪽이 함께 조용한 가장 긴 시간 {quiet_both:.1f}초, 끝이 겹치는 것을 못 피한 곳 {close}')
    mix = np.add(track[0][:n], track[1][:n], out=big((n, 2)))
    rows_ = [r for r in rows_ if r[2] < stop['LR'.index(r[0])]/SR]
    spots = [s for s in spots if s[1] <= stop[s[2]]]
    cut_at = sorted((e, k) for k in (0, 1) for e in ends[k] if e < n/SR - 0.5)
    least_ = min((b[0] - a[0] for a, b in zip(cut_at, cut_at[1:]) if a[1] != b[1]), default=None)
    if least_ is not None: print(f'좌우가 번갈아 끊기는 가장 짧은 간격 {least_:.1f}초')
    print(f'쉬는 자리에 넣은 미미후 {len(spots)}개')
    return mix, rows_, spots

def cut_piece(p, s, e):           # 조각의 [s,e) 샘플만. 원본 시각·줄인 무음 기록도 같이 옮김
    q = dict(p, audio=p['audio'][s:e], t=origin(p, s), t_end=origin(p, e), base=p.get('base', 0) + s, long=False)
    if 's0' in p: q['s0'], q['e0'] = p['s0'] + s, p['s0'] + e
    q['cuts'] = [(x, y) for x, y in p.get('cuts', ()) if origin(p, s) <= x < origin(p, e)]
    return q

def split_scenes(pieces, k, weights=None):   # 한 귀의 조각을 순서대로 장면 k개로(weights: 길이 비율). 경계는 3초 안의 가장 조용한 곳
    w = np.cumsum(weights or [1.0]*k); marks = [int(round(v)) for v in w/w[-1]*sum(len(p['audio']) for p in pieces)]; slack = 3*SR
    out, cur, done = [], [], 0
    for p in pieces:
        while len(out) < k-1:
            need = marks[len(out)] - done; n = len(p['audio'])
            if need <= slack or n - need <= slack: break
            c = quiet(p['audio'], need, need + slack)
            out.append(cur + [cut_piece(p, 0, c)]); cur = []; done += c
            p = cut_piece(p, c, n)
        cur.append(p); done += len(p['audio'])
        if len(out) < k-1 and done >= marks[len(out)] - slack: out.append(cur); cur = []
    return out + [cur] if cur else out

def edge_shape(a, side):          # 이음새 비교용 (크기, 톡톡거림, 음색)
    return np.array(wave_shape(dict(audio=a, side=side)), float)

def shape_gap(a, b): return float(np.abs((a - b)/[6.0, 1.0, 6.0]).mean())

FILLED = {}                        # 귀 → 재활용한 초(길이 내역용)
def fill_short(S, P):             # S: [왼쪽, 오른쪽] 조각(넣는 순서). 적은 쪽에 그쪽 조각을 다시 붙여 긴 쪽에 맞춤
    total = [sum(len(p['audio']) for p in v) for v in S]
    k = int(total[1] < total[0]); need = total[1-k] - total[k]
    if need < 8*SR or not total[k]: return
    pool, side, added, last, count = list(S[k]), 'LR'[k], 0, S[k][-1], 0
    used = [0]*len(pool)
    follow = set()            # 이미 이어 본 (앞 조각, 뒤 조각): 같은 순서가 통째로 반복되지 않게
    lap = float(P.get('fill_xfade_s', 2))      # 겹쳐 잇는 만큼 실제로 늘어나는 길이가 줄어듦
    lap = int(max(0.0, float(P['xfade_s']), lap)*SR)
    heads, tried = {}, [set() for _ in pool]     # 조각마다 시작할 수 있는 위치와 그 모양(한 번만 계산), 이미 쓴 위치
    while need - added >= 4*SR:
        tail = edge_shape(last['audio'][-4*SR:], side)
        def start(i):             # 앞 소리의 끝과 가장 잘 이어지는 시작 위치. 다시 쓸 때는 아직 안 쓴 위치부터
            if i not in heads:
                a = pool[i]['audio']
                spots = [0] + [quiet(a, o, o + 5*SR) for o in range(5*SR, len(a)*3//5 - 5*SR, 7*SR)][:40]   # 조각 앞 60% 안에서 7초 간격
                heads[i] = [(c, edge_shape(a[c:c + 4*SR], side)) for c in dict.fromkeys(spots)]
            if len(tried[i]) >= len(heads[i]): tried[i].clear()
            return min((shape_gap(tail, h), c) for c, h in heads[i] if c not in tried[i])
        cand = [i for i in range(len(pool)) if pool[i]['uid'] != last.get('of', last['uid'])] or list(range(len(pool)))
        low = min(used[i] for i in cand)
        prev = last.get('of', last['uid']); tier = [i for i in cand if used[i] == low]
        (_, at), i = min((start(i), i) for i in ([i for i in tier if (prev, pool[i]['uid']) not in follow] or tier))
        follow.add((prev, pool[i]['uid']))
        tried[i].add(at)
        p, left = pool[i], need - added + lap
        end = len(p['audio'])
        if end - at > left + 6*SR:          # 마지막 것은 모자란 만큼만, 조용한 곳에서 끊음
            goal = at + max(left, 4*SR)
            end = gap_cut(p['audio'], goal, 4*SR, 4*SR, P, side) or quiet(p['audio'], goal - 4*SR, goal + 4*SR)
            if end - at < 2*SR: end = goal
        used[i] += 1; count += 1
        base = p.get('s0', p.get('base', 0))
        q = dict(p, audio=p['audio'][at:end], t=origin(p, at), t_end=origin(p, end), base=p.get('base', 0) + at, s0=base + at,
                 e0=base + end, uid=('fill', p['uid'], used[i]), of=p['uid'], loop=True, long=False)
        q['cuts'] = [(x, y) for x, y in p.get('cuts', ()) if q['t'] <= x < q['t_end']]
        S[k].append(q); added += len(q['audio']) - min(lap, len(q['audio'])//2); last = q
    print(f"부족한 분량 재활용 · {('왼쪽', '오른쪽')[k]}: {mmss(total[k]/SR)} → {mmss((total[k] + added)/SR)} (다시 붙인 조각 {count}개)")
    FILLED[side] = added/SR
    print(f"재활용한 분량 {mmss(added/SR)} (원래 분량의 {added/total[k]:.1f}배)")
    if added > 3*total[k]: print(f"같은 소리를 여러 번 되풀이합니다(원래 분량의 약 {added/total[k]:.0f}배). 이런 음원은 '부족한 분량 재활용'를 끄는 편이 낫습니다.")

def reorder(v, P):                # 원본 번갈아에서의 '겹치는 순서': 앞의 몇 조각 중 바로 앞 소리와 가장 비슷한 것을 이음
    unit = P['pair_unit_s'] > 0
    if P.get('keep_order') or len(v) < 1 or not (unit or P['pair_window'] > 1): return v
    if unit: pool = pair_units(v, P)
    else: pool = [dict(q, s0=q['s0'] + p.get('base', 0), e0=q['e0'] + p.get('base', 0)) for p in v for q in phrases(p)]
    out, heads = [pool.pop(0)], {}
    def head(q):
        if id(q) not in heads: heads[id(q)] = edge_shape(q['audio'][:4*SR], q['side'])
        return heads[id(q)]
    while pool:
        tail = edge_shape(out[-1]['audio'][-4*SR:], out[-1]['side'])
        near = range(len(pool) if unit else min(int(P['pair_window']), len(pool)))
        i = min(near, key=lambda i: shape_gap(tail, head(pool[i])) + (float(P['pair_stay'])/10 if i else 0))
        out.append(pool.pop(i))
    return out

def mirror_balance(seq, P):       # 원본 소리 모드: 많은 쪽 장면 일부를 제자리에서 좌우만 뒤집어 분량을 맞춤(순서는 그대로)
    total = {s: sum(len(q['audio']) for q in seq if q['side'] == s) for s in 'LR'}
    long = max('LR', key=total.get); short = 'R' if long == 'L' else 'L'
    need = (total[long] - total[short])/2
    if need < 8*SR: return seq, []
    units = []
    for p in seq:                 # 긴 장면은 20초 안팎의 조용한 곳에서 나눔(뒤집지 않은 조각은 다시 그대로 이어짐)
        k = round(len(p['audio'])/(20*SR))
        units += [g[0] for g in split_scenes([p], k)] if p['side'] == long and k > 1 else [p]
    shapes = {}
    def shape(q):
        if id(q) not in shapes: shapes[id(q)] = np.array(wave_shape(q), float)
        return shapes[id(q)]
    def one_sided(q):
        lv = frames(q['audio']); return np.median(np.abs(lv[:, 0] - lv[:, 1])) >= 3
    own = [q for q in units if q['side'] == short]     # 적은 쪽에 원래 있던 장면
    cand = [q for q in units if q['side'] == long and len(q['audio']) >= 8*SR and one_sided(q)]
    chosen, moved = [], []
    def score(q):                 # 적은 쪽의 가까운 장면과 파형이 비슷할수록, 이미 고른 곳과 멀수록 먼저
        like = min((shape_gap(shape(q), shape(o)) + min(1.0, abs(q['t'] - o['t'])/600)/2 for o in own), default=0.0)
        return (like + max([0.0] + [1 - abs(q['t'] - t)/120 for t in chosen]), q['t'])
    while need >= 4*SR:
        ok = [q for q in cand if len(q['audio']) <= 2*need]
        if not ok: break
        q = min(ok, key=score); cand = [c for c in cand if c is not q]
        q['audio'] = q['audio'][:, ::-1]; q['side'] = short; q['swapped'] = True
        need -= len(q['audio']); chosen.append(q['t'])
        moved.append(f"{mmss(q['t'])} ({len(q['audio'])/SR:.0f}초) {long}→{short}")
    return units, moved

def label_both(seq):              # 좌우 따로 나는 녹음의 조각: 20초 안팎으로 나누고 큰 쪽 귀를 표시(버리는 소리 없이, 분량 맞춤용)
    out = []
    for p in seq:
        if p['side'] != 'B': out.append(p); continue
        k = round(len(p['audio'])/(20*SR))
        for q in ([g[0] for g in split_scenes([p], k)] if k > 1 else [p]):
            e = (q['audio']**2).sum(0); q['side'] = 'L' if e[0] >= e[1] else 'R'
            out.append(q)
    return out

def cut_gap(P):   # 원본 템포에서 잘린 자리에 둘 틈(초)
    return max(0.0, float(P['flow_pause_s'])) if P['keep_flow'] else 0.0

def gapped(P):    # stitch 에서 원본과 이어지지 않는 자리를 겹치지 않고 띄움
    v = float(P['flow_pause_s']) if P['keep_flow'] else 0.0
    return dict(P, xfade_s=-v, flow_cross=v < 0) if v else P     # 음수: 그만큼 겹쳐 넘김(조용한 길이에 맞춰 줄이지 않음)

def hold_sides(seq, P):   # 원본 템포: 최소 장면 길이보다 짧은 좌우 전환은 좌우를 뒤집어 옆 장면에 합침. (조각, 뒤집은 곳 수)
    need = float(P['min_scene_s'])*SR
    if need <= 0 or len(seq) < 2: return seq, 0
    size = lambda runs, s=None: sum(len(q['audio']) for r in runs for q in r if s in (None, q['side']))
    runs = []                     # 같은 귀가 이어지는 조각 묶음
    for q in seq:
        if runs and runs[-1][0]['side'] == q['side']: runs[-1].append(q)
        else: runs.append([q])
    blocks, short = [], []        # blocks: [귀, 묶음들]. 귀가 None 이면 옆의 긴 장면을 따름
    def flush():
        if not short: return
        if size(short) < need: blocks.append([None, list(short)])
        else:                     # 짧은 전환이 계속되면 최소 길이씩 모아 많이 나온 귀로
            chunks, cur = [], []
            for r in short:
                cur.append(r)
                if size(cur) >= need: chunks.append(cur); cur = []
            if cur: chunks[-1] += cur
            blocks.extend([max('LR', key=lambda s: size(c, s)), c] for c in chunks)
        short.clear()
    for r in runs:
        if size([r]) < need: short.append(r)
        else: flush(); blocks.append([r[0]['side'], [r]])
    flush()
    whole = max('LR', key=lambda s: size(runs, s))
    for i, b in enumerate(blocks):
        if b[0] is None:
            b[0] = blocks[i-1][0] if i else blocks[i+1][0] if len(blocks) > 1 else whole
    out = []
    for side, group in blocks:
        for q in (q for r in group for q in r):
            if q['side'] != side:
                q = dict(q, audio=big_copy(q['audio'][:, ::-1]), side=side, swapped=not q.get('swapped'), held=True)
            out.append(q)
    ramp = np.linspace(0, 1, SR//200, dtype=np.float32)[:, None]   # 원본에서 붙어 있던 곳에서 뒤집히면 틱 소리 방지(5ms)
    for a, b in zip(out, out[1:]):
        if contiguous(a, b) and bool(a.get('held')) != bool(b.get('held')):
            n = min(len(ramp), len(a['audio']), len(b['audio']))
            if n: a['audio'][-n:] *= ramp[:n][::-1]; b['audio'][:n] *= ramp[:n]
    count = sum(1 for i, q in enumerate(out) if q.get('held') and not (i and out[i-1].get('held')))
    return out, count

def original_order(seq, P, blows=()):   # 원본 소리 모드 + 원래 순서: 지울 장면만 빠진 채 원본 순서대로, 미미후는 원래 자리에
    home = seq[0]['side'] if seq else 'L'
    items = sorted([(q['t'], 0, q) for q in seq] + [(t, 1, v) for t, v in blows], key=lambda v: v[:2])
    groups = []                   # [바람인지, 좌우를 뒤집었는지, 내용]
    for t, blow, q in items:
        if blow: groups.append([True, None, (t, q)]); continue
        if P['brain_on'] and q['side'] != home:       # 뇌 핥기는 모두 처음 귀에 맞춰 움직임이 끊기지 않게
            q = dict(q, audio=q['audio'][:, ::-1], side=home, swapped=not q.get('swapped'))
        flag = bool(q.get('swapped')) and not q.get('held')   # 합치려고 뒤집은 곳은 따로 페이드하지 않음
        if groups and not groups[-1][0] and groups[-1][1] == flag: groups[-1][2].append(q)
        else: groups.append([False, flag, [q]])
    fade_s = max(0.05, float(P['scene_fade_s']))
    parts, placed, spots, pos = [], [], [], 0
    for i, (blow, _, g) in enumerate(groups):
        if blow:
            t, raw = g
            o = np.array(raw, np.float32) * 10**(P['blow_gain_db']/20)
            _ramp(o, P['blow_fade_s'], P['blow_fade_s'])
            spots.append((pos, pos + len(o), int((o[:, 1]**2).sum() > (o[:, 0]**2).sum()), t))
        else:
            if i and cut_gap(P) and not groups[i-1][0] and not contiguous(groups[i-1][2][-1], g[0]):
                parts.append(np.zeros((int(cut_gap(P)*SR), 2), np.float32)); pos += len(parts[-1])
            audio, at = stitch(g, gapped(P))
            o = big_copy(audio)
            soft = lambda j: 0 if not 0 <= j < len(groups) else 0.3 if groups[j][0] else min(fade_s, len(o)/SR/3)
            _ramp(o, soft(i-1), soft(i+1))             # 좌우가 뒤집히는 곳은 작아졌다 커짐
            placed += [(q['side'], q, pos/SR + t) for q, t in zip(g, at) if t is not None]
        parts.append(o); pos += len(o)
    mix = big_cat(parts) if parts else big((0, 2))
    total = {s: sum(len(q['audio']) for q in seq if q['side'] == s)/SR for s in 'LR'}
    print(f"원본 순서 그대로 이어 붙임: 왼쪽 {mmss(total['L'])} / 오른쪽 {mmss(total['R'])}")
    print(f'원래 자리에 넣은 미미후 {len(spots)}개')
    return mix, placed, spots

def alternate_original(left, right, P, blows=(), forced=()):
    """음원 하나: 원본 스테레오 장면을 좌·우 번갈아(겹치지 않음). 바뀌는 자리에서 작아졌다 커지고, 쉬는 시간과 미미후도 그 자리에 넣음.
    뇌 핥기를 켜면 모든 장면을 처음 귀 쪽에 맞춰 놓아 움직임이 끊기지 않게 함"""
    S = [sorted(v, key=lambda p: p['t']) for v in (left, right)]
    for q in S[0] + S[1]:
        q['s0'] = q.get('base', 0); q['e0'] = q['s0'] + len(q['audio']); q['t_end'] = origin(q, len(q['audio']))
    S = [reorder(v, P) for v in S]
    if P['fill_short']: fill_short(S, P)
    total = [sum(len(p['audio']) for p in v) for v in S]
    both_rest = P['rest_s'] > 0
    rest = float(P['rest_s'] if both_rest else P['ear_rest_s'])
    need = max(10.0, float(P['min_scene_s']), float(P['scene_s']) if both_rest else 0.0)
    k = max(1, int(min([t for t in total if t] or [0])//((need + 6)*SR)))
    jit, rng = float(P['min_scene_jitter_s']), random.Random(int(P['blow_seed']) + 2)
    weights = [max(0.3*need, need + rng.uniform(-jit, jit)) for _ in range(k)] if jit > 0 else None
    groups = [split_scenes(v, k, weights) if v else [] for v in S]
    order = sorted((i for i in (0, 1) if S[i]), key=lambda i: S[i][0]['t'])
    turns = [(i, groups[i][n]) for n in range(k) for i in order if n < len(groups[i])]
    home = turns[0][0] if turns else 0

    fade_s, lick_fade = max(0.05, float(P['scene_fade_s'])), float(P['blow_lick_fade_s'])
    shake, jitter = float(P['rest_jitter_s']), random.Random(int(P['blow_seed']) + 1)
    pick = random.Random(int(P['blow_seed'])); lo, hi = sorted((P['blow_gap_min_s'], P['blow_gap_max_s']))
    queue = sorted(blows, key=lambda v: v[0]); wait, last = pick.uniform(lo, hi), 0.0
    after = P['blow_after_s']
    if not any(sum(len(q['audio']) for q in g) >= after*SR for _, g in turns): after = 0
    per = max(1, int(P['blow_per_spot'])) if P['blow_after_s'] else 1
    first = 0.0 if P['blow_after_s'] else float(P['blow_first_s'])
    ear = 0 if P['blow_left_first'] else 1
    parts, placed, spots, pos, came_from_blow = [], [], [], 0, False
    silent = lambda sec_: np.zeros((max(0, int(sec_*SR)), 2), np.float32)
    for n, (i, g) in enumerate(turns):
        audio, at = stitch(g, gapped(P))
        o = big_copy(audio)
        flip = bool(P['brain_on']) and i != home
        if flip: o = big_copy(o[:, ::-1])
        take, size = [], len(o)/SR
        if n < len(turns) - 1 and (pos + len(o))/SR - last >= wait and (pos + len(o))/SR >= first:
            while len(take) < per:
                j = next((j for j, (t, _) in enumerate(queue) if t in forced or size >= after), None)
                if j is None: break
                take.append(queue.pop(j))
        if n: _ramp(o, min(lick_fade if came_from_blow else fade_s, size/3), 0)
        if n < len(turns) - 1: _ramp(o, 0, min(lick_fade if take else fade_s, size/3))
        placed += [('LR'[i], dict(q, swapped=bool(q.get('swapped')) != flip), pos/SR + t) for q, t in zip(g, at) if t is not None]
        parts.append(o); pos += len(o)
        if n == len(turns) - 1: break
        r = max(0.0, rest + jitter.uniform(-shake, shake)) if shake > 0 and rest > 0 else rest
        r = max(r, cut_gap(P))
        came_from_blow = bool(take)
        if not take:
            parts.append(silent(r)); pos += len(parts[-1]); continue
        begin = pos
        parts.append(silent(P['blow_pre_s'])); pos += len(parts[-1])
        for m, (t, raw) in enumerate(take):
            v = np.array(raw, np.float32) * 10**(P['blow_gain_db']/20)
            if int((v[:, 1]**2).sum() > (v[:, 0]**2).sum()) != ear: v = v[:, ::-1].copy()
            _ramp(v, P['blow_fade_s'], P['blow_fade_s'])
            if m: parts.append(silent(0.5)); pos += len(parts[-1])
            spots.append((pos, pos + len(v), ear, t)); parts.append(v); pos += len(v)
        parts.append(silent(max(P['blow_resume_s'], r - (pos - begin)/SR))); pos += len(parts[-1])
        last = spots[-1][1]/SR; ear = 1 - ear; wait = pick.uniform(lo, hi)
    for t, _ in queue:
        if t in forced: print(f'직접 고른 미미후 {mmss(t)}: 넣을 쉬는 자리가 없어 뺌')
    mix = big_cat(parts) if parts else big((0, 2))
    if not all(total): print('한쪽 귀의 소리만 남아 좌우를 번갈아 놓지 못했습니다.')
    elif min(total) < need*SR: print(f'한쪽 귀의 분량이 최소 장면 길이 {need:g}초보다 짧습니다.')
    for i, name in enumerate(('왼쪽', '오른쪽')):
        if groups[i]:
            sizes = [sum(len(q['audio']) for q in g)/SR for g in groups[i]]
            print(f'원본 번갈아 · {name}: 장면 {len(sizes)}개, {min(sizes):.0f}~{max(sizes):.0f}초')
    print(f'쉬는 자리에 넣은 미미후 {len(spots)}개')
    return mix, placed, spots

def cut_longer(L, R, ends, P):
    """긴 쪽 끝을 짧은 쪽에 맞춤. ends: 긴 핥기가 끝나는 [귀 번호, 샘플 위치] → (L, R, 결과 길이, 끝 페이드 초)"""
    n = min(len(L), len(R)); fade_s = P['trim_fade_s']
    if max(len(L), len(R)) > n:
        k = 0 if len(L) > n else 1
        long = (L, R)[k]
        floor = min(len(long), max((e for j, e in ends if j == k), default=0))   # 이 앞은 지우지 않음
        print(f'긴 쪽 끝 {(len(long)-max(n, floor))/SR:.1f}초 자름')
        c = gap_cut(long[:n], n, 4*SR, 0, P, 'LR'[k]) if P.get('quiet_edges') else None
        if c is not None:       # 긴 쪽만 틈에서 마침. 짧은 쪽은 자기 끝까지
            c = max(c, floor)
            m = min(SR//5, c); long[c-m:c] *= np.linspace(1, 0, m, dtype=np.float32)[:, None]; long[c:] = 0
        else:
            c = quiet(long, n - 4*SR, n)
            if detect.db(long[c:c+F]).max() > detect.db(long[:n]).max() - 12: fade_s = P['hard_fade_s']
            n = c or n
    keep_to = max((e for _, e in ends), default=0)
    if keep_to > n:          # 긴 핥기는 끝을 자르지 않음. 짧은 쪽은 무음
        n = keep_to
        L, R = (padded(v, n) for v in (L, R))
        print('긴 핥기를 자르지 않으려고 끝부분은 한쪽만 들릴 수 있음')
    return L, R, n, fade_s

def swap_centers(n, count):       # 좌우를 바꾸는 샘플 위치
    return [round(n/(count+1)*i) for i in range(1, count+1)]

def swapped_at(t, n, count):      # 결과 샘플 위치 t가 좌우를 바꾼 구간인지
    return sum(c <= t for c in swap_centers(n, count)) % 2 == 1

def swap_sides(mix, count, fade_s):   # 길이를 count+1 등분한 곳마다 좌우를 바꿈. 서서히 작아진 뒤 반대쪽에서 서서히 커짐(중앙을 지나지 않음)
    n = len(mix); part = n/(count+1)
    k = max(2, int(min(max(0.05, float(fade_s))*SR, part/3)))
    centers = swap_centers(n, count)
    edges = [0] + centers + [n]
    for seg in range(1, len(edges) - 1, 2):
        for s in range(edges[seg], edges[seg+1], 10*SR):
            e = min(edges[seg+1], s + 10*SR); mix[s:e] = np.array(mix[s:e][:, ::-1])
    r = np.sin(np.linspace(0, np.pi/2, k, dtype=np.float32))[:, None]
    for c in centers:
        a, b = mix[max(0, c-k):c], mix[c:c+k]
        a *= r[::-1][k-len(a):]; b *= r[:len(b)]
    print(f"좌우 바꿈 {count}번: {', '.join(mmss(c/SR) for c in centers)} (작아지고 커지는 시간 각 {k/SR:.1f}초)")

def brain_points(n, P):           # 뇌 핥기의 움직임: (샘플 위치, 좌우 위치 0=원래 귀 · 0.5=중앙 · 1=반대쪽)
    move, hold, jit = max(0.3, float(P['brain_move_s'])), max(0.0, float(P['brain_hold_s'])), float(P['brain_jitter_s'])
    stay, width, count = max(0.0, float(P['brain_center_s'])), min(100.0, max(0.0, float(P['brain_width'])))/100, int(P['brain_count'])
    rng = random.Random(int(P['blow_seed']) + 3)
    vary = lambda v, least: max(least, v + rng.uniform(-jit, jit)) if jit > 0 else max(least, v)
    def path(a, b, full):         # a→b. full: 한쪽 귀에서 반대쪽 귀까지 가는 시간
        if stay > 0 and a != 0.5 and min(a, b) < 0.5 <= max(a, b):
            return [(abs(0.5 - a)*full, 0.5), (stay, 0.5)] + ([(abs(b - 0.5)*full, b)] if b != 0.5 else [])
        return [(abs(b - a)*full, b)]
    xs, ys, here, there = [0.0], [0.0], 0.0, width
    def add(steps):
        for seconds_, y in steps: xs.append(xs[-1] + seconds_*SR); ys.append(y)
    if count > 0:                 # 정한 횟수만: 길이를 똑같이 나눈 곳에서
        for i in range(1, count+1):
            steps = path(here, there, vary(move, 0.3))
            begin = n*i/(count+1) - sum(v for v, _ in steps)*SR/2
            if begin > xs[-1]: xs.append(begin); ys.append(here)
            add(steps); here, there = there, here
        xs.append(max(n, xs[-1] + 1)); ys.append(here)
    else:
        while xs[-1] < n and width > 0:
            h = vary(hold, 0.0) if hold > 0 else 0.0
            if h > 0: add([(h, here)])
            add(path(here, there, vary(move, 0.3))); here, there = there, here
    return np.array(xs), np.array(ys)

def brain_lick(mix, P, keep=()):  # 뇌 핥기(脳舐め): 소리가 중앙을 지나 반대쪽 귀로 감. keep: 그대로 둘 구간(샘플)
    n = len(mix)
    if not n: return
    xs, ys = brain_points(n, P)
    if len(xs) < 2: return
    for s in range(0, n, 10*SR):
        e = min(n, s + 10*SR); t = np.arange(s, e)
        i = np.clip(np.searchsorted(xs, t, 'right') - 1, 0, len(xs) - 2)
        f = np.clip((t - xs[i])/np.maximum(xs[i+1] - xs[i], 1), 0, 1)
        w = ((ys[i] + (ys[i+1] - ys[i])*(1 - np.cos(np.pi*f))/2)*np.pi/2).astype(np.float32)
        for a, b in keep:
            if a < e and b > s: w[max(0, a-s):b-s] = 0
        m = np.array(mix[s:e])
        mix[s:e] = m*np.cos(w)[:, None] + m[:, ::-1]*np.sin(w)[:, None]
    mode = f"{int(P['brain_count'])}번" if P['brain_count'] > 0 else '끝까지 반복'
    print(f"뇌 핥기: {mode}, 가는 시간 {float(P['brain_move_s']):g}초, 머무는 시간 {float(P['brain_hold_s']):g}초")

def balance(pieces, split_long=False):   # 긴 쪽 장면을 통째로 L/R 스왑해 짧은 쪽으로
    total = {s: sum(len(p['audio']) for p in pieces if p['side'] == s) for s in 'LR'}
    long = max('LR', key=total.get); need = abs(total['L'] - total['R']) / 2
    cand = []
    for p in pieces:
        if p['side'] == long and not p.get('long') and len(p['audio']) >= 20*SR:
            lv = frames(p['audio'])
            if np.median(np.abs(lv[:, 0] - lv[:, 1])) >= 10: cand.append(p)
    chosen, moved = [], []
    P_long = D['keep_long_s']*SR
    mid = pieces[len(pieces)//2]['t']
    while need > 10*SR:
        ok = [p for p in cand if len(p['audio']) <= need * 1.3]
        if not ok: break
        p = (max(ok, key=lambda q: (min(abs(q['t']-c) for c in chosen), -q['t'])) if chosen
             else min(ok, key=lambda q: (abs(q['t']-mid), q['t'])))
        cand = [q for q in cand if q is not p]; chosen.append(p['t']); need -= len(p['audio'])
        p['audio'] = p['audio'][:, ::-1]; p['side'] = 'L' if long == 'R' else 'R'
        p['swapped'] = True
        moved.append(f"{mmss(p['t'])} ({len(p['audio'])/SR:.0f}초) {long}→{p['side']}")
    # 장면이 통째로 옮기기엔 너무 길면 긴 쪽 끝이 크게 잘려 버림 → 쉼에서 나눈 구절을 옮김
    other = 'L' if long == 'R' else 'R'
    while need >= 8*SR:           # 구절은 8초부터
        best = None
        for idx, p in enumerate(pieces):
            if p['side'] != long or p.get('swapped') or len(p['audio']) < 20*SR: continue
            lv = frames(p['audio'])
            if np.median(np.abs(lv[:, 0] - lv[:, 1])) < 10: continue
            ph = phrases(dict(p, long=False) if split_long else p)
            for k, q in enumerate(ph):
                n = len(q['audio'])
                if len(ph) < 2 or n < 8*SR or n > need*1.3: continue
                far = min((abs(q['t'] - c) for c in chosen), default=abs(q['t'] - mid))
                key = (min(n, need), far if chosen else -far, -q['t'])
                if best is None or key > best[0]: best = (key, idx, ph, k)
        if best is None: break
        _, idx, ph, k = best
        q = ph[k]; n = len(q['audio']); a0, s0, e0 = pieces[idx]['audio'], q['s0'], q['e0']
        parts = []
        for s, e, side, sw in ((0, s0, long, False), (s0, e0, other, True), (e0, len(a0), long, False)):
            if e <= s: continue
            src = pieces[idx]
            part = dict(src, audio=a0[s:e][:, ::-1] if sw else a0[s:e], side=side, t=origin(src, s), swapped=sw)
            part['cuts'] = [(cs, ce) for cs, ce in src.get('cuts', ()) if origin(src, s) <= cs < origin(src, e)]
            part['uid'], part['base'] = src['uid'], src.get('base', 0) + s
            if split_long: part['long'] = 0 < P_long <= e - s
            parts.append(part)
        pieces[idx:idx+1] = parts
        need -= n; chosen.append(q['t'])
        moved.append(f"{mmss(q['t'])} ({n/SR:.0f}초, 구절) {long}→{other}")
    return moved

def limiter(a, ceil):
    step = 10*SR                  # 긴 결과에서 메모리를 아끼려고 10초씩
    peak = big((len(a),))
    for s in range(0, len(a), step): peak[s:s+step] = np.abs(a[s:s+step]).max(1)
    over = np.nonzero(peak > ceil)[0]
    if not len(over): return a, [], 0.0
    groups = np.split(over, np.nonzero(np.diff(over) > SR//10)[0] + 1)
    events = [(g[0]/SR, float(20*np.log10(peak[g].max()/ceil))) for g in groups]
    del over, groups
    need = lambda s, e: np.minimum(1, ceil / np.maximum(peak[s:e], 1e-9))
    B = SR // 1000; blk = np.empty((len(a) + B - 1) // B, np.float32)
    for s in range(0, len(a), step):
        v = need(s, s + step); at = np.arange(0, len(v), B)
        blk[s//B:s//B + len(at)] = np.minimum.reduceat(v, at)
    g, cur = np.empty_like(blk), 1.0
    rel = 1 - np.exp(-1/80)
    for i in range(len(blk)):
        cur = min(blk[i:i+6].min(), cur + (1-cur)*rel); g[i] = cur
    out, xp, low = big(a.shape), np.arange(len(g))*B, 1.0
    for s in range(0, len(a), step):
        e = min(s + step, len(a))
        gain = np.minimum(np.interp(np.arange(s, e), xp, g), need(s, e))
        low = min(low, float(gain.min()))
        out[s:e] = a[s:e] * gain[:, None].astype(np.float32)
    return out, events, float(-20*np.log10(low))

def read_back(f):                # 저장한 파일을 조금씩 풀어 (초, ffmpeg 종료 코드, 최대 크기)
    r = subprocess.Popen(['ffmpeg', '-v', 'error', '-i', str(f), '-vn', '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-'],
                         stdout=subprocess.PIPE, creationflags=detect.NOWIN)
    top, count = 0.0, 0
    with r:
        for b in iter(lambda: r.stdout.read(1 << 22), b''):
            count += len(b)
            if len(b) >= 4: top = max(top, float(np.abs(np.frombuffer(b, np.float32, len(b)//4)).max()))
    return count / (8*SR), r.returncode, top

def source_kbps(files):           # 원본 소리의 평균 비트레이트(영상은 빼고 소리만 따로 재 봄)
    best = 0
    with tempfile.TemporaryDirectory(dir=TEMP_ROOT, prefix='_work_tmp_kbps_') as tmp:   # C: 의 시스템 임시 폴더 대신 고른 임시 위치에
        t = Path(tmp) / 'a.mka'
        for f in files:
            r = subprocess.run(['ffmpeg', '-hide_banner', '-y', '-i', str(f), '-map', '0:a:0', '-c', 'copy', str(t)],
                               capture_output=True, creationflags=detect.NOWIN)
            m = re.search(r'Duration: (\d+):(\d+):([\d.]+)', r.stderr.decode('utf-8', 'replace'))
            if r.returncode or not m: continue
            d = int(m[1])*3600 + int(m[2])*60 + float(m[3])
            if d > 0: best = max(best, round(t.stat().st_size * 8 / d / 1000))
    return best or 320

def stream_kind(f, sample_format=False):
    r = subprocess.run(['ffmpeg', '-hide_banner', '-i', str(f)], capture_output=True, creationflags=detect.NOWIN)
    text = r.stderr.decode('utf-8', 'replace')
    if sample_format:
        m = re.search(r'Audio: \w+.*? Hz, [^,]+, ([^,\r\n]+)', text)
        return m[1].strip() if m else ''
    m = re.search(r'Audio: (\w+)[^,]*, (\d+) Hz, ([^,]+)', text)
    return m.groups() if m else None

class NoRoom(Exception): pass

class Ram:                        # ffmpeg 출력을 담는 램 버퍼
    def __init__(self, size):
        self.buf, self.n = held(np.empty(size, np.uint8)), 0
    def run(self, cmd):
        view = memoryview(self.buf)
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, creationflags=detect.NOWIN) as p:
            while True:
                got = p.stdout.readinto(view[self.n:self.n + (1 << 22)])
                if not got:
                    if self.n == len(view) and p.stdout.read(1): p.kill(); raise NoRoom
                    break
                self.n += got
        return p.returncode

def decode_raw(files, raw, ram=None):   # 형식이 같은 조각은 한 흐름으로 이어서 풂(경계에서 파형이 끊기지 않게)
    out_args = ['-vn', '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-']
    def sink():
        if ram is None: return open(raw, 'wb', opener=short_lived)
        ram.n = 0; return contextlib.nullcontext()
    def pour(cmd, o):
        if ram: return ram.run(cmd)
        return subprocess.run(cmd, stdout=o, creationflags=detect.NOWIN).returncode
    kinds = {stream_kind(f) for f in files} if len(files) > 1 else set()
    if len(kinds) == 1 and None not in kinds:
        lst = raw.with_suffix('.txt')
        lst.write_text(''.join("file '%s'\n" % str(f).replace("'", "'\\''") for f in files), 'utf-8')
        with sink() as o:
            code = pour(['ffmpeg', '-v', 'error', '-f', 'concat', '-safe', '0', '-i', str(lst), *out_args], o)
        lst.unlink()
        if code == 0: return
        print('조각을 한 번에 풀지 못해 하나씩 풉니다.')
    with sink() as o:
        for f in files:
            cmd = ['ffmpeg', '-v', 'error', '-i', str(f), *out_args]
            code = pour(cmd, o)
            if code: raise subprocess.CalledProcessError(code, cmd)

def decode_ram(files, raw):       # 램에 담을 수 있으면 배열, 아니면 None
    secs = [duration(f) for f in files]
    size = (int(sum(secs)*SR*1.02) + SR*len(files))*8
    if not all(secs) or not spare(size): return None
    try:
        ram = Ram(size); decode_raw(files, raw, ram)
    except (NoRoom, MemoryError):
        raw.with_suffix('.txt').unlink(missing_ok=True)
        return None
    x = ram.buf[:ram.n//8*8].view(np.float32).reshape(-1, 2); x.flags.writeable = False
    return x

def duration(f):                  # 조각 하나의 길이(초). 모르면 0
    r = subprocess.run(['ffmpeg', '-hide_banner', '-i', str(f)], capture_output=True, creationflags=detect.NOWIN)
    m = re.search(r'Duration: (\d+):(\d+):([\d.]+)', r.stderr.decode('utf-8', 'replace'))
    return int(m[1])*3600 + int(m[2])*60 + float(m[3]) if m else 0

def part_thumps(files, x):        # 조각 첫 1초에 주변보다 20dB 이상 튀는 순간 소리가 있는지
    found, at = [], 0.0
    for f in files:
        head = x[int(at*SR):int((at+5)*SR)]
        if len(head) >= 2*SR:
            lv = frames(head).max(1)
            ref = max(float(np.median(lv[20:])), -60.0)
            i = int(np.argmax(lv[:20]))
            if lv[i] - ref >= 20: found.append((f.name, at + i*0.05, float(lv[i] - ref)))
        at += duration(f)
    return found

def soften_jumps(mix, start, rise, most=30):   # most: 한 번에 줄이는 한도(dB). 원본 템포는 끊긴 것처럼 들리지 않게 작게
 #    1초 사이에 rise dB 넘게 커지는 곳(이음새·원본 모두)은 소리가 시작하는 지점부터 서서히 올림
    hit = set()
    level = lambda i: detect.db(mix[i*SR:(i+1)*SR]).max()
    for turn in range(1, 5 if most >= 30 else 2):      # 한도가 작으면 한 번만(되풀이하면 쌓임)
        found = False
        for i in range(max(1, int(start) + 1), (len(mix) - 1)//SR):
            a, b = level(i-1), level(i)
            if b - a < rise or b <= -40: continue
            lv = frames(mix[(i-1)*SR:(i+1)*SR]).max(1)
            on = (i-1)*SR + (int(np.argmax(np.diff(lv))) + 1)*F
            if turn > 2: on = i*SR          # 시작점을 잘못 짚었으면 그 1초 처음부터
            cut = min(b - a - rise + 4, most)          # 직전이 완전 무음이어도 과하게 줄이지 않음
            head, n = min(SR//10, on), min(int(max(turn + 1, cut/7)*SR), len(mix) - on)
            db = np.concatenate((np.linspace(0, -cut, head), np.linspace(-cut, 0, n))).astype(np.float32)
            mix[on-head:on+n] *= (10**(db/20))[:, None]
            hit.add(i); found = True
        if not found: break
    return len(hit)

def write_csv(path, rows):
    rows = [[i18n.english(str(c)) for c in rows[0]], *rows[1:]]       # 열 이름은 영어
    with open(path, 'w', encoding='utf-8-sig', newline='') as f: csv.writer(f).writerows(rows)

def bitrate(choice, fmt, files):  # choice: 'source' 또는 숫자(kbps)
    if fmt in ('wav', 'flac'): return 0
    k = source_kbps(files) if choice == 'source' else int(choice)
    k = max(64, min(k, 500 if fmt == 'ogg' else 320))
    print(f'저장 형식: {fmt} {k}kbps', flush=True)
    return k

def fit(text, room):    # 리눅스·안드로이드의 파일 이름 한도는 255바이트(한글·일본어는 한 글자 3바이트). 끝의 번호는 남기고 가운데를 줄임
    if os.name == 'nt' or len(text.encode()) <= room: return text
    head, tail = text[:-12], text[-12:]
    while head and len((head + '…' + tail).encode()) > room: head = head[:-1]
    return head + '…' + tail

def target(folder, title, tail, ext):    # 같은 이름은 (2), (3)… 윈도우 경로 한도를 넘을 때만 이름을 줄임
    folder.mkdir(parents=True, exist_ok=True)
    title = title[:max(20, 250 - len(str(folder)) - len(tail) - len(ext) - 6)]
    title = fit(title, 240 - len((tail + ext).encode()))
    n, name = 1, title + tail
    while (folder / (name + ext)).exists():
        n += 1; name = f'{title}{tail} ({n})'
    return folder / name

def encode(a, path, fmt, kbps, show_peak=False):   # 임시 파일에 저장하고 검사를 통과해야 결과 이름을 붙임
    ext = '.' + fmt
    path = path.parent / (path.name + ext)
    tmp = path.parent / f'_saving{ext}'
    codec = {'ogg': ['-c:a', 'libvorbis', '-b:a', f'{kbps}k'],
             'm4a': ['-c:a', 'aac', '-b:a', f'{kbps}k', '-movflags', '+faststart'],
             'mp3': ['-c:a', 'libmp3lame', '-b:a', f'{kbps}k'],
             'aac': ['-c:a', 'aac', '-b:a', f'{kbps}k'],
             'opus': ['-c:a', 'libopus', '-b:a', f'{kbps}k'],
             'wav': ['-c:a', 'pcm_s16le', '-rf64', 'auto'], 'flac': ['-c:a', 'flac']}[fmt]
    cmd = ['ffmpeg', '-v', 'error', '-y', '-f', 'f32le', '-ar', str(SR), '-ac', '2', '-i', '-', *codec, str(tmp)]
    def fail(why):
        tmp.unlink(missing_ok=True)
        sys.exit(f'파일 저장에 실패했습니다: {why}')
    stream = not isinstance(a, np.ndarray)      # 이어 붙이기는 블록 흐름으로 받음(진행률은 부른 쪽)
    if not stream:
        a = np.ascontiguousarray(a, np.float32)
        if not len(a): fail('저장할 소리가 없습니다(길이 0초).')
    blocks = a if stream else (a[i:i+10*SR] for i in range(0, len(a), 10*SR))     # 나눠 보냄
    bad = sent = 0
    try:
        with subprocess.Popen(cmd, stdin=subprocess.PIPE, creationflags=detect.NOWIN) as p:
            for block in blocks:
                if not stream and len(a) > 60*SR: progress(90 + 9*sent/len(a), '파일 저장 중')
                ok = np.isfinite(block)
                if not ok.all():                  # 깨진 값은 무음으로(인코더가 도중에 멈추는 원인)
                    bad += int((~ok).sum()); block = np.where(ok, block, np.float32(0))
                try: p.stdin.write(block.tobytes())
                except OSError: break             # ffmpeg 가 먼저 끝남 → 아래에서 오류 처리
                sent += len(block)
    except BaseException:
        tmp.unlink(missing_ok=True); raise
    if p.returncode: fail(f'ffmpeg 오류 코드 {p.returncode} (위 내용 확인, 디스크 공간 확인)')
    if not sent: fail('저장할 소리가 없습니다(길이 0초).')
    # 다시 읽어 길이 확인(읽은 양만 셈)
    (got, code, top), want = read_back(tmp), sent / SR
    if code or abs(got - want) > 1: fail(f'만든 파일 길이가 다릅니다({got:.1f}초 / {want:.1f}초).')
    try:
        tmp.replace(path)
    except PermissionError:
        sys.exit(f'{path.name} 파일이 다른 프로그램에서 열려 있습니다. 닫고 다시 실행해 주세요. (새 결과는 {tmp.name})')
    if bad: print(f'깨진 소리 값 {bad}개를 무음으로 바꿨습니다.')
    print(f'길이 확인: {mmss(got)}')
    print('저장:', path)
    if show_peak: print(f'저장한 파일의 최대 크기: {20*np.log10(max(top, 1e-9)):.2f}dBFS')
    return sent / SR

def picture(path, W, spans, dur):   # scenes.png : L 파랑, R 주황, 제거 회색
    img = np.full((120, W, 3), 110, np.uint8)
    for s, e, side in spans:
        a, b = int(s/dur*W), max(int(s/dur*W)+1, int(e/dur*W))
        rows_ = slice(0, 60) if side == 'L' else slice(60, 120) if side == 'R' else slice(0, 120)
        img[rows_, a:b] = (50, 120, 220) if side == 'L' else (240, 150, 40) if side == 'R' else (60, 180, 110)
    raw = b''.join(b'\0' + r.tobytes() for r in img)
    def chunk(t, d): return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t+d))
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', W, 120, 8, 2, 0, 0, 0))
                     + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))

def number_order(f):             # 이름 속 숫자는 크기로 견줌(1, 2, 10). 편집기의 natural 과 같은 순서
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', f.name)]

def drop_same(files):             # 내용이 같은 파일(사본)은 한 번만
    sizes = [f.stat().st_size for f in files]
    seen, out = {}, []
    for f, size in zip(files, sizes):
        if sizes.count(size) > 1:
            mark = source_mark([f])
            if mark in seen:
                print(f'내용이 같은 파일은 한 번만 씁니다: {f.name} = {seen[mark]}')
                continue
            seen[mark] = f.name
        out.append(f)
    return out

def inputs(path):                 # 파일 하나 또는 조각 폴더
    p = Path(path).resolve()
    if not p.exists(): sys.exit(f'음원이 없습니다: {p}')
    files = sorted((f for f in p.iterdir() if f.suffix.lower() in detect.EXT), key=number_order) if p.is_dir() else [p]
    if not files: sys.exit(f'음원 파일이 없습니다: {p}')
    return files, fit(p.name if p.is_dir() else p.stem, 180)

def subtract(spans, holes):       # spans 에서 holes 를 뺀 나머지
    for a, b in holes:
        spans = [v for s, e in spans for v in ((s, min(e, a)), (max(s, b), e)) if v[1] - v[0] > 0.05]
    return spans

def center_spans(x, P):          # 중앙(양쪽 귀에 비슷한 크기로 나는) 소리 구간, 초 단위
    n = len(x) // SR
    lv = np.array([detect.db(x[i*SR:(i+1)*SR]) for i in range(n)])
    d = np.abs(lv[:, 0] - lv[:, 1])
    for i in range(n):              # 무음인 1초는 앞의 상태를 따름
        if lv[i].max() < -50: d[i] = d[i-1] if i else 99
    d = np.array([np.median(d[max(0, i-1):i+2]) for i in range(n)])
    edge = lambda i: quiet(x, (i-0.5)*SR, (i+0.5)*SR)/SR
    return [(edge(i), edge(j)) for i, j in detect.runs(d < P['drop_center_db']) if j - i >= P['drop_center_min_s']]

def split_center(x, spans, P):   # 중앙 판정 구간 → (한 소리라서 지울 곳, 좌우가 따로 나는 곳)
    def corr(i):                  # 1초의 좌우 상관(±1ms 안의 최대). 한중앙 한 소리면 높고, 따로 나면 0 근처
        a, b = (np.asarray(x[i*SR:(i+1)*SR, c], np.float64) for c in (0, 1))
        a, b = a - a.mean(), b - b.mean()
        r = np.fft.irfft(np.fft.rfft(a, 2*SR) * np.conj(np.fft.rfft(b, 2*SR)), 2*SR)
        return max(np.abs(r[:49]).max(), np.abs(r[-48:]).max()) / np.sqrt((a*a).sum()*(b*b).sum() + 1e-20)
    single = np.zeros(len(x)//SR + 1, bool); apart = single.copy()
    for s, e in spans:
        i, j = int(s), min(int(np.ceil(e)), len(x)//SR)
        if j <= i: continue
        v = np.array([corr(k) for k in range(i, j)])
        one = np.array([np.median(v[max(0, k-1):k+2]) for k in range(len(v))]) >= P['both_corr']
        single[i:j] |= one; apart[i:j] |= ~one
    def clip(mask):               # 1초 표시를 원래 구간 경계에 맞춤
        return [(max(s, float(i)), min(e, float(j))) for i, j in detect.runs(mask) for s, e in spans if min(e, j) - max(s, i) > 0.05]
    both = []
    for s, e in clip(apart):
        # 손으로 만지다 한쪽이 잠깐 커져 끊긴 것은 잇되, 뇌 핥기·키스는 넘어가지 않음
        if both and s - both[-1][1] <= P['both_gap_s'] and not single[int(np.ceil(both[-1][1])):int(s)].any():
            both[-1] = (both[-1][0], e)
        else: both.append((s, e))
    return clip(single), [(s, e) for s, e in both if e - s >= P['both_min_s']]

def insert_both(mix, rows, spots, both, P):   # 좌우가 이미 다 나는 구간은 겹치지 않고 원래 순서 자리에 그대로 끼움
    if not both: return mix, rows, spots
    cuts, last = [], 0
    for p in both:
        later = [r[7] for r in rows[1:] if sec(r[2]) > p['t'] and r[7]*SR < len(mix)]
        c = int(min(later)*SR) if later else len(mix)
        if 0 < c < len(mix): c = quiet(mix, c - 4*SR, c + 4*SR)
        for s, e, _, _ in spots:            # 미미후 한중앙은 피함
            if s < c < e: c = e
        last = max(last, min(c, len(mix))); cuts.append(last)
    edges = [0] + cuts + [len(mix)]
    parts, kind = [], []
    for k, (a_, b_) in enumerate(zip(edges, edges[1:])):
        if b_ > a_: parts.append(mix[a_:b_]); kind.append((a_, b_, None))
        if k < len(both): parts.append(both[k]['audio']); kind.append((None, None, k))
    places = []
    out = join(parts, P, trim=False, places=places)
    def moved(t):                           # 끼우기 전 위치(샘플) → 끼운 뒤 위치
        for (a_, b_, k), at in zip(kind, places):
            if k is None and a_ <= t < b_: return at + t - a_
        return t + len(out) - len(mix)
    for r in rows[1:]: r[7] = moved(int(r[7]*SR))/SR
    spots = [(moved(s), moved(e - 1) + 1, k_, t) for s, e, k_, t in spots]
    for (a_, b_, k), at in zip(kind, places):
        if k is not None:
            p = both[k]; n = len(p['audio'])
            rows.append(['양쪽', k+1, mmss(p['t']), mmss(origin(p, n)), '', round(float(detect.db(p['audio']).max()), 1), '', at/SR, round(n/SR, 1)])
    print(f"좌우가 따로 나는 구간 {len(both)}개({sum(len(p['audio']) for p in both)/SR:.0f}초)는 겹치지 않고 그대로 넣음")
    return out, rows, spots

def both_talk(x, out, name, P):   # 핥기+긁기 녹음의 지울 곳: 받아쓰기에 글자가 잡히고 소리 분류도 말인 곳 + 무음·작은 소리
    asr = json.loads((out/f'{name}.asr.json').read_text('utf-8'))
    hits = json.loads((out/f'{name}.tag.json').read_text('utf-8'))
    tag = {t: p for t, p, _ in hits}
    music = [(float(a), float(b)) for a, b in union([(t + 1 if t else 0, t + 3) for t, _, m in hits if m >= P.get('music_prob', 0.6)])
             if b - a >= P.get('music_min_s', 10)]
    music = music_window(music, len(x)/SR, P)
    if not P.get('music_on', True): music = []      # '노래·배경음악 지우기'를 끄면 분류기가 들은 음악도 남김
    talk = []                     # 핥는 소리는 글자가 거의 안 잡히므로, 짧은 섬·긴 앞뒤 여유는 쓰지 않음
    for key, chans in asr.items():
        t = float(key)
        near = max((tag.get(u, 0) for u in range(int(t) - int(t) % 2 - 2, int(t) + 5, 2)), default=0)
        if near < P.get('tag_prob', 0.3): continue
        for text, ts in chans:
            if ts and len(text) >= P.get('min_chars', 6) and len(set(text)) >= 4:
                before, after = FLOW_TALK_PAD if P.get('keep_flow') else (P['both_talk_pad_s'],)*2
                talk.append((max(0, t + ts[0] - before), t + ts[-1] + after))
    merged = []
    for s, e in union(talk):
        if merged and s - merged[-1][1] <= P['both_talk_gap_s']: merged[-1] = (merged[-1][0], e)
        else: merged.append((s, e))
    lv = np.array([detect.db(x[i*SR:(i+1)*SR]) for i in range(len(x)//SR)])
    faint = (lv.max(1) < P.get('quiet_db', -43)) & ((np.abs(lv[:, 0] - lv[:, 1]) < P.get('center_db', 20)) | (lv.max(1) < -50))
    silent = [(float(i), float(j)) for i, j in detect.runs(faint) if j - i >= P.get('quiet_min_s', 2)]
    return merged, union(merged + silent + music), silent, music

def blow_spans(x, P):             # 바람 불기: 200Hz 아래에 몰린 고른 소리가 blow_min_s 이상
    w = np.hanning(4096); f = np.fft.rfftfreq(4096, 1/SR); hit = []
    for t in range(len(x)//SR):
        sec_ = np.asarray(x[t*SR:(t+1)*SR], np.float64)
        y = sec_[:, int((sec_[:, 1]**2).sum() > (sec_[:, 0]**2).sum())]
        if 10*np.log10((y**2).mean() + 1e-12) <= -32: hit.append(False); continue
        S = (np.abs(np.fft.rfft(np.lib.stride_tricks.sliding_window_view(y, 4096)[::2048]*w, axis=1))**2).mean(0)
        S = S[f < 8000] + 1e-20; fk = f[f < 8000]
        env = np.sqrt((y[:len(y)//480*480].reshape(-1, 480)**2).mean(1)) + 1e-12
        hit.append(S[fk < 200].sum()/S.sum() >= 0.95 and (fk*S).sum()/S.sum() <= 100
                   and np.percentile(env, 98)/np.median(env) <= 2.5)
    return [(float(i), float(j)) for i, j in detect.runs(np.array(hit)) if j - i >= P['blow_min_s']]

def clicks(y):                    # 1초별 (입소리 톡톡거림 횟수, 그 크기 dB). 손 마찰음은 톡톡거림이 거의 없음
    H, rate, amp = SR//200, [], []
    for i in range(0, len(y)//SR, 60):
        v = np.asarray(y[i*SR:min(i+60, len(y)//SR)*SR], np.float64)
        S = np.fft.rfft(v); f = np.fft.rfftfreq(len(v), 1/SR); S[(f < 2000) | (f > 12000)] = 0
        e = 10*np.log10((np.fft.irfft(S, len(v)).reshape(-1, H)**2).mean(1) + 1e-14)
        base = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(e, 10, 'reflect'), 21), 1)
        hit = (e - base > 9) & (e > -75); on = hit & ~np.r_[False, hit[:-1]]
        for k in range(0, len(e), 200):
            h = e[k:k+200][hit[k:k+200]]
            rate.append(int(on[k:k+200].sum())); amp.append(float(np.percentile(h, 80)) if len(h) >= 3 else -120.0)
    return np.array(rate), np.array(amp)

def lick_time(a, ear, P):
    """조각에서 실제로 핥는 시간(초). ear='L'/'R'/'B'. 앞뒤 2초 안에 톡톡거림이 드문 곳(숨·정적)이나
    잦아든 곳이 1.5초 넘게 이어지면 그만큼 뺌"""
    if ear == 'B': return max(lick_time(a, 'L', P), lick_time(a, 'R', P))
    y = np.asarray(a[:, 'LR'.index(ear)], np.float32); H = SR//200; hits = []
    for i in range(0, len(y), 60*SR):
        v = np.asarray(y[i:i+60*SR], np.float64)
        if len(v) < 21*H: break
        S = np.fft.rfft(v); f = np.fft.rfftfreq(len(v), 1/SR); S[(f < 2000) | (f > 12000)] = 0
        e = 10*np.log10((np.fft.irfft(S, len(v))[:len(v)//H*H].reshape(-1, H)**2).mean(1) + 1e-14)
        base = np.median(np.lib.stride_tricks.sliding_window_view(np.pad(e, 10, 'reflect'), 21), 1)
        hit = (e - base > 9) & (e > -75); hits.append(hit & ~np.r_[False, hit[:-1]])
    lv = levels(y[:, None])
    if not hits or not (lv > -50).any(): return 0.0
    on = np.concatenate(hits); c = np.r_[0, np.cumsum(on)]; at = np.arange(len(on))
    dense = c[np.minimum(at + 200, len(on))] - c[np.maximum(at - 200, 0)] >= 2*P['lick_clicks']
    lv = np.repeat(lv, F//H)
    lv = np.pad(lv, (0, max(0, len(on) - len(lv))), 'edge')[:len(on)]
    blank = ~dense | (lv < np.median(lv[lv > -50]) - 12)
    return len(y)/SR - sum(j - i for i, j in detect.runs(blank) if j - i >= 300)*H/SR

def lick_spans(x, P, rate=None):  # 미미나메가 나는 (시작초, 끝초, 귀). rate: 빈 목록을 주면 귀별 톡톡거림 횟수를 담아 둠
    (rl, al), (rr, ar) = clicks(x[:, 0]), clicks(x[:, 1])
    if rate is not None: rate += [rl, rr]
    side = np.full(len(rl), -1)
    side[rl >= P['lick_clicks']] = 0
    side[(rr >= P['lick_clicks']) & ((side < 0) | (ar > al))] = 1
    on = np.nonzero(side >= 0)[0]
    for i, j in zip(on, on[1:]):      # 짧게 숨 쉬고 다시 핥는 곳은 이음
        if side[i] == side[j] and j - i - 1 <= P['lick_join_s']: side[i:j] = side[i]
    out = [(float(i), float(j), 'LR'[k]) for k in (0, 1) for i, j in detect.runs(side == k) if j - i > P['min_lick_s']]
    return sorted(out)

def refine_licks(x, licks, curve, P, rate=None):   # 개선39: 학습한 파형 판정으로 확실한 곳만 바로잡음(애매하면 톡톡거림 규칙 그대로)
    if curve is None: return licks
    base = np.full(len(curve), -1)
    for s, e, ear in licks: base[int(s):int(np.ceil(e))] = 'LR'.index(ear)
    rate = rate or [clicks(x[:, c])[0] for c in (0, 1)]     # lick_spans 에서 센 것이 있으면 다시 세지 않음
    side = base.copy()
    side[curve < P['wave_lo']] = -1
    for i in np.nonzero((curve > P['wave_hi']) & (base < 0))[0]:     # 규칙이 놓친 곳: 톡톡거림이 많은(같으면 큰) 귀
        l, r = (rate[c][i] if i < len(rate[c]) else 0 for c in (0, 1))
        lv = detect.db(x[i*SR:(i+1)*SR])
        side[i] = int(r > l or (r == l and lv[1] > lv[0]))
    out = [(float(i), float(j), 'LR'[k]) for k in (0, 1) for i, j in detect.runs(side == k) if j - i > P['min_lick_s']]
    return sorted(out)

def choose_ears(x, licks, vec, hand, P):   # 개선60: 학습한 귀 판정 → 직접 지정 순서로 귀를 정함
    n = len(x)//SR
    side = np.full(n, -1)
    for s, e, k in licks: side[int(s):int(np.ceil(e))] = 'LR'.index(k)
    before = side.copy()
    p = ear.curve(x, vec) if P['wave_on'] and P['ear_on'] else None
    if p is not None:
        side[(before >= 0) & (p >= ear.SURE)] = 0
        side[(before >= 0) & (p <= 1 - ear.SURE)] = 1
        print(f'학습한 귀 판정: {int((side != before).sum())}초를 반대쪽 귀로 바로잡음')
    forced = np.zeros(n, bool)
    for s, e, k in hand:
        i, j = int(min(s, n)), int(min(np.ceil(e), n))
        side[i:j] = 'LRB'.index(k); forced[i:j] = True
    if hand: print(f'귀 직접 지정 적용: {int(forced.sum())}초')
    if np.array_equal(side, before) and not hand: return licks
    out = [(float(i), float(j), 'LRB'[k]) for k in (0, 1, 2) for i, j in detect.runs(side == k)
           if j - i > P['min_lick_s'] or forced[i:j].any()]
    return sorted(out)

def bleed(src, other, N=4096, win_s=2):
    """other 중에서 src(미미나메 귀)의 소리가 새어 들어온 부분만 원래 크기로 뽑음.
    손 마찰음은 src 와 상관이 없어 win_s 초 평균에서 빠짐"""
    H, W = N//4, np.hanning(N+1)[:-1]
    n = len(src)
    nf, half, step = (n + N)//H + 1, int(win_s*SR/H)//2, 30*SR//H      # 앞뒤에 N 만큼 0 을 붙인 길이 기준
    def part(v, i, j):            # np.pad(v, N)[i:j]. 긴 조각 전체를 램에 복사하지 않고 필요한 부분만 만듦
        out = np.zeros(j - i, v.dtype); a, b = max(i, N), min(j, len(v) + N)
        if b > a: out[a-i:b-i] = v[a-N:b-N]
        return out
    res, scale = big((n,)), (W**2).reshape(4, H).sum(0).mean()
    acc = np.zeros(step*H + N)    # 겹쳐 더하는 중인 부분만 램에 둠. acc[0] = 0을 붙인 좌표의 a*H
    for a in range(0, nf, step):
        b = min(nf, a + step); lo, hi = max(0, a - half), min(nf, b + half)
        spec = lambda v: np.fft.rfft(np.lib.stride_tricks.sliding_window_view(part(v, lo*H, (hi-1)*H+N), N)[::H]*W, axis=1).astype(np.complex64)
        X, Y = spec(src), spec(other)
        k = np.arange(a - lo, b - lo)
        i, j = np.maximum(0, k - half), np.minimum(len(X), k + half + 1)
        def total(v):             # 앞뒤 win_s/2 초의 합
            c = np.cumsum(np.vstack([np.zeros((1, v.shape[1])), v]), axis=0)
            return c[j] - c[i]
        h = total(Y*np.conj(X)) / (total(np.abs(X)**2).real + 1e-9)
        h /= np.maximum(1, np.abs(h))        # 새는 소리는 원래 귀보다 클 수 없음
        z = np.fft.irfft(h*X[k], N, axis=1)*W
        for m, frame in enumerate(z): acc[m*H:m*H+N] += frame
        done = (b - a)*H                     # 여기까지는 더 더해지지 않음
        p, q = max(a*H, N), min(b*H, N + n)
        if q > p: res[p-N:q-N] = acc[p-a*H:q-a*H] / scale
        rest = acc[done:done+N].copy(); acc[:] = 0; acc[:len(rest)] = rest
    return res

def stop_empty(total, duo, mono):      # 만들 소리가 없을 때 까닭에 맞는 안내를 하고 끝냄
    if mono: sys.exit("모노 녹음이라 좌우를 나눌 수 없습니다. '좌우 CV를 따로 고르기'로 다른 음원과 함께 쓰면 만들 수 있습니다.")
    if not any(total.values()): sys.exit("남길 핥기 소리가 없습니다. '검토' 탭에서 넣을 부분을 '포함'으로 바꾼 뒤 다시 만들 수 있습니다.")
    if not duo: print("녹음이 한쪽 귀에 몰려 있으면 '단일 음성 잡음 제거' 프리셋을 쓰면 만들 수 있습니다.")
    sys.exit("남길 핥기 소리가 한쪽 귀에 없어 겹칠 수 없습니다. '검토' 탭에서 넣을 부분을 '포함'으로 바꾼 뒤 다시 만들 수 있습니다.")

def is_mono(x):                   # 좌우가 사실상 같은 파일(모노 녹음)
    diff = total = 0.0
    for i in range(0, len(x), 10*SR):
        v = np.asarray(x[i:i+10*SR], np.float64)
        diff += ((v[:, 0] - v[:, 1])**2).sum(); total += (v**2).sum()
    return total > 0 and diff < 0.01*total

def one_ear(a, side):             # 반대쪽 귀는 새어 들린 미미나메만 남기고 손 마찰음은 뺌
    a = big_copy(a); s = 0 if side == 'L' else 1
    a[:, 1-s] = bleed(a[:, s], a[:, 1-s])
    return a

def sustained(x, spans, P):      # 바람으로 판정한 곳 안에서 소리가 실제로 이어지는 구간(짧은 바람을 거르기 위해 길이를 잼)
    out = []
    for s, e in spans:
        lo, hi = max(0, int((s-2)*SR)), min(len(x), int((e+2)*SR))
        lv = frames(x[lo:hi]).T
        i, j = int((s*SR - lo)//F), max(int((s*SR - lo)//F) + 1, int((e*SR - lo)//F))
        if i >= lv.shape[1]: continue          # 분석 구간이 실제 소리 끝을 넘으면 잴 것이 없음
        c = int(np.percentile(lv[1][i:j], 95) > np.percentile(lv[0][i:j], 95))     # 바람이 나는 귀
        loud = lv[c] >= np.percentile(lv[c][i:j], 95) - P['blow_range_db']
        for a, b in detect.runs(~loud):                                             # 0.3초 안의 끊김은 이음
            if 0 < a and b < len(loud) and b - a <= 6: loud[a:b] = True
        out += [((lo + a*F)/SR, (lo + b*F)/SR) for a, b in detect.runs(loud) if a < j and b > i]
    return union(out)

def union(spans):
    out = []
    for s, e in sorted(spans):
        if out and s <= out[-1][1]: out[-1][1] = max(out[-1][1], e)
        else: out.append([s, e])
    return [tuple(v) for v in out]

def one_side(x, s, e):            # 좌우 크기 차이(dB). 귀에 부는 바람은 한쪽이 훨씬 큼
    lv = frames(x[int(s*SR):int(e*SR)])
    lv = lv[lv.max(1) >= lv.max() - 12]
    return float(np.median(np.abs(lv[:, 0] - lv[:, 1])))

def music_window(spans, dur, P):   # music_edge_min(분)이 있으면 처음·끝의 그만큼 안에서 찾은 음악만 씀
    edge = P['music_edge_min']*60
    if edge <= 0 or dur <= 2*edge: return list(spans)
    return subtract(list(spans), [(edge, dur - edge)])

def music_spans(x, P, out, name):   # 노래·배경음악이 들리는 구간(한 번 찾으면 저장해 둠)
    cache = out/f'{name}.music3.json'      # 판정 방법이 바뀌면 번호를 올려 다시 찾음
    old = detect.load_json(cache)
    if old is not None: return [tuple(v) for v in old]
    labels = next(iter((HERE/'models').glob('*ced*/class_labels_indices.csv')), None)
    found = music.spans(x, out/f'{name}.vec.npy', labels)
    detect.save_json(cache, found)
    return found

def place_blows(L, R, blows, ones, P, runs=(), forced=()):   # runs: (귀, 시작초, 끝초) 원본이 이어지는 핥기. forced: 직접 고른 바람의 원본 시각
    """미미후: 그쪽 핥기가 서서히 빠지고 blow_pre_s 뒤에 끊지 않고 냄. 반대쪽 핥기는 계속.
    미미후가 완전히 끝나고 blow_resume_s 뒤에 핥기가 서서히 들어옴.
    핥기는 버리지 않고 뒤로 밀림. 다음 미미후는 무작위 간격 뒤에 반대쪽에서"""
    rng = random.Random(int(P['blow_seed']))
    wait, resume = int(P['blow_pre_s']*SR), int(P['blow_resume_s']*SR)
    lo, hi = sorted((P['blow_gap_min_s'], P['blow_gap_max_s']))
    blows = sorted(blows, key=lambda b: b[0]); n = min(len(L), len(R))
    gaps = [int(max(rng.uniform(lo, hi)*SR, wait + SR)) for _ in blows]
    total = sum(m for _, m in ones) or 1
    starts, end = [], None
    for (t, v), g in zip(blows, gaps):          # 원래 순서의 자리, 앞 미미후와는 간격 이상
        s = max(wait, int(P['blow_first_s']*SR), int(n * sum(m for u, m in ones if u < t) / total), 0 if end is None else end + g)
        starts.append(s); end = s + len(v)
    limit = n - 5*SR
    for i in range(len(blows)-1, -1, -1):       # 끝을 넘는 것은 앞으로 당김
        starts[i] = min(starts[i], limit - len(blows[i][1])); limit = starts[i] - gaps[i]
    side = 0 if P['blow_left_first'] else 1
    tracks, parts, prev, added = (L, R), [[], []], [0, 0], [0, 0]
    spots, moves, end = [], [], 0
    after, long_, plan = P['blow_after_s'], ([], []), {}
    if after:                    # 긴 핥기가 끝난 자리에만 넣음. 없으면 버림
        for k, a, b in sorted(runs, key=lambda r: r[1]):
            if b - a >= after: long_[k].append((int(a*SR), int(b*SR)))
        anchors = sorted((b, k) for k in (0, 1) for a, b in long_[k])
        if not anchors:
            by_hand = [(t, v) for t, v in blows if t in forced]
            if len(by_hand) < len(blows):
                print(f'{after:g}초 이상 이어지는 핥기가 없어 미미후 {len(blows) - len(by_hand)}개를 뺌')
            if not by_hand: return L, R, [], []
            return place_blows(L, R, by_hand, ones, dict(P, blow_after_s=0), runs)    # 직접 고른 것은 조건 없이 넣음
        N = int(P['blow_per_spot']); idx = np.arange(len(blows))
        groups = [idx[i:i+N] for i in range(0, len(idx), N)] if N else np.array_split(idx, min(len(anchors), len(blows)))
        for g, anchor in zip(groups, anchors):
            plan[int(g[0])] = anchor
        used = sum(len(g) for g in groups[:len(anchors)])
        if used < len(blows): print(f'자리가 모자라 미미후 {len(blows) - used}개를 뺌')
    for i, ((t, v), s, g) in enumerate(zip(blows, starts, gaps)):
        if after:
            if i >= used: break
            s = end + g if spots else 0
            if i in plan:        # 긴 핥기가 끝난 쪽부터
                b, side = plan[i]
                s = max(s, b + added[side])
            elif not spots:
                continue
            for a, b in long_[side]:      # 긴 핥기 도중에는 끼어들지 않음
                if a + added[side] < s < b + added[side]: s = b + added[side]
        if P.get('quiet_edges'):        # 핥기는 다음 조용한 틈까지 들려준 뒤에 바람을 냄
            now = max(prev[side], s - wait - added[side])
            c = gap_cut(tracks[side], now, 0, 5*SR, P, 'LR'[side])
            if c is None: print(f'미미후 {mmss(t)}: 끊을 조용한 틈이 없어 뺌'); continue
            s = max(s, c + wait + added[side])
        if s < max(wait, end) or s + len(v) > min(len(L) + added[0], len(R) + added[1]) - 5*SR:
            print(f'미미후 {mmss(t)}: 넣을 자리가 없어 뺌'); continue
        v = np.array(v, np.float32) * 10**(P['blow_gain_db']/20)
        if int((v[:, 1]**2).sum() > (v[:, 0]**2).sum()) != side: v = v[:, ::-1].copy()
        _ramp(v, P['blow_fade_s'], P['blow_fade_s'])
        T = tracks[side]
        stop = c if P.get('quiet_edges') else max(prev[side], s - wait - added[side])
        head = T[prev[side]:stop]           # 복사하지 않음(메모리 절약)
        if parts[side]: _ramp(head, P['blow_lick_fade_s'], 0)
        _ramp(head, 0, P['blow_lick_fade_s'])
        parts[side] += [(prev[side] + added[side], head), (s, v)]
        c, back = stop + added[side], s + len(v) + resume
        moves.append((side, c, back - c))
        prev[side], added[side] = stop, back - stop
        spots.append((s, s + len(v), side, t))
        end = s + len(v); side = 1 - side
    out = []
    for k in (0, 1):
        tail = tracks[k][prev[k]:]
        if parts[k]: _ramp(tail, P['blow_lick_fade_s'], 0)
        parts[k].append((prev[k] + added[k], tail))
        a = big((max(p + len(q) for p, q in parts[k]), 2))
        for p, q in parts[k]: a[p:p+len(q)] += q
        out.append(a)
    return out[0], out[1], spots, moves

def _ramp(a, head, tail):         # 겹침과 같은 등전력 곡선
    for sec_, end in ((head, False), (tail, True)):
        k = min(int(sec_*SR), len(a)//2)
        if k:
            r = np.sin(np.linspace(0, np.pi/2, k, dtype=np.float32))[:, None]
            if end: a[-k:] *= r[::-1]
            else: a[:k] *= r

def temp_folder(chosen):          # 고른 곳 아래의 전용 폴더. 못 쓰면 None(저장할 폴더의 _cache)
    if not chosen: return None
    root = Path(chosen).resolve()/'ASMR_temp'
    try:
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=root): pass
    except OSError:
        print(f'고른 임시 저장 위치를 쓸 수 없어 저장할 폴더를 씁니다: {chosen}')
        return None
    return root

def source_mark(files):           # 원본 내용이 바뀌었는지 알아보는 값
    h = hashlib.md5()
    for f in files:
        with open(f, 'rb') as s:
            for b in iter(lambda: s.read(1 << 20), b''): h.update(b)
    return h.hexdigest()

def cache_dir(root, name, files):  # 이름·크기가 같아도 내용이 다르면 분석 폴더를 따로 씀
    mark = source_mark(files)
    seen = root/name/'source.md5'
    if seen.exists() and seen.read_text('utf-8', 'replace') != mark:
        name = f'{name}-{mark[:6]}'
    out = root/name; out.mkdir(parents=True, exist_ok=True)
    (out/'source.md5').write_text(mark, 'utf-8')     # 표시가 없던 예전 분석은 지금 원본의 것으로 봄
    return name, out

def prepare(files, stem, a, P, rm_key='remove_segments', span=(0, 80)):
    at = lambda frac, msg: progress(span[0] + (span[1]-span[0])*frac, msg)
    at(0, '파일 읽는 중')
    files = drop_same(files)
    detect.PROGRESS = lambda frac, msg: at(frac*0.75, msg)  # 분석 → 말 제거 → 좌우 장면 나누기
    key = json.dumps([[f.name, f.stat().st_size] for f in files] +
                     [P.get(k) for k in ('silence_db', 'center_db', 'center_min_s', 'min_chars', 'speech_merge_gap_s',
                                         'pre_s', 'tail_s', 'min_keep_s', 'asr_window_s', 'asr_step_s',
                                         'tag_prob', 'center_remove',
                                         'zone_prob', 'zone_gap_s', 'zone_pad_s',
                                         'quiet_db', 'quiet_min_s')] +
                     [P.get(k) for k in ('music_prob', 'music_min_s') if k in P] +
                     ([P['snap_s']] if P.get('snap_s', 0.3) != 0.3 else []) +
                     ([P['both_talk_pad_s'], P['both_talk_gap_s']] if (P['both_talk_pad_s'], P['both_talk_gap_s']) != (1.0, 8) else []) +
                     ([P['speech_rule']] if P['speech_rule'] != 'sound' else []) +
                     (['gpu2'] if detect.pick_device(P, HERE/'models') == 'cuda' else []))
    name = f"{stem}_{hashlib.md5(key.encode()).hexdigest()[:6]}"
    out = Path(a.out).resolve() / '_cache' / name
    old = Path(a.out).resolve() / name            # 예전 버전의 분석 결과는 옮겨서 다시 씀
    if old.is_dir() and not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True); shutil.move(str(old), str(out))
    name, out = cache_dir(out.parent, name, files)
    print('기록 폴더:', a.run, f'\n1) 분석 [{stem}] (처음 한 번은 오래 걸림)', flush=True)
    rec = None if detect.up_to_date(out/f'{name}.segments.json', P) else detect.load_asr(HERE/'models', P['threads'])
    detect.process(name, files, P, rec, out, 0, time.time())
    res = json.loads((out/f'{name}.segments.json').read_text('utf-8'))

    temp = getattr(a, 'temp_root', None)
    raw = temp/f'_work_{name}_{rm_key}.f32' if temp else out/f'_work_{rm_key}.f32'      # 좌우에 같은 파일을 골라도 겹치지 않게
    cache = Path(a.out).resolve()/'_cache'
    for old_raw in [*cache.glob('*/_work_*.f32'), *(temp.glob('_work_*.f32') if temp else [])]:   # 중단 때 남은 큰 임시 파일
        if old_raw in a.temps: continue        # 방금 만든 것(좌우 CV의 먼저 읽은 쪽)은 둠
        try: old_raw.unlink()
        except OSError: pass
    for old_tmp in [*cache.glob('_work_tmp_*'), *cache.glob('*/_work_tmp_*'), *(temp.glob('_work_tmp_*') if temp else [])]:
        shutil.rmtree(old_tmp, ignore_errors=True)
    x = decode_ram(files, raw)
    if x is None:
        a.temps.append(raw)
        decode_raw(files, raw)
    if (raw.stat().st_size if x is None else x.nbytes) < 2*SR*8: sys.exit(f'음원이 너무 짧습니다(2초 미만): {stem}')   # 빈 파일은 memmap 도 안 됨
    if x is None: x = np.memmap(raw, np.float32, 'r').reshape(-1, 2)
    dur = len(x)/SR
    rm = [(r['start'], r['end']) for r in res['remove']]
    must = [tuple(map(sec, s.split('-'))) for s in P.get('keep' + rm_key[len('remove'):], [])]
    if must:
        rm = subtract(rm, must)
        print(f"반드시 남길 구간 적용: {', '.join(P['keep' + rm_key[len('remove'):]])}")
    speech = list(rm)
    talk, silent, tag_music = list(rm), [], []
    rm += [tuple(map(sec, s.split('-'))) for s in P.get(rm_key, [])]
    manual = P.get(rm_key, [])
    if manual:
        print(f"직접 지정한 지울 구간 적용: {', '.join(manual)}  ← 다른 영상에서 쓰던 값이면 지우고 다시 실행하세요.")
    if P.get('speech_rule', 'sound') == 'sound' and json.loads((out/f'{name}.tag.json').read_text('utf-8') if (out/f'{name}.tag.json').exists() else '[]'):
        talk, cut_, silent, tag_music = both_talk(x, out, name, P)     # 핥는 소리를 말로 잘못 보지 않게, 글자가 잡힌 곳만 말로 침
        if P['keep_flow']: cut_, silent = union(talk + carve(tag_music, hush_spans(x))), []     # 원본 템포: 작은 소리·숨은 남김. 완전 무음은 뒤에서 flow_gap_s 까지만 줄임
        speech = subtract(cut_, must)
        rm = speech + [tuple(map(sec, s.split('-'))) for s in P.get(rm_key, [])]
        print('말로 확인해 지움: ' + (', '.join(f'{mmss(s)}-{mmss(e)}' for s, e in talk) or '없음'))
    center, both, whole = [], [], False
    seen = []                        # 중앙 소리 구간은 한 번만 찾아 다시 씀
    def centers():
        if not seen: seen.append(center_spans(x, P))
        return list(seen[0])
    flow = bool(P['keep_flow'])     # 원본 템포: 지울 소리만 빼고 순서대로 이음
    orig = bool(P.get('lick_alternate') or flow) and not P.get('_duo')     # 반대쪽 귀를 손대지 않은 원본 소리를 씀
    hand_ears = ear_ranges.parse(P.get('ear_segments', [])) if rm_key == 'remove_segments' else []
    vec = out/f'{name}.vec.npy'
    duo = bool(P.get('_duo'))       # 좌우 CV도 파일마다 단일 모드와 같은 귀 정리를 함
    mono = duo and is_mono(x)       # 모노 CV는 중앙 소리로 지우지 않고 한쪽 귀에만 둠
    if mono: print(f'[{stem}] 모노 녹음이라 한쪽 귀에만 그대로 넣음')
    mus = []
    if P['music_on']:                # 노래·배경음악이 깔린 곳은 핥기가 있어도 버림('반드시 남길 구간'은 남김)
        at(0.76, '노래·음악 찾는 중')
        mus = subtract(music_window(music_spans(x, P, out, name), dur, P), must)
        if P['keep_flow']: mus = carve(mus, hush_spans(x))     # 원본 템포: 무음은 음악으로 지우지 않음
        if mus:
            print(f"노래·음악이 들려 지움 {sum(e-s for s, e in mus):.0f}초: " + ', '.join(f'{mmss(s)}-{mmss(e)}' for s, e in mus))
        rm = rm + mus
    only = P['lick_only'] and (rm_key == 'remove_segments' or duo) and not mono
    spare, hand = [], []
    if only:       # 미미나메만 남김. 좌우가 같은 한 소리(뇌 핥기·키스)는 지움
        rate = []
        licks = lick_spans(x, P, rate)
        curve = learned.keep_curve(x, vec, SR, lambda f: at(0.78 + 0.12*f, '파형 판정 중')) if P['wave_on'] else None
        if curve is not None:
            before = sum(e - s for s, e, _ in licks)
            # 복수 사운드: 톡톡거림 핥기 안에서 따로 학습한 판정이 고른 곳은 '말'로 지우지 않고 살림(직접 지정한 지울 곳은 그대로)
            spare = learned.multi_spans(vec) if P['multi_on'] else []
            spare = subtract(spare, subtract(spare, [(s, e) for s, e, _ in licks]))
            if spare:
                by_hand = [tuple(map(sec, s.split('-'))) for s in manual]
                back = sum(e - s for s, e in speech) - sum(e - s for s, e in subtract(speech, spare))
                speech = subtract(speech, spare); rm = speech + by_hand + mus
                for s, e in spare: curve[int(s):int(np.ceil(e))] = 1.0
                print(f'복수 사운드로 보고 살림: 말 판정에서 {back:.0f}초 되살림')
            licks = refine_licks(x, licks, curve, P, rate)
            print(f"파형 판정 적용: 핥기 {before:.0f}초 → {sum(e-s for s, e, _ in licks):.0f}초")
        licks = choose_ears(x, licks, vec, hand_ears, P)
        if flow: licks = snap_swaps(x, flow_join(licks, P['lick_join_s']))
        elif P['keep_quiet']: licks = keep_quiet_gaps(x, licks, P)
        center, _ = split_center(x, subtract(centers(), must), P)
        if flow:     # 애매한 짧은 판정(핥는 중 잠깐 가운데로 온 것)은 끊지 않고, 확실한 중앙 소리는 짧아도 지움
            center = union(carve([(s, e) for s, e in center if e - s >= 3], hush_spans(x)) + subtract(clear_center(x), must))
            puff = learned.spans(vec, 'blow', FLOW_BLOW_THR)     # 짧은 바람(미미후)은 중앙으로 들려도 남김
            center = [(s, e) for s, e in center if e - s >= FLOW_BLOW_MAX or not any(min(e, b) > max(s, a_) for a_, b in puff)]
        rest = subtract([(0, dur)], [(s, e) for s, e, _ in licks] + must)
        hard = rm + center                  # 경계를 옮겨도 넘어가지 않을 곳(말·직접 지움·뇌 핥기)
        rm += center + rest
        print(f"미미나메가 없는 곳(손 소리·숨·말) {sum(e-s for s, e in rest):.0f}초, 중앙의 한 소리 {sum(e-s for s, e in center):.0f}초 지움")
    elif duo and not mono and P.get('drop_center', True):     # 좌우 CV: 한중앙 한 소리만 지움
        center, _ = split_center(x, subtract(centers(), must), P)
        rm += center
        print(f"중앙 소리 {sum(e-s for s, e in center):.0f}초 지움")
    elif not duo and P.get('drop_center', True):
        every = subtract(centers(), must)      # '반드시 남길 구간'은 중앙이어도 남김
        center, both = split_center(x, every, P)
        left = subtract(subtract([(0, dur)], union(rm)), center)
        length = lambda v: sum(e - s for s, e in v)
        apart = length(left) - length(subtract(left, both))
        one = length(subtract(center, union(rm)))       # 뇌 핥기·키스 같은 한중앙 한 소리의 양
        # 녹음 전체가 핥기+긁기처럼 좌우 따로인지. 뇌 핥기·키스가 섞인 녹음은 해당 없음(중앙을 모두 지움)
        whole = 0 < apart >= P['both_file_ratio']*length(left) and one <= P['both_single_max']*length(left)
        if not whole:                       # 일반 녹음: 좌우가 따로 나는 소리(손 + 핥기)만 살리고 나머지 중앙은 지움
            center = subtract(every, both)
        # 손만 만지는 소리(학습한 판정): 좌우가 따로인 구간 안에서만 지움. 남는 짧은 토막도 같이 지움
        found = subtract(learned.spans(vec, 'hand', P['hand_thr']), must) if P['hand_thr'] else []
        hand = [(max(s, a_), min(e, b)) for s, e in both for a_, b in found if min(e, b) - max(s, a_) >= 1]
        left_ = subtract(both, hand)
        hand += [(s, e) for s, e in left_ if e - s < P['both_min_s']]
        both = [(s, e) for s, e in left_ if e - s >= P['both_min_s']]
        if found: print('손만 만지는 소리로 지움: ' + (', '.join(f'{mmss(s)}-{mmss(e)}' for s, e in sorted(hand)) or '없음'))
        center = union(center + hand)
        rm += center
        print(f"중앙 소리 {sum(e-s for s, e in center):.0f}초 지움")
    for name_, at_, up in part_thumps(files, x):
        note = '맨 앞 잘라내기로 제거됨' if at_ < P['head_drop_s'] else '확인해 보세요'
        print(f'조각 앞 순간 소리: {name_} {mmss(at_)} (+{up:.0f}dB, {note})')
    blow, both_ears, manual_, blow_stay = [], [], [], []
    if P.get('blow_min_s', 3) and (rm_key == 'remove_segments' or duo):
        manual_ = [] if duo else [tuple(map(sec, v.split('-'))) for v in P.get('blow_segments', [])]
        blow = []
        long_blow = [(a, b) for a, b in sustained(x, learned.spans(vec, 'blow', P['blow_thr']), P) if b - a >= P['blow_min_s']]
        auto = subtract(subtract(long_blow, speech), mus)     # 짧은 바람은 핥기에 그대로 둠. 말·음악으로 지운 곳은 바람으로 보지 않음
        auto = subtract(auto, must)                           # '반드시 남길 구간'은 핥기로 둠
        if auto:                             # 뇌 핥기·키스(중앙 한 소리)는 바람이 아님
            brain = split_center(x, centers(), P)[0]
            auto = subtract(auto, [(s, e) for s, e in brain if e - s >= P['blow_min_s']])
        if P['blow_side_db'] > 0:            # 양쪽에 비슷하게 나는 것은 바람 불기가 아님(배경 소음·음악·숨 등)
            both_ears = [(s, e) for s, e in auto if one_side(x, s, e) < P['blow_side_db']]
            if both_ears:
                auto = [v for v in auto if v not in both_ears]
                print(f"양쪽에 비슷하게 나서 바람으로 보지 않음 {len(both_ears)}곳: " + ', '.join(f'{mmss(s)}-{mmss(e)}' for s, e in both_ears))
        for s, e in union(auto + manual_):     # 잠깐 끊긴 것은 하나로
            if blow and s - blow[-1][1] <= P['blow_merge_s']: blow[-1] = (blow[-1][0], e)
            else: blow.append((s, e))
        blow = subtract(blow, [tuple(map(sec, v.split('-'))) for v in P.get(rm_key, [])])
        picked = lambda s, e: any(min(e, b) - max(s, a_) > 0.3 for a_, b in manual_)
        blow = [(s, e) for s, e in blow if e - s >= P['blow_min_s'] or (picked(s, e) and e - s >= 0.5)]
        if flow and P['blow_on']:         # 원본 템포: 바람은 옮기지 않고 녹음된 자리에 그대로 둠
            off = [] if duo else [tuple(map(sec, v.split('-'))) for v in P.get('blow_exclude', [])]
            out_ = [(s, e) for s, e in blow if any(min(e, b) - max(s, a_) > (e - s)/2 for a_, b in off)]
            stay = [v for v in blow if v not in out_]
            rm = subtract(rm, stay) + out_
            for s, e in (stay if only else []):     # 바람이 나는 귀를 남김(좌우 CV에서 반대쪽 귀를 지울 때 바람이 같이 지워지지 않게)
                v = x[int(s*SR):int(e*SR)]; k = 'L' if (v[:, 0]**2).sum() >= (v[:, 1]**2).sum() else 'R'
                s, e = max(0, s - 0.3), min(dur, e + 0.3)
                licks = sorted([(i_, j_, k_) for a_, b, k_ in licks for i_, j_ in subtract([(a_, b)], [(s, e)])] + [(s, e, k)])
            if stay: print(f"바람 불기 {len(stay)}곳은 원래 자리에 그대로 둠: " + ', '.join(f'{mmss(s)}-{mmss(e)}' for s, e in stay))
            blow_stay, blow = stay, []
        else: rm += blow                  # 겹치기에서 빼고 따로 넣음
        if blow: print(f"바람 불기 {len(blow)}곳 {sum(e-s for s, e in blow):.0f}초: " + ', '.join(f'{mmss(s)}-{mmss(e)}' for s, e in blow))
    blows, blow_note, forced = [], [], set()
    said = [(r['start'], r['end']) for r in res['remove']]      # 앞뒤 여유에 말이 섞이지 않게
    for s, e in blow:
        lo = max([max(0, s-0.5)] + [min(b, s) for a_, b in said if a_ < s and b > s-0.5])
        hi = min([min(dur, e+0.5)] + [max(a_, e) for a_, b in said if b > e and a_ < e+0.5])
        if any(min(e, sec(v.split('-')[1])) - max(s, sec(v.split('-')[0])) > (e - s)/2 for v in ([] if duo else P.get('blow_exclude', []))):
            blow_note.append((s, e, '직접 뺌')); continue
        over = sum(max(0, min(e, b) - max(s, a_)) for a_, b in said)
        if over: print(f'확인: 미미후 {mmss(s)}-{mmss(e)} 안에 대화 판정 {over:.1f}초')
        v = np.array(x[int(lo*SR):int(hi*SR)])
        if only and not orig: v = one_ear(v, 'L' if (v[:, 0]**2).sum() >= (v[:, 1]**2).sum() else 'R')
        blows.append((s, v))
        if any(min(e, b) - max(s, a_) > 0.3 for a_, b in manual_): forced.add(s)
    who = {'remove_segments_left': '왼쪽', 'remove_segments_right': '오른쪽'}.get(rm_key, '원본')
    talk_kept = []
    if flow:     # 말은 좁게 넓히고(핥기를 덜 잃음), 그 밖은 전처럼 핥는 소리 사이까지 넓힘
        said_ = subtract(speech, must)
        rm = union(snap_out(x, subtract(rm, said_)) + snap_out(x, said_, FLOW_SNAP_TALK))
        rm = subtract(flow_talk(x, rm, said_, mus + [tuple(map(sec, v.split('-'))) for v in manual], P, talk_kept), must)
    shortest = SR*3//10 if flow else SR      # 원본 템포는 짧은 소리도 버리지 않음
    keep, prev = [], P['head_drop_s']
    for s, e in sorted(rm) + [(dur, dur)]:
        if s - 0.1 - prev >= shortest/SR: keep.append((int(prev*SR), int(min(s - 0.1, dur)*SR)))
        prev = max(prev, e + 0.1)
    total_ = lambda spans: mmss(sum(e - s for s, e in union([(s, min(e, dur)) for s, e in spans if s < dur])))
    print(f"[{stem}] 원본 {mmss(dur)} → 대화 {total_(speech)}, 중앙 {total_(center)}, "
          f"직접 지정 {total_([tuple(map(sec, v.split('-'))) for v in manual])}, 남김 {mmss(sum(j - i for i, j in keep)/SR)} (지운 항목끼리는 겹칠 수 있음)")
    print('2) 좌우 장면 나누기', flush=True)
    at(0.92, '좌우 장면 나누는 중')
    pieces, spans, silences = [], [], []
    parts_ = []                   # (시작, 끝, 좌우 따로 여부) 샘플 위치
    for i0, j0 in keep:
        one = [(i0, j0)]
        for s, e in both:
            i, j = max(i0, int(s*SR)), min(j0, int(e*SR))
            if j - i >= shortest: parts_.append((i, j, True)); one = subtract(one, [(i, j)])
        parts_ += [(i, j, False) for i, j in one if j - i >= shortest]
    if whole:
        parts_ = [(i, j, True) for i, j in keep if j - i >= shortest]      # 대부분 좌우가 따로 나는 녹음은 통째로
        print('양쪽 귀에 따로 소리가 나는 녹음이라 겹치지 않고 원래 순서 그대로 둡니다')
    # 길이 내역: 여기까지 단계마다 몇 초가 빠지는지
    base = [(s, e) for s, e, _ in licks] if only else [(0, dur)]
    free = must + spare
    left, tally = base, []
    for label, holes in (('말과 겹친 곳', subtract(talk, free)), ('작은 소리·무음', subtract(silent, free)),
                         ('노래·음악', subtract(mus + tag_music, must)),
                         ('직접 지정한 구간', [tuple(map(sec, v.split('-'))) for v in manual]),
                         ('중앙·손 소리', center), ('미미후로 따로 뺌', blow)):
        rest_ = subtract(left, union(holes))
        tally.append((label, seconds(left) - seconds(rest_))); left = rest_
    ears = {}                     # 미미나메만 남길 때의 (시작, 끝) → 귀
    nogap = []                    # 조용한 틈이 없어 뺀 조각
    if hand_ears and not only: print("'미미나메만 남기기'가 꺼져 있어 귀 직접 지정은 쓰지 않음")
    if only:
        parts_ = []
        for i0, j0 in keep:
            for s, e, ear in licks:
                i, j = max(i0, int(s*SR)), min(j0, int(e*SR))
                if j - i >= shortest: parts_.append((i, j, False)); ears[i, j] = ear
            for s, e in subtract([(i0/SR, j0/SR)], [(s, e) for s, e, _ in licks]):   # 직접 남긴 구간
                if e - s >= shortest/SR: parts_.append((int(s*SR), int(e*SR), False))
    before = sum(j - i for i, j, _ in parts_)/SR
    if only:
        added = sum(seconds(subtract([(i/SR, j/SR)], [(s, e) for s, e, _ in licks])) for i, j, _ in parts_)
        tally += [('직접 남긴 구간 (더함)', -added), ('지운 곳 앞뒤 여유·1초 미만', seconds(left) + added - before)]
    if only and P['quiet_edges'] and not flow:
        parts_, ears = quiet_edges(x, parts_, ears, union(hard + blow), P,
                                   keep=must + [(s, e) for s, e, _ in hand_ears], dropped=nogap)
    chain = None                  # 원본 템포: 원본에서 바로 이어지던 조각은 자르지 않은 것처럼 붙임
    for s, e, apart in sorted(parts_):
        for i, j in ([(s, e)] if apart or only else scenes(x, s, e, P)):
            side = 'B' if apart else ears.get((i, j))
            if side is None:
                lv = detect.db(x[i:j]); side = 'L' if lv[0] > lv[1] else 'R'
            y = one_ear(x[i:j], side) if (only or duo) and not mono and side != 'B' and not orig else big_copy(x[i:j])
            if mono: y[:, 1 - 'LR'.index(side)] = 0
            spans.append((i/SR, j/SR, side))
            cuts = []
            where = (rm_key, i/SR, j/SR)
            long_ = not flow and 0 < P['keep_long_s']*SR <= j - i          # 긴 핥기는 원형 그대로(무음도 안 줄임)
            if long_: print(f'통째로 두는 긴 핥기: {mmss(i/SR)}-{mmss(j/SR)} ({side})')
            if flow:          # 아무 소리도 없는 곳만 flow_gap_s 까지 줄임
                cap = max(0.5, float(P['flow_gap_s']))
                audio_ = squeeze(y, P, i/SR, cuts, least=cap, left=cap)
            else: audio_ = y if long_ or P['keep_quiet'] else squeeze(y, P, i/SR, cuts)
            pieces.append(dict(audio=audio_, blow=any(min(e, j/SR) - max(s, i/SR) > (e - s)/2 for s, e in blow_stay),
                               side=side, t=i/SR, cuts=cuts, uid=object(), long=long_, src=where, talk=(x, tuple(talk_kept)),
                               wanted=any(i/SR < b and j/SR > a_ for a_, b in must + [(s, e) for s, e, _ in (hand_ears if only else [])])))
            if flow:
                joined = bool(chain) and chain[0] == i
                uid, off = (chain[1], chain[2]) if joined else (pieces[-1]['uid'], 0)
                if joined and not orig and pieces[-2]['side'] != side:   # 좌우 CV: 남기는 귀가 바뀌는 곳은 5ms만 작아졌다 커지게(틱 소리 방지)
                    r = np.linspace(0, 1, SR//200, dtype=np.float32)[:, None]
                    pieces[-2]['audio'][-len(r):] *= r[::-1]; audio_[:len(r)] *= r
                pieces[-1].update(uid=uid, base=off); chain = (j, uid, off + len(audio_))
            silences += cuts
    cut_ = sum(e - s for s, e, _ in spans)
    if only: tally.append(('조용한 틈에 맞추며 잘림', before - cut_))
    else: tally.append(('지운 곳 앞뒤 여유·1초 미만', seconds(left) - cut_))
    tally.append(('긴 무음 줄임', cut_ - sum(len(p['audio']) for p in pieces)/SR))
    picture(out/'scenes.png', 1000, spans, dur)
    with open(out/'speech_suspects.csv', 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f); w.writerow([i18n.english(c) for c in ('작업시작', '작업끝', '원본영상시작', '유성음점수', '레벨dB', '최종위치')])
        for h in res['hold']: w.writerow([mmss(h['start']), mmss(h['end']), mmss(h['start']), '-', '-', '남김'])
    side = {'remove_segments_left': 'left_', 'remove_segments_right': 'right_'}.get(rm_key, '')
    for src, dst in ((out/'scenes.png', 'scenes.png'), (out/'speech_suspects.csv', 'speech_suspects.csv'),
                     (out/f'{name}.segments.csv', 'segments.csv')):
        shutil.copyfile(src, a.run/(side + dst))
    write_csv(a.run/(side + 'silences.csv'), [['원본 시작', '원본 끝', '줄인 길이(초)']] +
              [[mmss(s), mmss(e), round(e - s, 2)] for s, e in silences])
    write_csv(a.run/(side + 'removed.csv'), [['시작', '끝', '길이(초)']] +
              [[mmss(s), mmss(min(e, dur)), round(min(e, dur) - s, 1)] for s, e in sorted(subtract(rm, blow))])
    rm = subtract(rm, blow)             # 지운 목록에는 바람 구간을 넣지 않음
    as_list = lambda v: [tuple(map(sec, s.split('-'))) for s in v]
    marks = dict(music=union(mus + [v for v in tag_music if P['music_on']]), talk=subtract(talk, must), silent=silent, center=center,
                 manual=as_list(manual), hand=hand, spare=spare, blow=blow, blow_note=blow_note,
                 hold=[(h['start'], h['end']) for h in res['hold']], check=[(h['start'], h['end']) for h in res.get('check', [])])
    return dict(stem=stem, files=files, out=out, x=x, raw=raw, dur=dur, rm=rm, speech=speech, pieces=pieces, blows=blows,
                tally=tally, base=seconds(base), only=only,
                forced=forced, who=who, rm_key=rm_key, vec=vec, marks=marks, nogap=[(rm_key, i/SR, j/SR) for i, j, _ in nogap],
                hold=[(h['start'], h['end']) for h in res['hold']],
                check=subtract(subtract([(h['start'], h['end']) for h in res.get('check', [])], must), center))

def seconds(spans): return sum(e - s for s, e in spans)

LENGTH_HINT = {   # 길이 내역의 '줄이려면' 칸: 어느 설정이 그 단계를 정하는지
    '말과 겹친 곳': "지울 소리 › 말소리로 판단하는 기준",
    '작은 소리·무음': "지울 소리 › 키스·숨소리로 볼 작은 소리 기준",
    '노래·음악': "지울 소리 › 노래·배경음악",
    '중앙·손 소리': "지울 소리 › 양쪽에 똑같이 나는 소리",
    '미미후로 따로 뺌': "미미후는 쉬는 자리에 따로 넣음",
    '조용한 틈에 맞추며 잘림': "자르기·잇기 › 틈을 찾아 안쪽으로 자르는 한도",
    '긴 무음 줄임': "남길 소리 › 조용한 부분 그대로 틀기",
    '짧은 조각 버림': "남길 소리 › 이보다 짧은 핥기는 버림",
    '빠르기·장면 나누기에서 제외': "남길 소리 › 핥는 빠르기·핥는 방식",
}

def write_length_cv(a, srcs, final, result, ears):   # 좌우 CV: CV 마다 따로, 그리고 합계
    def hms(t): t = int(round(abs(t))); return f'{t//60}:{t%60:02d}'
    def row(label, v, sign=False): return [label] + [('+' if sign and x < -0.5 else '') + hms(x) for x in (*v, sum(v))]
    all_ear, kept = ears
    rows = [['단계', '왼쪽 CV', '오른쪽 CV', '합계'], row('원본', [d['dur'] for d in srcs])]
    if all(d['only'] for d in srcs): rows.append(row('핥기로 판정', [d['base'] for d in srcs]))
    steps = {}
    for k, d in enumerate(srcs):
        for label, v in d['tally']: steps.setdefault(label, [0, 0])[k] += v
    steps['짧은 조각 버림'] = [all_ear[s] - kept[s] for s in 'LR']
    steps['빠르기·장면 나누기에서 제외'] = [kept[s] - final[s] for s in 'LR']
    rows += [row('− ' + label, v, True) for label, v in steps.items() if max(map(abs, v)) >= 0.5]
    rows.append(row('남은 분량', [final[s] for s in 'LR']))
    if FILLED:
        rows.append(row('+ 부족한 분량 재활용', [FILLED.get(s, 0) for s in 'LR']))
    if result is not None: rows.append(['결과 길이', '', '', hms(result)])
    write_csv(a.run/'length_report.csv', rows)
    print('길이 내역 (왼쪽 CV | 오른쪽 CV | 합계)')
    for r in rows[1:]: print(f"  {r[0]}: {r[1]} | {r[2]} | {r[3]}")

def write_length(a, srcs, short, picked, final, result=None, orig=False, ears=None):
    """단계별로 빠진 시간을 length_report.csv 와 진행 상황에 남김. short·picked: 조각 고르기에서 빠진 초, final: 귀마다 남은 초"""
    if len(srcs) == 2 and ears: return write_length_cv(a, srcs, final, result, ears)
    def hms(t): t = int(round(abs(t))); return f'{t//60}:{t%60:02d}'
    dur, base, only = sum(d['dur'] for d in srcs), sum(d['base'] for d in srcs), all(d['only'] for d in srcs)
    steps = {}
    for d in srcs:
        for label, v in d['tally']: steps[label] = steps.get(label, 0) + v
    steps['짧은 조각 버림'], steps['빠르기·장면 나누기에서 제외'] = short, picked
    total = final
    word = '핥기' if only else '소리'
    rows = [['단계', '시간', '남은 시간', '줄이려면 / 설명'], ['원본', hms(dur), '', '']]
    if only: rows.append(['핥기로 판정', hms(base), hms(base), f'원본 중 나머지({hms(dur - base)})는 핥기가 아니라고 판정'])
    left = base
    for label, v in steps.items():
        if abs(v) >= 0.5:
            left -= v
            rows.append([('+ ' if v < 0 else '− ') + label, hms(v), hms(left), LENGTH_HINT.get(label, '')])
    kept = sum(total.values())
    if abs(left - kept) >= 1: rows.append(['− 기타' if left > kept else '+ 기타', hms(left - kept), hms(kept), ''])
    rows.append([f'남은 {word}', '', hms(kept), f"왼쪽 {hms(total['L'])} · 오른쪽 {hms(total['R'])}"
                 + (f" · 양쪽 {hms(total['B'])}" if total['B'] else '')])
    if result is not None:
        rows.append(['결과', hms(result), '', '원본 좌우 소리를 이어 붙임 (끝 무음 포함)' if orig else '좌우를 겹쳐 대략 절반 (쉼·끝 무음 포함)'])
    write_csv(a.run/'length_report.csv', rows)
    print('길이 내역')
    for r in rows[1:]: print(f'  {r[0]}: {r[1] or r[2]}' + (f' (남음 {r[2]})' if r[1] and r[2] else ''))

# 파일 이어 붙이기: 몇 시간짜리를 통째로 메모리에 올리지 않고 BLOCK 씩 읽어 바로 저장함.
# 결과는 trim_span + join(parts, P) 와 같음
BLOCK = 200*F                     # 10초. 50ms 블록의 배수여야 함

def read_blocks(f):
    cmd = ['ffmpeg', '-v', 'error', '-i', str(f), '-vn', '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-']
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, creationflags=detect.NOWIN)
    try:
        while True:
            b = p.stdout.read(BLOCK*8)
            if len(b) >= 8: yield np.frombuffer(b, np.float32, len(b)//8*2).reshape(-1, 2)
            if len(b) < BLOCK*8: break
        if p.wait(): raise subprocess.CalledProcessError(p.returncode, cmd)
    finally:
        if p.poll() is None: p.kill()
        p.stdout.close(); p.wait()

def trim_blocks(blocks):          # trim_span 과 같은 범위만 차례로 내보냄
    pre, held, owe, started = np.zeros((0, 2), np.float32), [], 0, False
    for b in blocks:
        if not started: b = np.concatenate([pre, b])
        loud = np.nonzero(frames(b).max(1) > -50)[0] if len(b) >= F else []
        if not started:
            if not len(loud): pre = b[-4*F:]; continue
            started, lo = True, max(0, loud[0]-4)
            b, loud = b[lo*F:], loud - lo
        if len(loud):
            end = (loud[-1]+5)*F
            yield from held
            yield b[:end]
            held, owe = [b[end:].copy()], max(0, end - len(b))
        else:
            if owe: yield b[:owe]
            held.append(b[owe:].copy()); owe = max(0, owe - len(b))

def join_stream(sources, P):      # sources: 파일마다 블록을 내는 것. join() 의 이음새 처리와 같음
    n = int(P['xfade_s']*SR)
    want = n if n > 0 else int(P.get('seam_fade_s', 1.0)*SR)   # 뒤 파일이 올 때까지 잡아 둘 길이
    ramp = lambda m: np.sin(np.linspace(0, np.pi/2, m, dtype=np.float32))[:, None]
    tail, last, pos = None, 0, 0
    for blocks in sources:
        it, head, size = iter(blocks), [], 0
        for b in it:
            head.append(b); size += len(b)
            if size >= 2*want + 2: break
        if not size: continue                          # 소리가 전혀 없는 파일
        buf = np.concatenate(head)
        if tail is not None:
            k = min(n, pos, size//2, last//2) if n > 0 else n
            f = min(int(P.get('seam_fade_s', 1.0)*SR), last//2, size//2) if k <= 0 else 0
            if k > 0:                                  # 겹치기
                t = np.linspace(0, np.pi/2, k, dtype=np.float32)[:, None]
                tail[-k:] *= np.cos(t); buf[:k] *= np.sin(t)
                tail[-k:] += buf[:k]; buf = np.concatenate([tail, buf[k:]])
            else:                                      # 앞은 서서히 작아지고 뒤는 서서히 커짐
                if f: tail[-f:] *= ramp(f)[::-1]; buf[:f] *= ramp(f)
                buf = np.concatenate([tail, np.zeros((-k, 2), np.float32), buf])
            pos -= k
        pos += size; last = size
        while True:
            cut = max(0, len(buf) - want)
            if cut: yield buf[:cut]
            buf = buf[cut:].copy()
            b = next(it, None)
            if b is None: break
            pos += len(b); last += len(b)
            buf = np.concatenate([buf, b])
        tail = buf
    if tail is not None and len(tail): yield tail

def decoded_seconds(f, log='error'):   # 실제로 풀어서 잰 길이(읽은 양만 셈). (초, ffmpeg 종료 코드)
    r = subprocess.Popen(['ffmpeg', '-v', log, '-i', str(f), '-vn', '-f', 's16le', '-ac', '1', '-ar', '8000', '-'],
                         stdout=subprocess.PIPE, creationflags=detect.NOWIN)
    with r: count = sum(map(len, iter(lambda: r.stdout.read(1 << 20), b'')))
    return count / 16000, r.returncode

COPY_OUT = {'.mp4': '.m4a', '.mkv': '.mka'}      # 영상은 소리만 담음
NO_FAST = '빠른 이어 붙이기 불가: '            # gui.py 가 이 말머리를 보고 일반 방식을 물어봄

def copy_signature(f):            # 그대로 붙이려면 같아야 하는 값: (코덱, 그 밖)
    r = subprocess.run(['ffmpeg', '-v', 'error', '-i', str(f), '-map', '0:a:0', '-c', 'copy', '-frames:a', '1', '-f', 'framecrc', '-'],
                       capture_output=True, creationflags=detect.NOWIN)
    head = dict(re.findall(r'^#(codec_id|sample_rate|channel_layout\w*|extradata) 0: *(.*?)\s*$', r.stdout.decode('utf-8', 'replace'), re.M))
    codec = head.pop('codec_id', None)
    if r.returncode or codec is None: sys.exit(f'{NO_FAST}{f.name}의 소리 정보를 읽지 못했습니다.')
    if codec not in ('aac', 'vorbis', 'alac'): head.pop('extradata', None)    # 이 셋만 설정값이 다르면 깨짐
    if codec == 'flac': head['bits'] = stream_kind(f, True)
    return codec, sorted(head.items())

def fast_concat(files, a):        # 다시 압축하지 않고 그대로 이어 붙임(FLAC 만 무손실로 다시 담음)
    exts = {f.suffix.lower() for f in files}
    if len(exts) > 1: sys.exit(NO_FAST + '확장자가 서로 다릅니다.')
    ext = exts.pop()
    progress(1, '파일 읽는 중')
    first = copy_signature(files[0])
    out_ext = COPY_OUT.get(ext, ext)
    if ext in ('.ts', '.mov', '.flv'): out_ext = '.m4a' if first[0] in ('aac', 'alac') else '.mka'    # 영상 형식: 소리 코덱에 맞춰 담음
    total = 0.0
    for f in files:
        print('읽는 중:', f.name, flush=True)
        if copy_signature(f) != first: sys.exit(f'{NO_FAST}{f.name}의 코덱·샘플레이트·채널이 첫 파일과 다릅니다.')
        total += decoded_seconds(f)[0] if ext in ('.aac', '.mp3') else duration(f)   # 이 둘은 적힌 길이가 부정확할 수 있음
    folder = Path(a.out).resolve()/'audio'
    path = target(folder, f'[joined] {files[0].stem}', f' +{len(files)-1} more', out_ext)
    path, tmp = path.parent/(path.name + out_ext), folder/f'_saving{out_ext}'
    codec = ['-c:a', 'flac' if first[0] == 'flac' else 'copy']
    extra = {'.wav': ['-rf64', 'auto'], '.m4a': ['-movflags', '+faststart']}.get(out_ext, [])
    with tempfile.TemporaryDirectory(dir=TEMP_ROOT, prefix='_work_tmp_list_') as t:
        lst = Path(t)/'list.txt'
        lst.write_text(''.join("file '%s'\n" % str(f).replace("'", "'\\''") for f in files), 'utf-8')
        cmd = ['ffmpeg', '-v', 'error', '-nostats', '-progress', 'pipe:1', '-y', '-f', 'concat', '-safe', '0',
               '-i', str(lst), '-map', '0:a:0', *codec, *extra, str(tmp)]
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, creationflags=detect.NOWIN) as p:
            for line in p.stdout:
                m = re.match(rb'out_time_us=(\d+)', line)
                if m and total: progress(min(95, 5 + 90*int(m[1])/1e6/total), '파일 저장 중')
    progress(96, '파일 저장 중')
    # 이음새의 시각 겹침 경고는 화면에 안 띄움
    got, code = decoded_seconds(tmp, 'fatal') if tmp.exists() else (0.0, 1)
    if p.returncode or code or abs(got - total) > 2 + 0.2*len(files):
        tmp.unlink(missing_ok=True)
        sys.exit(f'{NO_FAST}만든 파일 길이가 맞지 않습니다({got:.1f}초 / {total:.1f}초).')
    try: tmp.replace(path)
    except PermissionError: sys.exit(f'{path.name} 파일이 다른 프로그램에서 열려 있습니다. 닫고 다시 실행해 주세요. (새 결과는 {tmp.name})')
    print('저장:', path)
    print(f'완료: {mmss(got)}')

def file_level(blocks):           # (소리 나는 부분의 평균 음량 dB 또는 None, 최대 크기 dB)
    power, count, top = 0.0, 0, 0.0
    for b in blocks:
        top = max(top, float(np.abs(b).max()))
        if len(b) < F: continue
        lv = frames(b).max(1); lv = lv[lv > -50]        # 무음은 빼고 더 큰 쪽 귀
        power += float((10**(lv/10)).sum()); count += len(lv)
    return (float(10*np.log10(power/count)) if count else None), float(20*np.log10(max(top, 1e-9)))

def level_gains(stats, ceil_db, limit=12.0):    # 가운데 값에 맞춤. 올릴 때는 최대 크기를 넘기지 않음. [(dB, 덜 올렸는지)]
    heard = [lv for lv, _ in stats if lv is not None]
    goal = float(np.median(heard)) if heard else 0.0
    out = []
    for lv, peak in stats:
        g = 0.0 if lv is None else max(-limit, min(limit, goal - lv))
        room = max(0.0, ceil_db - peak)
        out.append((min(g, room), True) if g > 0 and g > room else (g, False))
    return out

def concat(paths, a, P):          # 음성 파일들을 순서대로 이어 붙임
    files = [Path(p).resolve() for p in paths]
    if len(files) < 2: sys.exit('이어 붙일 파일을 2개 이상 고르세요.')
    if a.fast: return fast_concat(files, a)
    total = sum(map(duration, files)) * SR
    gain, base = {}, 0
    if a.level:                    # 먼저 한 번 읽어 음량을 재고, 붙이면서 맞춤
        stats, seen = [], [0]
        def measured(f):
            for b in read_blocks(f):
                seen[0] += len(b)
                if total: progress(min(45, 45*seen[0]/total), '음량 재는 중')
                yield b
        for f in files: stats.append(file_level(measured(f)))
        for f, (g, held) in zip(files, level_gains(stats, float(20*np.log10(P['ceiling'])))):
            gain[f] = np.float32(10**(g/20))
            print(f"음량 맞춤: {g:+.1f}dB{' (최대 음량 때문에 덜 올림)' if held else ''} · {f.name}", flush=True)
        base = 45

    def source(f):
        done[0] += 1
        print('읽는 중:', f.name, flush=True)
        def counted():
            for b in read_blocks(f):
                read[0] += len(b)
                if total: progress(min(99, base + (99-base)*read[0]/total), '파일 저장 중')
                yield b
        trimmed = trim_blocks(counted())
        return (b*gain[f] for b in trimmed) if f in gain else trimmed

    done, read = [0], [0]
    path = target(Path(a.out).resolve()/'audio', f'[joined] {files[0].stem}', f' +{len(files)-1} more', '.' + a.format)
    seconds_ = encode(join_stream((source(f) for f in files), P), path, a.format, bitrate(a.kbps, a.format, files))
    print(f'완료: {mmss(seconds_)}')

OUTPUTS = re.compile(r'(left_|right_)?(scenes\.png|speech_suspects\.csv|segments\.csv|silences\.csv|removed\.csv)'
                     r'|timeline\.csv|timeline_full\.csv|mimihu\.csv|limiter\.csv|params_used\.json|positions_.*\.csv|길이내역\.csv')

def run_folder(out, sources, copy=1):     # out/<음원 이름>. 같은 음원은 같은 폴더를 다시 씀(지난 표는 지움)
    """sources: 고른 파일이나 폴더 경로. 이름이 같은 다른 음원은 (2), (3)…"""
    stem = ' + '.join(inputs(p)[1] for p in sources)
    stem = fit(stem[:max(20, min(150, 200 - len(str(out))))], 180).rstrip(' .') or 'result'
    if stem in ('audio', '_cache', '_preview', '_queue'): stem += '_result'
    mine = '\n'.join(str(Path(p).resolve()) for p in sources)
    if copy > 1: mine += f'\n#{copy}'       # 대기열에 같은 음원을 더 넣은 항목은 폴더를 따로
    path, n = out/stem, 1
    while path.exists():
        mark = path/'source.txt'
        if path.is_dir() and mark.exists() and mark.read_text('utf-8') == mine: break
        n += 1; path = out/f'{stem} ({n})'
    path.mkdir(parents=True, exist_ok=True)
    for f in path.iterdir():
        if f.is_file() and OUTPUTS.fullmatch(f.name):
            try: f.unlink()
            except OSError: sys.exit(f'{f} 파일이 다른 프로그램(엑셀 등)에서 열려 있습니다. 닫고 다시 실행해 주세요.')
    (path/'source.txt').write_text(mine, 'utf-8')
    return path

def main():
    if not os.environ.get("ASMR_GUI"): i18n.english_console()     # 편집기에서 띄우면 화면 언어로 옮기도록 원문 그대로 보냄
    ap = argparse.ArgumentParser()
    ap.add_argument('--params', default=HERE/'params.json'); ap.add_argument('--out', default=HERE.parent/'out')
    ap.add_argument('--mode', choices=['analyze', 'sample', 'full', 'blow'], default='sample')
    ap.add_argument('--source'); ap.add_argument('--parts'); ap.add_argument('--seconds', type=float)
    ap.add_argument('--left'); ap.add_argument('--right'); ap.add_argument('--concat', nargs='+'); ap.add_argument('--fast', action='store_true'); ap.add_argument('--level', action='store_true')
    ap.add_argument('--work', choices=['auto', 'disk', 'ram'], default='auto')     # 긴 음성 배열을 둘 곳
    ap.add_argument('--temp')         # 임시 파일을 만들 폴더. 없으면 저장할 폴더의 _cache
    ap.add_argument('--copy', type=int, default=1)
    ap.add_argument('--listen')       # 듣기 조각을 둘 폴더(GUI 대기열 항목마다 하나)
    ap.add_argument('--format', choices=['ogg', 'm4a', 'mp3', 'aac', 'opus', 'wav', 'flac'], default='ogg')
    ap.add_argument('--kbps', choices=['source', '320', '256', '192'], default='source')
    for f in ('--split', '--keep-order', '--trim', '--no-match'): ap.add_argument(f, action='store_true')
    a = ap.parse_args()
    limits.apply()
    migrate.output(a.out)
    P = dict(D, **json.loads(Path(a.params).read_text('utf-8-sig')))
    check_ranges(P)
    global TEMP_ROOT
    TEMP_ROOT = temp_folder(a.temp)     # 이어 붙이기도 고른 임시 위치를 씀
    if a.concat: return concat(a.concat, a, P)
    if bool(a.left or a.right):
        if not (a.left and a.right): sys.exit('왼쪽과 오른쪽 음원을 둘 다 고르세요.')
        sources = [a.left, a.right]
    else:
        if not (a.source or a.parts): sys.exit('원본 파일이나 조각 폴더를 고르세요.')
        sources = [a.source or a.parts]
    a.run = run_folder(Path(a.out).resolve(), sources, a.copy)     # 만든 음성은 모두 out/음성
    a.temps = []
    global SPILL_DIR, MIX
    MIX = a.work == 'auto'
    a.temp_root = TEMP_ROOT
    detect.TEMP_DIR = a.temp_root
    TEMP_ROOT = a.temp_root or Path(a.out).resolve()/'_cache'; TEMP_ROOT.mkdir(parents=True, exist_ok=True)
    SPILL_DIR = TEMP_ROOT if a.work != 'ram' else None
    a.listen = Path(a.listen).resolve() if a.listen else Path(a.out).resolve()/'_preview'
    a.listen.mkdir(parents=True, exist_ok=True)
    for f in a.listen.glob('*'):                           # 지난 실행의 듣기 조각
        try: f.unlink()
        except OSError: pass
    (a.listen/'run.txt').write_text(str(a.run), 'utf-8')    # GUI 가 이 항목의 장면 지도를 찾는 데 씀
    try:
        process(a, P)
    except MemoryError:
        sys.exit('램이 모자라 멈췄습니다. 설정 > 램·저장 공간에서 긴 음성 데이터를 하드에 두도록 바꿔 주세요.')
    finally:
        gc.collect()
        for t in a.temps:
            try: t.unlink(missing_ok=True)
            except OSError: pass

def process(a, P):
    audio = Path(a.out).resolve()/'audio'
    duo = bool(a.left or a.right)
    flow = bool(P['keep_flow'])
    orig = bool(P.get('lick_alternate') or flow) and not duo     # 겹치지 않고 원본을 좌·우 번갈아
    if flow: a.keep_order = True          # 원본 템포: 순서를 바꾸거나 쉼을 넣지 않음
    if duo: P = dict(P, _duo=True)   # 좌우 CV: 파일마다 반대 귀를 정리한 뒤 귀를 왼쪽/오른쪽으로 고정
    if duo:
        if not (a.left and a.right): sys.exit('왼쪽과 오른쪽 음원을 둘 다 고르세요.')
        srcs = [prepare(*inputs(p), a, P, f'remove_segments_{n}', (i*40, i*40+40)) for i, (p, n) in enumerate(((a.left, 'left'), (a.right, 'right')))]
        stem = f"{srcs[0]['stem']} + {srcs[1]['stem']}"
        pieces = []
        for d, side in zip(srcs, 'LR'):    # 왼쪽 음원은 전부 왼쪽 귀, 오른쪽 음원은 전부 오른쪽 귀
            for p in d['pieces']:
                if p['side'] != side: p['audio'] = p['audio'][:, ::-1]; p['side'] = side
                pieces.append(p)
    else:
        if not (a.source or a.parts): sys.exit('원본 파일이나 조각 폴더를 고르세요.')
        srcs = [prepare(*inputs(a.source or a.parts), a, P)]
        stem, pieces = srcs[0]['stem'], srcs[0]['pieces']
    def drop_short(pieces):      # 잘려서 min_lick_s 이하만 남은 핥기는 버림
        need = P['min_lick_s']
        def enough(p):
            t = trim_span(p['audio'])
            if not t: return False
            if p.get('wanted') or need <= 0: return True
            if t[1] - t[0] <= need*SR: return False
            return not P['lick_only'] or lick_time(p['audio'], p['side'], P) > need
        flags = [enough(p) for p in pieces]
        if flow and need > 0:     # 원본 템포: 바람은 짧아도 남기고, 원본에서 바로 이어지는 같은 귀 조각은 합친 길이로 봄
            runs = []
            for k, p in enumerate(pieces):
                q = pieces[runs[-1][-1]] if runs else None
                if q and q['uid'] == p['uid'] and q['side'] == p['side'] and q.get('base', 0) + len(q['audio']) == p.get('base', 0): runs[-1].append(k)
                else: runs.append([k])
            for run in runs:
                v = [pieces[k] for k in run]
                if len(run) > 1 and sum(len(p['audio']) for p in v) > need*SR and (
                        not P['lick_only'] or sum(lick_time(p['audio'], p['side'], P) for p in v) > need):
                    for k in run: flags[k] = True
            flags = [f or bool(p.get('blow')) for p, f in zip(pieces, flags)]
        out_ = [p for p, f in zip(pieces, flags) if not f]
        if out_:
            print(f"실제 핥는 시간이 {need:g}초 이하인 조각 {len(out_)}개 버림 ({sum(len(p['audio']) for p in out_)/SR:.0f}초): "
                  + ', '.join(f"{mmss(p['t'])}({p['side']})" for p in out_))
        return [p for p, f in zip(pieces, flags) if f]
    cut_pieces = [p['src'] for p in pieces]        # 검토 목록: 잘라낸 조각의 원본 위치
    size = lambda v: sum(len(p['audio']) for p in v)/SR
    by_ear = lambda v: {k: size([p for p in v if p['side'] == k]) for k in 'LRB'}
    first = size(pieces); FILLED.clear(); all_ear = by_ear(pieces)
    pieces = drop_short(pieces)
    short = first - size(pieces); kept_ear = by_ear(pieces)
    kept_pieces = [p['src'] for p in pieces]
    for d in srcs: cut_pieces += d['nogap']; kept_pieces += d['nogap']     # 검토에 '맞춤에서 빠짐'으로 보이게
    if len(srcs) == 1: srcs[0]['pieces'] = pieces
    out = a.run
    if duo and not a.no_match: match_level(pieces)
    if duo:
        for d, k, n in zip(srcs, 'LR', ('왼쪽', '오른쪽')):
            v = sum(len(p['audio']) for p in pieces if p['side'] == k)/SR
            print(f"{n} CV {d['stem']}: 원본 {mmss(d['dur'])} → 남김 {mmss(v)}")
    total = {s: sum(len(p['audio']) for p in pieces if p['side'] == s)/SR for s in 'LR'}
    middle = sum(len(p['audio']) for p in pieces if p['side'] == 'B')/SR
    print(f"남는 길이  왼쪽 {mmss(total['L'])} / 오른쪽 {mmss(total['R'])}" + (f" / 양쪽 {mmss(middle)}" if middle >= 0.1 else ''))
    if a.mode == 'analyze':
        P = dict(P, xfade_s=0.2)        # 확인용 미리듣기는 짧게 겹쳐야 위치표가 맞음
        for d in srcs:
            x, dur = d['x'], d['dur']
            cut = lambda s, e: big_copy(x[max(0, int(s*SR)):int(min(e, dur)*SR)])
            rm = [(s, e) for s, e in sorted(d['rm']) if s < dur]
            sets = {'지워질 부분 전체': [cut(s, e) for s, e in rm],
                    '지운 뒤 이음새': [join([cut(s-4.1, s-0.1), cut(e+0.1, e+4.1)], P, trim=False)
                                   for s, e in rm if s > 4.1 and e + 4.1 < dur],
                    '지웠지만 대화가 안 잡히는 곳': [cut(s, e) for s, e in d['check']],
                    '대화인지 애매한 곳': [cut(s-1, min(e+1, s+9)) for s, e in d['hold']]}
            k = bitrate(a.kbps, a.format, d['files'])
            gap = np.zeros((SR//2, 2), np.float32)    # 항목 사이 0.5초 쉼
            for label, spans_ in (('지워질 부분 전체', rm), ('지웠지만 대화가 안 잡히는 곳', d['check']),
                                  ('대화인지 애매한 곳', [(s-1, min(e+1, s+9)) for s, e in d['hold']])):
                rows, at = [['미리듣기 시작', '미리듣기 끝', '원본 시작', '원본 끝']], 0.0
                for (s, e), c in zip(spans_, sets[label]):      # 미리듣기 위치 → 원본 시각
                    rows.append([mmss(at), mmss(at + len(c)/SR), mmss(max(0, s)), mmss(min(e, dur))])
                    at += len(c)/SR + 0.5 - 2*P['xfade_s']
                if spans_: write_csv(a.run/f"positions_{i18n.english(label).replace(' ', '_')}.csv", rows)
            for label, clips in sets.items():
                if not clips: continue
                seq = [v for c in clips for v in (c, gap)]
                mix = join(seq, P, trim=False)
                mix, _, _ = limiter(mix, P['ceiling'])
                encode(mix, target(audio, f"[{i18n.english(label)}] {d['stem']}", '', '.' + a.format), a.format, k)
        write_review(a, P, srcs, cut_pieces, [p['src'] for p in pieces], None)
        write_length(a, srcs, short, 0, by_ear(pieces))
        return
    seeded = []                  # 한쪽 귀가 아예 비어 있으면 장면을 20초 안팎으로 나눠 일부를 반대쪽으로(옮기기를 끄지 않았을 때)
    if not (orig or duo or flow or a.trim or P['fill_short']) and (total['L'] > 0) != (total['R'] > 0):
        units, seeded = mirror_balance(sorted((p for p in pieces if p['side'] != 'B'), key=lambda p: p['t']), P)
        pieces = units + [p for p in pieces if p['side'] == 'B']
        total = {s: sum(len(p['audio']) for p in pieces if p['side'] == s)/SR for s in 'LR'}
    both = sorted((p for p in pieces if p['side'] == 'B'), key=lambda p: p['t'])
    if not (any(total.values()) if orig else all(total.values())) and not both:
        write_review(a, P, srcs, cut_pieces, [], set())     # 모두 지워져도 '검토'에서 골라 넣을 수 있게
        stop_empty(total, duo, not duo and all(is_mono(d['x']) for d in srcs))
    pieces = [p for p in pieces if p['side'] != 'B']
    ones = [(p['t'], len(p['audio'])) for p in pieces]
    rest = P['rest_s'] > 0 and not orig and not flow
    apart = not rest and not orig and not flow and P['ear_rest_s'] > 0      # 귀마다 따로 흘러가는 배치
    moved = seeded or ([] if a.trim or duo or orig or P['fill_short'] or not pieces or apart else balance(pieces, P['lick_only']))   # 원본 소리 모드는 뒤에서 따로 맞춤
    if (seeded or not apart) and not (orig and not moved): print('반대쪽 귀로 옮긴 장면:', ', '.join(moved) or '없음')
    had = size(pieces + both)
    pieces = drop_short(pieces)
    now = size(pieces + both); short += had - now
    pool = list(pieces + both)
    if P['rate_min'] > 0 or P['rate_max'] > 0 or shaped(P):
        print('핥는 빠르기·방식으로 구간 고르기', flush=True)
        chosen = pick_regions(pieces + both, P)
        if rest: chosen = [q for p in chosen for q in cut_scenes(p, P=P)]
        pieces = [p for p in chosen if p['side'] != 'B']; both = [p for p in chosen if p['side'] == 'B']
        if not rest: pieces = drop_short(pieces)     # 빠르기·방식으로 잘라 낸 뒤에도 다시 확인
    elif rest:
        chosen = [q for p in pieces + both for q in cut_scenes(p, P=P)]
        pieces = [p for p in chosen if p['side'] != 'B']; both = [p for p in chosen if p['side'] == 'B']
    picked = now - size(pieces + both)
    if flow:
        pieces = flow_refill(pieces)
        pieces = flow_bridge(pieces, pool, P)
    final = by_ear(pieces + both)      # 길이 내역용
    print('3) 원본 소리 이어 붙이기' if orig else '3) 짝 맞추기와 겹치기', flush=True)
    progress(82, '좌우 맞추는 중')
    sides = {s: sorted((p for p in pieces if p['side'] == s), key=lambda p: p['t']) for s in 'LR'}
    similar = P['pair_unit_s'] > 0 and not (a.keep_order or apart or rest or orig or P['fill_short'])
    if orig:
        tl, tr = sides['L'], sides['R']
    elif similar:
        ul, ur = (pair_units(sides[s], P) for s in 'LR')
        tl, tr, log, over = pair_similar(ul, ur, P)
        for q in tl + tr: q['f'] = feature(q)
        print(f'비슷한 파형끼리 맞춤: 조각 왼쪽 {len(tl)}개 / 오른쪽 {len(tr)}개, 5분 넘게 벗어난 짝 {over}개')
        write_csv(out/'timeline.csv', [['왼쪽 원본', '오른쪽 원본', '길이초']] + [[mmss(l), mmss(r), round(n, 1)] for l, r, n in log])
    elif a.keep_order or apart:
        tl, tr = ([dict(p, s0=p.get('base', 0), e0=p.get('base', 0) + len(p['audio']), t_end=origin(p, len(p['audio'])))
                   for p in sides[s]] for s in 'LR')
        if P['fill_short']: fill_short([tl, tr], P)
    else:
        ph = {s: [q for p in sides[s] for q in phrases(p)] for s in 'LR'}
        for p in sides['L'] + sides['R']: p.setdefault('base', 0)
        for q in ph['L'] + ph['R']:
            q['f'] = feature(q); q['s0'] += q.get('base', 0); q['e0'] += q.get('base', 0)
        if P['fill_short']: fill_short([ph['L'], ph['R']], P)
        tl, tr, log, over = (pair_near if P['pair_window'] or any(q.get('long') for q in ph['L'] + ph['R']) else pair)(ph['L'], ph['R'], P)
        print(f'구절 짝 {len(log)}개, 5분 넘게 벗어난 짝 {over}개')
        write_csv(out/'timeline.csv', [['왼쪽 원본', '오른쪽 원본', '길이초']] + [[mmss(l), mmss(r), round(n, 1)] for l, r, n in log])
    for d in srcs: d.pop('pieces')          # 다 쓴 조각은 바로 비움(긴 녹음의 메모리 절약)
    rows = [['귀', '번호', '원본 시작', '원본 끝', '좌우 바꿈', '세기dB', '템포/초', '결과 위치', '길이초']]
    blows = [b for d in srcs for b in d['blows']] if P['blow_on'] else []
    spots = []
    forced = set().union(*(d['forced'] for d in srcs))
    if orig:                      # 음원 하나: 원본 소리를 좌·우 번갈아(겹치지 않음)
        seq = sorted(tl + tr + both, key=lambda q: q['t']); both = []   # 좌우 따로 조각도 같은 순서 줄에 넣음
        for q in seq:
            q['s0'] = q.get('base', 0); q['e0'] = q['s0'] + len(q['audio']); q['t_end'] = origin(q, len(q['audio']))
        seq = label_both(seq)
        if not (a.trim or P['fill_short'] or P['brain_on'] or flow):
            seq, moved = mirror_balance(seq, P)
            print('반대쪽 귀로 옮긴 장면:', ', '.join(moved) or '없음')
        final = by_ear(seq)       # 길이 내역에는 뒤집은 뒤의 귀별 분량
        if a.keep_order and not P['fill_short']:       # 원래 순서: 번갈아 모으지 않음
            mix, placed_, spots = original_order(seq, P, blows)
        else:
            tl, tr = ([q for q in seq if q['side'] == s] for s in 'LR')
            mix, placed_, spots = alternate_original(tl, tr, dict(P, keep_order=a.keep_order), blows, forced)
        for side, q, t in placed_:
            f = q.get('f') or feature(q)
            rows.append([side, sum(r[0] == side for r in rows) + 1, mmss(q['t']), mmss(q['t_end']), 'O' if q.get('swapped') else '',
                         round(f[0], 1), round(f[1], 2), t, round(len(q['audio'])/SR, 1)])
        fade_s = P['trim_fade_s']
        pieces = sides = p = q = d = moved = seq = tl = tr = placed_ = None
    elif rest:                    # 양쪽이 같이 쉬는 배치(잠자기)
        mix, placed_, spots = arrange_rests(tl, tr, both, blows, P)
        for side, q, t, length in placed_:
            f = q.get('f') or feature(dict(q, side='L' if q['side'] == 'B' else q['side']))
            rows.append([side, sum(r[0] == side for r in rows) + 1, mmss(q['t']), mmss(q.get('t_end', origin(q, len(q['audio'])))),
                         'O' if q.get('swapped') else '', round(f[0], 1), round(f[1], 2), t, round(length, 1)])
        fade_s, both = P['trim_fade_s'], []
        pieces = sides = ph = p = q = d = moved = seq = tl = tr = placed_ = None
    elif apart:
        mix, placed_, spots = arrange_ears(tl, tr, blows, dict(P, keep_order=a.keep_order), even=not (a.trim or duo or P['fill_short'] or seeded), forced=forced)
        for side, q, t, length in placed_:
            f = q.get('f') or feature(q)
            rows.append([side, sum(r[0] == side for r in rows) + 1, mmss(q['t']), mmss(q['t_end']),
                         'O' if q.get('swapped') else '', round(f[0], 1), round(f[1], 2), t, round(length, 1)])
        fade_s = P['trim_fade_s']
        pieces = sides = ph = p = q = d = moved = seq = tl = tr = placed_ = None
    else:
        seams = {'L': [], 'R': []}
        L, atL = stitch(tl, P, seams['L'])
        R, atR = stitch(tr, P, seams['R'])
        for side, seq, at in (('L', tl, atL), ('R', tr, atR)):   # 어느 원본이 결과의 어디에 들어갔는지
            for i, (q, t) in enumerate(zip(seq, at), 1):
                if 't' not in q or t is None: continue
                f = q.get('f') or feature(q)
                rows.append([side, i, mmss(q['t']), mmss(q['t_end']), 'O' if q.get('swapped') else '', round(f[0], 1),
                             round(f[1], 2), t, round(len(q['audio'])/SR, 1)])
        ends = [[k, int(t*SR) + len(q['audio'])] for k, (seq, at) in enumerate(((tl, atL), (tr, atR)))
                for q, t in zip(seq, at) if q.get('long') and t is not None]
        pieces = sides = ph = p = q = d = moved = seq = tl = tr = None
        near = sum(1 for v in seams['L'] if any(abs(v - w) < SR for w in seams['R']))
        print(f"이음새  왼쪽 {len(seams['L'])}곳 / 오른쪽 {len(seams['R'])}곳, 1초 안에 겹친 곳 {near}")
        if blows:
            runs = []                # 원본에서 바로 이어지는 핥기 구간
            for row in rows[1:]:
                k, s0, e0 = 'LR'.index(row[0]), sec(row[2]), sec(row[3])
                if runs and runs[-1][0] == k and abs(s0 - runs[-1][3]) < 0.15: runs[-1][2:] = [row[7] + row[8], e0]
                else: runs.append([k, row[7], row[7] + row[8], e0])
            L, R, spots, moves = place_blows(L, R, blows, ones, P, [r[:3] for r in runs], forced)
            for k, c, length in moves:     # 밀린 만큼 타임라인 표의 위치를 뒤로
                ends = [[j, e + length if j == k and e > c else e] for j, e in ends]
                for row in rows[1:]:
                    if row[0] == 'LR'[k] and row[7]*SR >= c: row[7] += length/SR
        if flow and not P['fill_short']:     # 원본 템포: 자르지 않고 긴 쪽 끝까지 둠
            n, fade_s = max(len(L), len(R)), P['trim_fade_s']
            L, R = (padded(v, n) for v in (L, R))
        else: L, R, n, fade_s = cut_longer(L, R, ends, P)
        mix = np.add(L[:n], R[:n], out=big((n, 2)))
        lone = [0.0, 0.0]             # 한쪽 귀만 들린 가장 긴 구간(초)
        on = [frames(v[:n]).max(1) > -50 for v in (L, R)]
        for k in (0, 1):
            lone[k] = max((0.05*(j - i) for i, j in detect.runs(on[k] & ~on[1-k])), default=0.0)
        print(f'한쪽만 들리는 가장 긴 구간  왼쪽만 {lone[0]:.1f}초 / 오른쪽만 {lone[1]:.1f}초')
        L = R = long = on = None
    n_swap = int(P.get('swap_count', 0)) if duo and a.mode != 'blow' else 0
    n_out = min(len(mix), int((a.seconds or P['sample_s'])*SR)) if a.mode == 'sample' else len(mix)
    heard_ear = lambda k, s, e: 1 - k if n_swap and swapped_at((s + e)//2, n_out, n_swap) else k
    if spots:
        spots_ = [(s, e, heard_ear(k, s, e), t) for s, e, k, t in spots]
        write_csv(out/'mimihu.csv', [['귀', '원본 시각', '결과 시작', '결과 끝']] +
                  [['LR'[k], mmss(t), mmss(s/SR), mmss(e/SR)] for s, e, k, t in spots_])
        print('미미후 들어간 위치: ' + ', '.join(f"{'L' if k == 0 else 'R'} {mmss(s/SR)}-{mmss(e/SR)}" for s, e, k, t in spots_))
    mix, rows, spots = insert_both(mix, rows, spots, both, P)
    used_pieces = used_ranges(rows, len(mix)/SR, duo)      # 검토 목록: 빠르기 고르기·길이 맞춤까지 거친 뒤
    if n_swap:                    # '귀'는 원본 파일 그대로 두고, 반대쪽에서 나는 행을 '좌우 바꿈'에 표시
        n_out = min(len(mix), int((a.seconds or P['sample_s'])*SR)) if a.mode == 'sample' else len(mix)
        for r in rows[1:]:
            if swapped_at(int((r[7] + r[8]/2)*SR), n_out, n_swap): r[4] = '' if r[4] == 'O' else 'O'
    write_csv(out/'timeline_full.csv', [rows[0]] + [r[:7] + [mmss(r[7])] + r[8:] for r in rows[1:]])
    def fade(m, seconds, out_=True):
        k = min(int(seconds*SR), len(m))
        if k:
            r = np.linspace(0, 1, k, dtype=np.float32)[:, None]
            if out_: m[-k:] *= r[::-1]
            else: m[:k] *= r
    if a.mode == 'blow':          # 미미후 앞뒤만 모음
        if not spots:
            write_review(a, P, srcs, cut_pieces, used_pieces, set(), kept_pieces)
            sys.exit('들어간 미미후가 없습니다.')
        near_ = union([(max(0, s/SR - 8), min(len(mix), e + 10*SR)/SR) for s, e, _, _ in spots])
        mix = join([mix[int(s*SR):int(e*SR)] for s, e in near_], dict(P, xfade_s=0.5), trim=False)
    body = None                   # 끝 무음을 뺀 결과 길이
    fade(mix, P['fadein_s'], False)
    if a.mode == 'blow': pass
    elif a.mode == 'sample':
        mix = mix[:int((a.seconds or P['sample_s'])*SR)]; fade(mix, fade_s)
    else:
        fade(mix, fade_s); fade(mix, min(P['end_fade_s'], len(mix)/SR/3))
        body = len(mix)
        mix = padded(mix, len(mix) + int(P['tail_silence_s']*SR))
    if duo and int(P.get('swap_count', 0)) > 0 and a.mode != 'blow':
        swap_sides(mix[:body], int(P['swap_count']), P['swap_fade_s'])
    if P['brain_on'] and a.mode != 'blow':
        brain_lick(mix[:body], P, [(s, e) for s, e, _, _ in spots] if orig else [])
    progress(88, '소리 마무리 중')
    gain = max(-24.0, min(24.0, float(P['out_gain_db'])))
    if gain:
        mix *= np.float32(10**(gain/20)); print(f'결과 음량 {gain:+g}dB (최대 음량을 넘는 순간은 아래에서 줄임)')
    mix, events, red = limiter(mix, P['ceiling'])
    if a.mode != 'blow' and not flow:     # 원본 템포는 음량을 눌러 끊긴 것처럼 만들지 않음
        n = soften_jumps(mix, P['fadein_s'], float(P.get('soften_rise_db', 12)) or 1e9, 6 if flow else 30)
        if n: print(f'갑자기 커지는 곳 {n}곳을 서서히 커지게 고침')
    print(f'큰 소리 줄임: {len(events)}곳, 최대 {red:.1f}dB' if events else '큰 소리 줄임: 기준을 넘는 곳 없음')
    write_csv(out/'limiter.csv', [['결과 위치', '기준 초과 dB']] + [[mmss(t), round(v, 2)] for t, v in events])
    sec_db = [detect.db(mix[i:i+SR]).max() for i in range(0, len(mix)-SR, SR)]
    jumps = [mmss(i) for i in range(1, len(sec_db)) if i > P['fadein_s'] and sec_db[i] - sec_db[i-1] >= 12 and sec_db[i] > -40]
    print('갑자기 커지는 지점:', ', '.join(jumps) or '없음')
    gui = P.get('gui', {})
    preset = str(gui.get('file_label') or gui.get('preset', ''))
    preset = 'Custom' if preset == '커스텀' else preset
    preset = re.sub(r'[\\:*?"<>|\x00-\x1f]', '', preset.replace('/', '-')).strip()     # 파일 이름에 못 쓰는 글자
    title, ext = f'[{preset}] {stem}' if preset else stem, '.' + a.format
    kbps = bitrate(a.kbps, a.format, [f for d in srcs for f in d['files']])
    if a.split and a.mode == 'full':
        pos, k = 0, 1
        while pos < len(mix):
            end = len(mix) if len(mix) - pos <= 1260*SR else quiet(mix, pos + 1140*SR, pos + 1200*SR)
            part = big_copy(mix[pos:end]); fade(part, 0.05, False); fade(part, 0.05)
            encode(part, target(audio, title, f' (part{k})', ext), a.format, kbps); pos, k = end, k+1
    else:
        dest = target(audio, title, {'full': '', 'blow': ' (blow only)'}.get(a.mode, ' (preview)'), ext)
        encode(mix, dest, a.format, kbps, show_peak=True)
    (out/'params_used.json').write_text(json.dumps(P, ensure_ascii=False, indent=1), 'utf-8')
    write_review(a, P, srcs, cut_pieces, used_pieces, {t for *_, t in spots}, kept_pieces)
    if a.mode != 'blow':
        write_length(a, srcs, short, picked, final, len(mix)/SR if a.mode == 'full' else None, orig, (all_ear, kept_ear))
    print(f'완료: {mmss(len(mix)/SR)}')

def used_ranges(rows, length, duo):   # 결과 표에 실제로 들어간 (rm_key, 원본 시작초, 끝초). length: 결과 길이(초)
    keys = {'L': 'remove_segments_left', 'R': 'remove_segments_right'} if duo else {}
    return [(keys.get(r[0], 'remove_segments'), sec(r[2]), sec(r[3])) for r in rows[1:] if r[7] < length]

def write_review(a, P, srcs, cut_pieces, used_pieces, placed, kept=None):   # GUI '검토' 탭 목록. placed: 넣은 바람의 원본 시각(None=확인 모드)
    # kept: 짧아서 버리기를 통과한 조각. 여기 있는데 used 에 없으면 그 뒤(빠르기·길이 맞춤)에서 빠진 것
    progress(99, '검토 목록 만드는 중')
    result = dict(src={}, rows=[])
    for d in srcs:
        key, marks = d['rm_key'], d['marks']
        used = [(s, e) for k, s, e in used_pieces if k == key]
        kept_ = used_pieces if kept is None else kept
        short = [(s, e) for k, s, e in cut_pieces if k == key and (k, s, e) not in kept_]
        unused = [(s, e) for k, s, e in kept_ if k == key]
        starts = {t for t, _ in d['blows']}
        blow_on = [(s, e) for s, e in marks['blow'] if P['blow_on'] and s in starts and (placed is None or s in placed)]
        note = list(marks['blow_note'])
        noted = {s for s, *_ in note}
        for s, e in marks['blow']:
            if s not in noted and (s, e) not in blow_on:
                note.append((s, e, "'미미후 넣기'가 꺼져 있음" if not P['blow_on'] else
                             (f"{P['blow_after_s']:g}초 긴 핥기 없음·" if P['blow_after_s'] else '') + "자리 없음"))
        cls = learned.class_curve(d['x'], d['vec'], SR) if P['wave_on'] else None
        result['rows'] += review.rows(d['x'], SR, d['who'], dict(marks, used=used, short=short, unused=unused, placed=blow_on, blow_note=note), cls)
        at, parts = 0.0, []
        for f in d['files']:
            n = duration(f)
            parts.append([str(f), round(at, 3), round(n, 3)]); at += n
        result['src'][d['who']] = parts
    for row in result['rows']:          # 직접 정한 구간이 걸려 있던 행
        side = review.SIDES.get(row['who'], '')
        row['set'] = any(review.covered(review.parse(P.get(k, [])), row['a'], row['b']) > 0.5
                         for k in ('keep_segments' + side, 'remove_segments' + side, 'blow_exclude', 'blow_segments'))
    tmp = a.listen/'list.tmp'
    tmp.write_text(json.dumps(result, ensure_ascii=False), 'utf-8')
    tmp.replace(a.listen/'list.json')

def unreadable(error):           # ffmpeg 가 입력 파일을 못 읽었으면 그 파일 이름, 아니면 None
    cmd = [str(v) for v in error.cmd]
    f = cmd[cmd.index('-i') + 1] if '-i' in cmd[:-1] else '-'
    return Path(f).name if cmd[0] == 'ffmpeg' and f != '-' else None

if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError as e:
        name = unreadable(e)
        if name is None: raise
        sys.exit(f'소리를 읽지 못했습니다: {name}')
