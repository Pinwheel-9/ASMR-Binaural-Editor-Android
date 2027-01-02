"""말소리·중앙 소리 구간을 찾아 JSON/CSV로 저장.
python detect.py 파일또는폴더 [...] -o out      (폴더 하나 = 이름순으로 이어 붙인 녹음 하나)
python detect.py --each 녹음모음폴더 -o out     (폴더 안의 파일 하나하나를 따로 처리)"""
import argparse, csv, json, os, re, subprocess, sys, sysconfig, tempfile, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np

SR = 16000
EXT = {'.m4a', '.mp4', '.wav', '.flac', '.mp3', '.aac', '.mkv', '.webm', '.opus', '.ogg', '.ts', '.mov', '.flv', '.mka', '.wma'}
HERE = Path(__file__).resolve().parent
NOWIN = getattr(subprocess, 'CREATE_NO_WINDOW', 0)   # ffmpeg 명령창이 뜨지 않게
if (HERE / 'ffmpeg' / 'bin' / 'ffmpeg.exe').exists():   # ASMR Binaural Editor.bat 이 받아 둔 ffmpeg
    os.environ['PATH'] = str(HERE / 'ffmpeg' / 'bin') + os.pathsep + os.environ.get('PATH', '')
PROGRESS = lambda frac, msg: None                    # build.py 가 진행률 표시에 씀
DEVICE = 'cpu'                                       # pick_device 가 'cuda' 로 바꿈

def save_json(path, data, **kw):  # 다 쓴 뒤에 바꿔 넣어, 도중에 꺼져도 깨진 파일이 남지 않게
    tmp = path.with_name(path.name + '.tmp'); tmp.write_text(json.dumps(data, **kw), 'utf-8'); tmp.replace(path)

def load_json(path, default=None):    # 없거나 깨진 분석 파일은 처음부터 다시 만듦
    try: return json.loads(path.read_text('utf-8'))
    except (OSError, ValueError): return default

def save_npy(path, data):
    tmp = path.with_name(path.name + '.tmp')
    with open(tmp, 'wb') as f: np.save(f, data)
    tmp.replace(path)

def load_npy(path):
    try: return np.load(path)
    except (OSError, ValueError, EOFError): return None

def add_cuda_dlls():              # Install_GPU.bat 이 pip 로 받은 CUDA DLL 위치를 알려 줌
    if os.name != 'nt': return
    for d in Path(sysconfig.get_paths()['purelib']).glob('nvidia/*/bin'):
        os.add_dll_directory(str(d))
        os.environ['PATH'] = str(d) + os.pathsep + os.environ['PATH']

def asr_dir(model_dir, gpu):      # GPU는 원본(fp32) 모델, CPU는 int8 모델
    name = 'model.onnx' if gpu else 'model.int8.onnx'
    found = sorted((d for d in Path(model_dir).glob('sherpa-onnx-sense-voice*') if (d / name).exists()),
                   key=lambda d: ('int8' in d.name) == gpu)
    return found[0] if found else None

def native(p):                    # sherpa-onnx(C++)는 윈도우에서 한글 등이 섞인 경로를 못 열어서 상대 경로로 넘김
    p = str(p)
    if os.name != 'nt' or p.isascii(): return p
    try: r = os.path.relpath(p)
    except ValueError: return p   # 다른 드라이브
    return r if r.isascii() else p

def tagger_for(model_dir, threads, device, top_k=10):
    import sherpa_onnx
    d = next(Path(model_dir).glob('sherpa-onnx-ced-*'), None)
    if d is None: return None
    # 소리 분류는 GPU를 켜도 항상 CPU용(int8) 모델: 학습한 핥기 판정(wave_model.npz)이 이 값이 기준이라 다른 모델을 쓰면 판정이 달라짐
    m, device = d / 'model.int8.onnx', 'cpu'
    return sherpa_onnx.AudioTagging(sherpa_onnx.AudioTaggingConfig(
        model=sherpa_onnx.AudioTaggingModelConfig(ced=native(m), num_threads=threads, provider=device),
        labels=native(d / 'class_labels_indices.csv'), top_k=top_k))

def probe_gpu(model_dir):         # 별도 프로세스에서 실행: GPU로 실제 계산이 되는지
    rec = load_asr(model_dir, 1, 'cuda')
    recognize(rec, np.zeros(SR, np.float32))
    tg = tagger_for(model_dir, 1, 'cuda')
    if tg:
        s = tg.create_stream(); s.accept_waveform(SR, np.zeros(SR*4, np.float32)); tg.compute(s)
    print('GPU_OK')

