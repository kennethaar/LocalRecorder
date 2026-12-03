"""Record only the call app: Others is what Teams (or Zoom, or the browser) plays, so music and
notification sounds from other apps stay out of the recording and the transcript.

Windows (10 2004 and later): process loopback, the system's own way to record what one process
and its children play (ActivateAudioInterfaceAsync with VAD\\Process_Loopback), here through
ctypes. It hears a process and its children but not its grandchildren, and two recordings that
both cover a process both hear it (measured, 2026-12-03). So every other generation of the call
app's process tree is recorded (the top, its grandchildren, ...): each sound once, none twice.
Teams plays from msedgewebview2.exe two generations down. Processes that start later (Chrome
starts its sound process when sound starts) are found by the same 2-second scan as on Linux.

Linux: each of the call app's playback streams, through `parec --monitor-stream`, which
PulseAudio and PipeWire's pulse server both offer. Nothing is rerouted: the call sounds as before.
New streams of the app (a call that starts its sound late) are picked up as they come.

Each one is a device with the same recorder() as SoundCard's, so capture.py paces it like any
speaker. Where the app cannot be singled out, the caller records the speakers instead."""
import shutil
import subprocess
import sys
import threading

import numpy as np

from .detect import NAMES, _name

RATE = 48000


# ------------------------------------------------------------------ which processes and streams
def _shown(exe: str) -> str:
    """The name detect.py gives a call app's program, e.g. ms-teams.exe -> Teams."""
    exe = exe.lower()
    if exe.endswith(".exe"):
        exe = exe[:-4]
    return NAMES.get(exe) or exe.capitalize()


def windows_targets(procs, app: str) -> list[int]:
    """procs: (pid, parent pid, exe). The app's top processes (whose parent is not the app) and
    every other generation below them, whatever their program."""
    mine = {pid for pid, _, exe in procs if _shown(exe) == app}
    children = {}
    for pid, parent, _ in procs:
        if pid != parent:
            children.setdefault(parent, []).append(pid)
    out = []
    level = [pid for pid, parent, _ in procs if pid in mine and parent not in mine]
    depth, seen = 0, set()
    while level:
        level = [p for p in level if p not in seen]
        seen.update(level)
        if depth % 2 == 0:
            out += level
        level = [c for p in level for c in children.get(p, [])]
        depth += 1
    return sorted(out)


def linux_streams(sink_inputs, app: str) -> list[int]:
    """The indexes of the app's playback streams (pactl's JSON list of sink-inputs)."""
    return [s["index"] for s in sink_inputs if _name(s.get("properties", {})) == app]


def targets(app: str) -> list:
    """Devices that record only app, or [] where it cannot be done."""
    if not app:
        return []
    try:
        if sys.platform == "win32":
            return [ProcessLoopback(pid, "%s (process %d)" % (app, pid)) for pid in windows_targets(_windows_processes(), app)]
        if shutil.which("parec") and shutil.which("pactl"):
            return [StreamMonitor(i, "%s (stream %d)" % (app, i)) for i in linux_streams(_sink_inputs(), app)]
    except Exception:
        pass
    return []


def new_streams(app: str, known: set) -> list:
    """The app's processes (Windows) or streams (Linux) that started since."""
    try:
        if sys.platform == "win32":
            return [ProcessLoopback(pid, "%s (process %d)" % (app, pid))
                    for pid in windows_targets(_windows_processes(), app) if pid not in known]
        if not shutil.which("pactl"):
            return []
        return [StreamMonitor(i, "%s (stream %d)" % (app, i)) for i in linux_streams(_sink_inputs(), app) if i not in known]
    except Exception:
        return []


def _sink_inputs():
    import json
    r = subprocess.run(["pactl", "-f", "json", "list", "sink-inputs"], capture_output=True, text=True, timeout=1.5)
    return json.loads(r.stdout or "[]") if r.returncode == 0 else []


# ------------------------------------------------------------------ Linux: one stream's sound
class StreamMonitor:
    def __init__(self, index, name):
        self.id, self.name = index, name

    def recorder(self, samplerate, channels, blocksize):
        return _Parec(self.id, samplerate)


