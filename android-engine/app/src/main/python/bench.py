"""이 폰에서 받아쓰기·소리 분류를 동시에 몇 개 돌려야 가장 빠른지 잼.
두 모델의 계산 시간은 소리 내용이 아니라 길이에 따라 정해지므로 잡음으로 잼. 동시 처리 수는 결과 음원을 바꾸지 않음."""
import os, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import engine                       # tkinter 대신할 것을 올려 둠
detect = engine.detect
BASE = 4                            # 지금까지 쓰던 값

def pick(got, base):                # {동시 수: (받아쓰기 개/초, 분류 개/초)} → (받아쓰기 값, 분류 값, 모델 단계 예상 감소 %)
    best = []
    for i in (0, 1):                                            # 두 단계는 잘 맞는 동시 수가 달라 따로 고름
        w = max(got, key=lambda k: got[k][i])
        best.append(w if got[w][i] > 1.05*got[base][i] else base)   # 5% 안쪽 차이는 그대로 둠
    cost = lambda a, t: 713*got[base][0]/got[a][0] + 204*got[base][1]/got[t][1]   # 실제 처리에서 두 단계가 차지한 시간 비율
    return best[0], best[1], round(100*(1 - cost(*best)/cost(base, base)))

def run(models, cb=None, jobs=(48, 64)):
    models = Path(models); SR = detect.SR
    detect.HERE = models.parent
    noise = np.random.default_rng(0).normal(0, 0.05, SR*5).astype(np.float32)
    rec = detect.load_asr(models, 1, 'cpu')
    tagger = detect.tagger_for(models, 1, 'cpu', 527)
    def asr(_): detect.recognize(rec, noise)
    def tag(_):
        s = tagger.create_stream(); s.accept_waveform(SR, noise[:SR*4]); tagger.compute(s)
    asr(0); tag(0)                  # 첫 계산은 준비 시간이 섞이므로 재지 않음
    cores = os.cpu_count() or BASE
    base = min(BASE, cores)
    order = [base] + [w for w in (6, 8, 2, 1) if w <= cores and w != base] + [base]   # 마지막에 한 번 더 재서 발열을 확인
    seen = []
    for n, w in enumerate(order):
        if cb is not None: cb.step(f'{100*n//len(order)} 속도 재는 중 (동시 {w}개)')
        with ThreadPoolExecutor(w) as pool:
            rates = []
            for job, count in zip((asr, tag), jobs):
                t = time.time(); list(pool.map(job, range(count))); rates.append(count/max(time.time() - t, 1e-6))
        seen.append((w, rates))
    first, last = seen[0][1], seen[-1][1]
    got = {w: r for w, r in seen}
    got[base] = [(a + b)/2 for a, b in zip(first, last)]
    asr_n, tag_n, saved = pick(got, base)
    lines = [f'코어 {cores}개 · 초당 처리한 조각 수 (클수록 빠름)']
    lines += [f'동시 {w}개: 받아쓰기 {a:.1f} / 소리 분류 {t:.1f}' for w, (a, t) in sorted(got.items())]
    lines.append(f'→ 앞으로 받아쓰기는 동시 {asr_n}개, 소리 분류는 동시 {tag_n}개로 처리합니다.' + (f' 두 단계 시간이 약 {saved}% 줄 것으로 보입니다(동시 {base}개 대비, 짧은 시험 기준).' if (asr_n, tag_n) != (base, base) else ''))
    if max(abs(1 - b/a) for a, b in zip(first, last)) > 0.15:
        lines.append('처음과 끝의 속도 차이가 큽니다(발열 등). 폰을 식힌 뒤 다시 재는 것이 좋습니다.')
    return f'{asr_n} {tag_n}\n' + '\n'.join(lines)
