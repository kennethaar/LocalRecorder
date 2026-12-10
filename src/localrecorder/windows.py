"""The screens: the panel, the recording window, Settings and the first-start question.

Layout rules from the Windows app: the same margin all round, one primary button at the bottom
right, quiet links on the row above it, no space held for hidden controls. The panel and the
recording window never take focus: the user is typing in a call."""
import sys
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QFont, QGuiApplication, QPainter
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QPlainTextEdit, QProgressBar, QPushButton, QSlider, QTextBrowser, QVBoxLayout, QWidget)

from . import APP_NAME, VERSION, devices

TITLE = "%s %s" % (APP_NAME, VERSION)   # every title bar: which version runs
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


def keep_whole(win):
    """Moves a shown window so all of it, title bar and buttons included, is on its screen's
    work area. Windows: measured as drawn (the DWM frame, in the screen's own pixels), which Qt
    knows only after the window shows: placed by Qt's guess, the recording window reached past
    the screen's edge, and a transcript window could open where Minimize was out of reach.
    Called just after it shows, and again once Windows has drawn its frame."""
    def now():
        if not win.isVisible() or win.isMinimized() or win.isMaximized():
            return
        if sys.platform == "win32":
            import ctypes
            import ctypes.wintypes as w
            u, h = ctypes.windll.user32, int(win.winId())
            r = w.RECT()
            if ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 9, ctypes.byref(r), ctypes.sizeof(r)) != 0:
                u.GetWindowRect(h, ctypes.byref(r))

            class MonitorInfo(ctypes.Structure):
                _fields_ = [("cb", w.DWORD), ("rc", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]
            mi = MonitorInfo()
            mi.cb = ctypes.sizeof(mi)
            if not u.GetMonitorInfoW(u.MonitorFromWindow(h, 2), ctypes.byref(mi)):
                return
            a = mi.work
            dx = max(a.left - r.left, min(0, a.right - r.right))
            dy = max(a.top - r.top, min(0, a.bottom - r.bottom))   # the title bar wins if it is too tall
            if dx or dy:
                at = w.RECT()
                u.GetWindowRect(h, ctypes.byref(at))
                u.SetWindowPos(h, 0, at.left + dx, at.top + dy, 0, 0, 0x0001 | 0x0004 | 0x0010)   # no size, z-order, focus
            return
        f = win.frameGeometry()
        screen = QGuiApplication.screenAt(f.center()) or QGuiApplication.primaryScreen()
        a = screen.availableGeometry()
        dx = max(a.left() - f.left(), min(0, a.right() - f.right()))
        dy = max(a.top() - f.top(), min(0, a.bottom() - f.bottom()))
        if dx or dy:
            win.move(win.x() + dx, win.y() + dy)
    now()
    QTimer.singleShot(0, now)
    QTimer.singleShot(200, now)


def to_front(win):
    """In front of the other windows, with the focus: for a window the user just asked for (a
    notification clicked, a recording opened). Windows lets only the app in front do this, and a
    click on a notification does not make the app the one in front, so the transcript opened
    behind (0.18.0); joining the input of the app in front for a moment is allowed."""
    if win.isMinimized():
        win.showNormal()
    win.raise_()
    win.activateWindow()
    if sys.platform != "win32":
        return
    import ctypes
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    h = int(win.winId())
    fg = u.GetForegroundWindow()
    if fg == h:
        return
    theirs, mine = u.GetWindowThreadProcessId(fg, None), k.GetCurrentThreadId()
    joined = bool(theirs) and theirs != mine and u.AttachThreadInput(mine, theirs, True)
    try:
        u.SetWindowPos(h, -1, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)   # topmost: over all, for now
        u.SetWindowPos(h, -2, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)   # then an ordinary window again
        u.BringWindowToTop(h)
        u.SetForegroundWindow(h)
    finally:
        if joined:
            u.AttachThreadInput(mine, theirs, False)


class Floating(QWidget):
    """A small window that stays on top and never takes focus."""
    moved = Signal(int, int)
    closed = Signal()   # hidden by its X: the app goes on in the tray

    def __init__(self, in_taskbar=False):
        """in_taskbar: where there is no tray, so it can be minimised and found again."""
        kind = Qt.WindowType.Window if in_taskbar else Qt.WindowType.Tool
        super().__init__(None, kind | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setWindowTitle(TITLE)
        self.can_close = lambda: True
        self.minimise_on_close = in_taskbar
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(14, 12, 14, 12)
        self.box.setSpacing(4)

    def keep_on_top(self, want):
        """Over other windows only while that matters (asking, recording); otherwise they may
        cover it, and the tray brings it back. Qt hides a window whose flags change, so it is
        shown again, without taking focus."""
        if bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint) == want:
            return
        shown, minimised = self.isVisible(), self.isMinimized()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, want)
        if shown:
            self.showMinimized() if minimised else self.show()

    def closeEvent(self, e):
        e.ignore()
        if not self.can_close():     # the panel while recording: always in view
            return
        if self.minimise_on_close:   # no tray to come back from
            self.showMinimized()
        else:
            self.hide()
            self.closed.emit()

    def showEvent(self, e):
        super().showEvent(e)
        if sys.platform == "win32" and (self.windowFlags() & Qt.WindowType.WindowType_Mask) == Qt.WindowType.Window:
            # Windows leaves a window that never takes focus out of the taskbar; minimised, it
            # could not be found again. WS_EX_APPWINDOW puts it there.
            import ctypes
            h, user32 = int(self.winId()), ctypes.windll.user32
            ex = user32.GetWindowLongW(h, -20)
            if not ex & 0x40000:
                user32.SetWindowLongW(h, -20, ex | 0x40000)
        keep_whole(self)

    def changeEvent(self, e):
        super().changeEvent(e)
        if getattr(self, "minimise_on_close", False) and self.isMinimized() and not self.can_close():
            QTimer.singleShot(0, self.showNormal)   # minimised while recording: back in view

    def moveEvent(self, e):
        super().moveEvent(e)
        if self.isVisible():
            self.moved.emit(self.x(), self.y())

    def _target_size(self):
        """The size adjustSize() would give, without resizing yet: activating the layout as it
        is would grow a shown window on the spot, before it can be moved."""
        from PySide6.QtWidgets import QLayout
        old = self.box.sizeConstraint()
        self.box.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self.box.activate()
        s = self.sizeHint().expandedTo(self.minimumSizeHint())
        if self.box.hasHeightForWidth():
            s.setHeight(max(s.height(), self.box.totalHeightForWidth(s.width())))
        self.box.setSizeConstraint(old)
        return s

    def _margins(self):
        """The title bar and border: known once the native window exists, before it shows."""
        from PySide6.QtCore import QMargins
        self.winId()
        return self.windowHandle().frameMargins() if self.windowHandle() else QMargins()

    def _inside(self, x, y, size):
        """Where the window's outer corner (as move() takes it) goes so all of it, title bar
        included, is on the screen it is on, at the given inner size."""
        from PySide6.QtCore import QRect
        m = self._margins()
        f = QRect(x, y, size.width() + m.left() + m.right(), size.height() + m.top() + m.bottom())
        screen = QGuiApplication.screenAt(f.center()) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry()
        dx = max(area.left() - f.left(), min(0, area.right() - f.right()))
        dy = max(area.top() - f.top(), min(0, area.bottom() - f.bottom()))
        return x + dx, y + dy

    def fit(self):
        """Takes the size its contents need. While shown, it moves and resizes in one step, so it
        is never seen reaching off the screen (the recording window grows when it transcribes)."""
        size = self._target_size()
        if not self.isVisible():
            self.resize(size)
            return
        from PySide6.QtCore import QRect
        x, y = self._inside(self.x(), self.y(), size)
        m = self._margins()
        self.setGeometry(QRect(x + m.left(), y + m.top(), size.width(), size.height()))   # the inside, not the frame
        keep_whole(self)

    def keep_on_screen(self):
        """Moves the window, title bar included, inside the screen it is on. The recording
        window opens where the panel was and is taller, so it could reach below the screen."""
        x, y = self._inside(self.x(), self.y(), self.size())
        if (x, y) != (self.x(), self.y()):
            self.move(x, y)

    def show_at(self, x=-1, y=-1):
        """Shows it at x, y, or by the clock: placed on the screen before it shows, not after."""
        self.fit()
        if x < 0 or y < 0:
            screen = QGuiApplication.primaryScreen().availableGeometry()
            x, y = screen.right() - self.width() - 24, screen.bottom() - self.height() - 24
        self.move(*self._inside(x, y, self.size()))
        self.show()
        self.keep_on_screen()
        self.raise_()

    def show_near_tray(self, gap=12):
        """Shows it in the screen's bottom right corner, by the tray, title bar included."""
        self.fit()
        m = self._margins()
        area = QGuiApplication.primaryScreen().availableGeometry()
        self.show_at(area.right() - self.width() - m.left() - m.right() - gap,
                     area.bottom() - self.height() - m.top() - m.bottom() - gap)


TODO_GREEN = "#3fa66a"   # to-dos: their tag in the transcript, their ✓ under the timeline
AMBER = "#e8a33d"     # bookmarks: the panel's button, the timeline, the scrollbar ticks
RED = "#e5534b"       # recording


def _icon(kind, colour=None):
    """The panel's and the window's small icons, drawn so they need no files: record (a dot),
    stop (a square), chat (a speech bubble), chat-done (one with a tick), bookmark (outline),
    bookmark-fill, copy, play, pause, hide, more (three dots: the ⋯ character is not in Segoe UI, and Qt
    took a fifth of a second to find it in another font, at every start)."""
    from PySide6.QtCore import QPointF, QRectF
    from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap
    from PySide6.QtWidgets import QApplication
    text = QApplication.palette().color(QPalette.ColorRole.ButtonText)
    c = QColor(colour) if colour else text
    pm = QPixmap(48, 48)
    pm.setDevicePixelRatio(2.0)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    line = QPen(c, 2)
    line.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    if kind == "record":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(RED))
        p.drawEllipse(QRectF(4, 4, 16, 16))
    elif kind == "stop":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(5, 5, 14, 14), 2, 2)
    elif kind in ("chat", "chat-done"):
        bubble = QPainterPath(QPointF(4, 5))
        for x, y in ((20, 5), (20, 16), (10, 16), (4, 20)):
            bubble.lineTo(x, y)
        bubble.closeSubpath()
        p.setPen(line)
        p.drawPath(bubble)
        if kind == "chat-done":
            tick = QPainterPath(QPointF(8.5, 10.5))
            tick.lineTo(10.5, 12.5)
            tick.lineTo(14.5, 8.5)
            p.drawPath(tick)
    elif kind in ("bookmark", "bookmark-fill"):
        mark = QPainterPath(QPointF(6, 3))
        for x, y in ((18, 3), (18, 21), (12, 17), (6, 21)):
            mark.lineTo(x, y)
        mark.closeSubpath()
        amber = QColor(colour or AMBER)
        pen = QPen(amber, 2)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        if kind == "bookmark-fill":
            p.setBrush(amber)
        p.drawPath(mark)
    elif kind == "hide":   # the window's minimise bar, as Windows draws it
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(5, 16, 14, 2), 1, 1)
    elif kind == "play":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawPolygon([QPointF(7, 4), QPointF(19, 12), QPointF(7, 20)])
    elif kind == "pause":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(6, 4, 4, 16), 1, 1)
        p.drawRoundedRect(QRectF(14, 4, 4, 16), 1, 1)
    elif kind == "more":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        for x in (6, 12, 18):
            p.drawEllipse(QPointF(x, 12), 1.8, 1.8)
    elif kind == "copy":
        p.setPen(line)
        p.drawRoundedRect(QRectF(9, 9, 12, 12), 2, 2)
        back = QPainterPath(QPointF(5, 15))
        back.lineTo(5, 5)
        back.quadTo(5, 3, 7, 3)
        back.lineTo(15, 3)
        p.drawPath(back)
    p.end()
    return QIcon(pm)


