"""The screens: the panel, the recording window, Settings and the first-start question.

Layout rules from the Windows app: the same margin all round, one primary button at the bottom
right, quiet links on the row above it, no space held for hidden controls. The panel and the
recording window never take focus: the user is typing in a call."""
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QProgressBar, QPushButton, QSlider, QVBoxLayout, QWidget)

from . import APP_NAME, devices

DOT = "·"
QUIET = "color: palette(placeholder-text);"


def _label(text="", bold=False, size=0, quiet=False, wrap=True):
    l = QLabel(text)
    l.setWordWrap(wrap)
    if bold or size:
        f = l.font()
        if bold:
            f.setWeight(QFont.Weight.DemiBold)
        if size:
            f.setPointSizeF(f.pointSizeF() + size)
        l.setFont(f)
    if quiet:
        l.setStyleSheet(QUIET)
    return l


def _link(on_click):
    l = QLabel()
    l.setTextFormat(Qt.TextFormat.RichText)
    l.setTextInteractionFlags(Qt.TextInteractionFlag.LinksAccessibleByMouse | Qt.TextInteractionFlag.LinksAccessibleByKeyboard)
    l.linkActivated.connect(on_click)
    return l


def _bar():
    b = QProgressBar()
    b.setRange(0, 100)
    b.setTextVisible(False)
    b.setFixedHeight(10)
    return b


class Floating(QWidget):
    """A small window that stays on top and never takes focus."""
    moved = Signal(int, int)
    closed = Signal()   # hidden by its X: the app goes on in the tray

    def __init__(self, in_taskbar=False):
        """in_taskbar: where there is no tray, so it can be minimised and found again."""
        kind = Qt.WindowType.Window if in_taskbar else Qt.WindowType.Tool
        super().__init__(None, kind | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle(APP_NAME)
        self.can_close = lambda: True
        self.minimise_on_close = in_taskbar
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(14, 12, 14, 12)
        self.box.setSpacing(4)

    def closeEvent(self, e):
        e.ignore()
        if not self.can_close():     # the panel while recording: always in view
            return
        if self.minimise_on_close:   # no tray to come back from
            self.showMinimized()
        else:
            self.hide()
            self.closed.emit()

    def changeEvent(self, e):
        super().changeEvent(e)
        if getattr(self, "minimise_on_close", False) and self.isMinimized() and not self.can_close():
            QTimer.singleShot(0, self.showNormal)   # minimised while recording: back in view

    def moveEvent(self, e):
        super().moveEvent(e)
        if self.isVisible():
            self.moved.emit(self.x(), self.y())

    def fit(self):
        self.box.activate()
        self.adjustSize()
        if self.isVisible():
            self.keep_on_screen()

    def keep_on_screen(self):
        """Moves the window, title bar included, inside the screen it is on. The recording
        window opens where the panel was and is taller, so it could reach below the screen."""
        f = self.frameGeometry()
        screen = QGuiApplication.screenAt(f.center()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        dx = max(area.left() - f.left(), min(0, area.right() - f.right()))
        dy = max(area.top() - f.top(), min(0, area.bottom() - f.bottom()))
        if dx or dy:
            self.move(self.x() + dx, self.y() + dy)

    def show_at(self, x=-1, y=-1):
        self.fit()
        if x < 0 or y < 0:
            screen = QGuiApplication.primaryScreen().availableGeometry()
            x, y = screen.right() - self.width() - 24, screen.bottom() - self.height() - 24
        self.move(x, y)
        self.show()
        self.keep_on_screen()
        self.raise_()


class Panel(Floating):
    """What is happening, a quiet hint, and one button. While recording: Tell the others, the
    name with Rename, and a sound bar for each side. menu: the tray's menu, behind a ☰ button,
    where the desktop has no tray (GNOME without the AppIndicator extension)."""
    action = Signal()
    other = Signal()
    tell = Signal()
    mark = Signal()
    rename = Signal()

    def __init__(self, menu=None):
        super().__init__(in_taskbar=menu is not None)
        self.status = _label("Getting ready...", bold=True, size=1)
        self.hint = _label(quiet=True)
        self.tell_link = _link(lambda href: self.mark.emit() if href == "mark" else self.tell.emit())
        self.told, self.marks = False, 0
        self.name_link = _link(lambda _: self.rename.emit())
        self.rows = {}
        for side, where in (("Others", "your speakers"), ("Me", "your microphone")):
            label = _label("%s %s %s" % (side, DOT, where), quiet=True, wrap=False)
            label.setMinimumWidth(150)
            self.rows[side] = (label, _bar())
        self.button = QPushButton("Start recording")
        self.button.setDefault(True)
        self.button.clicked.connect(self.action.emit)
        self.second = QPushButton("")
        self.second.clicked.connect(self.other.emit)
        if menu is not None:
            from PySide6.QtWidgets import QToolButton
            top = QHBoxLayout()
            more = QToolButton()
            more.setText("☰")
            more.setToolTip("Search, recordings, settings, help")
            more.setAutoRaise(True)
            more.setMenu(menu)
            more.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            self.status.setFixedWidth(300 - 30)
            top.addWidget(self.status)
            top.addWidget(more)
            self.box.addLayout(top)
        for w in (self.status, self.hint, self.tell_link, self.name_link):
            if w is self.status and menu is not None:
                continue
            w.setFixedWidth(300)
            self.box.addWidget(w)
        self.box.addSpacing(4)
        for side in ("Others", "Me"):
            label, bar = self.rows[side]
            line = QWidget()
            lay = QHBoxLayout(line)
            lay.setContentsMargins(0, 0, 0, 0)
            lay.addWidget(label)
            lay.addWidget(bar, 1)
            self.rows[side] = (label, bar, line)
            self.box.addWidget(line)
        self.box.addSpacing(6)
        buttons = QHBoxLayout()
        buttons.addWidget(self.button, 1)
        buttons.addWidget(self.second, 1)
        self.box.addLayout(buttons)
        self.only_me = False
        self.set_recording(False)
        self.second.hide()

    def set_lines(self, status, hint=""):
        changed = self.status.text() != status or self.hint.text() != hint
        self.status.setText(status)
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))
        if changed:
            self.fit()

    def set_recording(self, on, only_me=False, name=""):
        self.only_me = only_me
        self.tell_link.setVisible(on)
        self.name_link.setVisible(on)
        self.rows["Others"][0].setText("Others %s %s" % (DOT, "not recorded" if only_me else "your speakers"))
        self.rows["Others"][2].setVisible(on)
        self.rows["Others"][1].setVisible(not only_me)
        self.rows["Me"][2].setVisible(on)
        if on:
            self.set_name(name)
            self.marks = 0
            self.set_told(False)
        self.fit()

    def set_others(self, what):
        """Others' row: "your speakers", or "Teams only" when only the call app is recorded."""
        self.rows["Others"][0].setText("Others %s %s" % (DOT, what))

    def set_name(self, title):
        title = " ".join((title or "Recording").split())
        if len(title) > 32:
            title = title[:31].rstrip() + "…"
        self.name_link.setText("%s &nbsp;%s&nbsp; <a href='rename'>Rename</a>" % (_esc(title), DOT))

    def set_told(self, copied):
        from . import states
        self.told = copied
        self.tell_link.setText(states.tell_line(copied, self.marks))

    def set_marks(self, count):
        self.marks = count
        self.set_told(self.told)

    def set_levels(self, others, me):
        self.rows["Others"][1].setValue(others)
        self.rows["Me"][1].setValue(me)

    def set_buttons(self, primary, second=""):
        self.button.setText(primary)
        self.second.setText(second)
        if self.second.isVisible() != bool(second):
            self.second.setVisible(bool(second))
            self.fit()


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Notice(Floating):
    """One recording and its transcript: Recording saved, Waiting, Transcribing, Transcript
    ready or Transcription failed. Closing it hides it; transcribing goes on."""
    primary = Signal()
    show_file = Signal()
    rename = Signal()

    def __init__(self):
        super().__init__()
        self.box.setContentsMargins(16, 14, 16, 14)
        self.heading = _label(bold=True, size=2)
        self.name = _link(lambda _: self.rename.emit())
        self.when = _label(quiet=True)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        self.line = _label()
        self.links = _link(lambda href: self.show_file.emit())
        self.button = QPushButton("Transcribe")
        self.button.setDefault(True)
        self.button.setMinimumWidth(130)
        self.button.clicked.connect(self.primary.emit)
        for w in (self.heading, self.name, self.when):
            w.setFixedWidth(440)
            self.box.addWidget(w)
        self.box.addSpacing(8)
        for w in (self.progress, self.line):
            w.setFixedWidth(440)
            self.box.addWidget(w)
        self.box.addSpacing(8)
        self.box.addWidget(self.links)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(self.button)
        self.box.addSpacing(6)
        self.box.addLayout(row)

    def show_view(self, heading, name, when, can_rename, primary, line="", percent=None):
        self.heading.setText(heading)
        self.name.setText(("%s &nbsp;%s&nbsp; <a href='rename'>Rename</a>" % (_esc(name), DOT)) if can_rename else _esc(name))
        self.when.setText(when)
        self.when.setVisible(bool(when))
        self.line.setText(line)
        self.line.setVisible(bool(line))
        if percent is None:
            self.progress.hide()
        else:
            self.progress.show()
            if percent < 0:
                self.progress.setRange(0, 0)   # moves by itself until there is a percent
            else:
                self.progress.setRange(0, 100)
                self.progress.setValue(percent)
        self.links.setText("<a href='show'>Show in folder</a>")
        self.button.setText(primary)
        self.fit()


