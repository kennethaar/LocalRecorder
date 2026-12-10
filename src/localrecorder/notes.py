"""Notes: a summary, to-dos, waiting-fors and topics, written by a language model on this PC.

    python -m localrecorder.notes <transcript.srt> <out.json> [--from-app] [--announce LANG]
    python -m localrecorder.notes --announce LANG [--from-app]
    python -m localrecorder.notes --highlights <name.highlights> <transcript.srt> [--from-app]
    python -m localrecorder.notes --stay --from-app    (jobs on stdin, llama-server kept: serve())

Runs llama.cpp's llama-server (its Vulkan build, so the graphics chip does the work; the CPU
where there is none) with Qwen3-4B-Instruct-2507 (Q4_K_M). Both come down once, the first
time: llama.cpp from its GitHub release, checked against its SHA-256, the model from Hugging
Face. The server listens on this PC only. Progress goes to stdout, one JSON object per line:

    {"state": "Working", "part": 0-n, "parts": n, "download": ...}
    {"state": "Announce", "language": "sv", "text": ...}   (with --announce: the note in LANG)
    {"state": "Highlight", "from": s, "to": s, "title": ...}   (with --highlights: one named)
    {"state": "Done"} / {"state": "Error", "detail": ...}

--announce LANG also writes the Announce recording note in LANG (announce.py), from the
English one, while the server is up: after the notes, or alone without a transcript.

--highlights names each highlight the user made that has no name yet (marks.py), from its
lines; it only says the names, and the app writes them into the file.

The transcript is read in pieces of about 1,400 words. For each, the model lists topics,
to-dos and waiting-fors, and copies the words each item comes from; an item whose words are
not in the piece is dropped, the speaker is taken from the transcript, and a yes/no question
to the model checks it once more. The pieces' summaries are then summed up once. Why
llama.cpp and this setup: DESIGN.md section 16.

The .notes file beside the recording is JSON: summary, topics [{at, title}], todos and
waiting [{at, who, text, done}], `at` in seconds from the start.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

from . import log, paths

LLAMA_BUILD = "b12974"
_ASSETS = {
    "win32": ("llama-%s-bin-win-vulkan-x64.zip" % LLAMA_BUILD,
              "ea56fbda61c95ec5a139d9eb309c799ae4f7bbc016c80e1fbf3c158af86c8eb9"),
    "linux": ("llama-%s-bin-ubuntu-vulkan-x64.tar.gz" % LLAMA_BUILD,
              "515f81dbd6ab171bb9b48fe6d7b00d6e18298514be3d28d826bfc62c5083e261"),
}
LLAMA_ASSET = _ASSETS.get(sys.platform)
LLAMA_URL = "https://github.com/ggml-org/llama.cpp/releases/download/%s/" % LLAMA_BUILD
LLAMA_DIR = paths.app_dir() / "llama" / LLAMA_BUILD
MODEL_REPO = "unsloth/Qwen3-4B-Instruct-2507-GGUF"
MODEL_FILE = "Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
PIECE_WORDS = 1400
MINE_LIMIT = 3000   # characters of the user's own notes the model reads: about 1,000 tokens
NEAR = 120   # s: an item's words are looked for in the turns this close to the time it gives
_SMALL = set("a an the to of and or for in on at with from by is are be i ll will we you it that this "
             "my your our me us he she they them his her its can do".split())

PIECE = """You read one part of a meeting transcript. Lines start with [hh:mm:ss] and a speaker: "Me" is the user; any other speaker ("Others", a name, or "Voice 2") is someone else on the call.
Reply with one line of compact JSON, no line breaks or indentation:
{"topics":[["hh:mm:ss","3-6 word title"]],"todos":[["hh:mm:ss","exact words copied from that line, max 12","short to-do"]],"waiting":[["hh:mm:ss","exact words copied from that line, max 12","what, from whom"]],"summary":"2-3 sentences"}
Rules:
- topics: at most 3, only where the subject clearly changes.
- todos: at most 3. Only a promise ("I will send...", "I'll check...") or a request to someone ("can you...", "please...") for something to be done after the meeting. Never advice, tips, opinions, ideas, stories, or things already done or shown during the call.
- waiting: at most 2. Only where a speaker says they are waiting for something from a person, company or system.
- The copied words must appear exactly in the line with that time.
- Empty lists are normal: most parts of a meeting have no to-dos.
Write in the transcript's language."""
CHECK = "You check one item found in a meeting transcript. Answer only yes or no."
JOIN = ("These are summaries of consecutive parts of one meeting. Write one summary of the whole meeting: "
        "5-8 sentences, plain words, most important points first. Reply with the summary only.")
