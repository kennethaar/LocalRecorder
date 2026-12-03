"""How many cores the transcriber uses: all of them unless a recording is running."""
from localrecorder.transcribe import thread_count


def test_all_cores_when_not_recording():
    assert thread_count(recording=False, cpus=14) == 14


def test_half_the_cores_while_recording():
    assert thread_count(recording=True, cpus=14) == 7
    assert thread_count(recording=True, cpus=1) == 1