def _more_button(tip):
    """⋯: a menu of what is done less often. Drawn, not typed (see _icon), and with no menu
    arrow."""
    from PySide6.QtWidgets import QToolButton
    b = QToolButton()
    b.setText("⋯")
    b.setAccessibleName("More")
    b.setIcon(_icon("more"))
    b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
    b.setToolTip(tip)
    b.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
    b.setStyleSheet("QToolButton::menu-indicator { image: none; }")
    return b


class Panel(Floating):
    """One slim row (Panel C, 2026-12-05). Not recording: Record. Before recording: Tell others,
    then They agreed: Record, each with × to say no. Recording: the time, a meter for each side
    (or a status line in their place), Bookmark and Stop. The \u22ef button holds the app's menu
    (the tray's), so it is there with or without a tray. The shortcuts are the buttons' tooltips."""
    action = Signal()
    other = Signal()
    cancel = Signal()
    copy = Signal()   # ⧉ while asking: copy the notice
    mark = Signal()

    def __init__(self, menu=None, in_taskbar=False):
        """in_taskbar: where the desktop has no tray (GNOME without the AppIndicator
        extension), so it can be minimised and found again."""
        from PySide6.QtWidgets import QToolButton
        super().__init__(in_taskbar=in_taskbar)
        self.box.setContentsMargins(12, 8, 10, 8)
        # With a tray: no title bar and its X, but Hide, which says where the app goes (Hide A,
        # 2026-12-05). Dragged by any empty part. Without a tray it keeps its title bar.
        self.frameless = not in_taskbar
        if self.frameless:
            self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.dot = QLabel()
        self.dot.setPixmap(_icon("record").pixmap(10, 10))
        self.status = _label("Getting ready...", wrap=False)
        self.hint = _label(wrap=False)
        self.meters = QWidget()
        col = QVBoxLayout(self.meters)
        col.setContentsMargins(4, 0, 0, 0)
        col.setSpacing(2)
        self.rows = {}
        for side in ("Others", "Me"):
            line = QHBoxLayout()
            line.setSpacing(6)
            label = _label(side, quiet=True, wrap=False)
            label.setFixedWidth(46)
            bar = _bar()
            bar.setFixedSize(64, 4)
            off = _label("off", quiet=True, wrap=False)
            line.addWidget(label)
            line.addWidget(bar)
            line.addWidget(off)
            col.addLayout(line)
            self.rows[side] = (label, bar, off)
        self.rows["Me"][2].hide()
        self.bookmark = QPushButton("Bookmark")
        self.bookmark.setIcon(_icon("bookmark"))
        self.bookmark.clicked.connect(self.mark.emit)
        self.second = QPushButton("")
        self.second.clicked.connect(self.other.emit)
        self.copy_button = QToolButton()
        self.copy_button.setText("Copy")
        self.copy_button.setIcon(_icon("copy"))
        self.copy_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.copy_button.setAutoRaise(True)
        self.copy_button.clicked.connect(self.copy.emit)
        self.button = QPushButton("Record")
        self.button.setDefault(True)
        self.button.clicked.connect(self.action.emit)
        self.no = QToolButton()
        self.no.setText("×")
        self.no.setAutoRaise(True)
        self.no.setToolTip("Don't record")
        self.no.clicked.connect(self.cancel.emit)
        self.more = _more_button("Search, recordings, settings, help")
        if menu is not None:
            self.more.setMenu(menu)
        else:
            self.more.hide()
        self.hide_button = QToolButton()
        self.hide_button.setText("Hide")
        self.hide_button.setIcon(_icon("hide"))
        self.hide_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.hide_button.setAutoRaise(True)
        self.hide_button.setToolTip(_states().HIDE_TIP)
        self.hide_button.clicked.connect(self.close)
        for w in (self.dot, self.status, self.hint, self.copy_button, self.meters):
            row.addWidget(w)
        row.addStretch(1)
        row.addSpacing(12)
        for w in (self.bookmark, self.second, self.button, self.no, self.more):
            row.addWidget(w)
        self.title = None
        if self.frameless:
            # No title bar, so a title line of its own, with Hide on it (Panel C, 2026-12-05),
            # shaded across the whole width as a title bar is (paintEvent). As high as Hide, so
            # the panel keeps its size when Hide goes while recording.
            self.box.setContentsMargins(0, 0, 0, 0)
            self.box.setSpacing(0)
            title = QHBoxLayout()
            title.setContentsMargins(12, 2, 4, 2)
            self.title_label = _label(TITLE, quiet=True, wrap=False)
            title.addWidget(self.title_label)
            title.addStretch(1)
            title.addWidget(self.hide_button)
            self.title = QWidget()
            self.title.setLayout(title)
            self.title.setMinimumHeight(self.hide_button.sizeHint().height() + 4)
            self.box.addWidget(self.title)
            row.setContentsMargins(12, 8, 10, 8)
        else:
            row.addWidget(self.hide_button)
        self.box.addLayout(row)
        self.on, self.only_me, self.marks = False, False, 0
        self.keys = ("", "")
        self.view = None
        self.set_recording(False)
        self.show_lines(_states().panel_lines("Ready"))

    def show_lines(self, v):
        """One state of the panel, from states.panel_lines or recording_lines."""
        if v == self.view:
            return
        self.view = v
        self.status.setText(v.status)
        self.status.setStyleSheet("font-weight: 600;" if self.on else QUIET)
        self.hint.setText(v.hint)
        self.hint.setVisible(bool(v.hint))
        self.copy_button.setVisible(v.copy)
        self.meters.setVisible(self.on and not v.hint)
        self.bookmark.setVisible(self.on and v.bookmark)
        self.second.setText(v.second)
        self.second.setVisible(bool(v.second))
        self.button.setText(v.primary)
        self.button.setIcon(_icon("record" if v.primary.endswith("Record") else "stop"))
        self.no.setVisible(v.cancel)
        self.hide_button.setVisible(self.frameless and not self.on)   # never hidden while recording
        self.keep_on_top(self.on or v.cancel)   # idle, other windows may cover it
        self._tips()
        self.fit()

    def set_lines(self, status, hint=""):
        """A message in the panel: Discarding..., Discarded, or what needs the user."""
        from dataclasses import replace
        self.show_lines(replace(self.view, status=status, hint=hint))

    def set_buttons(self, primary, second=""):
        from dataclasses import replace
        self.show_lines(replace(self.view, primary=primary, second=second))

    def set_recording(self, on, only_me=False):
        self.on, self.only_me = on, only_me
        self.dot.setVisible(on)
        self.rows["Others"][1].setVisible(not only_me)
        self.rows["Others"][2].setVisible(only_me)
        self.rows["Others"][0].setToolTip("Not recorded" if only_me else "Your speakers")
        self.rows["Me"][0].setToolTip("Your microphone")
        if on:
            self.marks = 0
            self.bookmark.setText(_states().bookmark_button(0))
        if self.view is not None:
            v, self.view = self.view, None
            self.show_lines(v)

    def set_note_tip(self, text):
        """⧉'s tooltip: the notice it copies, in the language suggested."""
        self.note_tip = text
        self._tips()

    def set_marks(self, count):
        self.marks = count
        self.bookmark.setText(_states().bookmark_button(count))
        self.fit()

    def set_keys(self, record, mark):
        """The shortcuts, as tooltips: "" where there is none."""
        if (record, mark) != self.keys:
            self.keys = (record, mark)
            self._tips()

    def _tips(self):
        note = getattr(self, "note_tip", "")
        self.copy_button.setToolTip(_states().COPY_TIP + (":\n" + note if note else ""))
        self.button.setToolTip(self.keys[0])
        self.bookmark.setToolTip(self.keys[1])

    def set_levels(self, others, me):
        self.rows["Others"][1].setValue(others)
        self.rows["Me"][1].setValue(me)

    def mousePressEvent(self, e):
        if self.frameless and e.button() == Qt.MouseButton.LeftButton and self.windowHandle():
            self.windowHandle().startSystemMove()   # no title bar: dragged by any empty part
        else:
            super().mousePressEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.frameless:   # no title bar: a thin edge, so it does not melt into what is behind
            p = QPainter(self)
            bg = self.palette().window().color()   # the title line: a shade off, as a title bar
            shade = bg.lighter(160) if bg.lightness() < 128 else bg.darker(108)
            p.fillRect(0, 0, self.width(), self.title.geometry().bottom() + 1, shade)
            p.setPen(self.palette().mid().color())
            p.drawRect(self.rect().adjusted(0, 0, -1, -1))
            p.end()


class Hidden(Floating):
    """For a few seconds after the panel is hidden, by the clock: where the app went."""

    def __init__(self):
        super().__init__()
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.note = _label(_states().HIDDEN_NOTE, wrap=False)
        self.box.addWidget(self.note)
        self.timer = QTimer(self, singleShot=True, interval=3500, timeout=self.hide)

    def show_near_tray(self, gap=12):
        super().show_near_tray(gap)
        self.timer.start()

    def mousePressEvent(self, e):
        self.hide()

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setPen(self.palette().mid().color())
        p.drawRect(self.rect().adjusted(0, 0, -1, -1))
        p.end()


def _states():
    from . import states
    return states


def _esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


class Notice(Floating):
    """One recording and its transcript: Recording saved, Waiting, Transcribing, Transcript
    ready or Transcription failed. Closing it hides it; transcribing goes on. It is in the
    taskbar with a minimise button, so it can be put away and found again while it works."""
    primary = Signal()
    rename = Signal()
    mine = Signal()   # Your notes

    def __init__(self):
        super().__init__(in_taskbar=True)
        self.minimise_on_close = False   # × hides it, as before
        W = Qt.WindowType
        self.setWindowFlags(W.Window | W.CustomizeWindowHint | W.WindowTitleHint | W.WindowMinimizeButtonHint
                            | W.WindowCloseButtonHint | W.WindowDoesNotAcceptFocus)   # on top: keep_on_top
        # Qt would grow it in place as lines show, reaching below the screen for a moment;
        # show_view ends in fit(), which moves and resizes in one step.
        from PySide6.QtWidgets import QLayout
        self.box.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self.box.setContentsMargins(16, 14, 16, 14)
        self.heading = _label(bold=True, size=2)
        self.name = _link(lambda _: self.rename.emit())
        self.when = _label(quiet=True)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(8)
        self.line = _label()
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
        row = QHBoxLayout()
        # Your notes (mockup A, 2026-12-09): after Stop, before the summary.
        self.mine_link = _link(lambda _: self.mine.emit())
        row.addWidget(self.mine_link)
        row.addStretch(1)
        row.addWidget(self.button)
        self.box.addSpacing(6)
        self.box.addLayout(row)

    def show_view(self, heading, name, when, can_rename, primary, line="", percent=None, mine=""):
        """mine: the Your notes link's words; "" hides it."""
        self.mine_link.setText("<a href='mine'>%s</a>" % _esc(mine))
        self.mine_link.setVisible(bool(mine))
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
        self.button.setText(primary)
        self.fit()


