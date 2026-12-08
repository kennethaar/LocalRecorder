def test_title_bar_names_the_app_once():
    # Qt adds " - <display name>" to a window title unless the title already ends with it.
    from PySide6.QtWidgets import QApplication
    from localrecorder.app import name_app
    from localrecorder.windows import TITLE
    qapp = QApplication.instance() or QApplication([])
    name_app(qapp)
    assert TITLE.endswith(qapp.applicationDisplayName())
