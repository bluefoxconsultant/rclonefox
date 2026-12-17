# SPDX-License-Identifier: GPL-3.0-or-later
import argparse
import os
import shutil
import signal
import sys

from . import APP_ID, APP_NAME, COMMAND, __version__, config, host, i18n
from .i18n import tr


def launcher_path():
    return shutil.which(COMMAND) or os.path.expanduser(f"~/.local/bin/{COMMAND}")


def gui(start_hidden):
    from PyQt6.QtNetwork import QLocalServer, QLocalSocket
    from PyQt6.QtWidgets import QApplication

    from .window import MainWindow

    app = QApplication(sys.argv[:1])
    i18n.install_qt(app)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_NAME)
    app.setOrganizationName(APP_NAME)
    app.setDesktopFileName(APP_ID)
    app.setQuitOnLastWindowClosed(False)
    signal.signal(signal.SIGINT, signal.SIG_DFL)

    # Single instance: a second launch just raises the first window.
    # The socket sits in a folder no other user can write to, so nobody can pose as the window.
    from .util import instance_socket
    server_name = instance_socket()
    sock = QLocalSocket()
    sock.connectToServer(server_name)
    if sock.waitForConnected(300):
        sock.disconnectFromServer()
        return 0
    QLocalServer.removeServer(server_name)
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    server.listen(server_name)

    if not host.which("rclone"):
        from PyQt6.QtWidgets import QMessageBox
        QMessageBox.warning(None, APP_NAME, tr("rclone was not found on this computer. Install it from your distribution's packages or from rclone.org, then start rclonefox again."))
    window = MainWindow(config.load(), launcher_path())

    def incoming():
        # A second launch connects and says nothing: show the window. The command line can also
        # send "copy:<text>" to put a share link on the clipboard.
        conn = server.nextPendingConnection()
        if conn is None:
            return

        def finish():
            data = bytes(conn.readAll()).decode(errors="replace").strip()
            conn.deleteLater()
            if data.startswith("copy:"):
                QApplication.clipboard().setText(data[5:])
            else:
                window.show_window()

        conn.disconnected.connect(finish)
        if conn.state() == QLocalSocket.LocalSocketState.UnconnectedState:
            finish()

    server.newConnection.connect(incoming)
    # Stop answering as soon as quitting begins: a launch made while the old window is still
    # shutting down must start a new one, not hand over to a program that is about to end.
    window.before_shutdown = server.close
    app.aboutToQuit.connect(window.shutdown)
    if not start_hidden:
        window.show()
    code = app.exec()
    if not window.wait_for_tasks(3000) or window.threads_running():
        os._exit(code)      # a long background job (a download, a remote listing) must not keep the app from quitting
    return code


def main():
    from .ctl import ALL_ACTIONS
    parser = argparse.ArgumentParser(
        prog=COMMAND, description="Watch and steer the upload queues of rclone mounts. "
        "With no arguments the window opens; with an action, it is applied to files or folders inside a mount.")
    parser.add_argument("--tray", action="store_true", help="start hidden in the system tray")
    parser.add_argument("--version", action="version", version=f"{COMMAND} {__version__}")
    parser.add_argument("--quiet", action="store_true", help="no desktop notification for actions")
    parser.add_argument("--yes", action="store_true", help="do not ask before creating a public link")
    setup = ["integrate", "unintegrate"]
    parser.add_argument("action", nargs="?", choices=ALL_ACTIONS + setup, metavar="action",
                        help=", ".join(ALL_ACTIONS) + "; or integrate / unintegrate followed by "
                        "dolphin, thunar or nautilus to add or remove the right-click menu there")
    parser.add_argument("paths", nargs="*", help="files or folders inside a mount")
    args = parser.parse_args()
    if args.action in setup:
        from .filemanagers import command
        return command(args.action, args.paths, launcher_path())
    if args.action:
        if not args.paths:
            parser.error("give at least one file or folder")
        from .ctl import run
        return run(args.action, args.paths, args.quiet, args.yes)
    return gui(args.tray)


if __name__ == "__main__":
    sys.exit(main())