class SettingsDialog(QDialog):
    """Where recordings go, the shortcut, who is recorded and from which devices, and the
    meetings' language. A test bar beside each device."""
    open_log = Signal()
    restart = Signal()
    change_shortcut = Signal()

    def __init__(self, s, recording=False):
        super().__init__()
        self.setWindowTitle(APP_NAME + " settings")
        self.s = s
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.addWidget(_label("Save recordings in"))
        row = QHBoxLayout()
        self.folder = QLineEdit(s.folder)
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        row.addWidget(self.folder, 1)
        row.addWidget(browse)
        lay.addLayout(row)

        from . import shortcut
        if shortcut.available():   # offered only where the app can set it up
            row = QHBoxLayout()
            row.addWidget(_label("Shortcut to start and stop", wrap=False))
            row.addStretch(1)
            self.shortcut = _label(s.shortcut, bold=True, wrap=False)
            row.addWidget(self.shortcut)
            change = QPushButton("Change...")
            change.clicked.connect(self.change_shortcut.emit)
            row.addWidget(change)
            lay.addSpacing(8)
            lay.addLayout(row)

        row = QHBoxLayout()
        row.addWidget(_label("Record", wrap=False))
        row.addStretch(1)
        self.record = QComboBox()
        self.record.addItems(["Me and the others", "Only me"])
        self.record.setCurrentIndex(1 if s.only_me else 0)
        self.record.currentIndexChanged.connect(self._who)
        row.addWidget(self.record)
        lay.addLayout(row)

        lay.addSpacing(8)
        # Others: a box of its own, hidden with Only me rather than greyed out.
        self.others = QWidget()
        others = QVBoxLayout(self.others)
        others.setContentsMargins(0, 0, 0, 0)
        others.setSpacing(lay.spacing())
        others.addWidget(_label("Others %s your speakers" % DOT))
        self.speakers, self.spk_bar, self.spk_hint = self._device_row(
            others, [devices.Device("", "All speakers and headsets")] + devices.speakers(), s.speakers, s.speakers_name, "Play a sound to test it")
        lay.addWidget(self.others)
        lay.addWidget(_label("Me %s your microphone" % DOT))
        self.mics, self.mic_bar, self.mic_hint = self._device_row(
            lay, [devices.Device("", "System default")] + devices.microphones(), s.microphone, s.microphone_name, "Talk to test it")


        # What the app does by itself. Only choices that work on this system are shown.
        from . import detect
        self.detect = self.autostart = None
        if detect.available() or detect.autostart_supported():
            lay.addSpacing(12)
            lay.addWidget(_label("Automatic"))
        if detect.available():
            self.detect = QCheckBox("Record when a call starts")
            self.detect.setChecked(s.detect)
            lay.addWidget(self.detect)
            apps = _label("Teams, Zoom, or a call in Chrome or Firefox", quiet=True)
            apps.setContentsMargins(24, 0, 0, 0)
            lay.addWidget(apps)
        if detect.autostart_supported():
            self.autostart = QCheckBox("Start with the computer")
            self.autostart.setChecked(detect.autostart_on())
            lay.addWidget(self.autostart)

        lay.addSpacing(12)
        lay.addWidget(_label("If something goes wrong", quiet=True))
        row = QHBoxLayout()
        for text, sig in (("Open log file", self.open_log), ("Restart the app", self.restart)):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(sig.emit)
            row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)

        lay.addSpacing(12)
        row = QHBoxLayout()
        row.addStretch(1)
        save, cancel = QPushButton("Save"), QPushButton("Cancel")
        save.setDefault(True)
        save.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        row.addWidget(save)
        row.addWidget(cancel)
        lay.addLayout(row)

        self.meters = {}
        self._who()
        self.speakers.currentIndexChanged.connect(lambda: self._meter("speaker"))
        self.mics.currentIndexChanged.connect(lambda: self._meter("mic"))
        if not recording:   # a device under test while recording would show the wrong level
            self._meter("speaker")
            self._meter("mic")
        self.timer = QTimer(self, interval=50, timeout=self._levels)
        self.timer.start()
        self.setMinimumWidth(480)

    def _device_row(self, lay, items, chosen, chosen_name, idle):
        combo = QComboBox()
        ids = [d.id for d in items]
        if chosen and chosen not in ids:   # kept while it is not connected, so Save keeps it
            items.append(devices.Device(chosen, (chosen_name or chosen) + " (not connected)"))
        for d in items:
            combo.addItem(d.name, d.id)
        combo.setCurrentIndex(max(0, combo.findData(chosen)))
        lay.addWidget(combo)
        row = QHBoxLayout()
        bar = _bar()
        bar.setFixedWidth(260)
        hint = _label(idle, quiet=True, wrap=False)
        row.addWidget(bar)
        row.addWidget(hint)
        row.addStretch(1)
        lay.addLayout(row)
        return combo, bar, hint

    def _who(self):
        self.others.setVisible(self.record.currentIndex() == 0)
        self.adjustSize()

    def _meter(self, kind):
        old = self.meters.pop(kind, None)
        if old:
            old.close()
        combo = self.mics if kind == "mic" else self.speakers
        self.meters[kind] = devices.Meter(kind, combo.currentData() or "")

    def _levels(self):
        for kind, bar in (("mic", self.mic_bar), ("speaker", self.spk_bar)):
            m = self.meters.get(kind)
            bar.setValue(m.take() if m else 0)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Save recordings in", self.folder.text())
        if d:
            self.folder.setText(d)

    def done(self, r):
        for m in self.meters.values():
            m.close()
        self.timer.stop()
        super().done(r)

    def values(self):
        s = self.s
        s.folder = self.folder.text().strip() or s.folder
        s.only_me = self.record.currentIndex() == 1
        s.speakers = self.speakers.currentData() or ""
        s.speakers_name = self.speakers.currentText().removesuffix(" (not connected)") if s.speakers else ""
        s.microphone = self.mics.currentData() or ""
        s.microphone_name = self.mics.currentText().removesuffix(" (not connected)") if s.microphone else ""
        if self.detect is not None:
            s.detect = self.detect.isChecked()
        return s


