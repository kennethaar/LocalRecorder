import pytest


@pytest.fixture(autouse=True)
def private_home(tmp_path, monkeypatch):
    """Tests never touch the user's real settings, log or queue."""
    monkeypatch.setenv("LOCALRECORDER_HOME", str(tmp_path / "home"))
    return tmp_path / "home"