_THREE = {"type": "array", "prefixItems": [{"type": "string"}] * 3, "minItems": 3, "maxItems": 3}
SCHEMA = {"type": "object", "required": ["topics", "todos", "waiting", "summary"], "additionalProperties": False,
          "properties": {
              "topics": {"type": "array", "maxItems": 3, "items": {"type": "array", "prefixItems": [
                  {"type": "string"}, {"type": "string"}], "minItems": 2, "maxItems": 2}},
              "todos": {"type": "array", "maxItems": 3, "items": _THREE},
              "waiting": {"type": "array", "maxItems": 2, "items": _THREE},
              "summary": {"type": "string"}}}


def say(text):
    log.write(text, "notes")


def emit(**kw):
    sys.stdout.write(json.dumps(kw) + "\n")
    sys.stdout.flush()


# ------------------------------------------------------------------ the .notes file
def path(recording) -> Path:
    return Path(recording).with_suffix(".notes")


def read(recording):
    """The notes beside a recording, or None when there are none (or they cannot be read)."""
    try:
        n = json.loads(path(recording).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return n if isinstance(n, dict) else None


def write(recording, n) -> None:
    tmp = path(recording).with_suffix(".notes.tmp")
    tmp.write_text(json.dumps(n, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path(recording))


# ------------------------------------------------------------------ your notes (<name>.mynotes)
def mine_path(recording) -> Path:
    return Path(recording).with_suffix(".mynotes")


def read_mine(recording) -> str:
    """The user's own notes from the call, pasted after Stop (mockup A, 2026-12-09), or ""."""
    try:
        return mine_path(recording).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def write_mine(recording, text) -> None:
    text = text.strip()
    if not text:
        mine_path(recording).unlink(missing_ok=True)
        return
    tmp = mine_path(recording).with_suffix(".mynotes.tmp")
    tmp.write_text(text + "\n", encoding="utf-8")
    os.replace(tmp, mine_path(recording))


def _told_mine(mine):
    mine = (mine or "").strip()[:MINE_LIMIT]
    return ("The user's own notes from this meeting. Use them for names, numbers and what mattered most; "
            "to-dos and waiting-fors still come only from the transcript:\n" + mine) if mine else ""


def set_done(recording, kind, index, done) -> None:
    n = read(recording)
    if n and 0 <= index < len(n.get(kind, [])):
        n[kind][index]["done"] = bool(done)
        write(recording, n)


FORMATS = ("Email", "GroupToDo", "Logseq", "Obsidian")   # Copy notes; the first is the default


def _what(item):
    """A to-do or waiting-for as words: the person first, unless it is me."""
    return item["text"] if item["who"] == "Me" else "%s: %s" % (item["who"], item["text"])


def text(title, n, fmt="Email") -> str:
    """The notes to paste: an email, journal tasks for GroupToDo or Logseq, or Markdown for
    Obsidian. No times: they mean nothing without the recording."""
    todos, waiting, topics = n.get("todos", []), n.get("waiting", []), [t["title"] for t in n.get("topics", [])]
    if fmt in ("GroupToDo", "Logseq"):
        wait = "WAIT" if fmt == "GroupToDo" else "WAITING"
        rows = [n.get("summary", "")]
        rows += ["%s %s" % ("DONE" if i.get("done") else "TODO", _what(i)) for i in todos]
        rows += ["%s %s" % ("DONE" if i.get("done") else wait, _what(i)) for i in waiting]
        rows += ["Topics: " + ", ".join(topics)] if topics else []
        return "- Meeting: %s\n" % title + "".join("  - %s\n" % r for r in rows if r)
    if fmt == "Obsidian":
        out = "## %s\n\n%s\n" % (title, n.get("summary", ""))
        for items, heading in ((todos, "To do"), (waiting, "Waiting for")):
            if items:
                out += "\n### %s\n" % heading + "".join("- [%s] %s\n" % ("x" if i.get("done") else " ", _what(i)) for i in items)
        return out + ("\n### Topics\n" + "".join("- %s\n" % t for t in topics) if topics else "")
    out = "Here are the notes from the meeting %s.\n\n%s\n" % (title, n.get("summary", ""))
    for items, heading in ((todos, "To do"), (waiting, "Waiting for")):
        if items:
            out += "\n%s:\n" % heading + "".join("- %s%s\n" % (_what(i), " (done)" if i.get("done") else "") for i in items)
    return out + ("\nTopics:\n" + "".join("- %s\n" % t for t in topics) if topics else "")


# ------------------------------------------------------------------ reading the transcript
def turns(segs):
    """Lines in a row from the same person, as in the .txt: [start, speaker, text, [segments]]."""
    out = []
    for s in sorted(segs, key=lambda s: s.start):
        if out and out[-1][1] == s.speaker and s.start - out[-1][3][-1].end < 2:
            out[-1][2] += " " + s.text
            out[-1][3].append(s)
        else:
            out.append([s.start, s.speaker, s.text, [s]])
    return out


def pieces(ts, words=PIECE_WORDS):
    out, cur, n = [], [], 0
    for t in ts:
        cur.append(t)
        n += len(t[2].split())
        if n >= words:
            out.append(cur)
            cur, n = [], 0
    if cur:
        out.append(cur)
    return out


def _hms(seconds):
    s = int(seconds)
    return "%02d:%02d:%02d" % (s // 3600, s // 60 % 60, s % 60)


def _seconds(hms):
    try:
        parts = [int(p) for p in str(hms).strip().split(":")]
    except ValueError:
        return None
    total = 0
    for p in parts:
        total = total * 60 + p
    return float(total)


def _norm(s):
    return re.sub(r"[^\w]+", " ", s.lower()).strip()


def _parse(reply):
    """The model's JSON, or None. Text around it is ignored."""
    a, b = reply.find("{"), reply.rfind("}")
    try:
        d = json.loads(reply[a:b + 1]) if a >= 0 else None
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


NAME = ("You read a part of a meeting transcript that the user highlighted. Name what is talked about in it "
        "in 3-6 words, in the transcript's language. Reply with the name only.")


def name_highlights(segs, items, ask) -> list[tuple[float, float, str]]:
    """(from, to, name) for each highlight that has no name yet, from the lines it covers."""
    out = []
    for h in items:
        if h.get("title"):
            continue
        lines = [s for s in segs if s.start >= h["from"] - 0.05 and s.end <= h["to"] + 0.05]
        if not lines:
            continue
        text = "\n".join("[%s] %s: %s" % (_hms(s.start), s.speaker, s.text) for s in lines)
        words = text.split()
        if len(words) > PIECE_WORDS:
            text = " ".join(words[:PIECE_WORDS])
        name = ask(NAME, text, 30).strip().splitlines()
        name = name[0].strip().strip("\"'*").rstrip(".").strip() if name else ""
        if name:
            out.append((h["from"], h["to"], name[:80]))
    return out


def _ground(items, piece, kind, ask):
    """Items whose copied words are in the piece, at the line they come from, said by whoever
    said that line, and that the model confirms on a second look."""
    kept = []
    for it in items if isinstance(items, list) else []:
        if not (isinstance(it, list) and len(it) >= 3 and all(isinstance(x, str) for x in it[:3])):
            continue
        said, quote, what = _seconds(it[0]), set(_norm(it[1]).split()), it[2].strip()
        if not quote or not what:
            continue
        # The model rewords what it copies. Measured on a real call: true items share half or
        # more of their words (small words aside) with a turn near the time it gives, wrong ones
        # a quarter to two fifths. The yes/no check below weeds out the rest.
        quote = (quote - _SMALL) or quote
        overlap = lambda text: len(quote & set(_norm(text).split()))
        near = [k for k, t in enumerate(piece) if said is None or abs(t[0] - said) <= NEAR or t[0] <= said <= t[3][-1].end]
        hits = [k for k in near if overlap(piece[k][2]) >= 0.5 * len(quote)]
        if not hits:
            say("Left out (words not found) %s: %s [%s] \"%s\"" % (kind, what, it[0], it[1]))
            continue
        k = max(hits, key=lambda k: (overlap(piece[k][2]), -abs(piece[k][0] - (said or 0))))
        turn = piece[k]
        line = max(turn[3], key=lambda s: overlap(s.text))   # the line in that turn, for its time
        # The check sees whole turns around it: with single lines it said no to real to-dos.
        context = "\n".join("[%s] %s: %s" % (_hms(t[0]), t[1], t[2][:600]) for t in piece[max(0, k - 1):k + 2])
        question = ("Transcript:\n%s\n\nThe line at [%s] is spoken by %s. Item: \"%s\".\n" % (context, _hms(turn[0]), turn[1], what)
                    + ("Does that speaker say they will or must do this (still to be done, not already done), "
                       "or ask someone on the call to do it? " if kind == "todo" else
                       "Does that speaker say they are waiting for this from a person, company or system? ")
                    + "Advice, tips, stories and things already done are no.")
        if ask(CHECK, question, 3).strip().lower().startswith("yes"):
            kept.append({"at": line.start, "who": line.speaker, "text": what, "done": False})
        else:
            say("Left out (check said no) %s: %s" % (kind, what))
    return kept


def analyse(segs, ask, progress=lambda part, parts: None, mine=""):
    """The notes for a transcript. ask(system, user, max_tokens, schema=None) -> the model's reply.
    mine: the user's own notes from the call; every part and the summing up see them."""
    ps = pieces(turns(segs))
    n = {"summary": "", "topics": [], "todos": [], "waiting": []}
    summaries = []
    from . import words
    told = "\n".join(p for p in (words.spelled(), _told_mine(mine)) if p)   # Names and words, your notes
    system = "\n".join(p for p in (PIECE, told) if p)
    for k, piece in enumerate(ps, 1):
        progress(k - 1, len(ps))
        lines = "\n".join("[%s] %s: %s" % (_hms(t[0]), t[1], t[2]) for t in piece)
        d = _parse(ask(system, lines, 500, SCHEMA))
        if d is None:
            say("Part %d of %d: the model's answer was not readable, left out" % (k, len(ps)))
            continue
        for t in d.get("topics") or []:
            at = _seconds(t[0]) if isinstance(t, list) and len(t) >= 2 else None
            if at is not None and isinstance(t[1], str) and t[1].strip():
                start = min(piece, key=lambda x: abs(x[0] - at))[0]   # the turn it starts at
                n["topics"].append({"at": start, "title": t[1].strip()})
        n["todos"] += _ground(d.get("todos"), piece, "todo", ask)
        n["waiting"] += _ground(d.get("waiting"), piece, "waiting", ask)
        if isinstance(d.get("summary"), str) and d["summary"].strip():
            summaries.append(d["summary"].strip())
    progress(len(ps), len(ps))
    if len(summaries) == 1:
        n["summary"] = summaries[0]
    elif summaries:
        n["summary"] = ask("\n".join(p for p in (JOIN, told) if p), "\n\n".join(summaries), 400).strip()
    return n


# ------------------------------------------------------------------ llama.cpp and the model
def _server_exe():
    name = "llama-server.exe" if sys.platform == "win32" else "llama-server"
    return next(iter(sorted(LLAMA_DIR.rglob(name))), None) if LLAMA_DIR.exists() else None


def _show_download(what, done, total, begin):
    from .transcribe import size_text, time_left_text
    rate = done / max(time.time() - begin, 0.001)
    left = max(total - done, 0) / rate if rate > 0 and total else None
    emit(state="Working", part=0, parts=0,
         download="Downloading %s, only this first time: %s, %s." % (what, size_text(min(done, total), total), time_left_text(left)))


def get_llama():
    """llama-server, downloaded and unpacked the first time. Its checksum must match."""
    import hashlib
    import shutil
    import tarfile
    import urllib.request
    import zipfile
    exe = _server_exe()
    if exe:
        return exe
    if LLAMA_ASSET is None:
        raise RuntimeError("Summaries are not available on this system yet.")
    name, sha = LLAMA_ASSET
    LLAMA_DIR.parent.mkdir(parents=True, exist_ok=True)
    part = LLAMA_DIR.parent / (name + ".part")
    say("Downloading %s" % (LLAMA_URL + name))
    begin, digest, done = time.time(), hashlib.sha256(), 0
    try:
        with urllib.request.urlopen(LLAMA_URL + name, timeout=60) as r, open(part, "wb") as f:
            total = int(getattr(r, "headers", {}).get("Content-Length", 0) or 0)
            while True:
                block = r.read(1 << 20)
                if not block:
                    break
                f.write(block)
                digest.update(block)
                done += len(block)
                _show_download("the summary engine", done, total, begin)
    except OSError as e:
        part.unlink(missing_ok=True)
        raise RuntimeError("Could not download the summary engine. Check the internet connection and try again. (%s)" % e)
    if digest.hexdigest() != sha:
        part.unlink(missing_ok=True)
        raise RuntimeError("The summary engine download did not match its checksum, so it was not used. Try again later.")
    tmp = LLAMA_DIR.with_name(LLAMA_DIR.name + ".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    if name.endswith(".zip"):
        with zipfile.ZipFile(part) as z:
            z.extractall(tmp)
    else:
        with tarfile.open(part) as t:
            t.extractall(tmp, filter="data")
    part.unlink(missing_ok=True)
    os.replace(tmp, LLAMA_DIR)
    exe = _server_exe()
    if exe is None:
        raise RuntimeError("The summary engine download had no server in it.")
    if sys.platform != "win32":
        for f in exe.parent.iterdir():
            if f.is_file():
                f.chmod(f.stat().st_mode | 0o111)
    say("Summary engine ready: %s (%.0f s)" % (exe, time.time() - begin))
    return exe


def get_model(stall=300):
    """The language model file, downloaded the first time with progress shown."""
    import threading
    from huggingface_hub import HfApi, constants, hf_hub_download, try_to_load_from_cache
    from .transcribe import folder_bytes
    cached = try_to_load_from_cache(MODEL_REPO, MODEL_FILE)
    if isinstance(cached, str):
        return cached
    try:
        info = HfApi().model_info(MODEL_REPO, files_metadata=True, timeout=30)
        total = sum(s.size or 0 for s in info.siblings if s.rfilename == MODEL_FILE)
    except Exception as e:
        raise RuntimeError("Could not reach the notes model download. Check the internet connection and try again. (%s)" % e)
    folder = os.path.join(constants.HF_HUB_CACHE, "models--" + MODEL_REPO.replace("/", "--"))
    result, error = [], []

    def run():
        try:
            result.append(hf_hub_download(MODEL_REPO, MODEL_FILE))
        except BaseException as e:
            error.append(e)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    begin = moved = time.time()
    first = done = folder_bytes(folder)
    while t.is_alive():
        t.join(0.5)
        now, size = time.time(), folder_bytes(folder)
        if size != done:
            done, moved = size, now
        if now - moved >= stall:
            raise RuntimeError("The notes model download stopped. Check the internet connection and try again.")
        _show_download("the notes model", done - first, total - first, begin)
    if error:
        raise RuntimeError("Could not download the notes model. Check the internet connection and try again. (%s)" % error[0])
    say("Downloaded %s in %.0f s" % (MODEL_FILE, time.time() - begin))
    return result[0]


def keep_awake():
    """Standby pauses programs, and a long summary would stop with it (seen 2026-12-04)."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | 0x00000001)   # ES_CONTINUOUS | ES_SYSTEM_REQUIRED


class Server:
    """llama-server on this PC only. On the graphics chip; if it will not start there, the CPU."""

    def __init__(self, exe, model):
        self.exe, self.model, self.proc = exe, model, None
        for gpu in (True, False):
            if self.start(gpu):
                return
        raise RuntimeError("The summary engine would not start. The log has the details.")

    def start(self, gpu):
        import socket
        import subprocess
        import urllib.request
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        args = [str(self.exe), "-m", self.model, "-c", "8192", "-np", "1", "--host", "127.0.0.1",
                "--port", str(self.port), "-ngl", "99" if gpu else "0"]
        log.rotate(paths.app_dir() / "llama-server.log")
        logf = open(paths.app_dir() / "llama-server.log", "a", encoding="utf-8")
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        self.proc = subprocess.Popen(args, stdout=logf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=flags)
        begin = time.time()
        while time.time() - begin < 180:
            if self.proc.poll() is not None:
                say("Summary engine stopped at start (%s, exit %s)" % ("graphics chip" if gpu else "CPU", self.proc.returncode))
                return False
            try:
                urllib.request.urlopen("http://127.0.0.1:%d/health" % self.port, timeout=2)
                say("Summary engine started on the %s in %.0f s" % ("graphics chip" if gpu else "CPU", time.time() - begin))
                self.gpu = gpu
                return True
            except OSError:
                time.sleep(0.5)
        self.close()
        return False

    def ask(self, system, user, max_tokens, schema=None):
        import urllib.request
        body = {"messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
                "temperature": 0, "max_tokens": max_tokens}
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "notes", "schema": schema}}
        req = urllib.request.Request("http://127.0.0.1:%d/v1/chat/completions" % self.port, json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        for attempt in range(2):
            try:
                with urllib.request.urlopen(req, timeout=600) as r:
                    return json.load(r)["choices"][0]["message"]["content"] or ""
            except OSError as e:
                say("Summary engine did not answer (%r); starting it again" % e)
                self.close()
                if not self.start(self.gpu):
                    break
        raise RuntimeError("The summary engine stopped answering. The log has the details.")

    def close(self):
        import subprocess
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()


def write_announcement(server, lang, alone):
    """The Announce recording note in lang. After the notes, a failure here is only logged:
    the notes are what was asked for."""
    from . import announce
    try:
        text = announce.translate(server.ask, announce.note("en"), lang)
        if text:
            say("Announcement written in %s" % lang)
            emit(state="Announce", language=lang, text=text)
    except Exception as e:
        if alone:
            raise
        say("Announcement in %s failed: %r" % (lang, e))


def let_sleep():
    """Between jobs (--stay) the PC may sleep again."""
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)   # ES_CONTINUOUS alone


def serve():
    """--stay (Settings: Keep the AI loaded): one job per line on stdin, its arguments as a JSON
    list, each ending in Done or Error as usual. llama-server stays up between jobs, so the next
    summary starts at once. stdin closing (the app exits, or the setting is turned off) stops it."""
    import queue
    import threading
    jobs, kept = queue.Queue(), []

    def read():
        for line in sys.stdin:
            if line.strip():
                jobs.put(json.loads(line))
        for server in kept:   # the app is gone, or wants the memory back: mid-job too
            server.close()
        os._exit(0)
    threading.Thread(target=read, daemon=True).start()
    while True:
        main(jobs.get(), kept=kept)
        let_sleep()


def main(argv=None, kept=None):
    """kept: None runs llama-server for this job alone; a list (--stay) holds the one server,
    started by the first job and used by the next."""
    import threading
    from . import transcript
    args = list(argv or sys.argv[1:])
    if args == ["--stay", "--from-app"] and kept is None:
        return serve()
    lang = hl = None
    if "--announce" in args:
        i = args.index("--announce")
        lang = args[i + 1]
        del args[i:i + 2]
    if "--highlights" in args:
        i = args.index("--highlights")
        hl = args[i + 1]
        del args[i:i + 2]
    srt, out = ([a for a in args if not a.startswith("--")] + [None, None])[:2]
    begin = time.time()
    server = None

    def parent_gone():
        """The app closes our stdin when it exits or stops us: llama-server goes too."""
        sys.stdin.read()
        if server is not None:
            server.close()
        os._exit(1)
    if "--from-app" in args and kept is None:   # --stay: serve() watches stdin
        threading.Thread(target=parent_gone, daemon=True).start()
    try:
        keep_awake()
        segs = transcript.parse_srt(Path(srt).read_text(encoding="utf-8")) if srt else None
        say("=== %s for %s ===" % ("Highlight names" if hl else "Notes", Path(srt).name) if srt else "=== Announcement in %s ===" % lang)
        emit(state="Working", part=0, parts=0)
        if kept:
            server = kept[0]
            say("Summary engine still loaded")
        else:
            exe, model = get_llama(), get_model()
            emit(state="Working", part=0, parts=0)
            server = Server(exe, model)
            if kept is not None:
                kept.append(server)
        if srt and hl:
            from . import marks
            for start, end, title in name_highlights(segs, marks.read_highlights(hl), server.ask):
                emit(state="Highlight", title=title, **{"from": start, "to": end})
            say("Highlights named in %.0f s" % (time.time() - begin))
        elif srt:
            n = analyse(segs, server.ask, lambda part, parts: emit(state="Working", part=part, parts=parts),
                        mine=read_mine(srt))
            n["model"] = MODEL_FILE
            Path(out).write_text(json.dumps(n, ensure_ascii=False), encoding="utf-8")
            say("Notes ready in %.0f s: %d to-dos, %d waiting, %d topics" % (time.time() - begin, len(n["todos"]), len(n["waiting"]), len(n["topics"])))
        if lang:
            write_announcement(server, lang, alone=not srt)
        emit(state="Done")
    except Exception as e:
        say("Notes failed: %r" % e)
        emit(state="Error", detail=str(e))
        return 1
    finally:
        if server is not None and kept is None:
            server.close()
    return 0


if __name__ == "__main__":
    log.utf8_stdio()
    sys.exit(main())
