"""게임·브라우저를 같이 켜 둔 PC가 덜 버벅이도록, 편집 프로세스가 CPU·램·디스크 사용 순위를 스스로 낮춤.
코어 수는 제한하지 않아 PC가 한가하면 전부 씀. 윈도우에서만 적용하며 하나가 실패해도 편집은 그대로 함. CPU 우선순위는 여기서 띄우는 ffmpeg 등에도 이어짐."""
import ctypes, sys

BELOW_NORMAL = 0x4000
def apply(show=True):
    if not sys.platform.startswith("win"):
        return
    try:
        from ctypes import wintypes as w
        k = ctypes.WinDLL("kernel32")
        k.GetCurrentProcess.restype = w.HANDLE
        me = k.GetCurrentProcess()
    except (OSError, AttributeError):
        return
    done = False
    try:                      # 게임·브라우저가 CPU를 먼저 쓰게
        k.SetPriorityClass.argtypes = [w.HANDLE, w.DWORD]
        done = bool(k.SetPriorityClass(me, BELOW_NORMAL))
    except (OSError, AttributeError):
        pass
    try:                      # 램이 모자라면 이 프로세스의 것부터 내리게
        k.SetProcessInformation.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.DWORD]
        low = w.ULONG(2)      # MEMORY_PRIORITY_LOW
        done |= bool(k.SetProcessInformation(me, 0, ctypes.byref(low), ctypes.sizeof(low)))
    except (OSError, AttributeError):
        pass
    try:                      # 디스크도 다른 프로그램이 먼저 (문서에 없는 함수라 실패하면 넘어감)
        nt = ctypes.WinDLL("ntdll")
        nt.NtSetInformationProcess.argtypes = [w.HANDLE, ctypes.c_int, ctypes.c_void_p, w.ULONG]
        low = w.ULONG(1)      # IoPriorityLow
        done |= nt.NtSetInformationProcess(me, 33, ctypes.byref(low), ctypes.sizeof(low)) == 0
    except (OSError, AttributeError):
        pass
    if done and show:
        print("다른 프로그램을 위해 우선순위를 낮춤", flush=True)