_picked = None                    # 한 번 고른 장치는 다시 시험하지 않음
def pick_device(P, model_dir):
    global DEVICE, _picked
    if _picked: return _picked
    DEVICE = _picked = 'cpu'
    if not P.get('use_gpu', True): return DEVICE
    add_cuda_dlls()
    import sherpa_onnx
    if 'cuda' not in getattr(sherpa_onnx, '__version__', ''): reason = 'Install_GPU.bat 을 아직 실행하지 않음'
    elif asr_dir(model_dir, True) is None: reason = 'GPU용 모델이 없음'
    else:
        r = subprocess.run([sys.executable, str(HERE / 'detect.py'), '--probe-gpu', str(model_dir)],
                           capture_output=True, creationflags=NOWIN)
        text = (r.stdout + r.stderr).decode('utf-8', 'replace')
        if r.returncode == 0 and 'GPU_OK' in text and 'fallback to cpu' not in text.lower():
            DEVICE = _picked = 'cuda'; print('GPU 사용 (CUDA)', flush=True); return DEVICE
        reason = 'GPU 시험 실패: ' + ' / '.join(text.strip().splitlines()[-3:])
    print(f'CPU 사용 - {reason}', flush=True)
    return DEVICE

def workers(P):                   # 동시에 처리할 구간 수
    if DEVICE == 'cuda': return 4
    return max(1, min(int(P['threads']), os.cpu_count() or 1))

TEMP_DIR = None                  # build.py 가 임시 저장 위치를 고르면 정함

def decode(files, tmp=None):      # 임시 파일 없이 ffmpeg 출력을 바로 램에 받음(1시간당 약 460MB)
    parts = []
    for f in files:
        cmd = ['ffmpeg', '-v', 'error', '-i', str(f), '-vn', '-f', 'f32le', '-ac', '2', '-ar', str(SR), '-']
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, creationflags=NOWIN) as p:
            parts += iter(lambda: p.stdout.read(1 << 22), b'')
        if p.returncode: raise subprocess.CalledProcessError(p.returncode, cmd)
    a = np.empty(sum(map(len, parts))//4, np.float32)
    view, at = memoryview(a).cast('B'), 0
    parts.reverse()
    while parts:                  # 옮긴 조각은 바로 버려 램을 두 배로 쓰지 않게
        b = parts.pop()[:len(view) - at]
        view[at:at + len(b)] = b; at += len(b)
    return a.reshape(-1, 2)

def db(a, step=1 << 20):
    if len(a) <= step:
        return 10 * np.log10((np.asarray(a, np.float64) ** 2).mean(0) + 1e-12)
    # 긴 조각은 나눠서 더함(통째로 float64 로 바꾸면 10분에 약 900MB)
    total = sum((np.asarray(a[i:i+step], np.float64) ** 2).sum(0) for i in range(0, len(a), step))
    return 10 * np.log10(total / len(a) + 1e-12)

def runs(mask):
    d = np.diff(np.r_[0, mask.astype(int), 0])
    return list(zip(np.where(d == 1)[0], np.where(d == -1)[0]))

def load_asr(model_dir, threads, device=None):
    import sherpa_onnx
    device = device or DEVICE
    d = asr_dir(model_dir, device == 'cuda')
    if d is None: raise SystemExit('음성 인식 모델이 없습니다. ASMR Binaural Editor.bat 으로 실행해 주세요.')
    return sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=native(d / ('model.onnx' if device == 'cuda' else 'model.int8.onnx')), tokens=native(d / 'tokens.txt'),
        num_threads=1, language='ja', use_itn=False, provider=device)

def recognize(rec, seg):
    seg = np.ascontiguousarray(seg, np.float32)
    seg = seg * min(30, 0.3 / (np.abs(seg).max() + 1e-9))
    s = rec.create_stream(); s.accept_waveform(SR, seg); rec.decode_stream(s)
    r = s.result
    return re.sub(r'<\|[^|]*\|>', '', r.text).strip(), [float(t) for t in r.timestamps]

