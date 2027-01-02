"""PC판 build.py 를 그대로 부름. 말소리 인식·소리 분류는 sherpa_onnx.py 를 거쳐 안드로이드 라이브러리를 씀."""
import contextlib, errno, io, json, os, re, shutil, subprocess, sys, tempfile, threading, time, traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import MagicMock
for _m in ("tkinter", "tkinter.ttk", "tkinter.font", "tkinter.messagebox", "tkinter.filedialog", "tkinter.simpledialog"):
    sys.modules[_m] = MagicMock()          # 안드로이드에는 tkinter 가 없음
import numpy as np
import detect, build, settings, learned, ear, learn_files, wavefeat, music

_idle, _since = [0.0], [None]                    # 멈춰 있던 시간의 합, 지금 멈춘 시각
def clock():                                     # 멈춘 시간을 뺀 시계(단계별 시간용)
    return (_since[0] or time.time()) - _idle[0]
_lock = threading.Lock()

def wait(cb):                                    # 일시정지: 새 계산을 시작하기 전에 여기서 기다림(돌던 조각은 끝냄)
    paused = getattr(cb, 'paused', None)
    if paused is None or not paused(): return
    with _lock:                                  # 여러 작업 스레드가 함께 기다려도 시간은 한 번만 셈
        if _since[0] is None: _since[0] = time.time()
    while paused(): time.sleep(0.2)
    with _lock:
        if _since[0] is not None: _idle[0] += time.time() - _since[0]; _since[0] = None

class Gate:                                      # 모델: 새 조각을 넣기 전에 기다림
    def __init__(self, model, cb): self.model, self.cb = model, cb
    def create_stream(self):
        wait(self.cb); return self.model.create_stream()
    def __getattr__(self, name): return getattr(self.model, name)

@contextlib.contextmanager
def pausable(cb):                                # 시간이 드는 계산(받아쓰기·소리 분류·파형)에 멈춤 지점을 둠
    kept = [(m, n, getattr(m, n)) for m, n in ((detect, 'recognize'), (detect, 'tagger_for'), (wavefeat, 'features_and_diff'), (music, '_peaks'))]
    recognize, tagger_for, features, peaks = (fn for _, _, fn in kept)
    def rec(*a, **k): wait(cb); return recognize(*a, **k)
    def tagger(*a, **k):
        got = tagger_for(*a, **k); return None if got is None else Gate(got, cb)
    def feats(*a, **k): wait(cb); return features(*a, **k)
    def found(*a, **k): wait(cb); return peaks(*a, **k)
    detect.recognize, detect.tagger_for, wavefeat.features_and_diff = rec, tagger, feats
    music._peaks = found
    try: yield
    finally:
        for m, n, fn in kept: setattr(m, n, fn)

def spent():                                     # 이 앱과 ffmpeg 가 지금까지 쓴 CPU 시간(초)
    return sum(os.times()[:4])

class Lines:                                     # 출력된 글을 줄 단위로 화면의 진행 로그에 보냄
    part = ''
    def __init__(self, cb):
        self.send = getattr(cb, 'line', None); self.lock = threading.Lock()
    def feed(self, s):
        if self.send is None: return
        with self.lock:
            *done, self.part = (self.part + s).replace('\r', '\n').split('\n')
            for line in done:
                for old, new in PHONE: line = line.replace(old, new)
                if line.strip() and not line.startswith('@@') and not self.skip(line): self.send(line.rstrip())
    def skip(self, line): return line == 'GPU_OK' or '받아쓰는 중' in line

def cores():                                     # 지금 이 앱이 쓸 수 있는 코어 수
    try: return len(os.sched_getaffinity(0))
    except (AttributeError, OSError): return os.cpu_count() or 1

class Log(io.StringIO):                          # '@@진행률 단계' 줄을 화면으로 보냄
    cb = None; lines = None
    def __init__(self, cb=None):
        super().__init__(); self.marks = []; self.mark('준비(소리 풀기 등)')
        if cb is not None: self.cb = cb; self.lines = Lines(cb)
    def mark(self, name):                        # 단계가 바뀐 시각, 그때까지 쓴 CPU 시간
        self.marks.append((clock(), spent(), name, cores()))
    def write(self, s):
        if s.startswith('@@'):
            name = s[2:].strip().partition(' ')[2]
            if name != self.marks[-1][2]: self.mark(name)
            if self.cb is not None: wait(self.cb); self.cb.step(s[2:].strip())
        elif self.lines is not None: self.lines.feed(s)
        return super().write(s)
    def times(self):                             # 단계별로 걸린 시간과 동시에 쓴 코어 수
        total = {}
        end = (clock(), spent())
        for a, b in zip(self.marks, self.marks[1:] + [end]):
            t = total.setdefault(a[2], [0, 0]); t[0] += b[0] - a[0]; t[1] += b[1] - a[1]
        seen = [m[3] for m in self.marks]
        return '\n'.join([f'쓸 수 있던 코어 {min(seen)}~{max(seen)}개'] +
                         [f'{n} {w:.0f}초 (코어 {c/w:.1f}개 씀)' for n, (w, c) in total.items() if w >= 1])

