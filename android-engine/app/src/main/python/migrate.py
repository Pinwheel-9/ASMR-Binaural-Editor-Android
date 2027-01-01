"""1.8 이하의 한글 파일·폴더 이름을 영어 이름으로 옮김. 이미 옮겼으면 아무 일도 하지 않음."""
import os

# (옛 이름, 새 이름). 배포본에 든 새 파일보다 옛 것(사용자의 학습 결과)이 우선
MOVES = [('정답지.csv', 'answers.csv'), ('작업기록/data', 'training/data'), ('작업기록/names.json', 'training/names.json'),
         ('작업기록/학습기록.txt', 'training/training_log.txt'), ('작업기록/학습음원', 'training/training_audio'),
         ('작업기록/백업', 'training/backup'), ('학습', 'learning')]
OUT_MOVES = [('음성', 'audio'), ('_분석캐시', '_cache'), ('_듣기', '_preview'), ('_대기열', '_queue')]


# 프로그램만 만드는 이름. 이 중 하나가 있어야 예전 결과 폴더로 봄('음성'은 사용자가 직접 만든 폴더일 수 있음)
OUT_MARKS = ('_분석캐시', '_듣기', '_대기열')


def _move(old, new, failed, keep=False):
    if os.path.isdir(old):
        if not os.path.exists(new):
            os.makedirs(os.path.dirname(new), exist_ok=True)
            try:
                os.replace(old, new)
                return
            except OSError:            # 윈도우: 탐색기 등이 폴더를 잡고 있으면 통째로는 못 옮김 → 하나씩
                pass
        os.makedirs(new, exist_ok=True)
        for name in os.listdir(old):
            _move(os.path.join(old, name), os.path.join(new, name), failed, keep)
        try:
            os.rmdir(old)
        except OSError:                # 빈 폴더가 남아도 지장 없음
            pass
    elif keep and os.path.exists(new):      # 같은 이름이 이미 있으면 덮어쓰지 않고 옛 자리에 둠
        return
    else:
        try:
            os.makedirs(os.path.dirname(new), exist_ok=True)
            os.replace(old, new)
        except OSError as e:
            failed.append(e)


def run(base, moves=MOVES, keep=False):
    for old, new in moves:
        old, new = os.path.join(base, old), os.path.join(base, new)
        if os.path.exists(old):
            failed = []
            try:
                _move(old, new, failed, keep)
            except OSError as e:
                failed.append(e)
            if failed:                 # 다른 프로그램이 쓰는 중이면 다음에 켤 때 다시
                print(f'{len(failed)} file(s) still in use, will retry next time: {old} ({failed[0]})')
                if keep:               # 표시 폴더를 남겨 둬야 다음에 다시 시도함
                    return


def output(folder):
    """결과 폴더 (설정에서 다른 곳을 고른 경우 포함)"""
    if any(os.path.isdir(os.path.join(folder, n)) for n in OUT_MARKS):
        run(folder, OUT_MOVES, keep=True)
