"""Mouse, keyboard, window and hotkey access through the Windows API."""
import ctypes
import sys
import time

WINDOWS = sys.platform == "win32"

_NAMED = {
    "Backspace": 0x08, "Tab": 0x09, "Enter": 0x0D, "Shift": 0x10, "Ctrl": 0x11, "Alt": 0x12,
    "Pause": 0x13, "Caps Lock": 0x14, "Esc": 0x1B, "Space": 0x20, "Page Up": 0x21,
    "Page Down": 0x22, "End": 0x23, "Home": 0x24, "Left": 0x25, "Up": 0x26, "Right": 0x27,
    "Down": 0x28, "Print Screen": 0x2C, "Insert": 0x2D, "Delete": 0x2E, "Win": 0x5B,
    "Menu": 0x5D, "Num *": 0x6A, "Num +": 0x6B, "Num -": 0x6D, "Num .": 0x6E, "Num /": 0x6F,
    "Num Lock": 0x90, "Scroll Lock": 0x91,
}
VK = {**{chr(c): c for c in range(0x30, 0x3A)}, **{chr(c): c for c in range(0x41, 0x5B)},
      **{f"F{i}": 0x6F + i for i in range(1, 25)}, **{f"Num {i}": 0x60 + i for i in range(10)},
      **_NAMED}
NAME = {v: k for k, v in VK.items()}
_EXTENDED = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2C, 0x2D, 0x2E, 0x5B, 0x5D,
             0x6F, 0x90}
MODIFIERS = {"Ctrl": 0x11, "Shift": 0x10, "Alt": 0x12}