class Welcome(QDialog):
    """First start: what it does, and the one question that matters, Only me or everyone."""

    def __init__(self, shortcut):
        super().__init__()
        self.setWindowTitle("Welcome to " + APP_NAME)
        self.only_me = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        for w in (
            _label("%s records your calls on this PC and writes down what was said.%s" % (APP_NAME, " Press %s to start." % shortcut if shortcut else "")),
            _label("What should it record?", bold=True, size=2),
            _label("Me and the others: the whole call. The transcript shows who said what."),
            _label("Only me: just what you say and promise. Best with a headset."),
            _label("Muting yourself in the call may not mute the recording. Others are not told that you "
                   "record, so follow the rules where you work. You can change this in Settings.", quiet=True),
        ):
            w.setFixedWidth(440)
            lay.addWidget(w)
        row = QHBoxLayout()
        row.addStretch(1)
        only, both = QPushButton("Only me"), QPushButton("Me and the others")
        both.setDefault(True)
        only.clicked.connect(lambda: (setattr(self, "only_me", True), self.accept()))
        both.clicked.connect(self.accept)
        row.addWidget(only)
        row.addWidget(both)
        lay.addSpacing(8)
        lay.addLayout(row)


class _Line(QLabel):
    """One line of the transcript. Click it, or Enter on it, to hear the call from there."""
    chosen = Signal(int)

    def __init__(self, index, text):
        super().__init__(text)
        self.index = index
        self.setWordWrap(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setContentsMargins(8, 2, 6, 2)
        self.lit(False)

    def lit(self, on):
        self.setStyleSheet("QLabel { border-left: 3px solid %s; background: %s; }"
                           % (("palette(highlight)", "palette(alternate-base)") if on else ("transparent", "transparent")))

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.chosen.emit(self.index)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.chosen.emit(self.index)
        else:
            super().keyPressEvent(e)


MARK = ("<span style='background:#ffe066; color:#000;'>", "</span>")   # AA contrast on any theme


MARK_FILL, MARK_EDGE = "#ffcc33", "#8a6500"   # a mark's yellow, and its edge on a light theme
PER_PX = 1.0   # s: while a mark is dragged, one pixel is one second


class _Mark:
    """pressed: the time in the .marks file. at: where it shows, the start of its line."""
    __slots__ = ("pressed", "at")

    def __init__(self, pressed, at):
        self.pressed, self.at = pressed, at


class _Timeline(QSlider):
    """The playing bar, with a thin yellow line where each mark is."""

    def __init__(self, win):
        super().__init__(Qt.Orientation.Horizontal)
        self.win = win

    def x_of(self, seconds):
        """Where seconds is on the bar, in its own pixels: the middle of the handle there."""
        from PySide6.QtWidgets import QStyle, QStyleOptionSlider
        opt = QStyleOptionSlider()
        self.initStyleOption(opt)
        cc, st = QStyle.ComplexControl.CC_Slider, self.style()
        groove = st.subControlRect(cc, opt, QStyle.SubControl.SC_SliderGroove, self)
        handle = st.subControlRect(cc, opt, QStyle.SubControl.SC_SliderHandle, self)
        value = max(self.minimum(), min(self.maximum(), round(seconds * 10)))
        span = max(1, groove.width() - handle.width())
        return groove.x() + handle.width() / 2 + QStyle.sliderPositionFromValue(self.minimum(), self.maximum(), value, span)

    def paintEvent(self, e):
        from PySide6.QtGui import QColor, QPainter
        super().paintEvent(e)
        if not self.win.marks:
            return
        p = QPainter(self)
        mid = self.height() // 2
        for m in self.win.marks:
            p.fillRect(round(self.x_of(m.at)) - 1, mid - 6, 2, 12, QColor(MARK_FILL))
        p.end()


class _MarkBar(QWidget):
    """A \u25bc over the timeline for each mark. Hover: its time and first words. Click: plays
    from it and chooses it, so \u2190 \u2192 move it a line. Drag: moves it, a second a pixel, from
    line start to line start, with the lens showing where it lands."""
    HIT = 9   # px either side of a \u25bc

    def __init__(self, win):
        super().__init__()
        self.win, self.sel, self.drag = win, -1, None
        self.setFixedHeight(20)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)

    def x_of(self, seconds):
        from PySide6.QtCore import QPointF
        tl = self.win.slider
        return self.mapFromGlobal(tl.mapToGlobal(QPointF(tl.x_of(seconds), 0))).x()

    def shown_at(self, k):
        return self.drag["t"] if self.drag and self.drag["k"] == k else self.win.marks[k].at

    def hit(self, x):
        near = [(abs(self.x_of(self.shown_at(k)) - x), k) for k in range(len(self.win.marks))]
        near = [n for n in near if n[0] <= self.HIT]
        return min(near)[1] if near else -1

    def tip(self, k):
        w, st = self.win, self.win._states
        m = w.marks[k]
        i = w.line_from(m.at)
        seg = w.segs[i] if i >= 0 else None
        d = w.player.duration
        return st.mark_tip(st.short_time(m.at, d), seg.speaker if seg else "", seg.text if seg else "",
                           st.short_time(m.pressed, d) if m.pressed != m.at else "")

    def paintEvent(self, e):
        from PySide6.QtCore import QPointF, QRectF
        from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        for k in range(len(self.win.marks)):
            x = self.x_of(self.shown_at(k))
            if k == self.sel or (self.drag and self.drag["k"] == k):
                back = QColor(MARK_FILL)
                back.setAlpha(90)
                p.setPen(QPen(QColor(MARK_FILL), 1))
                p.setBrush(back)
                p.drawRoundedRect(QRectF(x - 9, 0.5, 18, 19), 4, 4)
            p.setPen(QPen(QColor(MARK_EDGE), 1))
            p.setBrush(QColor(MARK_FILL))
            p.drawPolygon(QPolygonF([QPointF(x - 6, 5), QPointF(x + 6, 5), QPointF(x, 16)]))
        p.end()

    def mousePressEvent(self, e):
        from PySide6.QtWidgets import QToolTip
        k = self.hit(e.position().x()) if e.button() == Qt.MouseButton.LeftButton else -1
        if k < 0:
            return super().mousePressEvent(e)
        QToolTip.hideText()
        t = self.win.marks[k].at
        self.drag = {"k": k, "x0": e.position().x(), "t0": t, "t": t, "moved": False}
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        from PySide6.QtWidgets import QToolTip
        d, x = self.drag, e.position().x()
        if d is None:
            k = self.hit(x)
            self.setCursor(Qt.CursorShape.OpenHandCursor if k >= 0 else Qt.CursorShape.ArrowCursor)
            if k >= 0:
                QToolTip.showText(e.globalPosition().toPoint(), self.tip(k), self)
            else:
                QToolTip.hideText()
            return
        dx = x - d["x0"]
        if not d["moved"] and abs(dx) < 3:
            return
        d["moved"] = True
        t = self.win._marks.snap(d["t0"] + dx * PER_PX, self.win.segs)
        if t != d["t"] or not self.win.lens.isVisible():
            d["t"] = t
            self.win.lens.show_drag(self.win.marks[d["k"]].pressed, d["t0"], t)
            self.win.show_target(t)
            self.update()

    def mouseReleaseEvent(self, e):
        d, self.drag = self.drag, None
        if d is None:
            return super().mouseReleaseEvent(e)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.win.lens.hide()
        if d["moved"]:
            self.win.move_mark(d["k"], d["t"])
        else:
            self.win.play_mark(d["k"])

    def keyPressEvent(self, e):
        key = e.key()
        if self.sel >= 0 and key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            step = -1 if key == Qt.Key.Key_Left else 1
            self.win.move_mark(self.sel, self.win._marks.step(self.win.marks[self.sel].at, self.win.segs, step))
        elif self.sel >= 0 and key == Qt.Key.Key_Escape:
            self.sel = -1
            self.update()
            self.win.rail.update()
        else:
            super().keyPressEvent(e)