# 한 단계 이름에 뭉쳐 있던 일을 따로 잼. 함수가 하는 일은 그대로
ENV = 2400                                        # 검토 파형 한 칸 = 0.05초(48kHz)
def keep_waves(write_review):                    # 검토 목록을 만들 때 좌우 최댓값만 따로 저장
    def call(a, P, srcs, *rest, **kw):
        write_review(a, P, srcs, *rest, **kw)
        try:
            index = {}
            for i, d in enumerate(srcs):
                x, n = d['x'], len(d['x']) // ENV
                env = np.zeros((n, 2), np.float32)
                for s in range(0, n, 2000):
                    e = min(n, s + 2000)
                    env[s:e] = np.abs(x[s*ENV:e*ENV]).reshape(e - s, ENV, 2).max(axis=1)
                top = float(env.max()) if n else 0
                (a.listen/f'wave{i}.bin').write_bytes((np.sqrt(env / (top or 1)) * 255).astype(np.uint8).tobytes())
                index[d['who']] = f'wave{i}.bin'
            (a.listen/'waves.json').write_text(json.dumps(index, ensure_ascii=False), 'utf-8')
        except (OSError, ValueError, MemoryError) as e:
            print('파형 자료를 저장하지 못했습니다:', e)
    return call

PARTS = ((detect, 'decode', '분석용 소리 풀기'), (build, 'decode_raw', '편집용 소리 풀기'),
         (build, 'both_talk', '말인지 다시 확인'), (build, 'center_spans', '중앙 소리 찾기'), (build, 'lick_spans', '핥기 찾기'))

@contextlib.contextmanager
def measured(log):
    kept = [(m, n, getattr(m, n)) for m, n, _ in PARTS] + [(build, 'write_review', build.write_review)]
    build.write_review = keep_waves(build.write_review)
    def timed(fn, label):
        def call(*a, **k):
            before = log.marks[-1][2]; log.mark(label)
            try: return fn(*a, **k)
            finally: log.mark(before)
        return call
    for m, n, label in PARTS: setattr(m, n, timed(getattr(m, n), label))
    try: yield
    finally:
        for m, n, fn in kept: setattr(m, n, fn)

def lengths(text):                                # PC판이 출력한 '길이 내역'(단계별로 빠진 시간)만 뽑음
    lines = text.splitlines()
    at = [i for i, l in enumerate(lines) if l.startswith('길이 내역')]
    if not at: return ''
    end = at[-1] + 1
    while end < len(lines) and lines[end].startswith('  '): end += 1
    return '\n' + korean('\n'.join(lines[at[-1]:end]))

def korean(text):                                 # 길이 내역의 '분:초'를 '시간 분 초'로
    def unit(m):
        h, rest = divmod(int(m[1]) * 60 + int(m[2]), 3600); mm, ss = divmod(rest, 60)
        return (f'{h}시간 ' if h else '') + (f'{mm}분 ' if h or mm else '') + f'{ss}초'
    return re.sub(r'(?<![\d:.])(\d+):(\d\d)(?![\d:.])', unit, text)

@contextlib.contextmanager
def tagging(n):                                  # 소리 분류만 다른 동시 수로 돌림. 결과는 같음
    kept = detect.tag_speech
    detect.tag_speech = lambda x, P, cache, model_dir: kept(x, {**P, 'threads': n}, cache, model_dir)
    try: yield
    finally: detect.tag_speech = kept

# build.py 안내 문구 중 폰에는 없는 화면·파일을 가리키는 부분
PHONE = (("'좌우 CV를 따로 고르기'로", "'CV 2명'에서"),
         ("'검토' 탭에서 넣을 부분을 '포함'으로 바꾼 뒤 다시 만들 수 있습니다.", '다른 음원이나 프리셋으로 다시 시도해 주세요.'),
         ('설정 > 램·저장 공간에서 긴 음성 데이터를 하드에 두도록 바꿔 주세요.', '다른 앱을 닫고 다시 시도해 주세요.'),
         ('ASMR Binaural Editor.bat 으로 실행해 주세요.', '앱을 다시 실행해 주세요.'))

