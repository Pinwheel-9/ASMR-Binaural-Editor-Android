"""PC판에서 학습한 값(wave_model.npz, ear_model.npz, learned.json)을 가져와 씀. 폰에서 학습하지는 않음."""
import json, os, shutil
from pathlib import Path
import numpy as np
import learned, ear

SHIPPED = Path(learned.__file__).resolve().parent
NAMES = ('wave_model.npz', 'ear_model.npz', 'learned.json')
KEYS = {'wave_model.npz': ('classes', 'roots', 'left', 'right', 'feature', 'threshold', 'value', 'mean', 'scale', 'coef', 'bias'),
        'ear_model.npz': ('w', 'scale')}

def which(filename):                      # '…(1).npz' 처럼 이름이 조금 바뀌어도 알아봄
    low = filename.lower()
    for n in NAMES:
        stem, ext = os.path.splitext(n)
        if low.startswith(stem) and low.endswith(ext): return n
    raise ValueError(f'학습 파일이 아닙니다: {filename}\n{", ".join(NAMES)} 중에서 고르세요.')

def _check(path, name):
    try:
        if name == 'learned.json':
            m = json.loads(Path(path).read_text('utf-8'))
            for k in ('blow', 'hand'):
                if not len(m[k]['mean']) == len(m[k]['scale']) == len(m[k]['coef']): raise ValueError
                float(m[k]['bias'])
        else:
            with np.load(path) as new, np.load(SHIPPED/name) as old:
                for k in KEYS[name]: new[k]
                key = 'w' if name == 'ear_model.npz' else 'mean'
                if new[key].shape != old[key].shape: raise ValueError
    except Exception:
        raise ValueError(f'{name} 내용이 이 버전과 맞지 않습니다.')

def add(path, filename, folder):
    name = which(filename)
    _check(path, name)
    Path(folder).mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, Path(folder)/name)
    return name

def use(folder):
    """가져온 파일이 있으면 그것을, 없는 것은 앱에 든 것을 쓰게 함. folder 가 비면 앱에 든 것"""
    folder = Path(folder) if folder else None
    own = {n for n in NAMES if folder and (folder/n).is_file()}
    ear.MODEL = (folder if 'ear_model.npz' in own else SHIPPED)/'ear_model.npz'
    if not own & {'wave_model.npz', 'learned.json'}:
        learned.__file__ = str(SHIPPED/'learned.py'); return
    merged = folder/'_use'; merged.mkdir(exist_ok=True)      # learned.py 는 두 파일을 같은 폴더에서 찾음
    for n in ('wave_model.npz', 'learned.json'):
        link = merged/n
        if link.is_symlink() or link.exists(): link.unlink()
        link.symlink_to((folder if n in own else SHIPPED)/n)
    learned.__file__ = str(merged/'learned.py')
