"""화면 표시 번역. 코드와 저장값은 한국어 원문을 열쇠로 쓰고, 화면은 고른 언어로, 로그는 항상 영어(en.json)로 바꿈.

언어 추가: language/_template.json 을 language/<코드>.json (예: fr.json)으로 복사해 채우면 설정 > 언어에 나옵니다.
  _meta.name   : 메뉴에 보일 이름
  _meta.system : 이 언어를 자동으로 고를 윈도우 언어 코드 (예: ["fr"])
  _meta.font   : 윈도우 글꼴
  strings      : "한국어 원문": "번역". {} 는 값이 들어가는 자리이며 순서를 바꿀 때는 {0} {1} 처럼 적음
번역이 없는 글은 한국어로 보입니다."""
import functools, importlib.util, json, locale, os, re, sys
import tkinter as tk
from tkinter import messagebox, ttk

HERE = os.path.dirname(os.path.abspath(__file__))
FOLDER = os.path.join(HERE, "language")
SETTING = os.path.join(HERE, "language_setting.txt")
SOURCE, FALLBACK = "ko", "en"
KOREAN = {"code": "ko", "name": "한국어", "system": ["ko"], "font": "맑은 고딕"}
HANGUL = re.compile("[가-힣]")
UNIT = re.compile(r" ?\((초|dB|개|0~1|최대 dB)\)$")
SEPARATOR = re.compile(r"(\n| · |, |\s*→\s*)")
SLOT = re.compile(r"\{(\d*)\}")

code, font = SOURCE, KOREAN["font"]
_exact, _patterns, _prefixes = {}, [], []


def _read(c):
    try:
        with open(os.path.join(FOLDER, c + ".json"), encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data.get("strings"), dict) else None
    except (OSError, ValueError, AttributeError):
        return None


def available():
    """[(코드, 메뉴에 보일 이름)]"""
    out = [(SOURCE, KOREAN["name"])]
    try:
        names = sorted(os.listdir(FOLDER))
    except OSError:
        names = []
    for n in names:
        if n.endswith(".json") and not n.startswith("_"):
            data = _read(n[:-5])
            if data:
                out.append((n[:-5], data.get("_meta", {}).get("name", n[:-5])))
    return out


def system_code():
    try:
        if sys.platform.startswith("win"):
            import ctypes
            name = locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage(), "")
        else:
            name = next((os.environ[k] for k in ("LC_ALL", "LC_MESSAGES", "LANG") if os.environ.get(k)), "")
    except (OSError, AttributeError):
        name = ""
    prefix = re.split(r"[_\-.]", name)[0].lower()
    if prefix == SOURCE:
        return SOURCE
    for c, _ in available():
        if c != SOURCE and prefix in _read(c).get("_meta", {}).get("system", [c]):
            return c
    return FALLBACK


def saved():
    """저장해 둔 선택. 'auto' 면 시스템 언어를 따라감"""
    try:
        with open(SETTING, encoding="utf-8") as f:
            return f.read().strip() or "auto"
    except OSError:
        return "auto"


def save(choice):
    with open(SETTING, "w", encoding="utf-8") as f:
        f.write(choice)


def resolve(choice):
    return choice if choice in dict(available()) else system_code()


def load(choice=None):
    global code, font
    c = resolve(choice or saved())
    data = None if c == SOURCE else _read(c)
    code, meta = (c, data.get("_meta", {})) if data else (SOURCE, KOREAN)
    font = meta.get("font", "Segoe UI")
    _exact.clear(); _patterns.clear(); _prefixes.clear(); tr.cache_clear()
    for key, value in (data or {}).get("strings", {}).items():
        if not value:
            continue
        _exact[key] = value
        if UNIT.search(key):
            _exact.setdefault(UNIT.sub("", key), re.sub(r" ?\([^()]*\)$", "", value))
    for key, value in list(_exact.items()):
        _exact.setdefault(key.strip(), value.strip())
    for key, value in _exact.items():
        parts = key.split("{}")
        if len(parts) > 1 and HANGUL.search(key):
            rx = re.compile("(.*?)".join(map(re.escape, parts)), re.S if "\n" in key else 0)
            _patterns.append((len("".join(parts)), rx, value))
    _patterns.sort(key=lambda p: -p[0])          # 글자가 많이 맞는 틀부터
    _prefixes.extend(sorted((k for k in _exact if "{}" not in k and len(k) >= 6), key=len, reverse=True))


def _fill(template, values):
    count = iter(range(len(values)))

    def one(m):
        i = int(m[1]) if m[1] else next(count, len(values))
        return values[i] if i < len(values) else ""
    return SLOT.sub(one, template)


MOVED = re.compile(r"(?<=[LR]→[LR])(, )")


