"""내려받은 모델 묶음(tar.bz2)에서 필요한 파일만 꺼냄."""
import os, tarfile, time

def unpack(archive, root, names, step=None):   # names: 줄바꿈으로 구분한 묶음 안 경로. step: 취소 확인
    wanted = set(names.split('\n'))
    with tarfile.open(archive, 'r|bz2') as tar:
        for member in tar:
            if member.name not in wanted or not member.isfile(): continue
            to = os.path.join(root, member.name)
            os.makedirs(os.path.dirname(to), exist_ok=True)
            with tar.extractfile(member) as src, open(to + '.part', 'wb') as dst:
                for block in iter(lambda: src.read(1 << 20), b''):
                    while step is not None and step.paused(): time.sleep(0.2)
                    if step is not None: step.check()
                    dst.write(block)
            os.replace(to + '.part', to)   # 다 풀린 파일만 제 이름을 가짐
            wanted.remove(member.name)
            if not wanted: break
    if wanted: raise RuntimeError('모델 묶음에 파일이 없습니다: ' + ', '.join(sorted(wanted)))