if WINDOWS:
    from ctypes import wintypes as w

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class _Mouse(ctypes.Structure):
        _fields_ = [("dx", w.LONG), ("dy", w.LONG), ("data", w.DWORD), ("flags", w.DWORD),
                    ("time", w.DWORD), ("extra", ctypes.c_size_t)]

    class _Key(ctypes.Structure):
        _fields_ = [("vk", w.WORD), ("scan", w.WORD), ("flags", w.DWORD), ("time", w.DWORD),
                    ("extra", ctypes.c_size_t)]

    class _Union(ctypes.Union):
        _fields_ = [("mi", _Mouse), ("ki", _Key)]

    class _Input(ctypes.Structure):
        _fields_ = [("type", w.DWORD), ("u", _Union)]

    _EnumProc = ctypes.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
    user32.SendInput.argtypes = [w.UINT, ctypes.POINTER(_Input), ctypes.c_int]
    user32.EnumWindows.argtypes = [_EnumProc, w.LPARAM]
    user32.GetWindowTextW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]
    user32.GetForegroundWindow.restype = w.HWND
    user32.GetWindow.argtypes, user32.GetWindow.restype = [w.HWND, w.UINT], w.HWND
    user32.GetWindowLongW.argtypes = [w.HWND, ctypes.c_int]
    for _f in ("IsWindowVisible", "IsIconic", "SetForegroundWindow", "BringWindowToTop"):
        getattr(user32, _f).argtypes = [w.HWND]
    user32.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    user32.RegisterHotKey.argtypes = [w.HWND, ctypes.c_int, w.UINT, w.UINT]
    kernel32.OpenProcess.restype = w.HANDLE
    kernel32.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    kernel32.CloseHandle.argtypes = [w.HANDLE]
    kernel32.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR,
                                                    ctypes.POINTER(w.DWORD)]

    def _send(item):
        if user32.SendInput(1, ctypes.byref(item), ctypes.sizeof(_Input)) != 1:
            raise OSError("Windows blocked the input. If the target program runs as "
                          "administrator, run Voice Macro as administrator too.")

    def _mouse(flags, data=0):
        _send(_Input(0, _Union(mi=_Mouse(0, 0, data & 0xFFFFFFFF, flags, 0, 0))))

    def key_event(vk, down):
        scan = user32.MapVirtualKeyW(vk, 0)
        flags = (0x0008 if scan else 0) | (0 if down else 0x0002)
        flags |= 0x0001 if vk in _EXTENDED else 0
        _send(_Input(1, _Union(ki=_Key(vk, scan, flags, 0, 0))))

    def move(x, y):
        user32.SetCursorPos(int(x), int(y))
        _mouse(0x0001)  # an empty relative move, so that programs notice the new position

    def cursor():
        p = w.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    def button_event(button, down):
        _mouse({"left": (0x02, 0x04), "right": (0x08, 0x10),
                "middle": (0x20, 0x40)}[button][0 if down else 1])

    def scroll(amount):
        for _ in range(abs(int(amount))):
            _mouse(0x0800, 120 if amount > 0 else -120)
            time.sleep(0.02)

    def _exe(hwnd):
        pid = w.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        proc = kernel32.OpenProcess(0x1000, False, pid.value)
        if not proc:
            return ""
        try:
            size = w.DWORD(1024)
            buf = ctypes.create_unicode_buffer(size.value)
            ok = kernel32.QueryFullProcessImageNameW(proc, 0, buf, ctypes.byref(size))
            return buf.value.rsplit("\\", 1)[-1] if ok else ""
        finally:
            kernel32.CloseHandle(proc)

    def windows():
        """Visible top-level windows as (hwnd, title, exe)."""
        out = []

        def visit(hwnd, _):
            if user32.IsWindowVisible(hwnd) and not user32.GetWindow(hwnd, 4):
                buf = ctypes.create_unicode_buffer(512)
                user32.GetWindowTextW(hwnd, buf, 512)
                if buf.value and not user32.GetWindowLongW(hwnd, -20) & 0x80:
                    out.append((hwnd, buf.value, _exe(hwnd)))
            return True

        user32.EnumWindows(_EnumProc(visit), 0)
        return out

    def _activate(hwnd):
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, 9)
        # Windows only lets the program that made the last input change the front window, so
        # send an empty mouse event first. Attaching to the front window's thread is the backup.
        _mouse(0)
        user32.SetForegroundWindow(hwnd)
        front = user32.GetForegroundWindow()
        if front != hwnd:
            here = kernel32.GetCurrentThreadId()
            there = user32.GetWindowThreadProcessId(front, None) if front else 0
            attached = there and user32.AttachThreadInput(here, there, True)
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            if attached:
                user32.AttachThreadInput(here, there, False)
        for _ in range(20):
            if user32.GetForegroundWindow() == hwnd:
                return True
            time.sleep(0.025)
        return False

    def key_label(vk):
        if vk in NAME:
            return NAME[vk]
        char = user32.MapVirtualKeyW(vk, 2) & 0xFFFF
        return chr(char).upper() if char > 32 else f"Key {vk}"
else:  # lets the interface run elsewhere for development; nothing is sent
    def key_event(vk, down): pass
    def move(x, y): pass
    def cursor(): return 0, 0
    def button_event(button, down): pass
    def scroll(amount): pass
    def windows(): return []
    def _activate(hwnd): return False
    def key_label(vk): return NAME.get(vk, f"Key {vk}")


def bring_to_front(title, exe):
    """Prefer the same program and title, then the same program, then the title alone."""
    def rank(item):
        same_exe = bool(exe) and item[2].lower() == exe.lower()
        same_title = bool(title) and title.lower() in item[1].lower()
        return 3 if same_exe and same_title else 2 if same_exe else 1 if same_title and not exe else 0

    found = max(windows(), key=rank, default=None)
    if not found or not rank(found):
        raise OSError(f"Window not found: {title or exe}")
    if not _activate(found[0]):
        raise OSError(f"Windows did not let {title or exe} come to the front")


def register_hotkey(vk):
    """Global hotkey for the calling thread. Works while a game or another program is in front."""
    return not WINDOWS or bool(user32.RegisterHotKey(None, 1, 0x4000, vk))


def is_hotkey(message):
    """Whether the native message (its address) is the registered hotkey."""
    return w.MSG.from_address(int(message)).message == 0x0312
