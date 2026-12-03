"""Where the floating windows appear."""
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def _inside(win):
    from PySide6.QtGui import QGuiApplication
    screen = QGuiApplication.primaryScreen().availableGeometry()
    return screen.contains(win.frameGeometry())


def test_recording_window_is_kept_on_screen_where_the_panel_was():
    """The panel sits near the bottom corner; the taller recording window opens at its place
    and must still show its button."""
    from PySide6.QtGui import QGuiApplication
    from localrecorder.windows import Notice
    app = _app()
    screen = QGuiApplication.primaryScreen().availableGeometry()
    w = Notice()
    w.show_view("Transcript ready", "Recording", "Thursday", True, "Open transcript", True)
    w.show_at(screen.right() - 50, screen.bottom() - 50)
    app.processEvents()
    assert _inside(w)


def test_recording_window_stays_on_screen_when_it_grows():
    from PySide6.QtGui import QGuiApplication
    from localrecorder.windows import Notice
    app = _app()
    screen = QGuiApplication.primaryScreen().availableGeometry()
    w = Notice()
    w.show_view("Transcribing", "Recording", "", True, "Cancel", False)
    w.show_at(screen.left() + 10, screen.bottom() - w.height() - 10)
    app.processEvents()
    w.show_view("Transcript ready", "Recording", "Thursday\nThe file was incomplete.", True,
                "Open transcript", True, "A longer line\nover\nseveral\nrows", 50)
    app.processEvents()
    assert _inside(w)