@functools.lru_cache(maxsize=8192)
def tr(text):
    if text == "모르겠음":                   # 저장값은 그대로, 보이는 이름만 바꿈
        text = "복수 사운드 (지움)"
    elif text == "건너뜀":
        text = "모르겠음 (건너뜀)"
    if code == SOURCE or not isinstance(text, str) or not HANGUL.search(text):
        return text
    if text in _exact:
        return _exact[text]
    core = text.strip()
    if core != text:
        start = text.index(core)
        return text[:start] + tr(core) + text[start + len(core):]
    if len(core) > 2 and core[0] == core[-1] == "'" and core[1:-1] in _exact:
        return f"'{_exact[core[1:-1]]}'"
    items = MOVED.split(text)                # 옮긴 장면 목록은 항목마다 따로(틀이 여러 항목을 한꺼번에 삼킴)
    if len(items) > 1:
        return "".join(p if i % 2 else tr(p) for i, p in enumerate(items))
    for _, rx, value in _patterns:
        m = rx.fullmatch(text)
        if m:
            return _fill(value, [tr(g) for g in m.groups()])
    if text[0] in "▶▼●−+" and len(text) > 1:
        return text[0] + tr(text[1:])
    at = text.find(": ")                         # "설명: 값"
    if 0 < at < len(text) - 2:
        head, tail = tr(text[:at]), tr(text[at + 2:])
        label = _exact.get(text[:at + 1])        # 번역 열쇠가 ':' 까지인 말머리
        if label:
            return f"{label} {tail}"
        if (head, tail) != (text[:at], text[at + 2:]):
            return f"{head}: {tail}"
    parts = SEPARATOR.split(text)
    if len(parts) > 1:
        return "".join(p if i % 2 else tr(p) for i, p in enumerate(parts))
    for k in _prefixes:                          # 이어 붙인 문장
        if text.startswith(k):
            return _exact[k] + " " + tr(text[len(k):].lstrip())
    return text


def every(text):
    """원문과 모든 번역 (이미 켜진 창 찾기용)"""
    found = [text]
    for c, _ in available()[1:]:
        found.append(_read(c)["strings"].get(text) or text)
    return tuple(found)


class Var(tk.StringVar):
    """글자를 넣을 때 번역하는 변수 (화면에 보여 주기만 하는 곳)"""
    def __init__(self, *a, value=None, **kw):
        super().__init__(*a, value=None if value is None else tr(value), **kw)

    def set(self, value):
        super().set(tr(value))


class Combobox(ttk.Combobox):
    """목록과 선택값은 번역해서 보여 주고, 연결한 변수에는 한국어 원래 값을 둠"""
    def __init__(self, master, textvariable, values=(), **kw):
        self._var, self._shown, self._back = textvariable, tk.StringVar(master), {}
        super().__init__(master, textvariable=self._shown, **kw)
        self.configure(values=values)
        textvariable.trace_add("write", lambda *_: self._shown.set(tr(textvariable.get())))
        self._shown.set(tr(textvariable.get()))
        tag = f"tr{id(self)}"                    # 화면 코드의 bind 보다 먼저 원래 값을 돌려놓음
        self.bindtags((tag, *self.bindtags()))
        self.bind_class(tag, "<<ComboboxSelected>>",
                        lambda e: textvariable.set(self._back.get(self._shown.get(), self._shown.get())))

    def configure(self, cnf=None, **kw):
        if "values" in kw:
            originals = list(kw["values"])
            kw["values"] = [tr(v) for v in originals]
            self._back = dict(zip(kw["values"], originals))
            if code != SOURCE and kw["values"]:      # 번역이 길면 칸을 넓힘
                kw["width"] = max(int(str(self.cget("width"))), max(map(len, map(str, kw["values"]))) + 1)
        return super().configure(cnf, **kw)
    config = configure


def _texts(options):
    out = dict(options)
    for k, v in out.items():
        name = k.rstrip("_")
        if name == "text" and v in ("OK", "Cancel") and code != SOURCE:    # 입력 창 단추
            out[k] = tr("확인" if v == "OK" else "취소")
        elif name in ("text", "title", "label", "message", "detail") and isinstance(v, str):
            out[k] = tr(v)
        elif name == "filetypes":
            out[k] = [(tr(n), p) for n, p in v]
        elif name == "values" and isinstance(v, (list, tuple)):
            out[k] = type(v)(tr(x) for x in v)
    return out


_en = None


def english(text):
    """로그에 쓰는 영어 번역. 화면 언어와 상관없이 en.json 을 따로 읽음"""
    global _en
    if not HANGUL.search(text):
        return text
    if _en is None:
        spec = importlib.util.spec_from_file_location("i18n_en", __file__)
        _en = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(_en)
        _en.load("en")
    return _en.tr(text)