def failure(e, log):                             # 첫 문단: 화면에 보일 원인 한 줄, 그 아래: '자세히 보기'에 넣을 기록
    if isinstance(e, MemoryError): why = '메모리가 모자랍니다. 다른 앱을 닫고 다시 시도해 주세요.'
    elif isinstance(e, OSError) and e.errno == errno.ENOSPC: why = '저장 공간이 모자랍니다. 공간을 비우고 다시 시도해 주세요.'
    else: why = str(e) if isinstance(e, (SystemExit, RuntimeError, ValueError)) else f'{type(e).__name__}: {e}'
    bad = getattr(e, 'cmd', None) and build.unreadable(e)
    if bad: why = f'음원을 읽지 못했습니다(손상됐거나 지원하지 않는 형식): {bad}'
    for old, new in PHONE: why = why.replace(old, new)
    said = '\n'.join(l for l in log.getvalue().splitlines() if not l.startswith('@@'))
    return RuntimeError(' '.join(why.split())[:300] + '\n\n' + said[-1500:] + '\n' + traceback.format_exc()[-3000:])

def setup(work, ffmpeg, models):                 # 임시 폴더, ffmpeg, 모델 위치
    os.environ['ASMR_GUI'] = '1'
    detect.HERE = build.HERE = Path(models).parent     # 'models' 폴더를 찾는 위치
    Path(work).mkdir(parents=True, exist_ok=True)
    tempfile.tempdir = os.environ['TMPDIR'] = str(work)   # 기본 임시 폴더는 캐시를 비울 때 지워짐
    if ffmpeg:                                   # APK 안의 libffmpeg.so 를 'ffmpeg' 이름으로 연결
        link = Path(work)/'ffmpeg'
        if link.is_symlink(): link.unlink()
        link.symlink_to(ffmpeg)
        os.environ['PATH'] = str(work) + os.pathsep + os.environ.get('PATH', '')

def run(src, out, work, ffmpeg, models, cb=None, chosen='', threads=4, tag_threads=4, sample=False, right='', segs='', split=False, learn='', ask=False):
    setup(work, ffmpeg, models)
    learn_files.use(learn)
    P, extra, fmt, name = settings.build(chosen)      # 설정 화면에서 고른 프리셋·세부값·형식
    if right and '잡음 제거' in P['gui']['preset_base']:
        raise RuntimeError('단일 음성 잡음 제거 프리셋은 CV 2명 작업에 쓸 수 없습니다. 설정에서 다른 프리셋을 골라 주세요.')
    P.update(use_gpu=False, threads=int(threads))
    if segs: P.update(json.loads(segs))
    if sample: P['sample_s'] = 120
    params = Path(work)/'params.json'; params.write_text(json.dumps(P), 'utf-8')
    sys.argv = ['build.py', '--mode', 'analyze' if ask else 'sample' if sample else 'full', *(['--left', str(src), '--right', str(right)] if right else ['--source', str(src)]), '--out', str(out),
                '--temp', str(work), '--work', 'disk', '--params', str(params), *extra, *(['--split'] if split and not sample else [])]
    old = set((Path(out)/'audio').rglob('*.' + fmt))
    log = Log(cb)
    try:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log), measured(log), tagging(int(tag_threads)), pausable(cb): build.main()
    except BaseException as x:
        raise failure(x, log)
    if ask:                                      # 학습 문제: 검토 목록(_preview/list.json)만 남기고 미리듣기 음원은 지움
        shutil.rmtree(Path(out)/'audio', ignore_errors=True)
        return '\n' + log.times()
    made = sorted(set((Path(out)/'audio').rglob('*.' + fmt)) - old, key=lambda f: f.stat().st_size)
    if not made: raise RuntimeError('결과 음원이 없습니다.\n' + log.getvalue()[-2000:])
    picked = [made[-1]]
    if split and not sample:                     # 나눈 파일은 1부부터 모두 돌려줌(탭으로 구분)
        picked = sorted((f for f in made if re.search(r'\(part\d+\)', f.name)), key=lambda f: int(re.findall(r'\(part(\d+)\)', f.name)[-1])) or picked
    return '\t'.join(map(str, picked)) + f'\n프리셋 {name} · {fmt} · 동시 받아쓰기 {int(threads)}개 · 분류 {int(tag_threads)}개\n' + log.times() + lengths(log.getvalue())

