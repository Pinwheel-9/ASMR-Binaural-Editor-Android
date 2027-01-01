"""PC판 build.py 를 그대로 부름. 말소리 인식·소리 분류는 sherpa_onnx.py 를 거쳐 안드로이드 라이브러리를 씀."""
import contextlib, io, json, os, sys, tempfile, time, traceback
from pathlib import Path
from unittest.mock import MagicMock
for _m in ("tkinter", "tkinter.ttk", "tkinter.font", "tkinter.messagebox", "tkinter.filedialog", "tkinter.simpledialog"):
    sys.modules[_m] = MagicMock()          # 안드로이드에는 tkinter 가 없음
import detect, build, settings

def spent():                                     # 이 앱과 ffmpeg 가 지금까지 쓴 CPU 시간(초)
    return sum(os.times()[:4])

def cores():                                     # 지금 이 앱이 쓸 수 있는 코어 수
    try: return len(os.sched_getaffinity(0))
    except (AttributeError, OSError): return os.cpu_count() or 1

class Log(io.StringIO):                          # '@@진행률 단계' 줄을 화면으로 보냄
    cb = None
    def __init__(self):
        super().__init__(); self.marks = []; self.mark('준비(소리 풀기 등)')
    def mark(self, name):                        # 단계가 바뀐 시각, 그때까지 쓴 CPU 시간
        self.marks.append((time.time(), spent(), name, cores()))
    def write(self, s):
        if s.startswith('@@'):
            name = s[2:].strip().partition(' ')[2]
            if name != self.marks[-1][2]: self.mark(name)
            if self.cb is not None: self.cb.step(s[2:].strip())
        return super().write(s)
    def times(self):                             # 단계별로 걸린 시간과 동시에 쓴 코어 수
        total = {}
        end = (time.time(), spent())
        for a, b in zip(self.marks, self.marks[1:] + [end]):
            t = total.setdefault(a[2], [0, 0]); t[0] += b[0] - a[0]; t[1] += b[1] - a[1]
        seen = [m[3] for m in self.marks]
        return '\n'.join([f'쓸 수 있던 코어 {min(seen)}~{max(seen)}개'] +
                         [f'{n} {w:.0f}초 (코어 {c/w:.1f}개 씀)' for n, (w, c) in total.items() if w >= 1])

# 한 단계 이름에 뭉쳐 있던 일을 따로 잼. 함수가 하는 일은 그대로
PARTS = ((detect, 'decode', '분석용 소리 풀기'), (build, 'decode_raw', '편집용 소리 풀기'),
         (build, 'both_talk', '말인지 다시 확인'), (build, 'center_spans', '중앙 소리 찾기'), (build, 'lick_spans', '핥기 찾기'))

@contextlib.contextmanager
def measured(log):
    kept = [(m, n, getattr(m, n)) for m, n, _ in PARTS]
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
    return '\n' + '\n'.join(lines[at[-1]:end])

@contextlib.contextmanager
def tagging(n):                                  # 소리 분류만 다른 동시 수로 돌림. 결과는 같음
    kept = detect.tag_speech
    detect.tag_speech = lambda x, P, cache, model_dir: kept(x, {**P, 'threads': n}, cache, model_dir)
    try: yield
    finally: detect.tag_speech = kept

def run(src, out, work, ffmpeg, models, cb=None, chosen='', threads=4, tag_threads=4, sample=False, right=''):
    os.environ['ASMR_GUI'] = '1'
    detect.HERE = build.HERE = Path(models).parent     # 'models' 폴더를 찾는 위치
    Path(work).mkdir(parents=True, exist_ok=True)
    tempfile.tempdir = os.environ['TMPDIR'] = str(work)   # 기본 임시 폴더는 캐시를 비울 때 지워짐
    if ffmpeg:                                   # APK 안의 libffmpeg.so 를 'ffmpeg' 이름으로 연결
        link = Path(work)/'ffmpeg'
        if link.is_symlink(): link.unlink()
        link.symlink_to(ffmpeg)
        os.environ['PATH'] = str(work) + os.pathsep + os.environ.get('PATH', '')
    P, extra, fmt, name = settings.build(chosen)      # 설정 화면에서 고른 프리셋·세부값·형식
    if right and '잡음 제거' in P['gui']['preset_base']:
        raise RuntimeError('단일 음성 잡음 제거 프리셋은 CV 2명 작업에 쓸 수 없습니다. 설정에서 다른 프리셋을 골라 주세요.')
    P.update(use_gpu=False, threads=int(threads))
    if sample: P['sample_s'] = 120
    params = Path(work)/'params.json'; params.write_text(json.dumps(P), 'utf-8')
    sys.argv = ['build.py', '--mode', 'sample' if sample else 'full', *(['--left', str(src), '--right', str(right)] if right else ['--source', str(src)]), '--out', str(out),
                '--temp', str(work), '--params', str(params), *extra]
    log = Log(); log.cb = cb
    try:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log), measured(log), tagging(int(tag_threads)): build.main()
    except BaseException:
        raise RuntimeError(log.getvalue()[-1500:] + '\n' + traceback.format_exc()[-4000:])
    made = sorted((Path(out)/'audio').rglob('*.' + fmt), key=lambda f: f.stat().st_size)
    if not made: raise RuntimeError('결과 음원이 없습니다.\n' + log.getvalue()[-2000:])
    return str(made[-1]) + f'\n프리셋 {name} · {fmt} · 동시 받아쓰기 {int(threads)}개 · 분류 {int(tag_threads)}개\n' + log.times() + lengths(log.getvalue())

def join(files, out, work, ffmpeg, models, cb=None, chosen='', fast=False, level=False):
    os.environ['ASMR_GUI'] = '1'
    detect.HERE = build.HERE = Path(models).parent
    Path(work).mkdir(parents=True, exist_ok=True)
    tempfile.tempdir = os.environ['TMPDIR'] = str(work)
    if ffmpeg:
        link = Path(work)/'ffmpeg'
        if link.is_symlink(): link.unlink()
        link.symlink_to(ffmpeg)
        os.environ['PATH'] = str(work) + os.pathsep + os.environ.get('PATH', '')
    P, extra, fmt, name = settings.build(chosen)
    params = Path(work)/'params.json'; params.write_text(json.dumps(P), 'utf-8')
    sys.argv = ['build.py', '--concat', *files.split('\n'), '--out', str(out), '--temp', str(work), '--params', str(params),
                *extra[:4], *(['--fast'] if fast else []), *(['--level'] if level else [])]
    log = Log(); log.cb = cb
    try:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log): build.main()
    except BaseException:
        raise RuntimeError(log.getvalue()[-1500:] + '\n' + traceback.format_exc()[-4000:])
    made = [f for f in (Path(out)/'audio').rglob('*') if f.is_file() and not f.name.startswith('_')]
    if not made: raise RuntimeError('결과 음원이 없습니다.\n' + log.getvalue()[-2000:])
    return str(max(made, key=lambda f: f.stat().st_size)) + '\n' + log.getvalue()[-1500:]
