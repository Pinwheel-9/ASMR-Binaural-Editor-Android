"""음원의 말을 시각·좌우가 붙은 텍스트(.txt)와 자막(.srt)으로 저장. Transcribe.bat 이 호출한다.
편집(build.py)과는 따로 돌며, 결과는 원본 파일 옆에 만든다."""
import difflib, json, os, re, subprocess, sys, tempfile, time, unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import detect
import i18n
import limits
import space

SR, HERE = detect.SR, detect.HERE
MODELS = HERE / 'models'
SPEECH_PROB = 0.2      # 말·속삭임일 가능성이 이 값 이상인 곳만 받아씀. 말이 빠지면 낮추고, 엉뚱한 글자가 많으면 높임
CHUNK_S = 8            # 한 번에 받아쓰는 최대 길이(초). 길면 모델이 말을 빠뜨림
PAUSE_S = 1.0          # 이만큼 쉬면 줄을 나눔
CJK = '\u3000-\u30ff\u3400-\u9fff\uff00-\uffef'     # 띄어 쓰지 않는 일본어·중국어 글자와 문장부호
GAPS = re.compile(f'(?<=[{CJK}]) +(?=[{CJK}0-9])|(?<=[0-9]) +(?=[{CJK}])')


def load_params():
    try:
        saved = json.loads((HERE / 'params.json').read_text('utf-8-sig'))
    except (OSError, ValueError):
        saved = {}
    return dict(dict(threads=4, silence_db=-50, use_gpu=True), **saved)


