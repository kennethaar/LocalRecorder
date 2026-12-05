"""Windows: the global shortcuts (Ctrl+Alt+R starts and stops, Ctrl+Alt+M bookmarks).

Unlike Wayland, Windows lets an app own a key: RegisterHotKey. The keys belong to the thread
that registers them, so a thread of its own registers them and waits for WM_HOTKEY; Qt's loop
needs no native event filter. on_key(what) is called on that thread: the app passes it on
through a Qt signal. Nothing is stored: the keys go when the app exits."""
import threading

MOD_ALT, MOD_CONTROL, MOD_SHIFT, MOD_WIN, MOD_NOREPEAT = 0x0001, 0x0002, 0x0004, 0x0008, 0x4000
MODS = {"ctrl": MOD_CONTROL, "alt": MOD_ALT, "shift": MOD_SHIFT, "meta": MOD_WIN, "win": MOD_WIN}
WM_HOTKEY, WM_QUIT = 0x0312, 0x0012


def parse(text: str) -> tuple[int, int]:
    """"Ctrl+Alt+R" as (modifiers, virtual key)."""
    parts = [p.strip() for p in text.split("+") if p.strip()]
    mods = MOD_NOREPEAT
    for p in parts[:-1]:
        mods |= MODS[p.lower()]
    key = parts[-1].upper()
    if len(key) == 1 and key.isalnum():
        return mods, ord(key)
    if key.startswith("F") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        return mods, 0x70 + int(key[1:]) - 1
    raise ValueError("Unknown key: " + text)


class Hotkeys:
    def __init__(self, on_key):
        self.on_key = on_key
        self.thread_id = 0
        self.thread = None

    def start(self, keys: dict) -> dict:
        """keys: {what: "Ctrl+Alt+R"}. Returns {what: "ready" or why not}, once they are set up."""
        results, ready = {}, threading.Event()
        self.thread = threading.Thread(target=self._run, args=(keys, results, ready), daemon=True, name="hotkeys")
        self.thread.start()
        ready.wait(5)
        return results

    def _run(self, keys, results, ready):
        import ctypes
        from ctypes import wintypes
        user32, kernel32 = ctypes.WinDLL("user32", use_last_error=True), ctypes.WinDLL("kernel32")
        user32.RegisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT)
        self.thread_id = kernel32.GetCurrentThreadId()
        whats = {}
        for i, (what, text) in enumerate(keys.items(), 1):
            try:
                mods, vk = parse(text)
            except (ValueError, KeyError, IndexError):
                results[what] = "not a key Windows knows: %s" % text
                continue
            if user32.RegisterHotKey(None, i, mods, vk):
                whats[i] = what
                results[what] = "ready"
            else:
                results[what] = "taken by another app (error %d)" % ctypes.get_last_error()
        ready.set()
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == WM_HOTKEY and msg.wParam in whats:
                try:
                    self.on_key(whats[msg.wParam])
                except Exception:
                    pass
        for i in whats:
            user32.UnregisterHotKey(None, i)

    def stop(self):
        if self.thread and self.thread_id:
            import ctypes
            ctypes.WinDLL("user32").PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)
            self.thread.join(2)