class _Rail(QWidget):
    """Beside the transcript's scrollbar: a yellow tick where each mark is in the text, as
    editors show search hits, and a shade for the part in view. Click a tick: plays from that
    mark. Anywhere else: the transcript goes there."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setFixedWidth(12)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def y_of(self, k):
        body = self.win.scroll.widget()
        row = self.win.mark_rows[k]
        return (row.y() + row.height() / 2) / max(1, body.height()) * self.height()

    def hit(self, y):
        near = [(abs(self.y_of(k) - y), k) for k in self.win.mark_rows]
        near = [n for n in near if n[0] <= 5]
        return min(near)[1] if near else -1

    def paintEvent(self, e):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QPainter
        body = self.win.scroll.widget()
        if body is None:
            return
        p = QPainter(self)
        h, total = self.height(), max(1, body.height())
        view = self.win.scroll.viewport().height()
        shade = self.palette().mid().color()
        shade.setAlpha(70)
        top = self.win.scroll.verticalScrollBar().value()
        p.fillRect(QRectF(0, top / total * h, self.width(), min(h, view / total * h)), shade)
        for k in self.win.mark_rows:
            y, big = self.y_of(k), k == self.win.markbar.sel
            p.fillRect(QRectF(1, y - (3 if big else 2), self.width() - 2, 6 if big else 4), QColor(MARK_FILL))
        p.end()

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(e)
        k = self.hit(e.position().y())
        if k >= 0:
            self.win.play_mark(k)
            return
        bar = self.win.scroll.verticalScrollBar()
        f = e.position().y() / max(1, self.height())
        bar.setValue(round(f * self.win.scroll.widget().height() - self.win.scroll.viewport().height() / 2))

    def mouseMoveEvent(self, e):
        from PySide6.QtWidgets import QToolTip
        k = self.hit(e.position().y())
        if k >= 0:
            QToolTip.showText(e.globalPosition().toPoint(), self.win.markbar.tip(k), self)
        else:
            QToolTip.hideText()


class _Lens(QWidget):
    """While a mark is dragged, over the bottom of the transcript: the call around it, a second
    a pixel (Others above, Me below, the \u25bc where it will land, a dashed line where it was
    pressed), and the lines around the one it lands on."""
    STRIP, ROW, ABOVE, BELOW = 62, 20, 6, 3

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.pressed = self.t0 = self.t = 0.0
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def show_drag(self, pressed, t0, t):
        self.pressed, self.t0, self.t = pressed, t0, t
        area = self.win.scroll.geometry()
        h = min(area.height() - 12, 20 + self.STRIP + self.ROW * (self.ABOVE + 1 + self.BELOW))
        self.setGeometry(area.x() + 8, area.bottom() - h - 6, area.width() - 16, h)
        self.raise_()
        self.show()
        self.update()

    def paintEvent(self, e):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
        w = self.win
        st, d = w._states, w.player.duration
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = self.palette()
        p.setPen(QPen(QColor(MARK_FILL), 1))
        p.setBrush(pal.window())
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 8, 8)

        strip = QRectF(10, 10, self.width() - 20, self.STRIP)
        p.fillRect(strip, pal.base())
        start = self.t0 - strip.width() / 2 * PER_PX
        x = lambda t: strip.x() + (t - start) / PER_PX
        p.save()
        p.setClipRect(strip)
        small = p.font()
        small.setPointSizeF(max(6.0, small.pointSizeF() - 2))
        p.setFont(small)
        lanes = {"Others": (strip.y() + 6, "#3b82f6"), "Me": (strip.y() + 26, "#a78bfa")}
        on = w.line_from(self.t)
        for i, s in enumerate(w.segs):
            if s.end < start or s.start > start + strip.width() * PER_PX or s.speaker not in lanes:
                continue
            top, colour = lanes[s.speaker]
            c = QColor(MARK_FILL if i == on else colour)
            p.setPen(QPen(c, 1))
            c.setAlpha(110)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(x(s.start), top, max(3.0, (s.end - s.start) / PER_PX), 14), 3, 3)
        p.setPen(pal.placeholderText().color())
        for name, (top, _) in lanes.items():
            p.drawText(QRectF(strip.x() + 4, top, 60, 14), Qt.AlignmentFlag.AlignVCenter, name)
        t = int(start // 10 + 1) * 10
        while t < start + strip.width() * PER_PX:
            big = t % 60 == 0
            p.drawLine(round(x(t)), round(strip.bottom()) - (9 if big else 5), round(x(t)), round(strip.bottom()))
            if big:
                p.drawText(QRectF(x(t) - 30, strip.bottom() - 22, 60, 12), Qt.AlignmentFlag.AlignCenter, st.short_time(t, d))
            t += 10
        p.setPen(QPen(QColor(MARK_FILL), 1, Qt.PenStyle.DashLine))
        p.drawLine(round(x(self.pressed)), round(strip.y()), round(x(self.pressed)), round(strip.bottom()))
        p.fillRect(QRectF(x(self.t) - 1, strip.y(), 2, strip.height()), QColor(MARK_FILL))
        p.restore()

        # The lines around the one it lands on: that one in a band, always in the same place.
        top = strip.bottom() + 8
        fm = QFontMetrics(p.font())
        width = self.width() - 20
        for r in range(-self.ABOVE, self.BELOW + 1):
            i = on + r
            y = top + (r + self.ABOVE) * self.ROW
            if y + self.ROW > self.height() - 4:
                break
            if not 0 <= i < len(w.segs):
                continue
            s = w.segs[i]
            band = QRectF(10, y, width, self.ROW)
            f = p.font()
            f.setBold(r == 0)
            p.setFont(f)
            if r == 0:
                back = QColor(MARK_FILL)
                back.setAlpha(70)
                p.fillRect(band, back)
                p.fillRect(QRectF(10, y, 3, self.ROW), QColor(MARK_FILL))
            p.setPen(pal.text().color() if r == 0 else pal.placeholderText().color())
            line = "%s%s  %s  %s" % ("\u2605 " if r == 0 else "   ", st.short_time(s.start, d), s.speaker, s.text)
            p.drawText(band.adjusted(8, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter, fm.elidedText(line, Qt.TextElideMode.ElideRight, width - 12))
        p.end()


def _search_box(placeholder):
    box = QLineEdit()
    box.setPlaceholderText(placeholder)
    box.setClearButtonEnabled(True)
    return box


class TranscriptWindow(QWidget):
    """The transcript to read, search and listen to. Turns of each speaker, one clickable line
    per stretch of speech; the playing line is lit and kept in view. Space plays and pauses,
    Ctrl+F searches, Enter goes to the next match. Rename and Show in folder are here too: it
    opens by itself when the transcript is done, so there is no window in between."""
    closed = Signal()

    def __init__(self, title, segs, player, can_play, open_text, transcribe_again, rename, show_folder, marks=(),
                 save_marks=lambda seconds: None, notes=None, notes_status="", save_notes=lambda n: None,
                 write_notes=lambda: None):
        """marks: the times pressed, from the .marks file. save_marks(seconds): writes them
        back after the user moved one. notes: the .notes (summary, to-dos...), or None with
        notes_status saying why (states.notes_status). save_notes(notes): after a tick.
        write_notes(): Write summary / Try again."""
        from PySide6.QtGui import QKeySequence, QShortcut
        from PySide6.QtWidgets import QScrollArea, QTabWidget, QToolButton
        from . import marks as marks_mod, notes as notes_mod, states, transcript
        super().__init__()
        self._states, self._tx, self._marks, self._notes = states, transcript, marks_mod, notes_mod
        self.segs, self.player, self.can_play = segs, player, can_play
        self.marks = [_Mark(t, marks_mod.place(t, segs)) for t in sorted(marks)]
        self.save_marks = save_marks
        self.notes, self.save_notes, self.write_notes = notes, save_notes, write_notes
        self.nstatus = (notes_status, 0, 0, "", "")
        self.tags = {}
        self.resize(560, 660)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 12)
        self.heading = _link(lambda _: rename())
        f = self.heading.font()
        f.setPointSizeF(f.pointSizeF() + 2)
        self.heading.setFont(f)
        self.heading.setWordWrap(True)
        lay.addWidget(self.heading)
        self.set_title(title)

        # Transcript | Summary, opening on the summary (mockup C, 2026-12-04).
        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        page = QWidget()
        tlay = QVBoxLayout(page)
        tlay.setContentsMargins(0, 8, 0, 0)
        self.notes_scroll = QScrollArea()
        self.notes_scroll.setWidgetResizable(True)
        self.notes_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.notes_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.tabs.addTab(page, "Transcript")
        self.tabs.addTab(self.notes_scroll, "Summary")
        lay.addWidget(self.tabs, 1)
        self._tag_lines()

        find = QHBoxLayout()
        self.box = _search_box("Search this transcript")
        self.box.textChanged.connect(lambda: self.search_timer.start())
        self.box.returnPressed.connect(lambda: self.step(-1 if QGuiApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier else 1))
        self.count = _label(quiet=True, wrap=False)
        self.prev, self.next = QToolButton(), QToolButton()
        for b, text, tip, d in ((self.prev, "\u25b2", "Previous match (Shift+Enter)", -1), (self.next, "\u25bc", "Next match (Enter)", 1)):
            b.setText(text)
            b.setToolTip(tip)
            b.setAutoRaise(True)
            b.clicked.connect(lambda _=False, d=d: self.step(d))
        self.copy_link = _link(lambda _: self.copy_text())
        self.copy_link.setText("<a href='copy'>Copy text</a>")
        self.copy_link.setToolTip("The whole transcript, to paste anywhere")
        self.copy_timer = QTimer(self, singleShot=True, interval=2500,
                                 timeout=lambda: self.copy_link.setText("<a href='copy'>Copy text</a>"))
        find.addWidget(self.box, 1)
        find.addWidget(self.count)
        find.addWidget(self.prev)
        find.addWidget(self.next)
        find.addSpacing(8)
        find.addWidget(self.copy_link)
        tlay.addLayout(find)
        self.search_timer = QTimer(self, singleShot=True, interval=150, timeout=self.search)
        QShortcut(QKeySequence.StandardKey.Find, self,
                  activated=lambda: (self.tabs.setCurrentIndex(0), self.box.setFocus(), self.box.selectAll()))

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.rail = _Rail(self)
        text = QHBoxLayout()
        text.setSpacing(2)
        text.addWidget(self.scroll, 1)
        text.addWidget(self.rail)
        tlay.addLayout(text, 1)
        self.lens = _Lens(self)
        self.lines, self.mark_rows = [], {}
        self._fill()
        self.scroll.verticalScrollBar().valueChanged.connect(self.rail.update)
        self.scroll.verticalScrollBar().rangeChanged.connect(self.rail.update)

        self.hint = _label(quiet=True)
        lay.addWidget(self.hint)
        bar = QHBoxLayout()
        self.play_button = QToolButton()
        self.play_button.setAutoRaise(True)
        self.play_button.setFixedWidth(36)
        self.play_button.clicked.connect(self.play_pause)
        self.slider = _Timeline(self)
        self.slider.setRange(0, max(1, int(player.duration * 10)))
        self.slider.sliderReleased.connect(lambda: self.player.seek(self.slider.value() / 10))
        self.markbar = _MarkBar(self)
        timeline = QVBoxLayout()
        timeline.setSpacing(0)
        timeline.addWidget(self.markbar)
        timeline.addWidget(self.slider)
        self.time = _label(wrap=False)
        bar.addWidget(self.play_button, 0, Qt.AlignmentFlag.AlignBottom)
        bar.addLayout(timeline, 1)
        bar.addWidget(self.time, 0, Qt.AlignmentFlag.AlignBottom)
        lay.addLayout(bar)
        self.markbar.setVisible(bool(self.marks))
        self.rail.setVisible(bool(self.marks))
        row = QHBoxLayout()
        text_link = _link(lambda href: {"show": show_folder, "txt": open_text, "again": transcribe_again}[href]())
        text_link.setText("<a href='show'>Show in folder</a>&nbsp; %s &nbsp;<a href='txt'>Show text file</a>&nbsp; %s "
                          "&nbsp;<a href='again'>Transcribe again</a>" % (DOT, DOT))
        row.addWidget(text_link)
        row.addStretch(1)
        close = QPushButton("Close")
        close.setAutoDefault(False)
        close.clicked.connect(self.close)
        row.addWidget(close)
        lay.addLayout(row)

        self.hits, self.hit, self.marked = [], -1, set()
        self.current = -1
        self.timer = QTimer(self, interval=100, timeout=self.follow)
        self.timer.start()
        self._fill_notes()
        self.tabs.setCurrentIndex(1)
        self.search()
        self.follow()

    # ---- the Summary tab
    def _tag_lines(self):
        """Which transcript lines a to-do or waiting-for comes from: a small tag on each."""
        self.tags = {}
        for kind, tag in (("waiting", "Waiting for"), ("todos", "To do")):
            for item in (self.notes or {}).get(kind, []):
                if self.segs:
                    self.tags[self.line_from(item["at"])] = tag

    def _line_html(self, i, html=None):
        html = _esc(self.segs[i].text) if html is None else html
        tag = self.tags.get(i)
        return html + ("&nbsp; <span style='color:#3fa66a; font-size:small'>· %s</span>" % tag if tag else "")

    def _fill_notes(self):
        """The summary, To do and Waiting for (each ticked off when done), and the topics. A time
        shows that line in the transcript and plays it. Before the notes: how far they are."""
        from PySide6.QtWidgets import QCheckBox
        body = QWidget()
        col = QVBoxLayout(body)
        col.setContentsMargins(0, 10, 0, 4)
        col.setSpacing(6)
        n, st = self.notes, self._states
        duration = self.player.duration
        go = lambda href: self.show_line(float(href[3:])) if href.startswith("at:") else (
            self.write_notes() if href == "write" else self.copy_notes())
        if n is None:
            status, part, parts, download, error = self.nstatus
            col.addWidget(_label(st.notes_status(status, part, parts, download, error), quiet=status != "failed"))
            if status in ("", "failed"):
                again = _link(go)
                again.setText("<a href='write'>%s</a>" % ("Try again" if status == "failed" else "Write summary"))
                col.addWidget(again)
        else:
            col.addWidget(_label("Summary", bold=True, quiet=True))
            summary = _label(n.get("summary", ""))
            summary.setTextFormat(Qt.TextFormat.PlainText)
            summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            col.addWidget(summary)
            for kind in ("todos", "waiting"):
                items = n.get(kind, [])
                head = _label(bold=True, quiet=True)
                col.addSpacing(10)
                col.addWidget(head)

                def show_head(head=head, kind=kind, items=items):
                    left = sum(1 for i in items if not i.get("done"))
                    head.setText(st.todo_heading(len(items), left) if kind == "todos" else st.waiting_heading(len(items)))
                show_head()
                if not items:
                    col.addWidget(_label("None found.", quiet=True))
                for k, item in enumerate(items):
                    row = QHBoxLayout()
                    box = QCheckBox()
                    words = "%s  %s" % (item["who"], item["text"])
                    box.setAccessibleName(words)
                    what = _label("<b>%s</b>&nbsp; %s" % (_esc(item["who"]), _esc(item["text"])))   # wraps; a checkbox's text would not
                    what.mousePressEvent = lambda e, box=box: box.toggle()
                    what.setStyleSheet(QUIET if item.get("done") else "")
                    box.setChecked(bool(item.get("done")))
                    box.toggled.connect(lambda on, kind=kind, k=k, show_head=show_head, what=what:
                                        (what.setStyleSheet(QUIET if on else ""), self.tick(kind, k, on, show_head)))
                    row.addWidget(box, 0, Qt.AlignmentFlag.AlignTop)
                    row.addWidget(what, 1)
                    at = _link(go)
                    at.setText("<a href='at:%s'>%s ▶</a>" % (item["at"], st.short_time(item["at"], duration)))
                    at.setToolTip("Show this line in the transcript and play it")
                    row.addWidget(at)
                    col.addLayout(row)
            if n.get("topics"):
                col.addSpacing(10)
                col.addWidget(_label("Topics", bold=True, quiet=True))
                for t in n["topics"]:
                    topic = _link(go)
                    topic.setText("<a href='at:%s'>%s</a>&nbsp; %s" % (t["at"], st.short_time(t["at"], duration), _esc(t["title"])))
                    col.addWidget(topic)
            col.addSpacing(10)
            self.copy_notes_link = _link(go)
            self.copy_notes_link.setText("<a href='copy'>Copy notes</a>")
            col.addWidget(self.copy_notes_link)
        col.addStretch(1)
        self.notes_scroll.setWidget(body)

    def tick(self, kind, k, on, show_head):
        self.notes[kind][k]["done"] = on
        show_head()
        self.save_notes(self.notes)

    def copy_notes(self):
        QGuiApplication.clipboard().setText(self._notes.text(self.windowTitle(), self.notes, self.player.duration))
        self.copy_notes_link.setText("Copied")
        QTimer.singleShot(2500, lambda: self.copy_notes_link.setText("<a href='copy'>Copy notes</a>"))

    def show_line(self, seconds):
        """From the Summary tab: the line in the transcript, playing from there."""
        self.tabs.setCurrentIndex(0)
        if self.segs:
            self.go_to(self.line_from(seconds), play=True)

    def show_notes_status(self, status, part=0, parts=0, download="", error=""):
        """How far the summary is, while there are no notes yet."""
        if self.nstatus != (status, part, parts, download, error):
            self.nstatus = (status, part, parts, download, error)
            if self.notes is None:
                self._fill_notes()

    def set_notes(self, n):
        """The notes arrived (or were written again): shown, and the lines they come from tagged."""
        self.notes = n
        self._tag_lines()
        for i, line in enumerate(self.lines):
            line.setText(self._line_html(i))
        self.marked = set()
        self.search_marks()
        self._fill_notes()

    def _fill(self):
        """The transcript's turns and lines, with a \u2605 Marked row before the line each mark
        is at. Built again when a mark moves; the scroll position stays."""
        body = QWidget()
        col = QVBoxLayout(body)
        col.setContentsMargins(0, 4, 0, 4)
        col.setSpacing(2)
        self.lines, self.mark_rows = [], {}
        speaker = None
        waiting = sorted(range(len(self.marks)), key=lambda k: self.marks[k].at)
        for i, s in enumerate(self.segs):
            while waiting and self.marks[waiting[0]].at <= s.start:
                col.addWidget(self._mark_row(waiting.pop(0)))
                speaker = None   # the speaker is named again under the mark
            if s.speaker != speaker:
                speaker = s.speaker
                head = QHBoxLayout()
                head.addWidget(_label(self._states.short_time(s.start, self.player.duration), quiet=True, wrap=False))
                head.addSpacing(8)
                head.addWidget(_label(s.speaker or "", bold=True, wrap=False))
                head.addStretch(1)
                col.addSpacing(10)
                col.addLayout(head)
            line = _Line(i, self._line_html(i))
            line.chosen.connect(self.play_line)
            col.addWidget(line)
            self.lines.append(line)
        for k in waiting:
            col.addWidget(self._mark_row(k))
        if not self.segs:
            col.addWidget(_label("No speech was found in this recording.", quiet=True))
        col.addStretch(1)
        keep = self.scroll.verticalScrollBar().value()
        self.scroll.setWidget(body)
        body.adjustSize()
        self.scroll.verticalScrollBar().setValue(keep)
        self.current = -1

    def _mark_row(self, k):
        row = _Line(-1, "\u2605 Marked")
        row.setStyleSheet("color: palette(highlight); font-weight: 600;")
        row.chosen.connect(lambda _i, k=k: self.play_mark(k))
        self.mark_rows[k] = row
        return row

    def line_from(self, seconds):
        """The first line that starts at or after seconds; the last line if none does."""
        return next((i for i, s in enumerate(self.segs) if s.start >= seconds), len(self.segs) - 1)

    def play_mark(self, k):
        """Chooses mark k (\u2190 \u2192 then move it), shows its row and plays from it."""
        self.markbar.sel = k
        self.markbar.update()
        self.rail.update()
        self.scroll.ensureWidgetVisible(self.mark_rows[k], 0, 120)
        if self.can_play():
            self.player.play(self.marks[k].at)
        self.follow()

    def move_mark(self, k, seconds):
        """The user put mark k at seconds (a line start): kept there, in the file too."""
        m = self.marks[k]
        m.at = m.pressed = seconds
        self.save_marks([x.pressed for x in self.marks])
        self._fill()
        self.search_marks()
        self.markbar.sel = k
        for w in (self.markbar, self.slider, self.rail):
            w.update()
        self.scroll.widget().layout().activate()
        self.scroll.ensureWidgetVisible(self.mark_rows[k], 0, 120)
        self.follow()

    def show_target(self, seconds):
        """While a mark is dragged: the line it would land on, lit and in view."""
        i = self.line_from(seconds)
        for j, line in enumerate(self.lines):
            line.lit(j == i)
        self.current = -1    # lit again by follow() once the drag ends
        if 0 <= i < len(self.lines):
            self.scroll.ensureWidgetVisible(self.lines[i], 0, 120)

    def copy_text(self):
        """The name, then every turn with its time, as in the .txt file."""
        QGuiApplication.clipboard().setText("%s\n\n%s" % (self.windowTitle(), self._tx.text(self.segs)))
        self.copy_link.setText("Copied")
        self.copy_timer.start()

    def set_title(self, title):
        """The name and time; again after a rename."""
        self.setWindowTitle(title)
        self.heading.setText("<span style='font-weight:600'>%s</span> &nbsp;%s&nbsp; <a href='rename'>Rename</a>" % (_esc(title), DOT))

    # ---- search
    def search(self):
        self.hits = self._tx.find(self.segs, self.box.text())
        self.search_marks()
        # The first match at or after where it is now, so typing does not jump back to the top.
        here = self.current if self.current >= 0 else 0
        self.hit = next((k for k, i in enumerate(self.hits) if i >= here), 0) if self.hits else -1
        if self.hit >= 0:
            self.scroll.ensureWidgetVisible(self.lines[self.hits[self.hit]], 0, 120)
        self.show_count()

    def search_marks(self):
        """The words found, marked in their lines; lines no longer found plain again."""
        q = self.box.text()
        for i in self.marked - set(self.hits):
            if i < len(self.lines):
                self.lines[i].setText(self._line_html(i))
        for i in self.hits:
            self.lines[i].setText(self._line_html(i, self._tx.mark(self.segs[i].text, q, *MARK)))
        self.marked = set(self.hits)

    def show_count(self):
        self.count.setText(self._states.match_count(self.hit, len(self.hits), self.box.text()))
        for b in (self.prev, self.next):
            b.setEnabled(len(self.hits) > 0)

    def step(self, direction):
        """Next or previous match: shown, and the call moves there (it keeps playing if it was)."""
        if not self.hits:
            return
        self.hit = (self.hit + direction) % len(self.hits)
        self.go_to(self.hits[self.hit])
        self.show_count()

    def go_to(self, index, play=False):
        self.scroll.ensureWidgetVisible(self.lines[index], 0, 120)
        if play and self.can_play():
            self.player.play(self.segs[index].start)
        else:
            self.player.seek(self.segs[index].start)
        self.follow()

    def find_and_play(self, query, index):
        """From Search recordings: the same words marked, at that line, playing from there."""
        self.tabs.setCurrentIndex(0)
        self.box.setText(query)
        self.search()
        if index in self.hits:
            self.hit = self.hits.index(index)
            self.show_count()
        self.go_to(index, play=True)

    # ---- playing
    def play_line(self, index):
        if not self.can_play():
            self.follow()
            return
        self.player.play(self.segs[index].start)
        self.follow()

    def play_pause(self):
        if self.player.playing:
            self.player.pause()
        elif self.can_play():
            self.player.play()
        self.follow()

    def follow(self):
        """Every 100 ms: the button, the bar, the time, and the playing line kept in view."""
        playing = self.player.playing
        self.play_button.setText("\u23f8" if playing else "\u25b6")
        self.play_button.setToolTip("Pause (Space)" if playing else "Play (Space)")
        self.hint.setText(self.player.error or self._states.player_hint(recording=not self.can_play()))
        pos = self.player.position
        if not self.slider.isSliderDown():
            self.slider.setValue(int(pos * 10))
        self.time.setText(self._states.play_time(pos, self.player.duration))
        i = self._tx.line_at(self.segs, pos) if (playing or pos > 0) else -1
        if i != self.current:
            if 0 <= self.current < len(self.lines):
                self.lines[self.current].lit(False)
            self.current = i
            if i >= 0:
                self.lines[i].lit(True)
                if playing:
                    self.scroll.ensureWidgetVisible(self.lines[i], 0, 120)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            if self.box.text():
                self.box.clear()      # first Esc clears the search, the next one closes
            else:
                self.close()
        elif e.key() == Qt.Key.Key_Space and not self.box.hasFocus():
            self.play_pause()
        else:
            super().keyPressEvent(e)

    def closeEvent(self, e):
        self.player.pause()
        self.timer.stop()
        super().closeEvent(e)
        self.closed.emit()


class SearchWindow(QWidget):
    """Search every transcript in the recordings folder. Hits are grouped by meeting, newest
    first; clicking one opens that transcript at that line and plays it."""
    chosen = Signal(str, int, str)   # wav, line index, query
    found_similar = Signal(str, object)   # query, [MeetingHits]: from the meaning thread
    MAX_LINES = 300

    def __init__(self, folder):
        from PySide6.QtWidgets import QScrollArea
        from . import states, transcript
        super().__init__()
        self._states, self._tx = states, transcript
        self.folder = folder
        self.setWindowTitle("Search recordings")
        self.resize(560, 600)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 12)
        self.box = _search_box("Search all transcripts")
        self.box.textChanged.connect(lambda: self.timer.start())
        lay.addWidget(self.box)
        self.summary = _label(quiet=True)
        lay.addWidget(self.summary)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        lay.addWidget(self.scroll, 1)
        row = QHBoxLayout()
        row.addWidget(_label("Click a line to open it and hear it", quiet=True, wrap=False))
        row.addStretch(1)
        close = QPushButton("Close")
        close.setAutoDefault(False)
        close.clicked.connect(self.close)
        row.addWidget(close)
        lay.addLayout(row)
        self.timer = QTimer(self, singleShot=True, interval=250, timeout=self.search)
        self.slow = QTimer(self, singleShot=True, interval=700, timeout=lambda: self.show_hits(looking=True))
        self.found_similar.connect(self._similar_arrived)
        self.hits, self.similar = [], []
        self.search()

    def search(self):
        """Exact matches at once; lines with the same meaning follow from the meaning thread."""
        q = self.box.text()
        self.hits, self.similar = self._tx.search_folder(self.folder, q), []
        self.show_hits()
        self.slow.stop()
        if q.strip():
            self.slow.start()
            from . import meaning
            exact = {h.wav: {i for i, _ in h.lines} for h in self.hits}
            folder = self.folder

            def look():
                try:
                    meaning.index_folder(folder)
                    found = meaning.similar(meaning.shared_model(), folder, q, exact)
                except Exception as e:   # offline the first time, or no model: exact only
                    from . import log
                    log.write("Search by meaning not available: %r" % e, "app")
                    found = []
                self.found_similar.emit(q, found)
            meaning.submit(look)

    def _similar_arrived(self, q, found):
        if q != self.box.text():
            return   # typed on since
        self.slow.stop()
        self.similar = found
        self.show_hits()

    def show_hits(self, looking=False):
        from . import naming
        q = self.box.text()
        total = sum(len(h.lines) for h in self.hits)
        more = sum(len(h.lines) for h in self.similar)
        self.summary.setText(self._states.search_summary(q, total, len(self.hits), more))
        body = QWidget()
        col = QVBoxLayout(body)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        shown = 0

        def meeting(h, mark_words):
            nonlocal shown
            name, when = naming.recording_title(h.wav)
            col.addSpacing(10)
            col.addWidget(_label("%s %s %s" % (_esc(name), DOT, when.rsplit(",", 1)[0]) if when else _esc(name), bold=True))
            for index, seg in h.lines[: self.MAX_LINES - shown]:
                text = self._tx.mark(seg.text, q, *MARK) if mark_words else _esc(seg.text)
                line = _Line(index, "<span style='%s'>%s</span>&nbsp;&nbsp;<b>%s</b>&nbsp;&nbsp;%s" % (
                    QUIET, self._states.short_time(seg.start, seg.start + 1), _esc(seg.speaker), text))
                line.chosen.connect(lambda i, wav=str(h.wav): self.chosen.emit(wav, i, self.box.text()))
                col.addWidget(line)
                shown += 1

        for h in self.hits:
            if shown >= self.MAX_LINES:
                break
            meeting(h, True)
        if shown < total:
            col.addSpacing(8)
            col.addWidget(_label("And %d more lines. Add a word to narrow it down." % (total - shown), quiet=True))
        if self.similar:
            col.addSpacing(16)
            col.addWidget(_label(self._states.SIMILAR_HEADING, bold=True, size=1))
            shown = 0
            for h in self.similar:
                meeting(h, False)
        elif looking:
            col.addSpacing(16)
            col.addWidget(_label(self._states.SIMILAR_LOOKING, quiet=True))
        col.addStretch(1)
        self.scroll.setWidget(body)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            if self.box.text():
                self.box.clear()
            else:
                self.close()
        else:
            super().keyPressEvent(e)