def join(files, out, work, ffmpeg, models, cb=None, chosen='', fast=False, level=False):
    setup(work, ffmpeg, models)
    P, extra, fmt, name = settings.build(chosen)
    params = Path(work)/'params.json'; params.write_text(json.dumps(P), 'utf-8')
    sys.argv = ['build.py', '--concat', *files.split('\n'), '--out', str(out), '--temp', str(work), '--params', str(params),
                *extra[:4], *(['--fast'] if fast else []), *(['--level'] if level else [])]
    log = Log(cb)
    try:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log): build.main()
    except BaseException as x:
        raise failure(x, log)
    made = [f for f in (Path(out)/'audio').rglob('*') if f.is_file() and not f.name.startswith('_')]
    if not made: raise RuntimeError('결과 음원이 없습니다.\n' + log.getvalue()[-2000:])
    return str(max(made, key=lambda f: f.stat().st_size)) + '\n' + log.getvalue()[-1500:]

def split(src, out, work, ffmpeg, models, cb=None, seconds=840):
    """PC판 Split_Audio.bat 과 같음: 14분 조각(AAC 256k). 돌려주는 값: 조각 경로들(탭으로 구분)"""
    setup(work, ffmpeg, models)
    stem, total = Path(src).stem, build.duration(Path(src))
    Path(out).mkdir(parents=True, exist_ok=True)
    said = Path(work)/'split.log'
    with open(said, 'w') as err:
        p = subprocess.Popen(['ffmpeg', '-v', 'error', '-nostdin', '-y', '-i', str(src), '-map', '0:a:0', '-c:a', 'aac', '-b:a', '256k', '-f', 'segment',
                              '-segment_time', str(seconds), '-segment_start_number', '1', '-reset_timestamps', '1', '-progress', 'pipe:1',
                              str(Path(out)/(stem.replace('%', '%%') + '_%03d.m4a'))], stdout=subprocess.PIPE, stderr=err, text=True)
        try:
            for line in p.stdout:
                if cb is not None:
                    cb.check()
                    m = re.match(r'out_time_us=(\d+)', line)
                    if m and total: cb.step(f'{min(99, int(int(m[1]) / 1e4 / total))} 음원 나누는 중')
        except BaseException:          # 취소: ffmpeg 를 끄고 나감
            p.kill(); raise
        finally: p.wait()
    if p.returncode: raise RuntimeError('음원을 나누지 못했습니다.\n\n' + said.read_text(errors='replace')[-1500:])
    made = sorted(f for f in Path(out).iterdir() if f.name.startswith(stem + '_') and f.suffix == '.m4a')
    return '\t'.join(map(str, made))

class Said(io.StringIO):                        # 받아쓰기 출력 → 진행률
    def __init__(self, cb): super().__init__(); self.cb = cb; self.lines = Lines(cb)
    def write(self, s):
        wait(self.cb); self.lines.feed(s)
        m = re.search(r'받아쓰는 중 (\d+)%', s)
        if self.cb is not None and m: self.cb.step(f'{m[1]} 받아쓰는 중')
        elif self.cb is not None and '말이 있는 곳' in s: self.cb.step('0 말이 있는 곳 찾는 중')
        return super().write(s)

class Watched:                                  # 말 찾는 동안에도 취소가 되게
    def __init__(self, tagger, cb): self.tagger, self.cb = tagger, cb
    def create_stream(self):
        wait(self.cb)
        if self.cb is not None: self.cb.check()
        return self.tagger.create_stream()
    def compute(self, s): return self.tagger.compute(s)
    def __getattr__(self, name): return getattr(self.tagger, name)

def dictate(src, work, ffmpeg, models, cb=None, threads=4):
    """음원의 말을 .txt 와 .srt 로. PC판 transcribe.py 를 그대로 씀. 돌려주는 값: 'txt 경로\\n줄 수'"""
    setup(work, ffmpeg, models)
    import sherpa_onnx, transcribe
    P = dict(settings._shipped(), use_gpu=False, threads=int(threads))
    model = detect.asr_dir(Path(models), False)
    tagger = detect.tagger_for(Path(models), 1, 'cpu')
    if model is None or tagger is None: raise RuntimeError('모델이 없습니다. 다시 시도해 주세요.')
    rec = sherpa_onnx.OfflineRecognizer.from_sense_voice(model=detect.native(model/'model.int8.onnx'), tokens=detect.native(model/'tokens.txt'),
                                                         num_threads=1, language='auto', use_itn=False, provider='cpu')
    log = Said(cb)
    try:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log), ThreadPoolExecutor(detect.workers(P)) as pool:
            base, count = transcribe.transcribe(Path(src), P, Gate(rec, cb), Watched(tagger, cb), pool)
    except BaseException as x:
        raise failure(x, log)
    return f'{base}.txt\n{count}'
