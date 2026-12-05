"""One app at a time. The running app listens on a local socket (a named pipe on Windows); a
second start, or `localrecorder toggle` from a global shortcut, sends it one word and exits.
The client side needs no Qt, so the shortcut answers fast."""
import getpass
import os
import sys

from .paths import app_dir


def address() -> str:
    if sys.platform == "win32":
        return r"\\.\pipe\localrecorder-" + getpass.getuser()
    return str(app_dir() / "instance.sock")


def send(command: str) -> bool:
    """True when a running app took the command."""
    try:
        if sys.platform == "win32":
            with open(address(), "r+b", buffering=0) as pipe:
                pipe.write(command.encode() + b"\n")
            return True
        import socket   # not on Windows: it loads slowly there and the pipe needs none
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(2)
            s.connect(address())
            s.sendall(command.encode() + b"\n")
        return True
    except OSError:
        return False


def listen(server, on_command):
    """Starts the Qt side. A socket file left by a crash is removed first."""
    from PySide6.QtNetwork import QLocalServer

    path = address()
    if sys.platform != "win32" and os.path.exists(path):
        QLocalServer.removeServer(path)
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    if not server.listen(path):
        return False

    def connection():
        conn = server.nextPendingConnection()

        def read():
            while conn.canReadLine():
                on_command(bytes(conn.readLine()).decode().strip())

        conn.readyRead.connect(read)
        conn.disconnected.connect(lambda: (read(), conn.deleteLater()))

    server.newConnection.connect(connection)
    return True