def tag_speech(x, P, cache, model_dir):
    """음향 분류(CED)로 4초 창마다 [시작 초, 말/속삭임 확률, 음악/노래 확률]. 받아쓰기가 놓치는 말을 보충한다."""
    full = cache.with_name(cache.name.replace('.tag.json', '.vec.npy'))   # 창마다 전체 분류값(learned.py 가 씀)
    if cache.exists() and full.exists():
        old = load_json(cache)
        if old is not None and load_npy(full) is not None and all(len(h) == 3 for h in old):      # 음악 확률이 없는 예전 결과는 다시 분류
            return old
    tagger = tagger_for(model_dir, 1, DEVICE, 527)
    if tagger is None:
        print('경고: 음향 분류 모델이 없어 받아쓰기만으로 대화를 찾습니다. ASMR Binaural Editor.bat 으로 한 번 실행하면 받습니다.')
        return []

    vec = np.zeros((len(range(0, len(x) // SR - 1, 2)), 527), np.float32)
    def one(t):                                 # 4초 창, 2초 간격
        best = music = 0.0
        seg = x[t*SR:(t+4)*SR]
        for c in (0, 1):
            if db(seg[:, c]) <= P['silence_db']:
                continue
            s = np.ascontiguousarray(seg[:, c])
            st = tagger.create_stream()
            st.accept_waveform(SR, s * min(30, 0.3 / (np.abs(s).max() + 1e-9)))
            found = tagger.compute(st)
            for e in found:
                vec[t//2, e.index] = max(vec[t//2, e.index], e.prob)
            best = max([best] + [float(e.prob) for e in found if e.name in ('Speech', 'Whispering')])
            music = max([music] + [float(e.prob) for e in found if e.name in ('Music', 'Singing')])
        return best, music

    hits, times, step = [], range(0, len(x) // SR - 1, 2), workers(P) * 8
    with ThreadPoolExecutor(workers(P)) as pool:
        for i in range(0, len(times), step):
            PROGRESS(0.02 + 0.18*i/len(times), '소리 분류 중')
            part = times[i:i+step]
            hits += [[t, round(b, 3), round(m, 3)] for t, (b, m) in zip(part, pool.map(one, part)) if b > 0 or m > 0]
    save_npy(full, vec.astype(np.float16))
    save_json(cache, hits)
    return hits

RULE = 5            # 말 판정 방식이 바뀌면 올림(받아쓰기·음향 분류 결과는 다시 쓰고 판정만 새로)

def up_to_date(res_path, P):
    if not res_path.exists(): return False
    res = load_json(res_path)
    for end in ('.asr.json', '.tag.json'):        # 같이 쓰는 파일이 깨졌으면 다시 분석
        other = res_path.with_name(res_path.name.replace('.segments.json', end))
        if res is None or (other.exists() and load_json(other) is None): return False
    return res.get('rule') == RULE and res['params'].get('speech_rule', 'sound') == P.get('speech_rule', 'sound')

def process(name, files, P, rec, out, limit, t0):
    res_path = out / f'{name}.segments.json'
    if up_to_date(res_path, P):
        return True
    # 임시 파일은 분석 폴더에 둠: 중지해서 남으면 다음 실행 때 지움
    with tempfile.TemporaryDirectory(dir=TEMP_DIR or out, prefix='_work_tmp_') as tmp:
        x = decode(files, tmp)
        n = len(x); dur = n / SR; N = n // SR
        lv = np.array([db(x[t*SR:(t+1)*SR]) for t in range(N)]).reshape(-1, 2)   # 1초 미만이면 0행
        active = lv.max(1) > P['silence_db']
        center = active & (np.abs(lv[:, 0] - lv[:, 1]) < P['center_db'])
        for a, b in runs(center):          # 좌우 전환 순간은 중앙으로 치지 않음
            if b - a < P['center_min_s']:
                center[a:b] = False
        cache = out / f'{name}.asr.json'
        asr = load_json(cache, {})
        W, S = P['asr_window_s'], P['asr_step_s']
        tagged = tag_speech(x, P, out / f'{name}.tag.json', HERE / 'models')
        heard = None                        # 말 흔적이 있는 1초들. 없는 곳의 받아쓰기는 판정에 쓰이지 않음
        if tagged and P.get('speech_rule', 'sound') == 'sound':
            heard = np.zeros(N + 8, bool)
            for t, p, _ in tagged:
                if p >= min(P.get('zone_prob', 0.1), P.get('tag_prob', 0.3)):
                    heard[t+1 if t else 0:t+3] = True
        # 편집(build.both_talk)은 근처 말 가능성이 tag_prob 이상인 창의 글자만 씀. 나머지는 받아쓰지 않음
        by_tag = bool(tagged) and P.get('speech_rule', 'sound') == 'sound'
        chance = {t: p for t, p, _ in tagged}
        def useful(t):
            return max((chance.get(u, 0) for u in range(int(t) - int(t) % 2 - 2, int(t) + 5, 2)), default=0) >= P.get('tag_prob', 0.3)

        def wanted(t):
            a, b = int(t), min(N, int(t + W) + 1)
            if heard is not None and not heard[max(0, int(t - 0.5)):int(t + W + 0.5) + 1].any():
                return False
            return f'{t:.1f}' not in asr and (not by_tag or useful(t)) and active[a:b].any()
        every = list(np.arange(0, dur - 0.5, S))
        # 한 칸씩 건너 먼저 받아쓰면 녹음 전체를 한 번 훑게 됨. 그때 이미 말로 정해진 곳 안쪽의 창은 결과를 못 바꾸므로 건너뜀
        passes = [every[0::2], every[1::2]] if by_tag else [every]

        def said():               # 지금까지 말로 정해진 구간(build.both_talk 와 같은 계산)
            pad, gap, found = P.get('both_talk_pad_s', 1.0), P.get('both_talk_gap_s', 8), []
            for key, chans in asr.items():
                t = float(key)
                if useful(t):
                    found += [(max(0, t + ts[0] - pad), t + ts[-1] + pad) for text, ts in chans
                              if ts and len(text) >= P.get('min_chars', 6) and len(set(text)) >= 4]
            out = []
            for a, b in sorted(found):
                if out and a - out[-1][1] <= gap: out[-1][1] = max(out[-1][1], b)
                else: out.append([a, b])
            return out

        def one(t):
            seg = x[int(t*SR):int((t+W)*SR)]
            level = db(seg)
            return [recognize(rec, seg[:, c]) for c in (0, 1) if level[c] > P['silence_db']]

        step = workers(P) * 4
        with ThreadPoolExecutor(workers(P)) as pool:      # 여러 구간을 동시에 받아씀
            for no, group in enumerate(passes):
                todo = [t for t in group if wanted(t)]
                if no:
                    pad, spans_ = P.get('both_talk_pad_s', 1.0), said()
                    todo = [t for t in todo if not any(a <= max(0, t - pad) and t + W + pad <= b for a, b in spans_)]
                for i in range(0, len(todo), step):
                    PROGRESS(0.2 + 0.8*(no + todo[i]/dur)/len(passes), '받아쓰는 중')
                    if limit and time.time() - t0 > limit:
                        save_json(cache, asr, ensure_ascii=False)
                        print(f'{name}: {todo[i]:.0f}/{dur:.0f}초까지. 같은 명령을 다시 실행하면 이어집니다.')
                        return False
                    part = todo[i:i+step]
                    for t, r in zip(part, pool.map(one, part)):
                        asr[f'{t:.1f}'] = r
                    if i // step % 10 == 9:                   # 중단해도 이어서 할 수 있게 중간 저장
                        save_json(cache, asr, ensure_ascii=False)
        save_json(cache, asr, ensure_ascii=False)

        g = 10                              # 0.1초 격자
        G = int(dur * g) + 1
        speech = np.zeros(G, bool); weak = np.zeros(G, bool); words = []
        for key, chans in asr.items():
            t = float(key)
            for text, ts in chans:
                if not ts or len(text) < 2 or len(set(text)) < 2:
                    continue
                strong = len(text) >= P['min_chars'] and (len(set(text)) >= 3 or len(text) >= 8)
                m = speech if strong else weak
                for u in ts:
                    m[max(0, int((t+u-0.3)*g)):int((t+u+0.5)*g)+1] = True
                if strong:
                    words.append((t + ts[0], text))
        ev = np.zeros(G, bool)              # 말 흔적(약한 것까지). 대화 구간을 정하는 데만 씀
        for t, p, _ in tagged:              # 창의 가운데 2초
            a, b = (t+1 if t else 0)*g, (t+3)*g
            if p >= P.get('tag_prob', 0.3):
                speech[a:b] = True
            if p >= P.get('zone_prob', 0.1):
                ev[a:b] = True
        by_sound = P.get('speech_rule', 'sound') == 'sound' and bool(tagged)
        unsure = np.zeros(G, bool)          # 음향 분류가 확신하지 못하는 곳(남기고 확인)
        if by_sound:
            # 받아쓰기는 핥는 소리를 글자로 잘못 적는 일이 많아, 음향 분류가 뒷받침할 때만 말로 침
            sound = np.zeros(G, bool)
            for t, p, _ in tagged:
                a, b = (t+1 if t else 0)*g, (t+3)*g
                if p >= P.get('tag_prob', 0.3): sound[a:b] = True
                elif p >= P.get('zone_prob', 0.1): unsure[a:b] = True
            asr_strong = np.zeros(G, bool)
            for key, chans in asr.items():
                t = float(key)
                for text, ts in chans:
                    if ts and len(text) >= P['min_chars'] and (len(set(text)) >= 3 or len(text) >= 8):
                        for u in ts:
                            asr_strong[max(0, int((t+u-0.3)*g)):int((t+u+0.5)*g)+1] = True
            speech = sound | (asr_strong & ev)
        zone = ev | speech | weak           # 흔적이 모인 곳 = 대화 구간
        for a, b in runs(~zone):
            if 0 < a and b < G and b - a <= P.get('zone_gap_s', 40) * g:
                zone[a:b] = True
        pad = int(P.get('zone_pad_s', 10) * g)
        spans = [(a, b) for a, b in runs(zone) if b - a >= 4 * g]     # 외딴 한 번은 제외
        zone = np.zeros(G, bool)
        for a, b in ([] if by_sound else spans):
            zone[max(0, a-pad):b+pad] = True
        speech |= weak & zone               # 대화 구간 안의 짧은 말(大好き 등)도 말로 침
        for a, b in runs(~speech):
            if 0 < a and b < G and b - a <= P['speech_merge_gap_s'] * g:
                speech[a:b] = True

        cut = np.zeros(G, bool); why = np.zeros(G, int)   # 1 말, 2 중앙, 4 짧은 섬, 8 무음, 32 음악
        for a, b in runs(speech):
            a2, b2 = max(0, a - int(P['pre_s']*g)), min(G, b + int(P['tail_s']*g))
            cut[a2:b2] = True; why[a2:b2] |= 1
        everywhere = P.get('center_remove', False)     # 기본은 대화 구간 안에서만 지움
        for a, b in runs(center):
            m = np.ones((b-a)*g, bool) if everywhere else zone[a*g:b*g]
            cut[a*g:b*g][m] = True; why[a*g:b*g][m] |= 2
        # 작고 좌우가 비슷한 소리 = 키스·숨소리
        mx = lv.max(1)
        faint = mx < P.get('quiet_db', -43)
        quiet = faint & ((np.abs(lv[:, 0] - lv[:, 1]) < P['center_db']) | ~active)
        for a, b in runs(quiet):
            if b - a >= P.get('quiet_min_s', 2):
                cut[a*g:b*g] = True; why[a*g:b*g] |= 16
        for a, b in runs(why & 1 == 1):     # 말 앞뒤에 이어지는 작은 숨소리까지 함께(최대 12초)
            i, j = a // g - 1, -(-b // g)
            while i >= 0 and a//g - i <= 12 and faint[i]:
                cut[i*g:a] = True; why[i*g:a] |= 16; i -= 1
            while j < N and j - b//g < 12 and faint[j]:
                cut[b:(j+1)*g] = True; why[b:(j+1)*g] |= 16; j += 1

        music = np.zeros(G, bool)           # 음악·노래가 이어지는 곳(지시 문서 1-2)
        for t, _, m in tagged:
            if m >= P.get('music_prob', 0.6):
                music[(t+1 if t else 0)*g:(t+3)*g] = True
        for a, b in runs(music):
            if b - a >= P.get('music_min_s', 10) * g:
                cut[a:b] = True; why[a:b] |= 32

        for a, b in runs(~active):          # 10초 이상 무음
            if b - a >= P['min_keep_s']:
                cut[a*g:b*g] = True; why[a*g:b*g] |= 8
        for a, b in runs((why & 1) == 0):   # 말과 말 사이(또는 파일 끝)에 낀 짧은 구간만 제거
            if b - a < P['min_keep_s'] * g:
                cut[a:b] = True; why[a:b] |= 4
        for a, b in runs(~cut):             # 대화 구간 안에서는 중앙·무음 사이의 짧은 조각도 제거
            if b - a < P['min_keep_s'] * g and zone[a:b].all():
                cut[a:b] = True; why[a:b] |= 4

        def snap(t):
            if t <= 0 or t >= dur - 0.1:
                return round(min(max(t, 0), dur), 2)
            c = np.arange(max(0, t - P['snap_s']), min(dur - 0.05, t + P['snap_s']), 0.05)
            if not len(c):              # 다듬는 범위가 0: 표시한 자리 그대로
                return round(t, 2)
            return round(float(min(c, key=lambda u: db(x[int(u*SR):int((u+0.05)*SR)]).max())) + 0.025, 2)

        def seg(a, b):
            s, e = snap(a/g), snap(min(b/g, dur))
            r = int(np.bitwise_or.reduce(why[a:b]))
            return {'start': s, 'end': e,
                    'reason': [k for bit, k in ((1, '대화'), (2, '중앙'), (8, '무음'), (4, '짧은섬'), (16, '작은소리'), (32, '음악')) if r & bit],
                    'text': ' / '.join(w for t, w in sorted(words) if s - 2 <= t <= e)[:80]}

        remove = [seg(a, b) for a, b in runs(cut)]
        check = []                          # 지웠지만 말은 안 잡히는 곳(잘못 지웠는지 들어 볼 곳)
        if by_sound:
            loud = np.repeat(mx[:N] > P.get('quiet_db', -43), g)
            bare = cut[:N*g] & ~speech[:N*g] & loud
            check = [{'start': round(a/g, 1), 'end': round(b/g, 1)} for a, b in runs(bare) if b - a >= 3*g]
        doubt = unsure if by_sound else weak
        hold = [{'start': round(a/g, 1), 'end': round(b/g, 1)} for a, b in runs(doubt & ~cut)
                if not by_sound or b - a >= 2*g]
        mid = [{'start': int(a), 'end': int(b)} for a, b in runs(center) if not cut[a*g:b*g].all()]
        keep, prev = [], 0.0
        for r in remove + [{'start': dur, 'end': dur}]:
            if r['start'] - prev > 0.5:
                l, rr = db(x[int(prev*SR):int(r['start']*SR)])
                keep.append({'start': prev, 'end': round(r['start'], 2), 'side': 'L' if l > rr else 'R'})
            prev = r['end']
    res = {'files': [f.name for f in files], 'duration': round(dur, 2), 'params': P, 'rule': RULE, 'check': check,
           'remove': remove, 'hold': hold, 'center': mid, 'keep': keep}
    save_json(res_path, res, ensure_ascii=False, indent=1)
    with open(out / f'{name}.segments.csv', 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f); w.writerow(['tier', 'start_s', 'end_s', 'reason', 'text'])
        for r in remove:
            w.writerow(['제거', r['start'], r['end'], '+'.join(r['reason']), r['text']])
        for r in hold:
            w.writerow(['보류', r['start'], r['end'], '', ''])
        for r in mid:
            w.writerow(['중앙(남김)', r['start'], r['end'], '', ''])
    kept = sum(k['end'] - k['start'] for k in keep)
    side = {s: sum(k['end'] - k['start'] for k in keep if k['side'] == s) for s in 'LR'}
    print(f"{name}: 전체 {dur:.0f}초, 남김 {kept:.0f}초 (L {side['L']:.0f} / R {side['R']:.0f}), 보류 {len(hold)}곳")
    return True

def main():
    if sys.argv[1:2] == ['--probe-gpu']:
        add_cuda_dlls(); return probe_gpu(sys.argv[2])
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('inputs', nargs='+'); ap.add_argument('-o', '--out', default='out')
    ap.add_argument('-p', '--params', default=HERE / 'params.json')
    ap.add_argument('-m', '--models', default=HERE / 'models')
    ap.add_argument('--each', action='store_true')
    ap.add_argument('--time-limit', type=float, default=0)
    a = ap.parse_args()
    P = json.loads(Path(a.params).read_text('utf-8-sig'))
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    jobs = []
    for i in (Path(v).resolve() for v in a.inputs):
        if i.is_dir():
            fs = sorted(f for f in i.iterdir() if f.suffix.lower() in EXT)
            jobs += [(f.stem, [f]) for f in fs] if a.each else [(i.name, fs)]
        else:
            jobs.append((i.stem, [i]))
    pick_device(P, a.models)
    rec = load_asr(a.models, P['threads']); t0 = time.time(); failed = []
    for name, files in jobs:
        try:
            if not process(name, files, P, rec, out, a.time_limit, t0):
                sys.exit(2)
        except Exception as e:
            failed.append(name); print(f'{name}: 실패 - {e}')
    if failed:
        sys.exit('실패: ' + ', '.join(failed))

if __name__ == '__main__':
    main()