class _English:
    def __init__(self, stream):
        self.stream = stream

    def write(self, text):
        if not text.startswith("@@"):           # 진행률 문구는 GUI 가 화면 언어로 보여 줌
            text = "".join(english(x) for x in text.splitlines(True))
        return self.stream.write(text)

    def __getattr__(self, name):
        return getattr(self.stream, name)


def english_console():
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name)
        if stream is not None and not isinstance(stream, _English):
            setattr(sys, name, _English(stream))


def _ask(title, message, buttons, default, parent=None, icon=None):
    """윈도우 알림 창의 단추는 윈도우 언어를 따르므로, 다른 언어를 골랐으면 직접 그림"""
    root = parent or tk._default_root
    own = None
    if root is None:
        root = own = tk.Tk(); own.withdraw()
    before = root.grab_current()
    win = tk.Toplevel(root)
    win.title(title); win.resizable(False, False)
    if root.winfo_viewable():
        win.transient(root)
    answer = [buttons[-1][1]]

    def pick(value):
        answer[0] = value
        win.destroy()
    body = ttk.Frame(win, padding=16); body.pack(fill="both", expand=True)
    if icon:
        size = int(win.winfo_fpixels("0.34i"))
        mark, color = {"information": ("i", "#0078D4"), "question": ("?", "#0078D4"),
                       "warning": ("!", "#D9730D"), "error": ("✕", "#D13438")}[icon]
        dot = tk.Canvas(body, width=size, height=size, highlightthickness=0, bg=ttk.Style(win).lookup("TFrame", "background") or win.cget("bg"))
        dot.create_oval(1, 1, size - 1, size - 1, fill=color, outline=color)
        dot.create_text(size / 2, size / 2, text=mark, fill="white", font=("Segoe UI", -int(size * 0.55), "bold"))
        dot.pack(side="left", anchor="n", padx=(0, 12))
    ttk.Label(body, text=message, wraplength=int(win.winfo_fpixels("4.2i")), justify="left").pack(side="left")
    bar = ttk.Frame(win, padding=(16, 0, 16, 12)); bar.pack(fill="x")
    focus = None
    for label, value in reversed(buttons):
        b = ttk.Button(bar, text=label, command=lambda v=value: pick(v))
        b.pack(side="right", padx=(8, 0))
        if value == default:
            focus = b
    win.bind("<Return>", lambda e: e.widget.invoke() if isinstance(e.widget, ttk.Button) else pick(default))
    win.bind("<Escape>", lambda e: pick(buttons[-1][1]))
    win.update_idletasks()
    if root.winfo_viewable():
        x = root.winfo_rootx() + (root.winfo_width() - win.winfo_reqwidth()) // 2
        y = root.winfo_rooty() + (root.winfo_height() - win.winfo_reqheight()) // 3
        win.geometry(f"+{max(0, x)}+{max(0, y)}")
    win.wait_visibility(); win.grab_set()
    if focus:
        focus.focus_set()
    win.wait_window()
    if before is not None and before.winfo_exists():
        before.grab_set()
    if own is not None:
        own.destroy()
    return answer[0]


def _own_dialogs():
    def show(icon):
        return lambda title=None, message=None, parent=None, **_: _ask(title, message, [("확인", "ok")], "ok", parent, icon)
    messagebox.showinfo, messagebox.showwarning, messagebox.showerror = show("information"), show("warning"), show("error")
    messagebox.askyesno = lambda title=None, message=None, default="yes", parent=None, **_: _ask(
        title, message, [("예", True), ("아니요", False)], default != "no", parent, "question")
    messagebox.askyesnocancel = lambda title=None, message=None, parent=None, **_: _ask(
        title, message, [("예", True), ("아니요", False), ("취소", None)], True, parent, "question")


def install():
    """tkinter 가 글자를 받는 곳에 번역을 끼움. 한국어면 아무것도 바꾸지 않음"""
    _own_dialogs()               # 어떤 언어에서든 같은 모양
    if code == SOURCE:
        return
    plain = tk.Misc._options

    def options(self, cnf, kw=None):
        merged = tk._cnfmerge((cnf, kw)) if kw else tk._cnfmerge(cnf)
        return plain(self, _texts(merged) if merged else merged)
    tk.Misc._options = options
    title = tk.Wm.wm_title
    tk.Wm.wm_title = tk.Wm.title = lambda self, string=None: title(self, None if string is None else tr(string))

    def wrap(cls, name):
        old = getattr(cls, name)

        def new(self, *a, **kw):
            return old(self, *a, **_texts(kw))
        setattr(cls, name, new)
    for name in ("insert", "item", "heading"):
        wrap(ttk.Treeview, name)
    for name in ("add", "tab"):
        wrap(ttk.Notebook, name)
    cell = ttk.Treeview.set
    ttk.Treeview.set = lambda self, item, column=None, value=None: cell(
        self, item, column, None if value is None else tr(value))