class _Parec:
    def __init__(self, index, rate):
        self.index, self.rate = index, rate

    def __enter__(self):
        self.p = subprocess.Popen(["parec", "--monitor-stream=%d" % self.index, "--format=float32le",
                                   "--rate=%d" % self.rate, "--channels=2", "--latency-msec=30"],
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        return self

    def record(self, numframes):
        data = self.p.stdout.read1(numframes * 8) if hasattr(self.p.stdout, "read1") else self.p.stdout.read(numframes * 8)
        if not data:
            raise RuntimeError("the stream ended")
        data = data[:len(data) // 8 * 8]
        return np.frombuffer(data, np.float32).reshape(-1, 2)

    def __exit__(self, *a):
        self.p.terminate()
        try:
            self.p.wait(1)
        except subprocess.TimeoutExpired:
            self.p.kill()
        return False


# ------------------------------------------------------------------ Windows: one process tree
def _windows_processes():
    import ctypes
    import ctypes.wintypes as wt

    class ENTRY(ctypes.Structure):
        _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                    ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)   # TH32CS_SNAPPROCESS
    if snap in (None, wt.HANDLE(-1).value):
        return []
    out = []
    try:
        e = ENTRY()
        e.dwSize = ctypes.sizeof(ENTRY)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out.append((e.th32ProcessID, e.th32ParentProcessID, e.szExeFile))
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return out


class ProcessLoopback:
    def __init__(self, pid, name):
        self.id, self.name = pid, name

    def recorder(self, samplerate, channels, blocksize):
        return _ProcessCapture(self.id, samplerate)


def _guid(text):
    import ctypes
    import uuid

    class GUID(ctypes.Structure):
        _fields_ = [("b", ctypes.c_ubyte * 16)]
    g = GUID()
    ctypes.memmove(ctypes.byref(g), uuid.UUID(text).bytes_le, 16)
    return g


def _method(ptr, index, restype, *argtypes):
    """Method index of the COM object at ptr."""
    import ctypes
    vtbl = ctypes.cast(ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(vtbl[index])


class _ProcessCapture:
    """WASAPI process loopback, 16-bit stereo at rate, read as the system delivers it."""
    IID_IAudioClient = "1CB9AD4C-DBFA-4C32-B178-C2F568A703B2"
    IID_IAudioCaptureClient = "C8ADBD64-E71E-48A0-A4DE-185C395CD317"
    IID_Handler = "41D949AB-9862-444A-80F6-C261334DA5EB"
    IID_IUnknown = "00000000-0000-0000-C000-000000000046"
    IID_IAgileObject = "94EA2B94-E9CC-49E0-C0FF-EE64CA8F5B90"

    def __init__(self, pid, rate):
        self.pid, self.rate = pid, rate
        self.client = self.capture = self.op = None
        self.event = None

    def __enter__(self):
        import ctypes
        import ctypes.wintypes as wt
        from ctypes import HRESULT, POINTER, byref, c_uint32, c_void_p
        self.ole = ctypes.WinDLL("ole32")
        self.ole.CoInitializeEx(None, 0)   # this thread joins the multithreaded apartment
        self.k32 = ctypes.WinDLL("kernel32")
        self.k32.CreateEventW.restype = wt.HANDLE

        class LOOPBACK(ctypes.Structure):
            _fields_ = [("TargetProcessId", wt.DWORD), ("ProcessLoopbackMode", ctypes.c_int)]

        class ACTIVATION(ctypes.Structure):
            _fields_ = [("ActivationType", ctypes.c_int), ("ProcessLoopbackParams", LOOPBACK)]

        class BLOB(ctypes.Structure):
            _fields_ = [("cbSize", c_uint32), ("pBlobData", c_void_p)]

        class PROPVARIANT(ctypes.Structure):
            _fields_ = [("vt", ctypes.c_ushort), ("r1", ctypes.c_ushort), ("r2", ctypes.c_ushort),
                        ("r3", ctypes.c_ushort), ("blob", BLOB)]

        # 1 = process loopback; 0 = the process and its children
        self.params = ACTIVATION(1, LOOPBACK(self.pid, 0))
        pv = PROPVARIANT()
        pv.vt = 65   # VT_BLOB
        pv.blob.cbSize = ctypes.sizeof(ACTIVATION)
        pv.blob.pBlobData = ctypes.cast(byref(self.params), c_void_p)

        # The completion handler: a minimal COM object (IUnknown, IAgileObject, the handler).
        done = threading.Event()
        known = {bytes(_guid(i).b) for i in (self.IID_Handler, self.IID_IUnknown, self.IID_IAgileObject)}
        QI = ctypes.WINFUNCTYPE(HRESULT, c_void_p, c_void_p, POINTER(c_void_p))
        REF = ctypes.WINFUNCTYPE(ctypes.c_ulong, c_void_p)
        DONE = ctypes.WINFUNCTYPE(HRESULT, c_void_p, c_void_p)

        def query(this, iid, out):
            if ctypes.string_at(iid, 16) in known:
                out[0] = this
                return 0
            out[0] = None
            return -2147467262   # E_NOINTERFACE

        class VTBL(ctypes.Structure):
            _fields_ = [("qi", QI), ("addref", REF), ("release", REF), ("done", DONE)]

        class HANDLER(ctypes.Structure):
            _fields_ = [("vtbl", POINTER(VTBL))]
        self.vtbl = VTBL(QI(query), REF(lambda this: 1), REF(lambda this: 1), DONE(lambda this, op: done.set() or 0))
        self.handler = HANDLER(ctypes.pointer(self.vtbl))

        mmdev = ctypes.WinDLL("mmdevapi")
        activate = mmdev.ActivateAudioInterfaceAsync
        activate.restype = HRESULT
        activate.argtypes = [wt.LPCWSTR, c_void_p, c_void_p, c_void_p, POINTER(c_void_p)]
        op = c_void_p()
        iid_client = _guid(self.IID_IAudioClient)
        activate("VAD\\Process_Loopback", byref(iid_client), byref(pv), byref(self.handler), byref(op))
        self.op = op.value
        if not done.wait(5):
            raise RuntimeError("process loopback did not start")
        result, client = HRESULT(), c_void_p()
        _method(self.op, 3, HRESULT, POINTER(HRESULT), POINTER(c_void_p))(self.op, byref(result), byref(client))
        if result.value or not client.value:
            raise OSError("process loopback refused (0x%08X)" % (result.value & 0xFFFFFFFF))
        self.client = client.value

        class WAVEFORMATEX(ctypes.Structure):
            _pack_ = 1
            _fields_ = [("wFormatTag", wt.WORD), ("nChannels", wt.WORD), ("nSamplesPerSec", wt.DWORD),
                        ("nAvgBytesPerSec", wt.DWORD), ("nBlockAlign", wt.WORD), ("wBitsPerSample", wt.WORD),
                        ("cbSize", wt.WORD)]
        fmt = WAVEFORMATEX(1, 2, self.rate, self.rate * 4, 4, 16, 0)
        # Shared, loopback (0x20000), woken by an event (0x40000), 200 ms of buffer.
        _method(self.client, 3, HRESULT, ctypes.c_int, wt.DWORD, ctypes.c_longlong, ctypes.c_longlong, c_void_p, c_void_p)(
            self.client, 0, 0x20000 | 0x40000, 2000000, 0, byref(fmt), None)
        self.event = self.k32.CreateEventW(None, False, False, None)
        _method(self.client, 13, HRESULT, wt.HANDLE)(self.client, self.event)
        cap = c_void_p()
        iid_cap = _guid(self.IID_IAudioCaptureClient)
        _method(self.client, 14, HRESULT, c_void_p, POINTER(c_void_p))(self.client, byref(iid_cap), byref(cap))
        self.capture = cap.value
        self._next = _method(self.capture, 5, HRESULT, POINTER(c_uint32))
        self._get = _method(self.capture, 3, HRESULT, POINTER(c_void_p), POINTER(c_uint32), POINTER(wt.DWORD), c_void_p, c_void_p)
        self._release = _method(self.capture, 4, HRESULT, c_uint32)
        _method(self.client, 10, HRESULT)(self.client)   # Start
        return self

    def record(self, numframes):
        """What arrived, waiting up to 0.1 s; an empty array when the process played nothing."""
        import ctypes
        import ctypes.wintypes as wt
        from ctypes import byref, c_uint32, c_void_p
        self.k32.WaitForSingleObject(ctypes.c_void_p(self.event), 100)
        parts = []
        size = c_uint32()
        self._next(self.capture, byref(size))
        while size.value:
            data, frames, flags = c_void_p(), c_uint32(), wt.DWORD()
            self._get(self.capture, byref(data), byref(frames), byref(flags), None, None)
            n = frames.value
            if flags.value & 0x2 or not data.value:   # AUDCLNT_BUFFERFLAGS_SILENT
                parts.append(np.zeros((n, 2), np.float32))
            else:
                raw = np.frombuffer(ctypes.string_at(data.value, n * 4), np.int16).reshape(-1, 2)
                parts.append(raw.astype(np.float32) / 32768.0)
            self._release(self.capture, n)
            self._next(self.capture, byref(size))
        return np.concatenate(parts) if parts else np.zeros((0, 2), np.float32)

    def __exit__(self, *a):
        from ctypes import HRESULT
        import ctypes
        try:
            if self.client:
                _method(self.client, 11, HRESULT)(self.client)   # Stop
        except OSError:
            pass
        for ptr in (self.capture, self.client, self.op):
            if ptr:
                _method(ptr, 2, ctypes.c_ulong)(ptr)          # Release
        self.capture = self.client = self.op = None
        if self.event:
            self.k32.CloseHandle(ctypes.c_void_p(self.event))
            self.event = None
        return False