class TextDialog(QDialog):
    """A box of text with Save: Names and words (mockup B) and Your notes (mockup A),
    2026-12-09. note(text): a quiet line under it, updated as the user types ("" hides it)."""

    def __init__(self, parent, title, tip, text, note=lambda text: ""):
        super().__init__(parent)
        self.setWindowTitle(title)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.addWidget(_label(tip))
        self.text = QPlainTextEdit(text)
        lay.addWidget(self.text)
        self.note = _label(quiet=True)
        lay.addWidget(self.note)

        def show_note():
            self.note.setText(note(self.text.toPlainText()))
            self.note.setVisible(bool(self.note.text()))
        self.text.textChanged.connect(show_note)
        show_note()
        row = QHBoxLayout()
        row.addStretch(1)
        save, cancel = QPushButton("Save"), QPushButton("Cancel")
        save.setDefault(True)
        save.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        row.addWidget(save)
        row.addWidget(cancel)
        lay.addLayout(row)
        self.resize(380, 420)


class SettingsDialog(QDialog):
    """Where recordings go, the shortcut, who is recorded and from which devices, and the
    meetings' language. A test bar beside each device."""
    open_log = Signal()
    copy_report = Signal()
    restart = Signal()
    change_shortcut = Signal()
    open_folder = Signal(str)
    write_note = Signal(str)   # a language: the local AI writes the note in it
    uninstall = Signal()

    def __init__(self, s, recording=False, keys_work=True, system_lang="en", speakers=(), mics=(), meter=None):
        """keys_work: False when the shortcut could not be set up (Windows: another app holds it).
        speakers, mics: (id, name) of each device, as the engine lists them; meter(kind, id): a
        test bar's source, measured in the engine. This process never opens a sound device."""
        super().__init__()
        self.make_meter = meter
        self.setWindowTitle(TITLE)
        self.s = s
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.addWidget(_label("Save recordings in"))
        row = QHBoxLayout()
        self.folder = QLineEdit(s.folder)
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        show = QPushButton("Open")
        show.setAutoDefault(False)
        show.clicked.connect(lambda: self.open_folder.emit(self.folder.text().strip()))
        row.addWidget(self.folder, 1)
        row.addWidget(browse)
        row.addWidget(show)
        lay.addLayout(row)

        from . import shortcut
        if shortcut.available() and keys_work:   # offered only where it works
            row = QHBoxLayout()
            row.addWidget(_label("Shortcut to start and stop", wrap=False))
            row.addStretch(1)
            self.shortcut = _label(s.shortcut, bold=True, wrap=False)
            row.addWidget(self.shortcut)
            if shortcut.changeable():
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
            others, self._speaker_items(speakers), s.speakers, s.speakers_name, "Play a sound to test it")
        lay.addWidget(self.others)
        lay.addWidget(_label("Me %s your microphone" % DOT))
        self.mics, self.mic_bar, self.mic_hint = self._device_row(
            lay, self._mic_items(mics), s.microphone, s.microphone_name, "Talk to test it")


        # What the app does by itself. Only choices that work on this system are shown.
        from . import detect
        self.detect = self.autostart = None
        if detect.available() or detect.autostart_supported():
            lay.addSpacing(12)
            lay.addWidget(_label("Automatic"))
        if detect.available():
            self.detect = QCheckBox("Ask to record when a call starts")
            self.detect.setChecked(s.detect)
            lay.addWidget(self.detect)
            apps = _label("Teams, Zoom, or a call in Chrome or Firefox", quiet=True)
            apps.setContentsMargins(24, 0, 0, 0)
            lay.addWidget(apps)
        if detect.autostart_supported():
            self.autostart = QCheckBox("Start with the computer")
            self.autostart.setChecked(detect.autostart_on())
            lay.addWidget(self.autostart)

        # Speed or memory (2026-12-06): off, the models leave memory after each job.
        lay.addSpacing(12)
        lay.addWidget(_label("Speed"))
        self.keep_models = QCheckBox(_states().KEEP_AI[0])
        self.keep_models.setChecked(s.keep_models)
        lay.addWidget(self.keep_models)
        cost = _label(_states().KEEP_AI[1], quiet=True)
        cost.setContentsMargins(24, 0, 0, 0)
        lay.addWidget(cost)

        # Names and words (mockup B, 2026-12-09): how many, and a box to change them.
        lay.addSpacing(12)
        row = QHBoxLayout()
        row.addWidget(_label(_states().WORDS, wrap=False))
        row.addStretch(1)
        self.words_count = _label(wrap=False)
        row.addWidget(self.words_count)
        edit = QPushButton("Edit...")
        edit.setAutoDefault(False)
        edit.clicked.connect(self._edit_words)
        row.addWidget(edit)
        lay.addLayout(row)
        self.words_note = _label(quiet=True)
        lay.addWidget(self.words_note)
        self.words_box = None
        self._show_words()
        self._voices(lay)

        self._announcement(lay, system_lang)

        lay.addSpacing(12)
        lay.addWidget(_label("If something goes wrong", quiet=True))
        row = QHBoxLayout()
        for text, sig in (("Open log file", self.open_log), ("Copy for a bug report", self.copy_report),
                          ("Restart the app", self.restart)):
            b = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(sig.emit)
            row.addWidget(b)
            if sig is self.copy_report:
                b.setToolTip("The log without names, paths or words from your calls")
                b.clicked.connect(lambda _=False, b=b: (b.setText("Copied"),
                                                        QTimer.singleShot(2500, lambda: b.setText("Copy for a bug report"))))
        row.addStretch(1)
        lay.addLayout(row)

        if not recording:   # Settings B, 2026-12-05: its own last section; not while recording
            lay.addSpacing(12)
            lay.addWidget(_label("Remove the app", quiet=True))
            row = QHBoxLayout()
            b = QPushButton("Uninstall...")
            b.setAutoDefault(False)
            b.clicked.connect(self.uninstall.emit)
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

    def _show_words(self):
        from . import words
        n = len(words.load())
        self.words_count.setText(str(n) if n else "")
        self.words_note.setText(words.note())
        self.words_note.setVisible(bool(self.words_note.text()))

    def _edit_words(self):
        """Its Save saves the list at once: the transcriber and the summary read the file."""
        from . import words
        box = self.words_box = TextDialog(self, _states().WORDS, _states().WORDS_TIP, "\n".join(words.load()))
        box.accepted.connect(lambda: (words.save(box.text.toPlainText()), self._show_words()))
        box.open()

    def _voices(self, lay):
        """Voices (mockup B, 2026-12-10): each name the user gave a voice, with Forget. Forgotten
        on Save, as the rest of Settings."""
        from PySide6.QtWidgets import QFrame, QScrollArea
        from . import voices
        st = _states()
        self.forgotten = []
        lay.addSpacing(12)
        lay.addWidget(_label(st.VOICES))
        known = voices.names()
        self.voices_none = _label(st.VOICES_NONE, quiet=True)
        self.voices_none.setVisible(not known)
        lay.addWidget(self.voices_none)
        if not known:
            return
        body = QWidget()
        rows = QVBoxLayout(body)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(2)
        for name in known:
            holder = QWidget()
            row = QHBoxLayout(holder)
            row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(_label(name, wrap=False))
            row.addStretch(1)
            forget = QPushButton(st.FORGET)
            forget.setAutoDefault(False)
            forget.clicked.connect(lambda _=False, n=name, h=holder: self._forget(n, h, len(known)))
            row.addWidget(forget)
            rows.addWidget(holder)
        if len(known) <= 4:
            lay.addWidget(body)
            return
        area = QScrollArea()   # a long list scrolls; Settings stays its size
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(body)
        area.setFixedHeight(body.sizeHint().height() * 4 // len(known) + 4)
        lay.addWidget(area)

    def _forget(self, name, holder, count):
        self.forgotten.append(name)
        holder.hide()
        self.voices_none.setVisible(len(self.forgotten) == count)

    def _announcement(self, lay, system_lang):
        """The notice Copy notice copies, per language (Announce 1, 2026-12-05)."""
        from . import announce, notes
        lay.addSpacing(12)
        lay.addWidget(_label("Announcement"))
        row = QHBoxLayout()
        row.addWidget(_label("Language", wrap=False))
        self.note_lang = QComboBox()
        self.notes = {}
        for lang in announce.languages(system_lang):
            self.note_lang.addItem(announce.name(lang), lang)
            self.notes[lang] = announce.note(lang) or ""
        row.addWidget(self.note_lang)
        row.addStretch(1)
        self.write = QPushButton("Write it with local AI")
        self.write.setAutoDefault(False)
        self.write.setToolTip("Translates the English notice on this PC")
        self.write.clicked.connect(lambda: self.write_note.emit(self.note_lang.currentData()))
        self.can_write = notes.LLAMA_ASSET is not None   # offered only where the local AI runs
        row.addWidget(self.write)
        lay.addLayout(row)
        self.note = QPlainTextEdit()
        self.note.setFixedHeight(self.note.fontMetrics().lineSpacing() * 4 + 12)
        lay.addWidget(self.note)
        row = QHBoxLayout()
        self.reset = QPushButton("Reset to default")
        self.reset.setAutoDefault(False)
        self.reset.clicked.connect(lambda: self.note.setPlainText(announce.builtin(self.shown_lang) or ""))
        row.addWidget(self.reset)
        row.addStretch(1)
        lay.addLayout(row)
        self.shown_lang = None
        self.note_lang.currentIndexChanged.connect(self._show_note)
        self._show_note()

    def _show_note(self):
        if self.shown_lang is not None:
            self.notes[self.shown_lang] = self.note.toPlainText()
        lang = self.shown_lang = self.note_lang.currentData()
        self.note.setPlainText(self.notes.get(lang, ""))
        from . import announce
        built_in = announce.builtin(lang) is not None
        self.note.setPlaceholderText("" if built_in else "None yet: the English notice is copied")
        self.write.setVisible(self.can_write and not built_in)
        self.reset.setVisible(built_in)

    def set_note(self, lang, text):
        """The local AI wrote the note in lang."""
        self.notes[lang] = text
        if lang == self.shown_lang:
            self.note.setPlainText(text)
        self.writing(lang, False)

    def writing(self, lang, busy, detail=""):
        """Write it with local AI: Writing... while the local AI works."""
        self.write.setEnabled(not busy)
        self.write.setText((detail or "Writing...") if busy else "Write it with local AI")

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

    @staticmethod
    def _speaker_items(speakers):
        return [devices.Device("", "All speakers and headsets")] + [devices.Device(i, n) for i, n in speakers]

    @staticmethod
    def _mic_items(mics):
        return [devices.Device("", "System default")] + [devices.Device(i, n) for i, n in mics]

    def devices_changed(self, speakers, mics):
        """The engine's fresh list: the same choice stays chosen."""
        for combo, items, kind in ((self.speakers, self._speaker_items(speakers), "speaker"),
                                   (self.mics, self._mic_items(mics), "mic")):
            chosen, name = combo.currentData(), combo.currentText().removesuffix(" (not connected)")
            if [combo.itemData(i) for i in range(combo.count())] == [d.id for d in items] + \
                    ([chosen] if chosen and chosen not in [d.id for d in items] else []):
                continue
            combo.blockSignals(True)
            combo.clear()
            if chosen and chosen not in [d.id for d in items]:
                items.append(devices.Device(chosen, name + " (not connected)"))
            for d in items:
                combo.addItem(d.name, d.id)
            combo.setCurrentIndex(max(0, combo.findData(chosen)))
            combo.blockSignals(False)
            if kind in self.meters:
                self._meter(kind)

    def _meter(self, kind):
        old = self.meters.pop(kind, None)
        if old:
            old.close()
        if self.make_meter is None:
            return
        combo = self.mics if kind == "mic" else self.speakers
        self.meters[kind] = self.make_meter(kind, combo.currentData() or "")

    def _levels(self):
        for kind, bar in (("mic", self.mic_bar), ("speaker", self.spk_bar)):
            m = self.meters.get(kind)
            bar.setValue(m.take() if m else 0)

    def _browse(self):
        d = QFileDialog.getExistingDirectory(self, "Save recordings in", self.folder.text())
        if d:
            self.folder.setText(d)

    def showEvent(self, e):
        super().showEvent(e)
        keep_whole(self)   # tall: on a small screen Save could be out of reach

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
        s.keep_models = self.keep_models.isChecked()
        from . import announce
        self.notes[self.shown_lang] = self.note.toPlainText()
        for lang, text in self.notes.items():
            if text.strip() != (announce.note(lang) or ""):
                announce.set_note(lang, text)
        from . import voices
        for name in self.forgotten:
            voices.forget(name)
        return s


class Welcome(QDialog):
    """First start: what it does, and the one question that matters, Only me or everyone."""

    def __init__(self, shortcut):
        super().__init__()
        self.setWindowTitle(TITLE)
        self.only_me = False
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        for w in (
            _label("Your calls, summarized and written down. On your PC only.%s"
                   % (" Press %s to start." % shortcut if shortcut else "")),
            _label("What should it record?", bold=True, size=2),
            _label("Me and the others: the whole call. The transcript shows who said what."),
            _label("Only me: just what you say and promise. Best with a headset."),
            _label("Muting yourself in the call may not mute the recording. You can change this in Settings.",
                   quiet=True),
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


class UninstallDialog(QDialog):
    """Uninstall: one choice (the models, which another app may share), and the recordings stay.
    trash: "Recycle Bin" or "Trash"; models_size: "" when no models are on this PC."""

    def __init__(self, trash, models_size, folder):
        super().__init__()
        self.setWindowTitle(TITLE)
        t = _states().uninstall_lines(trash, models_size, folder)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.addWidget(_label(t["title"], bold=True, size=2))
        lay.addWidget(_label(t["what"]))
        self.models = None
        if t["models"]:
            self.models = QCheckBox(t["models"])
            self.models.setChecked(True)
            lay.addWidget(self.models)
        lay.addSpacing(8)
        lay.addWidget(_label(t["stays"], quiet=True))
        row = QHBoxLayout()
        row.addStretch(1)
        cancel, go = QPushButton("Cancel"), QPushButton(t["go"])
        cancel.setDefault(True)   # Enter does not uninstall
        cancel.clicked.connect(self.reject)
        go.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(go)
        lay.addSpacing(8)
        lay.addLayout(row)
        self.setFixedWidth(460)

    def with_models(self) -> bool:
        return bool(self.models and self.models.isChecked())


class _Line(QLabel):
    """One line of the transcript. Click it, or Enter on it, to hear the call from there."""
    chosen = Signal(int)

    def __init__(self, index, text):
        super().__init__(text)
        self.index = index
        self.setWordWrap(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setContentsMargins(11, 2, 6, 2)
        self.on = False

    def lit(self, on):
        """The playing line: a band and a bar on its left. Painted, not a style sheet: a style
        sheet on each of a long call's thousand lines made the window take seconds to open."""
        if on != self.on:
            self.on = on
            self.update()

    def paintEvent(self, e):
        if self.on:
            from PySide6.QtGui import QPainter
            p = QPainter(self)
            pal = self.palette()
            p.fillRect(self.rect(), pal.alternateBase())
            p.fillRect(0, 0, 3, self.height(), pal.highlight())
            p.end()
        super().paintEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.chosen.emit(self.index)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.chosen.emit(self.index)
        else:
            super().keyPressEvent(e)


MARK = ("<span style='background:#ffe066; color:#000;'>", "</span>")   # AA contrast on any theme


MARK_FILL, MARK_EDGE = AMBER, "#8a5a00"   # a bookmark's amber, and its edge on a light theme
PER_PX = 1.0   # s: while a mark is dragged, one pixel is one second


class _Mark:
    """pressed: the time in the .marks file. at: where it shows, the start of its line."""
    __slots__ = ("pressed", "at")

    def __init__(self, pressed, at):
        self.pressed, self.at = pressed, at


class _Timeline(QSlider):
    """The playing bar, with a thin amber line where each bookmark is."""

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
    """A bookmark over the timeline for each one. Hover: its time and first words. Click: plays
    from it and chooses it, so \u2190 \u2192 move it a line. Drag: moves it, a second a pixel, from
    line start to line start, with the lens showing where it lands. Along its foot, an amber band
    for each highlight: hover says its name, click plays it, drag an end to move that end to
    another line's start or end."""
    HIT = 9   # px either side of a \u25bc
    BAND = 6  # px: a highlight's band, at the foot

    def __init__(self, win):
        super().__init__()
        self.win, self.sel, self.drag, self.edge = win, -1, None, None
        self.setFixedHeight(26)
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

    def band(self, y):
        return y >= self.height() - self.BAND - 3

    def edge_at(self, x):
        """(highlight, "from" or "to") whose end is under x, or None."""
        near = [(abs(self.x_of(h[side]) - x), k, side) for k, h in enumerate(self.win.highlights) for side in ("from", "to")]
        near = [n for n in near if n[0] <= 5]
        return min(near)[1:] if near else None

    def highlight_at(self, x):
        return next((k for k, h in enumerate(self.win.highlights) if self.x_of(h["from"]) <= x <= self.x_of(h["to"])), -1)

    def highlight_tip(self, k):
        h, st, d = self.win.highlights[k], self.win._states, self.win.player.duration
        return st.highlight_tip(st.short_time(h["from"], d), st.short_time(h["to"], d), h["title"])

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
        foot = self.height() - self.BAND - 1
        for k, h in enumerate(self.win.highlights):
            start, end = h["from"], h["to"]
            if self.edge and self.edge["k"] == k:
                start, end = (self.edge["t"], end) if self.edge["side"] == "from" else (start, self.edge["t"])
            x0, x1 = self.x_of(start), self.x_of(end)
            back = QColor(MARK_FILL)
            back.setAlpha(150)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(back)
            p.drawRoundedRect(QRectF(x0, foot, max(3.0, x1 - x0), self.BAND), 2, 2)
            p.setBrush(QColor(MARK_EDGE))
            for x in (x0, x1):
                p.drawRect(QRectF(x - 1, foot - 1, 2, self.BAND + 2))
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
            p.drawPolygon(QPolygonF([QPointF(x - 5, 2), QPointF(x + 5, 2), QPointF(x + 5, 18),
                                     QPointF(x, 14), QPointF(x - 5, 18)]))
        p.end()

    def mousePressEvent(self, e):
        from PySide6.QtWidgets import QToolTip
        x, left = e.position().x(), e.button() == Qt.MouseButton.LeftButton
        if left and self.band(e.position().y()):
            end = self.edge_at(x)
            if end is not None:
                k, side = end
                t = self.win.highlights[k][side]
                self.edge = {"k": k, "side": side, "x0": x, "t0": t, "t": t, "moved": False}
                self.setCursor(Qt.CursorShape.SizeHorCursor)
                return
            k = self.highlight_at(x)
            if k >= 0:
                self.win.play_highlight(k)
                return
        k = self.hit(x) if left else -1
        if k < 0:
            return super().mousePressEvent(e)
        QToolTip.hideText()
        t = self.win.marks[k].at
        self.drag = {"k": k, "x0": e.position().x(), "t0": t, "t": t, "moved": False}
        self.setCursor(Qt.CursorShape.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        from PySide6.QtWidgets import QToolTip
        d, x = self.drag, e.position().x()
        g = self.edge
        if g is not None:
            dx = x - g["x0"]
            if not g["moved"] and abs(dx) < 3:
                return
            g["moved"] = True
            marks, segs, h = self.win._marks, self.win.segs, self.win.highlights[g["k"]]
            if g["side"] == "from":
                t = min(marks.snap(g["t0"] + dx * PER_PX, segs), h["to"])
            else:
                t = max(marks.snap_end(g["t0"] + dx * PER_PX, segs), h["from"])
            if t != g["t"]:
                g["t"] = t
                self.win.show_target(t)
                self.update()
            return
        if d is None and self.band(e.position().y()) and (self.edge_at(x) is not None or self.highlight_at(x) >= 0):
            end = self.edge_at(x)
            self.setCursor(Qt.CursorShape.SizeHorCursor if end is not None else Qt.CursorShape.PointingHandCursor)
            QToolTip.showText(e.globalPosition().toPoint(), self.highlight_tip(end[0] if end else self.highlight_at(x)), self)
            return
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
        g, self.edge = self.edge, None
        if g is not None:
            self.setCursor(Qt.CursorShape.SizeHorCursor)
            if g["moved"]:
                self.win.move_highlight(g["k"], g["side"], g["t"])
            else:
                self.win.play_highlight(g["k"])
            return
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


class _TodoBar(QWidget):
    """Under the timeline: a green ✓ where each to-do was said and a ⧗ for each waiting-for,
    faint once ticked off. Hover: what it is. Click: its line in the transcript, playing from
    there (Todo B and Waiting A, 2026-12-05)."""
    SIGN = {"todos": "✓", "waiting": "⧗"}
    HIT = 7

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setFixedHeight(14)
        self.setMouseTracking(True)

    def items(self):
        """The to-dos, then the waiting-fors, each with its kind."""
        n = self.win.notes or {}
        return [dict(t, kind=kind) for kind in ("todos", "waiting") for t in n.get(kind, [])]

    def x_of(self, seconds):
        from PySide6.QtCore import QPointF
        tl = self.win.slider
        return self.mapFromGlobal(tl.mapToGlobal(QPointF(tl.x_of(seconds), 0))).x()

    def hit(self, x):
        near = [(abs(self.x_of(t["at"]) - x), k) for k, t in enumerate(self.items())]
        near = [n for n in near if n[0] <= self.HIT]
        return min(near)[1] if near else -1

    def tip(self, k):
        t, st = self.items()[k], self.win._states
        return st.todo_tip(st.short_time(t["at"], self.win.player.duration), t["who"], t["text"], bool(t.get("done")),
                           t["kind"] == "waiting")

    def paintEvent(self, e):
        from PySide6.QtGui import QColor, QPainter
        p = QPainter(self)
        f = p.font()
        f.setPixelSize(12)
        f.setBold(True)
        p.setFont(f)
        for t in self.items():
            c = QColor(TODO_GREEN)
            c.setAlpha(90 if t.get("done") else 255)
            p.setPen(c)
            x = round(self.x_of(t["at"]))
            p.drawText(x - 7, 0, 14, self.height(), Qt.AlignmentFlag.AlignCenter, self.SIGN[t["kind"]])
        p.end()

    def mouseMoveEvent(self, e):
        from PySide6.QtWidgets import QToolTip
        k = self.hit(e.position().x())
        self.setCursor(Qt.CursorShape.PointingHandCursor if k >= 0 else Qt.CursorShape.ArrowCursor)
        if k >= 0:
            QToolTip.showText(e.globalPosition().toPoint(), self.tip(k), self)
        else:
            QToolTip.hideText()

    def mouseReleaseEvent(self, e):
        k = self.hit(e.position().x()) if e.button() == Qt.MouseButton.LeftButton else -1
        if k >= 0:
            self.win.show_line(self.items()[k]["at"])
        else:
            super().mouseReleaseEvent(e)


class _Rail(QWidget):
    """Beside the transcript's scrollbar: an amber tick where each mark is in the text, as
    editors show search hits, and a shade for the part in view. Click a tick: plays from that
    mark. Anywhere else: the transcript goes there."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setFixedWidth(12)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def total(self):
        return max(1.0, self.win.scroll.document().size().height())

    def y_of(self, k):
        text = self.win.scroll
        return text.rect_of(text.mark_block[k]).center().y() / self.total() * self.height()

    def hit(self, y):
        near = [(abs(self.y_of(k) - y), k) for k in self.win.scroll.mark_block]
        near = [n for n in near if n[0] <= 5]
        return min(near)[1] if near else -1

    def paintEvent(self, e):
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor, QPainter
        p = QPainter(self)
        h, total = self.height(), self.total()
        view = self.win.scroll.viewport().height()
        shade = self.palette().mid().color()
        shade.setAlpha(70)
        top = self.win.scroll.verticalScrollBar().value()
        p.fillRect(QRectF(0, top / total * h, self.width(), min(h, view / total * h)), shade)
        for k in self.win.scroll.mark_block:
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
        bar.setValue(round(f * self.total() - self.win.scroll.viewport().height() / 2))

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
        from PySide6.QtCore import QPoint, QRect
        area = QRect(self.win.scroll.mapTo(self.win, QPoint(0, 0)), self.win.scroll.size())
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
            if s.end < start or s.start > start + strip.width() * PER_PX or not s.speaker:
                continue
            top, colour = lanes["Me" if s.speaker == "Me" else "Others"]   # a named voice is Others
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
            if r == 0:   # a small bookmark where it lands
                p.drawPixmap(16, round(y + (self.ROW - 12) / 2), _icon("bookmark-fill").pixmap(12, 12))
            line = "%s  %s  %s" % (st.short_time(s.start, d), st.voice_label(s.speaker), s.text)
            p.drawText(band.adjusted(24, 0, -4, 0), Qt.AlignmentFlag.AlignVCenter, fm.elidedText(line, Qt.TextElideMode.ElideRight, width - 28))
        p.end()


class _Text(QTextBrowser):
    """The transcript as one document: a heading per turn, a paragraph per line, a Bookmark row
    before the line each bookmark is at. One document lays out a 2-hour call in a twentieth of
    a second; a label per line took seconds. Click a line (or Enter on it) to hear the call
    from there, Space plays and pauses; text can still be selected and copied."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.kinds = []          # per block: ("head"|"line"|"mark"|"none", index)
        self.line_block, self.mark_block = {}, {}
        self.hl_lines = set()    # lines in a highlight: shaded amber
        self.lit_line = -1
        self.pressed_at = None
        self.setOpenLinks(False)
        self.setFrameShape(QTextBrowser.Shape.NoFrame)
        self.setMouseTracking(True)
        pal = self.palette()
        pal.setColor(pal.ColorRole.Base, pal.color(pal.ColorRole.Window))
        self.setPalette(pal)

    def loadResource(self, kind, name):
        if name == QUrl("bookmark"):
            return _icon("bookmark-fill").pixmap(14, 14).toImage()
        return super().loadResource(kind, name)

    def set_blocks(self, html, kinds):
        """The whole text again; where it was scrolled to stays."""
        keep = self.verticalScrollBar().value()
        self.setHtml(html)
        self.kinds = kinds
        self.line_block = {i: n for n, (k, i) in enumerate(kinds) if k == "line"}
        self.mark_block = {i: n for n, (k, i) in enumerate(kinds) if k == "mark"}
        self.verticalScrollBar().setValue(keep)

    def texts(self):
        """Each paragraph's words, as the user reads them."""
        doc, out = self.document(), []
        for n in range(doc.blockCount()):
            out.append(doc.findBlockByNumber(n).text().replace("￼", "").strip())
        return out

    def rect_of(self, n):
        """Block n's place in the document."""
        doc = self.document()
        return doc.documentLayout().blockBoundingRect(doc.findBlockByNumber(n))

    def show_block(self, n, margin=120):
        """Scrolls so block n is in view, with room around it."""
        if n is None:
            return
        r, bar = self.rect_of(n), self.verticalScrollBar()
        view = self.viewport().height()
        if r.top() - margin < bar.value():
            bar.setValue(round(r.top() - margin))
        elif r.bottom() + margin > bar.value() + view:
            bar.setValue(round(r.bottom() + margin - view))

    def kind_at(self, pos):
        n = self.cursorForPosition(pos).blockNumber()
        if 0 <= n < len(self.kinds) and self.rect_of(n).contains(pos.x() + self.horizontalScrollBar().value(),
                                                                   pos.y() + self.verticalScrollBar().value()):
            return self.kinds[n]
        return ("none", -1)

    def light(self, i):
        """The playing line: a band and a bar on its left."""
        if i != self.lit_line:
            self.lit_line = i
            self.viewport().update()

    def paintEvent(self, e):
        from PySide6.QtGui import QColor
        if self.hl_lines:
            p = QPainter(self.viewport())
            shade = QColor(MARK_FILL)
            shade.setAlpha(55)
            dx, dy = -self.horizontalScrollBar().value(), -self.verticalScrollBar().value()
            for i in self.hl_lines:
                n = self.line_block.get(i)
                if n is not None:
                    p.fillRect(self.rect_of(n).translated(dx, dy), shade)
            p.end()
        n = self.line_block.get(self.lit_line)
        if n is not None:
            r = self.rect_of(n).translated(-self.horizontalScrollBar().value(), -self.verticalScrollBar().value())
            p = QPainter(self.viewport())
            pal = self.palette()
            if self.lit_line not in self.hl_lines:   # a highlighted line keeps its amber
                p.fillRect(r, pal.alternateBase())
            p.fillRect(round(r.x()), round(r.y()), 3, round(r.height()), pal.highlight())
            p.end()
        super().paintEvent(e)

    def mousePressEvent(self, e):
        self.pressed_at = e.position().toPoint() if e.button() == Qt.MouseButton.LeftButton else None
        super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        at, self.pressed_at = self.pressed_at, None
        pos = e.position().toPoint()
        if at is None or (pos - at).manhattanLength() > 4 or self.textCursor().hasSelection():
            return   # text was selected, not a line clicked
        kind, i = self.kind_at(pos)
        if kind == "line":
            self.win.play_line(i)
        elif kind == "mark":
            self.win.play_mark(i)
        elif kind == "head":
            self.win.ask_voice(i)

    def mouseMoveEvent(self, e):
        super().mouseMoveEvent(e)
        if not e.buttons():
            kind, i = self.kind_at(e.position().toPoint())
            can = kind in ("line", "mark") or (kind == "head" and self.win.voice_of(i))
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if can else Qt.CursorShape.IBeamCursor)
            self.setToolTip(_states().NAME_VOICE_TIP if kind == "head" and self.win.voice_of(i) else "")

    def selected_lines(self):
        """(first, last) line of the selection, or None."""
        c = self.textCursor()
        if not c.hasSelection():
            return None
        doc = self.document()
        a, b = doc.findBlock(c.selectionStart()), doc.findBlock(c.selectionEnd())
        last = b.blockNumber() - (1 if c.selectionEnd() == b.position() and b != a else 0)
        lines = [i for k, i in self.kinds[a.blockNumber():last + 1] if k == "line"]
        return (min(lines), max(lines)) if lines else None

    def menu_at(self, pos):
        """Right-click: Highlight the selected lines (or this line); Remove highlight on a
        highlighted line; Remove bookmark on a bookmark; then Copy and Select all."""
        from PySide6.QtWidgets import QMenu
        menu = self.createStandardContextMenu(pos)
        first = menu.actions()[0] if menu.actions() else None
        kind, i = self.kind_at(pos)
        add = []
        lines = self.selected_lines() or ((i, i) if kind == "line" else None)
        if lines:
            add.append(("Highlight", lambda: self.win.add_highlight(*lines)))
        k = self.win.highlight_of(i) if kind == "line" else -1
        if k >= 0:
            add.append(("Remove highlight", lambda: self.win.remove_highlight(k)))
        if kind == "mark":
            add.append(("Remove bookmark", lambda: self.win.remove_mark(i)))
        for text, do in add:
            a = QMenu.addAction(menu, text)
            a.triggered.connect(do)
            menu.insertAction(first, a)
        if add and first is not None:
            menu.insertSeparator(first)
        return menu

    def contextMenuEvent(self, e):
        self.menu_at(e.pos()).exec(e.globalPos())

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Space:
            self.win.play_pause()
        elif e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            kind, i = self.kinds[self.textCursor().blockNumber()] if self.kinds else ("none", -1)
            if kind == "line":
                self.win.play_line(i)
            elif kind == "mark":
                self.win.play_mark(i)
            elif kind == "head":
                self.win.ask_voice(i)
        elif e.key() == Qt.Key.Key_Escape:
            e.ignore()   # the window: clears the search, then closes
        else:
            super().keyPressEvent(e)



def _search_box(placeholder):
    box = QLineEdit()
    box.setPlaceholderText(placeholder)
    box.setClearButtonEnabled(True)
    return box


class TranscriptWindow(QWidget):
    """The transcript to read, search and listen to. Turns of each speaker, one clickable line
    per stretch of speech; the playing line is lit and kept in view. Space plays and pauses,
    Ctrl+F searches, Enter goes to the next match. Rename and Show in folder are here too.
    Opened from Summary ready, Recordings or the recording window, the summary first."""
    closed = Signal()
    switch = Signal(str)        # another recording picked in Recordings ▾
    all_recordings = Signal()   # All recordings... in it

    def __init__(self, title, segs, player, can_play, open_text, transcribe_again, rename, show_folder, marks=(),
                 save_marks=lambda seconds: None, notes=None, notes_status="", save_notes=lambda n: None,
                 write_notes=lambda: None, notes_format="Email", save_format=lambda fmt: None,
                 highlights=(), save_highlights=lambda items: None, name_highlights=lambda: None,
                 recordings=None, mine="", save_mine=lambda text: None, name_voice=None):
        """name_voice(speaker): a voice's heading was clicked (Voice 2, or a name the app gave);
        the app asks who it is and calls set_segments. mine: the user's own notes from the call; save_mine(text) keeps them. marks: the times pressed, from the .marks file. save_marks(seconds): writes them
        back after the user moved one. notes: the .notes (summary, to-dos...), or None with
        notes_status saying why (states.notes_status). save_notes(notes): after a tick.
        write_notes(): Write summary / Try again. notes_format: what Copy notes copies, one of
        notes.FORMATS; save_format(fmt): another was picked from its arrow. highlights: from the
        .highlights file; save_highlights(items) writes them back; name_highlights() asks the
        local AI to name the new ones. recordings(): naming.by_time of the folder, for
        Recordings ▾ (read off the window thread); None: no such button."""
        from PySide6.QtGui import QKeySequence, QShortcut
        from PySide6.QtWidgets import QBoxLayout, QFrame, QMenu, QScrollArea, QToolButton
        from . import marks as marks_mod, notes as notes_mod, states, transcript
        super().__init__()
        self._states, self._tx, self._marks, self._notes = states, transcript, marks_mod, notes_mod
        self.segs, self.player, self.can_play = segs, player, can_play
        self.marks = [_Mark(t, marks_mod.place(t, segs)) for t in sorted(marks)]
        self.save_marks = save_marks
        self.highlights = [dict(h) for h in highlights]
        self.save_highlights, self.name_highlights = save_highlights, name_highlights
        self.notes, self.save_notes, self.write_notes = notes, save_notes, write_notes
        self.notes_format, self.save_format = notes_format, save_format
        self.mine, self.save_mine, self.mine_box = mine, save_mine, None
        self.name_voice = name_voice
        self.setWindowTitle(TITLE)
        self.nstatus = (notes_status, 0, 0, "", "")
        self.tags = {}
        screen = QGuiApplication.primaryScreen().availableGeometry()
        self.resize(min(1120, screen.width() - 80), min(760, screen.height() - 80))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 14, 16, 12)

        # The name with Rename, and \u22ef for what is done less often.
        top = QHBoxLayout()
        self.heading = _link(lambda _: rename())
        f = self.heading.font()
        f.setPointSizeF(f.pointSizeF() + 2)
        self.heading.setFont(f)
        self.heading.setWordWrap(True)
        top.addWidget(self.heading, 1)
        # Recordings ▾: switch to another call without going back to the tray (2026-12-06).
        self.recordings_button = QToolButton()
        self.recordings_button.setText("Recordings")
        self.recordings_button.setAutoRaise(True)
        self.recordings_button.setToolTip("Open another recording")
        self.recordings_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.recordings_button.setMenu(QMenu(self.recordings_button))
        self.recordings_button.menu().aboutToShow.connect(self.fill_recordings)
        self.list_recordings, self._recordings = recordings, None
        if recordings is None:
            self.recordings_button.hide()
        else:
            from .background import Latest
            self.recordings_looker = Latest("recordings", self)
            self.recordings_looker.run(recordings, self._got_recordings)
        top.addWidget(self.recordings_button, 0, Qt.AlignmentFlag.AlignTop)
        self.more = _more_button("More")
        more = QMenu(self.more)
        for text, do in (("Show in folder", show_folder), ("Show text file", open_text), ("Transcribe again", transcribe_again),
                         (states.SUMMARIZE_AGAIN[0], self.summarize_again)):
            more.addAction(text).triggered.connect(lambda _=False, do=do: do())
        self.more.setMenu(more)
        top.addWidget(self.more, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(top)
        self.set_title(title)

        # The notes beside the transcript; on a narrow window, on top of it (Window C, 2026-12-05).
        self.notes_side = QWidget()
        left = QVBoxLayout(self.notes_side)
        left.setContentsMargins(0, 0, 0, 0)
        copy_row = QHBoxLayout()
        copy_row.addStretch(1)
        copy_row.addWidget(self._copy_notes_button())
        left.addLayout(copy_row)
        self.notes_scroll = QScrollArea()
        self.notes_scroll.setWidgetResizable(True)
        self.notes_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.notes_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        left.addWidget(self.notes_scroll, 1)
        self.rule = QFrame()
        self.rule.setStyleSheet("color: palette(mid);")
        text_side = QWidget()
        tlay = QVBoxLayout(text_side)
        tlay.setContentsMargins(0, 0, 0, 0)
        self.sides = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.sides.setSpacing(16)
        self.sides.addWidget(self.notes_side)
        self.sides.addWidget(self.rule)
        self.sides.addWidget(text_side, 1)
        lay.addSpacing(6)
        lay.addLayout(self.sides, 1)
        self.narrow = None
        self._tag_lines()

        find = QHBoxLayout()
        self.box = _search_box("Search this call")
        self.box.textChanged.connect(lambda: self.search_timer.start())
        self.box.returnPressed.connect(lambda: self.step(-1 if QGuiApplication.keyboardModifiers() & Qt.KeyboardModifier.ShiftModifier else 1))
        self.count = _label(quiet=True, wrap=False)
        self.prev, self.next = QToolButton(), QToolButton()
        for b, text, tip, d in ((self.prev, "\u25b2", "Previous match (Shift+Enter)", -1), (self.next, "\u25bc", "Next match (Enter)", 1)):
            b.setText(text)
            b.setToolTip(tip)
            b.setAutoRaise(True)
            b.clicked.connect(lambda _=False, d=d: self.step(d))
        self.copy_button = QToolButton()
        self.copy_button.setText("Copy transcript")
        self.copy_button.setIcon(_icon("copy"))
        self.copy_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.copy_button.setToolTip("The whole transcript, to paste anywhere")
        self.copy_button.clicked.connect(self.copy_text)
        self.copy_timer = QTimer(self, singleShot=True, interval=2500,
                                 timeout=lambda: self.copy_button.setText("Copy transcript"))
        find.addWidget(self.box, 1)
        find.addWidget(self.count)
        find.addWidget(self.prev)
        find.addWidget(self.next)
        find.addSpacing(8)
        find.addWidget(self.copy_button)
        tlay.addLayout(find)
        self.search_timer = QTimer(self, singleShot=True, interval=150, timeout=self.search)
        QShortcut(QKeySequence.StandardKey.Find, self, activated=lambda: (self.box.setFocus(), self.box.selectAll()))

        self.scroll = _Text(self)
        self.rail = _Rail(self)
        text = QHBoxLayout()
        text.setSpacing(2)
        text.addWidget(self.scroll, 1)
        text.addWidget(self.rail)
        tlay.addLayout(text, 1)
        self.lens = _Lens(self)
        self.hits, self.hit = [], -1
        self.current = -1
        self._fill()
        self.scroll.verticalScrollBar().valueChanged.connect(self.rail.update)
        self.scroll.verticalScrollBar().rangeChanged.connect(self.rail.update)

        self.hint = _label(quiet=True)
        lay.addWidget(self.hint)
        bar = QHBoxLayout()
        self.play_button = QToolButton()
        self.play_button.setAutoRaise(True)
        self.play_button.setFixedWidth(36)
        self.play_button.setIcon(_icon("play"))
        self.play_shows_pause = False
        self.play_button.clicked.connect(self.play_pause)
        self.slider = _Timeline(self)
        self.slider.setRange(0, max(1, int(player.duration * 10)))
        self.slider.sliderReleased.connect(lambda: self.player.seek(self.slider.value() / 10))
        self.markbar = _MarkBar(self)
        timeline = QVBoxLayout()
        timeline.setSpacing(0)
        timeline.addWidget(self.markbar)
        timeline.addWidget(self.slider)
        self.todobar = _TodoBar(self)
        timeline.addWidget(self.todobar)
        self.time = _label(wrap=False)
        bar.addWidget(self.play_button, 0, Qt.AlignmentFlag.AlignBottom)
        bar.addLayout(timeline, 1)
        bar.addWidget(self.time, 0, Qt.AlignmentFlag.AlignBottom)
        self.mark_button = QToolButton()   # Bookmark A, 2026-12-05
        self.mark_button.setText("Bookmark")
        self.mark_button.setIcon(_icon("bookmark-fill"))
        self.mark_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.mark_button.setAutoRaise(True)
        self.mark_button.setToolTip("Bookmark the line playing")
        self.mark_button.clicked.connect(self.add_bookmark)
        bar.addSpacing(4)
        bar.addWidget(self.mark_button, 0, Qt.AlignmentFlag.AlignBottom)
        close = QPushButton("Close")
        close.setAutoDefault(False)
        close.setMinimumWidth(110)
        close.clicked.connect(self.close)
        bar.addSpacing(8)
        bar.addWidget(close, 0, Qt.AlignmentFlag.AlignBottom)
        lay.addLayout(bar)
        self._show_bars()
        self._arrange()

        self.timer = QTimer(self, interval=100, timeout=self.follow)
        self.timer.start()
        self._fill_notes()
        self.search()
        self.follow()

    # ---- the notes column
    NOTES_WIDTH, NARROW = 420, 860   # px: the notes' width; below NARROW they go on top

    def _arrange(self):
        """Side by side on a wide window; the notes on top of the transcript on a narrow one,
        at most 45 % of the height."""
        from PySide6.QtWidgets import QBoxLayout, QFrame
        narrow = self.width() < self.NARROW
        if narrow != self.narrow:
            self.narrow = narrow
            self.sides.setDirection(QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight)
            self.rule.setFrameShape(QFrame.Shape.HLine if narrow else QFrame.Shape.VLine)
            if narrow:
                self.notes_side.setMinimumWidth(0)
                self.notes_side.setMaximumWidth(16777215)
            else:
                self.notes_side.setFixedWidth(self.NOTES_WIDTH)
                self.notes_side.setMaximumHeight(16777215)
        if narrow:
            body = self.notes_scroll.widget()
            inner = body.layout().totalHeightForWidth(self.width() - 32) if body else 0   # as wrapped at this width
            want = max(inner, 0) + self.copy_notes_button.sizeHint().height() + 12
            self.notes_side.setMaximumHeight(max(120, min(want, int(self.height() * 0.45))))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._arrange()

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
        return html + ("&nbsp; <span style='color:%s; font-size:small'>· %s</span>" % (TODO_GREEN, tag) if tag else "")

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
        def go(href):
            if href.startswith("at:"):
                self.show_line(float(href[3:]))
            elif href.startswith("mark:"):
                self.play_mark(int(href[5:]))
            elif href.startswith("hl:"):
                self.play_highlight(int(href[3:]))
            elif href == "mine":
                self.edit_mine()
            else:
                self.write_notes()
        if n is None:
            status, part, parts, download, error = self.nstatus
            col.addWidget(_label(st.notes_status(status, part, parts, download, error), quiet=status != "failed"))
            if status in ("", "failed"):
                again = _link(go)
                again.setText("<a href='write'>%s</a>" % ("Try again" if status == "failed" else "Write summary"))
                col.addWidget(again)
        else:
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
        if self.nstatus[0] != "busy" or n is not None:   # Your notes (mockup A, 2026-12-09)
            mine = _link(go)
            mine.setText("<a href='mine'>%s</a>" % _esc(st.mine_link(bool(self.mine))))
            col.addSpacing(10)
            col.addWidget(mine)
        if self.marks:   # Notes B, 2026-12-05: after To do and Waiting for, before Topics
            col.addSpacing(10)
            col.addWidget(_label(st.BOOKMARKS_HEADING, bold=True, quiet=True))
            for k in sorted(range(len(self.marks)), key=lambda k: self.marks[k].at):
                at = self.marks[k].at
                words = st.bookmark_line(self.segs[self.line_from(at)].text) if self.segs else ""
                row = _link(go)
                row.setText("<a href='mark:%d'>%s</a>&nbsp; %s" % (k, st.short_time(at, duration), _esc(words)))
                row.setToolTip("Play from this bookmark")
                col.addWidget(row)
        if self.highlights:
            col.addSpacing(10)
            col.addWidget(_label(st.HIGHLIGHTS_HEADING, bold=True, quiet=True))
            for k, h in enumerate(self.highlights):
                name = _esc(h["title"]) if h["title"] else "<span style='%s'>%s</span>" % (QUIET, st.NAMING)
                row = _link(go)
                row.setText("<a href='hl:%d'>%s\u2013%s</a>&nbsp; %s" % (
                    k, st.short_time(h["from"], duration), st.short_time(h["to"], duration), name))
                row.setToolTip("Play this highlight")
                col.addWidget(row)
        if n is not None:
            if n.get("topics"):
                col.addSpacing(10)
                col.addWidget(_label("Topics", bold=True, quiet=True))
                for t in n["topics"]:
                    topic = _link(go)
                    topic.setText("<a href='at:%s'>%s</a>&nbsp; %s" % (t["at"], st.short_time(t["at"], duration), _esc(t["title"])))
                    col.addWidget(topic)
        col.addStretch(1)
        self.notes_scroll.setWidget(body)
        self.copy_notes_button.setVisible(n is not None)
        self.todobar.setVisible(bool(self.todobar.items()))
        self.todobar.update()
        if self.narrow is not None:
            self._arrange()

    def edit_mine(self):
        """Your notes: saved, then, with a summary there, a new one is written with them."""
        st = self._states
        box = self.mine_box = TextDialog(self, st.MINE, st.MINE_TIP, self.mine, st.mine_note)

        def saved():
            self.mine = box.text.toPlainText().strip()
            self.save_mine(self.mine)
            if self.notes is not None:
                self.summarize_again()
            else:
                self._fill_notes()
        box.accepted.connect(saved)
        box.open()

    def summarize_again(self):
        """A new summary and to-dos, after asking: they replace these, ticks too."""
        from PySide6.QtWidgets import QMessageBox
        title, ask = self._states.SUMMARIZE_AGAIN
        if QMessageBox.question(self, title, ask) != QMessageBox.StandardButton.Yes:
            return
        self.notes, self.nstatus = None, ("waiting", 0, 0, "", "")
        self._tag_lines()
        self._fill()
        self.write_notes()
        self._fill_notes()

    def tick(self, kind, k, on, show_head):
        self.notes[kind][k]["done"] = on
        show_head()
        self.todobar.update()
        self.save_notes(self.notes)

    def _copy_notes_button(self):
        """Copy notes, above the notes, named for what it copies ("Copy as email" at first);
        its arrow picks another: GroupToDo, Logseq or Obsidian."""
        from PySide6.QtGui import QAction, QActionGroup
        from PySide6.QtWidgets import QMenu, QToolButton
        b = self.copy_notes_button = QToolButton()
        b.setText(_states().copy_notes_label(self.notes_format))
        b.setIcon(_icon("copy"))
        b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        b.setToolTip("To paste in an email, GroupToDo, Logseq or Obsidian")
        b.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        b.clicked.connect(lambda: self.copy_notes())
        menu, group = QMenu(b), QActionGroup(b)
        for fmt in self._notes.FORMATS:
            a = QAction(fmt, menu, checkable=True, checked=fmt == self.notes_format)
            a.triggered.connect(lambda _=False, fmt=fmt: self.copy_notes(fmt))
            group.addAction(a)
            menu.addAction(a)
        b.setMenu(menu)
        return b

    def set_notes_format(self, fmt):
        """Another transcript picked this format: Copy notes here says it too."""
        self.notes_format = fmt
        self.copy_notes_button.setText(_states().copy_notes_label(fmt))
        for a in self.copy_notes_button.menu().actions():
            a.setChecked(a.text() == fmt)

    def copy_notes(self, fmt=None):
        """Copies the notes; a format picked from the arrow is kept for next time."""
        if fmt and fmt != self.notes_format:
            self.notes_format = fmt
            self.save_format(fmt)
        QGuiApplication.clipboard().setText(self._notes.text(self.title, self.notes, self.notes_format))
        b = self.copy_notes_button
        b.setText("Copied")
        QTimer.singleShot(2500, lambda: b.setText(_states().copy_notes_label(self.notes_format)))

    def show_line(self, seconds):
        """From the notes: the line in the transcript, playing from there."""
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
        self._fill()
        self._fill_notes()

    def _fill(self):
        """The transcript's turns and lines, with a Bookmark row before the line each bookmark
        is at, and the words searched for marked. Built again when a mark moves, the search
        changes or the notes arrive; the scroll position stays."""
        from PySide6.QtGui import QPalette
        quiet = self.palette().color(QPalette.ColorRole.PlaceholderText).name()
        q, hits = self.box.text(), set(self.hits)
        html, kinds = [], []

        def para(kind, i, style, inner):
            html.append("<p style='%s'>%s</p>" % (style, inner))
            kinds.append((kind, i))

        speaker = None
        waiting = sorted(range(len(self.marks)), key=lambda k: self.marks[k].at)
        mark = lambda k: para("mark", k, "margin: 8px 0 0 6px;", "<img src='bookmark' width='14' height='14'>"
                              "<span style='color:%s; font-weight:600;'>&nbsp;Bookmark</span>" % AMBER)
        for i, s in enumerate(self.segs):
            while waiting and self.marks[waiting[0]].at <= s.start:
                mark(waiting.pop(0))
                speaker = None   # the speaker is named again under the mark
            if s.speaker != speaker:
                speaker = s.speaker
                para("head", i, "margin: 12px 0 2px 0;", "<span style='color:%s'>%s</span>&nbsp;&nbsp;&nbsp;<b>%s</b>"
                     % (quiet, self._states.short_time(s.start, self.player.duration), _esc(self._states.voice_label(s.speaker or ""))))
            para("line", i, "margin: 2px 6px 2px 11px;",
                 self._line_html(i, self._tx.mark(s.text, q, *MARK) if i in hits else None))
        for k in waiting:
            mark(k)
        if not self.segs:
            para("none", -1, "margin-top: 8px; color:%s;" % quiet, "No speech was found in this recording.")
        self.scroll.hl_lines = {i for i in range(len(self.segs)) if self.highlight_of(i) >= 0}
        self.scroll.set_blocks("".join(html), kinds)
        self.scroll.light(self.current)

    def voice_of(self, i):
        """The voice whose heading is at line i, when it can be named: not Me, and not Others
        (a transcript from before voices were told apart has no prints to learn from)."""
        if self.name_voice is None or not 0 <= i < len(self.segs):
            return ""
        speaker = self.segs[i].speaker
        return "" if speaker in ("", "Me", "Others") else speaker

    def ask_voice(self, i):
        """A voice's heading was clicked, or Enter pressed on it."""
        voice = self.voice_of(i)
        if voice:
            self.name_voice(voice)

    def set_segments(self, segs):
        """The transcript's lines again, after a voice was named; marks and scroll stay."""
        self.segs = segs
        self._tag_lines()
        self._fill()

    def line_from(self, seconds):
        """The first line that starts at or after seconds; the last line if none does."""
        return next((i for i, s in enumerate(self.segs) if s.start >= seconds), len(self.segs) - 1)

    def play_mark(self, k):
        """Chooses mark k (\u2190 \u2192 then move it), shows its row and plays from it."""
        self.markbar.sel = k
        self.markbar.update()
        self.rail.update()
        self.scroll.show_block(self.scroll.mark_block.get(k))
        if self.can_play():
            self.player.play(self.marks[k].at)
        self.follow()

    def move_mark(self, k, seconds):
        """The user put mark k at seconds (a line start): kept there, in the file too."""
        m = self.marks[k]
        m.at = m.pressed = seconds
        self._marks_changed(k)
        self.scroll.show_block(self.scroll.mark_block.get(k))
        self.follow()

    def _show_bars(self):
        self.markbar.setVisible(bool(self.marks or self.highlights))
        self.rail.setVisible(bool(self.marks))

    def _marks_changed(self, sel=-1):
        self.save_marks([x.pressed for x in self.marks])
        self._fill()
        self._fill_notes()
        self.markbar.sel = sel
        self._show_bars()
        for w in (self.markbar, self.slider, self.rail):
            w.update()

    def add_bookmark(self):
        """Bookmark: the line playing, at its start, as the panel's Bookmark would have."""
        t = self._marks.place(self.player.position, self.segs)
        if any(m.at == t for m in self.marks):
            return
        self.marks.append(_Mark(t, t))
        self.marks.sort(key=lambda m: m.at)
        self._marks_changed(next(k for k, m in enumerate(self.marks) if m.at == t))

    def remove_mark(self, k):
        del self.marks[k]
        self._marks_changed()

    def highlight_of(self, i):
        """The highlight line i is in, or -1."""
        if not 0 <= i < len(self.segs):
            return -1
        s = self.segs[i]
        return next((k for k, h in enumerate(self.highlights) if s.start >= h["from"] - 0.05 and s.end <= h["to"] + 0.05), -1)

    def _highlights_changed(self):
        self.highlights.sort(key=lambda h: h["from"])
        self.save_highlights(self.highlights)
        self._fill()
        self._fill_notes()
        self._show_bars()
        self.markbar.update()

    def add_highlight(self, first, last):
        """Lines first to last, as one highlight; one it overlaps is joined to it. The AI names it."""
        lines = self.segs[first:last + 1]
        start, end = min(s.start for s in lines), max(s.end for s in lines)
        keep = []
        for h in self.highlights:
            if h["from"] <= end and h["to"] >= start:
                start, end = min(start, h["from"]), max(end, h["to"])
            else:
                keep.append(h)
        self.highlights = keep + [{"from": start, "to": end, "title": ""}]
        c = self.scroll.textCursor()
        c.clearSelection()
        self.scroll.setTextCursor(c)
        self._highlights_changed()
        self.name_highlights()

    def remove_highlight(self, k):
        del self.highlights[k]
        self._highlights_changed()

    def move_highlight(self, k, side, seconds):
        """An end dragged on the bar to another line's start or end."""
        self.highlights[k][side] = seconds
        self._highlights_changed()

    def set_highlights(self, items):
        """The AI named one: shown here too."""
        self.highlights = [dict(h) for h in items]
        self._fill_notes()
        self._show_bars()
        self.markbar.update()

    def play_highlight(self, k):
        h = self.highlights[k]
        self.scroll.show_block(self.scroll.line_block.get(self.line_from(h["from"])))
        if self.can_play():
            self.player.play(h["from"])
        self.follow()

    def show_target(self, seconds):
        """While a mark is dragged: the line it would land on, lit and in view."""
        i = self.line_from(seconds)
        self.scroll.light(i)
        self.current = -1    # lit again by follow() once the drag ends
        self.scroll.show_block(self.scroll.line_block.get(i))

    def copy_text(self):
        """The name, then every turn with its time, as in the .txt file."""
        QGuiApplication.clipboard().setText("%s\n\n%s" % (self.title, self._tx.text(self.segs)))
        self.copy_button.setText("Copied")
        self.copy_timer.start()

    MENU_RECORDINGS = 25   # the newest in Recordings ▾; All recordings... has the rest

    def _got_recordings(self, listed):
        self._recordings = listed

    def fill_recordings(self):
        """Recordings ▾, as it opens: the newest under their day, this one ticked. From the list
        read last; read again for the next time (a call saved since shows then)."""
        from . import naming
        listed = self._recordings
        if listed is None:
            listed = self._recordings = self.list_recordings()   # not read yet: once, here
        else:
            self.recordings_looker.run(self.list_recordings, self._got_recordings)
        menu = self.recordings_button.menu()
        menu.clear()
        here = Path(getattr(self, "wav", "")).with_suffix("")
        day = None
        for wav, at in listed[: self.MENU_RECORDINGS]:
            heading = self._states.day_heading(at.date()) if at else "Other"
            if heading != day:
                day = heading
                menu.addSection(heading)
            a = menu.addAction("%s  %s" % (naming.recording_title(Path(wav))[0], at.strftime("%H:%M") if at else ""))
            a.setCheckable(True)
            a.setChecked(Path(wav).with_suffix("") == here)   # the WAV may be an M4A by now
            a.triggered.connect(lambda _=False, wav=str(wav): self.switch.emit(wav))
        if not listed:
            menu.addAction("No recordings yet.").setEnabled(False)
        menu.addSeparator()
        menu.addAction("All recordings...").triggered.connect(self.all_recordings.emit)

    def set_title(self, title):
        """The name and time; again after a rename."""
        self.title = title
        self.heading.setText("<span style='font-weight:600'>%s</span> &nbsp;%s&nbsp; <a href='rename'>Rename</a>" % (_esc(title), DOT))

    # ---- search
    def search(self):
        old = self.hits
        self.hits = self._tx.find(self.segs, self.box.text())
        if self.hits or old:
            self._fill()   # the words found, marked in their lines; the rest plain again
        # The first match at or after where it is now, so typing does not jump back to the top.
        here = self.current if self.current >= 0 else 0
        self.hit = next((k for k, i in enumerate(self.hits) if i >= here), 0) if self.hits else -1
        if self.hit >= 0:
            self.scroll.show_block(self.scroll.line_block.get(self.hits[self.hit]))
        self.show_count()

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
        self.scroll.show_block(self.scroll.line_block.get(index))
        if play and self.can_play():
            self.player.play(self.segs[index].start)
        else:
            self.player.seek(self.segs[index].start)
        self.follow()

    def find_and_play(self, query, index):
        """From Search recordings: the same words marked, at that line, playing from there."""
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
        if playing != self.play_shows_pause:   # drawn: these two characters are not in Segoe UI
            self.play_shows_pause = playing
            self.play_button.setIcon(_icon("pause" if playing else "play"))
        self.play_button.setToolTip("Pause (Space)" if playing else "Play (Space)")
        hint = self.player.error or self._states.player_hint(recording=not self.can_play())
        self.hint.setText(hint)
        self.hint.setVisible(bool(hint))
        pos = self.player.position
        if not self.slider.isSliderDown():
            self.slider.setValue(int(pos * 10))
        self.time.setText(self._states.play_time(pos, self.player.duration))
        i = self._tx.line_at(self.segs, pos) if (playing or pos > 0) else -1
        if i != self.current:
            self.current = i
            self.scroll.light(i)
            if i >= 0 and playing:
                self.scroll.show_block(self.scroll.line_block.get(i))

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

    def showEvent(self, e):
        super().showEvent(e)
        keep_whole(self)

    def closeEvent(self, e):
        self.player.pause()
        self.timer.stop()
        super().closeEvent(e)
        self.closed.emit()


class RecordingsWindow(QWidget):
    """Every recording, newest first under its day; click one to open it. Typing searches every
    transcript instead: hits grouped by meeting, newest first, and clicking one opens that
    transcript at that line and plays it (Recordings A, 2026-12-05)."""
    chosen = Signal(str, int, str)   # wav, line index, query
    opened = Signal(str)             # wav: a recording clicked in the list
    found_similar = Signal(str, object)   # query, [MeetingHits]: from the meaning thread
    MAX_LINES = 300

    def __init__(self, folder, similar=None):
        """similar(folder, query, exact, done): lines that may be about the query, looked for by
        the engine; done(hits) on the window thread. None: exact matches only."""
        from PySide6.QtWidgets import QScrollArea
        from . import states, transcript
        super().__init__()
        self._states, self._tx = states, transcript
        self.folder = folder
        self.look_similar = similar
        self.setWindowTitle(TITLE)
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
        self.hint = _label("Click a line to open it and hear it", quiet=True, wrap=False)
        row.addWidget(self.hint)
        row.addStretch(1)
        close = QPushButton("Close")
        close.setAutoDefault(False)
        close.clicked.connect(self.close)
        row.addWidget(close)
        lay.addLayout(row)
        self.timer = QTimer(self, singleShot=True, interval=250, timeout=self.search)
        self.slow = QTimer(self, singleShot=True, interval=700, timeout=lambda: self.show_hits(looking=True))
        self.waiting = QTimer(self, singleShot=True, interval=300, timeout=self._searching)
        self.found_similar.connect(self._similar_arrived)
        self.hits, self.similar = [], []
        from .background import Latest
        self.looker, self._todo = Latest("search", self), None
        self.search()

    @property
    def busy(self):
        """Still looking, or still drawing what was found."""
        return self.looker.busy or self._todo is not None

    def _fill(self, rows):
        """Puts rows (functions that each add to the list) on screen a few at a time, a frame's
        worth per turn of the event loop: a long list never holds the window (300 lines took
        0.4 s on Linux, more on Windows). Replaces any list still being drawn."""
        body = QWidget()
        col = QVBoxLayout(body)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(2)
        self.scroll.setWidget(body)
        self._todo = (col, iter(rows))
        self._fill_more()

    def _fill_more(self):
        if self._todo is None:
            return
        import time
        todo = self._todo
        col, rows = todo
        end = time.monotonic() + 0.015
        for add in rows:
            add(col)
            if time.monotonic() > end:
                QTimer.singleShot(0, self._fill_more)
                return
        if self._todo is todo:
            col.addStretch(1)
            self._todo = None

    def show_list(self, recordings):
        """No words typed: the recordings, under Today, Yesterday or their date."""
        from . import naming
        self.summary.hide()
        self.hint.hide()
        rows, day = [], None
        for wav, at in recordings:
            heading = self._states.day_heading(at.date()) if at else ""
            if heading != day:
                day = heading
                rows.append(lambda col, h=heading: (col.addSpacing(10), col.addWidget(_label(h or "Other", bold=True))))

            def row(col, wav=wav, at=at):
                link = _link(lambda href: self.opened.emit(href[5:]))
                link.setText("<a href='open:%s' style='text-decoration:none'>%s</a>&nbsp;&nbsp;<span style='%s'>%s</span>"
                             % (_esc(str(wav)), _esc(naming.recording_title(wav)[0]), QUIET, at.strftime("%H:%M") if at else ""))
                col.addWidget(link)
            rows.append(row)
        if day is None:
            rows.append(lambda col: col.addWidget(_label("No recordings yet.", quiet=True)))
        self._fill(rows)

    def search(self):
        """Reads the folder on the search thread, so typing never waits for it; exact matches
        show when it is done, and lines with the same meaning follow from the meaning thread."""
        from . import naming
        q, folder = self.box.text(), self.folder
        self.slow.stop()
        if q.strip():
            self.waiting.start()   # said only if it takes long enough to notice
        if not q.strip():
            self.looker.run(lambda: naming.by_time(folder), self._listed)
        else:
            def look():
                hits = self._tx.search_folder(folder, q)
                return hits, {h.wav: {i for i, _ in h.lines} for h in hits}   # for meaning: not on the window thread
            self.looker.run(look, lambda found: self._found(q, *found))

    def _searching(self):
        if self.looker.busy and self.box.text().strip():
            self.summary.setText(self._states.SEARCHING)
            self.summary.show()

    def _listed(self, recordings):
        self.waiting.stop()
        self.hits, self.similar = [], []
        self.show_list(recordings)

    def _found(self, q, hits, exact):
        self.waiting.stop()
        self.hits, self.similar = hits, []
        self.summary.show()
        self.hint.show()
        self.show_hits()
        if self.look_similar is not None:
            self.slow.start()
            self.look_similar(self.folder, q, exact, lambda found: self.found_similar.emit(q, found))

    def _similar_arrived(self, q, found):
        if q != self.box.text() or not q.strip() or self.looker.busy:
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
        rows, shown = [], 0

        def heading(h):
            name, when = naming.recording_title(h.wav)
            text = "%s %s %s" % (_esc(name), DOT, when.rsplit(",", 1)[0]) if when else _esc(name)
            return lambda col: (col.addSpacing(10), col.addWidget(_label(text, bold=True)))

        def line(h, index, seg, mark_words):
            def add(col):
                text = self._tx.mark(seg.text, q, *MARK) if mark_words else _esc(seg.text)
                l = _Line(index, "<span style='%s'>%s</span>&nbsp;&nbsp;<b>%s</b>&nbsp;&nbsp;%s" % (
                    QUIET, self._states.short_time(seg.start, seg.start + 1), _esc(seg.speaker), text))
                l.chosen.connect(lambda i, wav=str(h.wav): self.chosen.emit(wav, i, self.box.text()))
                col.addWidget(l)
            return add

        for h in self.hits:
            if shown >= self.MAX_LINES:
                break
            rows.append(heading(h))
            for index, seg in h.lines[: self.MAX_LINES - shown]:
                rows.append(line(h, index, seg, True))
                shown += 1
        if shown < total:
            rows.append(lambda col: (col.addSpacing(8), col.addWidget(_label(
                "And %d more lines. Add a word to narrow it down." % (total - shown), quiet=True))))
        if self.similar:
            rows.append(lambda col: (col.addSpacing(16), col.addWidget(_label(self._states.SIMILAR_HEADING, bold=True, size=1))))
            shown = 0
            for h in self.similar:
                rows.append(heading(h))
                for index, seg in h.lines[: self.MAX_LINES - shown]:
                    rows.append(line(h, index, seg, False))
                    shown += 1
        elif looking:
            rows.append(lambda col: (col.addSpacing(16), col.addWidget(_label(self._states.SIMILAR_LOOKING, quiet=True))))
        self._fill(rows)

    def showEvent(self, e):
        super().showEvent(e)
        keep_whole(self)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape:
            if self.box.text():
                self.box.clear()
            else:
                self.close()
        else:
            super().keyPressEvent(e)
