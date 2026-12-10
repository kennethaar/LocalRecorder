import pytest


@pytest.fixture(autouse=True)
def private_home(tmp_path, monkeypatch):
    """Tests never touch the user's real settings, log or queue."""
    monkeypatch.setenv("LOCALRECORDER_HOME", str(tmp_path / "home"))
    return tmp_path / "home"


@pytest.fixture(autouse=True)
def no_voice_model(monkeypatch):
    """Tests never fetch or run the real voice model (voices.py): a transcript test sees Others
    as before. Tests of voices give a fake one, or ask for the real one where it is cached."""
    from localrecorder import transcribe

    def none(threads):
        raise RuntimeError("no voice model in tests")
    monkeypatch.setattr(transcribe, "voice_model", none)