def decode(path, tmp):
    raw = Path(tmp) / 'a.f32'
    r = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-i', str(path), '-map', '0:a:0', '-ac', '2', '-ar', str(SR),
                        '-f', 'f32le', str(raw)], creationflags=detect.NOWIN)
    if r.returncode or not raw.exists() or raw.stat().st_size < SR * 8 // 10:
        raise ValueError('소리를 읽지 못했습니다.')
    return np.memmap(raw, np.float32, 'r', shape=(raw.stat().st_size // 8, 2))


def loud(seg):         # 작은 속삭임도 잘 들리게 음량을 올림(detect.recognize 와 같은 방식)
    seg = np.ascontiguousarray(seg, np.float32)
    return seg * min(30, 0.3 / (np.abs(seg).max() + 1e-9))


def speech_spans(x, P, tagger, pool):
    """좌우 어느 쪽이든 말·속삭임이 들리는 구간 [(시작 초, 끝 초)]"""
    dur = len(x) / SR

    def one(t):
        seg = x[t*SR:(t+4)*SR]
        for c in (0, 1):
            if detect.db(seg[:, c]) <= P['silence_db']:
                continue
            s = tagger.create_stream(); s.accept_waveform(SR, loud(seg[:, c]))
            if any(e.name in ('Speech', 'Whispering') and e.prob >= SPEECH_PROB for e in tagger.compute(s)):
                return True
        return False

    times = range(0, max(1, int(dur) - 1), 2)
    spans = []
    for t, hit in zip(times, pool.map(one, times)):
        if not hit:
            continue
        a, b = (0 if t == 0 else t), min(dur, t + 4)        # 창 가운데 2초 + 앞뒤 1초
        if spans and a <= spans[-1][1]:
            spans[-1][1] = b
        else:
            spans.append([a, b])
    return spans


def split_speech(x, a, b):
    """말이 쉬는 곳에서 끊음. 한 조각에 문장이 여러 개 들어가면 모델이 내용을 빠뜨림"""
    step = SR // 20                                  # 0.05초
    part = x[int(a*SR):int(b*SR)]
    power = np.array([float((part[k:k+step] ** 2).mean(0).max()) for k in range(0, len(part) - step + 1, step)])
    if not len(power):
        return [(a, b)]
    level = 10 * np.log10(power + 1e-12)
    quiet = level < max(-60, np.percentile(level, 95) - 30)
    cuts = [a + (i + j) / 2 * 0.05 for i, j in detect.runs(quiet) if j - i >= 6 and i and j < len(level)]     # 0.3초 이상 쉰 곳
    pieces, start = [], a
    for end in cuts + [b]:
        if end - start < 1.5 and end < b:            # 너무 짧은 토막은 다음 것과 합침
            continue
        while end - start > CHUNK_S:                 # 쉬는 곳 없이 길면 가장 조용한 곳에서
            i, j = round((start + CHUNK_S/2 - a) * 20), round((start + CHUNK_S - a) * 20)
            k = i + int(np.argmin(np.convolve(power[i:j], np.ones(6) / 6, 'valid'))) + 3
            pieces.append((start, a + k * 0.05)); start = a + k * 0.05
        pieces.append((start, end)); start = end
    return pieces


def to_lines(tokens, stamps, offset):
    """글자별 시각 → [시작, 끝, 문장]. 쉬는 곳과 문장 끝에서 나눔"""
    lines, cur = [], []

    def flush():
        text = re.sub(r'<\|[^|]*\|>', '', ''.join(t for t, _ in cur)).replace('▁', ' ').strip()
        text = GAPS.sub('', re.sub(' {2,}', ' ', text))
        letters = [ch for ch in text if unicodedata.category(ch)[0] in 'LN']
        if len(letters) >= 2:       # 한 글자짜리는 대부분 잡음을 잘못 적은 것
            lines.append([offset + cur[0][1], offset + cur[-1][1] + 0.4, text])
        cur.clear()

    for token, at in zip(tokens, stamps):
        if cur and at - cur[-1][1] > PAUSE_S:
            flush()
        cur.append((token, at))
        if token.strip() and token.strip()[-1] in '.?!。？！':
            flush()
    if cur:
        flush()
    return lines


def similar(a, b):
    norm = lambda s: re.sub(r'[\W_]', '', s).lower()
    return difflib.SequenceMatcher(None, norm(a), norm(b)).ratio()


def merge_ears(x, left, right):
    """한쪽 목소리가 반대쪽에도 새어 두 번 적힌 것을 하나로 하고, 좌우를 붙임"""
    items = []
    for c, lines in ((0, left), (1, right)):
        for a, b, text in lines:
            seg = x[int(a*SR):max(int(a*SR) + 1, int(b*SR))]
            lv = (detect.db(seg[:, 0]), detect.db(seg[:, 1]))
            items.append(dict(a=a, b=b, text=text, c=c, lv=lv, own=float(lv[c]), diff=float(lv[0] - lv[1]), both=False))
    kept = []
    for it in sorted(items, key=lambda i: -i['own']):       # 크게 들리는 쪽을 먼저
        clash, others = False, []
        for k in kept:
            over = min(it['b'], k['b']) - max(it['a'], k['a'])
            if k['c'] == it['c'] or over <= 0.3 * min(it['b'] - it['a'], k['b'] - k['a']):
                continue
            # 같은 말이거나, 반대쪽보다 훨씬 작게 들리는 글자(새어 나온 소리)는 버림
            if similar(it['text'], k['text']) >= 0.5 or it['lv'][1 - it['c']] - it['own'] >= 12:
                clash = True
                break
            others.append(k)
        if not clash:
            for k in others:                                # 남기는 줄만 '좌우에서 서로 다른 말'로 표시
                it['both'] = k['both'] = True
            kept.append(it)
    for it in kept:
        if it['both']:
            it['side'] = '왼쪽' if it['c'] == 0 else '오른쪽'
        else:
            it['side'] = '왼쪽' if it['diff'] > 3 else '오른쪽' if it['diff'] < -3 else '중앙'
    return sorted(kept, key=lambda i: (i['a'], i['c']))


def stamp(t, srt=False):
    ms = int(round(t * 1000)); h, ms = divmod(ms, 3600000); m, ms = divmod(ms, 60000); s, ms = divmod(ms, 1000)
    if srt:
        return f'{h:02}:{m:02}:{s:02},{ms:03}'
    return (f'{h}:' if h else '') + f'{m:02}:{s:02}.{ms // 100}'


def out_base(path):
    """결과 파일 이름. 옆에 이름이 같고 확장자만 다른 음원이 있으면 서로 덮어쓰지 않게 확장자를 붙임"""
    twin = any(p.name.lower() != path.name.lower() and p.stem.lower() == path.stem.lower() and p.suffix.lower() in detect.EXT
               for p in path.parent.iterdir())
    return path.with_name(path.stem + (f'_{path.suffix[1:].lower()}' if twin else '') + '_transcript')


def save(path, lines):
    base = out_base(path)
    lines = [dict(i, side=i18n.tr(i['side'])) for i in lines]       # 좌우 표시는 화면 언어로(받아쓴 말은 그대로)
    txt = [f"[{stamp(i['a'])}] {i['side']}\t{i['text']}" for i in lines] or [i18n.tr('(받아쓸 말을 찾지 못했습니다.)')]
    base.with_name(base.name + '.txt').write_text('\n'.join(txt) + '\n', 'utf-8-sig')
    srt = [f"{n}\n{stamp(i['a'], True)} --> {stamp(i['b'], True)}\n[{i['side']}] {i['text']}\n" for n, i in enumerate(lines, 1)]
    base.with_name(base.name + '.srt').write_text('\n'.join(srt), 'utf-8-sig')
    return base


def temp_dir():                # 설정 > 램·저장 공간에서 고른 위치. 안 골랐거나 못 쓰면 None(시스템 임시 폴더)
    chosen = space.load(HERE)['temp']
    if not chosen:
        return None
    root = os.path.join(chosen, 'ASMR_temp')
    try:
        os.makedirs(root, exist_ok=True)
        with tempfile.TemporaryFile(dir=root):
            pass
    except OSError:
        return None
    return root


def transcribe(path, P, rec, tagger, pool):
    with tempfile.TemporaryDirectory(dir=temp_dir(), prefix='_work_transcribe_') as tmp:   # 중단돼 남으면 '저장 공간 정리'에서 지움
        x = decode(path, tmp)
        print('  말이 있는 곳을 찾는 중...', flush=True)
        chunks = [c for a, b in speech_spans(x, P, tagger, pool) for c in split_speech(x, a, b)]

        def one(chunk):
            a, b = chunk
            seg = x[int(a*SR):int(b*SR)]
            found = []
            for c in (0, 1):
                if detect.db(seg[:, c]) <= P['silence_db']:
                    found.append([])
                    continue
                s = rec.create_stream(); s.accept_waveform(SR, loud(seg[:, c])); rec.decode_stream(s)
                r = s.result
                found.append(to_lines(list(r.tokens), list(r.timestamps), a))
            return found

        left, right, shown = [], [], -1
        for n, (l, r) in enumerate(pool.map(one, chunks), 1):
            left += l; right += r
            pct = n * 100 // len(chunks)
            if pct // 10 > shown:
                shown = pct // 10
                print(f'  받아쓰는 중 {pct}%', flush=True)
        lines = merge_ears(x, left, right)
        del x                          # 윈도우는 열려 있는 임시 파일을 지우지 못함
    return save(path, lines), len(lines)


def pick_files():
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk(); root.withdraw()
    files = filedialog.askopenfilenames(title=i18n.tr('받아쓸 음성·영상 파일'), filetypes=[
        (i18n.tr('음성·영상'), ' '.join('*' + e for e in sorted(detect.EXT))), (i18n.tr('모든 파일'), '*.*')])
    root.destroy()
    return list(files)


def main():
    sys.stdout.reconfigure(errors='replace')
    if not os.environ.get("ASMR_GUI"): i18n.english_console()
    i18n.load()                    # 결과 파일과 파일 고르는 창에 쓸 화면 언어
    limits.apply()
    files = [Path(f) for f in (sys.argv[1:] or pick_files())]
    if not files:
        return print('고른 파일이 없습니다.')
    P = load_params()
    device = detect.pick_device(P, MODELS)
    model = detect.asr_dir(MODELS, device == 'cuda')
    tagger = detect.tagger_for(MODELS, 1, device)
    if model is None or tagger is None:
        sys.exit('모델이 없습니다. ASMR Binaural Editor.bat 을 한 번 실행해 받은 뒤 다시 해 주세요.')
    import sherpa_onnx
    rec = sherpa_onnx.OfflineRecognizer.from_sense_voice(
        model=detect.native(model / ('model.onnx' if device == 'cuda' else 'model.int8.onnx')), tokens=detect.native(model / 'tokens.txt'),
        num_threads=1, language='auto', use_itn=False, provider=device)
    failed = 0
    with ThreadPoolExecutor(detect.workers(P)) as pool:
        for i, path in enumerate(files, 1):
            print(f'\n[{i}/{len(files)}] {path.name}', flush=True)
            t0 = time.time()
            try:
                base, count = transcribe(path, P, rec, tagger, pool)
                print(f'  {count}줄, {time.time() - t0:.0f}초 걸림\n  저장: {base}.txt / .srt')
            except (OSError, ValueError, RuntimeError) as e:
                failed += 1
                print(f'  실패: {e}')
    if failed:
        sys.exit(1)


if __name__ == '__main__':
    main()
