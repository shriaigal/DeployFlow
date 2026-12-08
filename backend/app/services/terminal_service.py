import asyncio
import os
import signal
import sys
import uuid
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any

# Check if PTY is supported (Linux / Unix)
HAVE_PTY = False
try:
    import pty
    import termios
    import fcntl
    import struct
    import select
    HAVE_PTY = True
except ImportError:
    HAVE_PTY = False


class TerminalSession:
    def __init__(
        self,
        session_id: str,
        user_id: uuid.UUID,
        project_id: uuid.UUID,
        project_name: str,
        workspace_dir: Path,
        env_vars: dict[str, str] | None = None,
    ):
        self.session_id = session_id
        self.user_id = user_id
        self.project_id = project_id
        self.project_name = project_name
        self.workspace_dir = workspace_dir
        self.created_at = datetime.utcnow()
        self.last_activity = datetime.utcnow()
        self.output_buffer: deque[str] = deque(maxlen=2000)
        self.active = True
        self.exit_code: int | None = None
        self.env_vars = env_vars or {}

        self.master_fd: int | None = None
        self.slave_fd: int | None = None
        self.pid: int | None = None
        self.process: Any = None
        self._reader_task: asyncio.Task | None = None

        self._start_shell()

    def _start_shell(self):
        """Start an interactive restricted shell in the workspace directory."""
        env = os.environ.copy()
        env["TERM"] = "xterm-256color"
        env["COLORTERM"] = "truecolor"
        env["DEPLOYFLOW_WORKSPACE"] = str(self.workspace_dir)
        env["DEPLOYFLOW_PROJECT"] = self.project_name
        env["PS1"] = f"\\[\\033[01;32m\\]deployflow@{self.project_name}\\[\\033[00m\\]:\\[\\033[01;34m\\]\\w\\[\\033[00m\\]\\$ "

        # Inject project environment variables
        for k, v in self.env_vars.items():
            if k and v is not None:
                env[str(k)] = str(v)

        workspace_str = str(self.workspace_dir)

        if HAVE_PTY:
            self.master_fd, self.slave_fd = pty.openpty()

            # Set non-blocking on master_fd
            flags = fcntl.fcntl(self.master_fd, fcntl.F_GETFL)
            fcntl.fcntl(self.master_fd, fcntl.F_SETFL, flags | os.O_NONBLOCK)

            # Restrict directory traversal with a shell rc file
            rc_file = f"/tmp/df_rc_{self.session_id}"
            try:
                with open(rc_file, "w") as f:
                    f.write(
                        f'export WORKSPACE_ROOT="{workspace_str}"\n'
                        f'export PWD="{workspace_str}"\n'
                        'cd() {\n'
                        '  local target="${1:-$WORKSPACE_ROOT}"\n'
                        '  local full\n'
                        '  full=$(realpath -m "$PWD/$target" 2>/dev/null || realpath -m "$target")\n'
                        '  case "$full" in\n'
                        '    "$WORKSPACE_ROOT"*|"$WORKSPACE_ROOT") builtin cd "$full" ;;\n'
                        '    *) echo "DeployFlow security: Navigation outside workspace boundary ($WORKSPACE_ROOT) is restricted." ;;\n'
                        '  esac\n'
                        '}\n'
                        'export -f cd 2>/dev/null || true\n'
                        f'builtin cd "{workspace_str}"\n'
                        f'echo "DeployFlow Terminal initialized in {workspace_str}"\n'
                    )
            except Exception:
                pass

            shell_binary = "/bin/bash" if os.path.exists("/bin/bash") else "/bin/sh"

            pid = os.fork()
            if pid == 0:
                # Child process
                os.close(self.master_fd)
                os.setsid()

                # Set slave_fd as controlling terminal
                if hasattr(fcntl, "TIOCSCTTY"):
                    try:
                        fcntl.ioctl(self.slave_fd, fcntl.TIOCSCTTY, 0)
                    except Exception:
                        pass

                os.dup2(self.slave_fd, 0)
                os.dup2(self.slave_fd, 1)
                os.dup2(self.slave_fd, 2)
                if self.slave_fd > 2:
                    os.close(self.slave_fd)

                os.chdir(workspace_str)
                os.execvpe(shell_binary, [shell_binary, "--rcfile", rc_file, "-i"], env)
                os._exit(1)
            else:
                # Parent process
                self.pid = pid
                os.close(self.slave_fd)
                self.slave_fd = None
        else:
            # Fallback for Windows host environments
            import subprocess
            cmd = ["powershell.exe", "-NoLogo", "-NoExit", "-Command", f"Set-Location '{workspace_str}'"] if sys.platform == "win32" else ["sh"]
            self.process = subprocess.Popen(
                cmd,
                cwd=workspace_str,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=env,
                text=True,
                bufsize=0
            )
            self.pid = self.process.pid

    def read_available(self) -> str:
        """Read available data from PTY non-blockingly."""
        self.last_activity = datetime.utcnow()
        if HAVE_PTY and self.master_fd is not None:
            try:
                r, _, _ = select.select([self.master_fd], [], [], 0)
                if r:
                    data = os.read(self.master_fd, 16384)
                    if data:
                        text = data.decode("utf-8", errors="replace")
                        self.output_buffer.append(text)
                        return text
            except (OSError, IOError):
                self.active = False
            return ""
        elif self.process and self.process.stdout:
            try:
                out = self.process.stdout.read(1024)
                if out:
                    self.output_buffer.append(out)
                    return out
            except Exception:
                pass
        return ""

    def write(self, data: str):
        """Write string to terminal master PTY."""
        self.last_activity = datetime.utcnow()
        if HAVE_PTY and self.master_fd is not None:
            try:
                os.write(self.master_fd, data.encode("utf-8"))
            except (OSError, IOError):
                self.active = False
        elif self.process and self.process.stdin:
            try:
                self.process.stdin.write(data)
                self.process.stdin.flush()
            except Exception:
                self.active = False

    def resize(self, cols: int, rows: int):
        """Resize terminal window."""
        if HAVE_PTY and self.master_fd is not None:
            try:
                winsize = struct.pack("HHHH", rows, cols, 0, 0)
                fcntl.ioctl(self.master_fd, termios.TIOCSWINSZ, winsize)
            except Exception:
                pass

    def stop_current_process(self):
        """Send SIGINT (Ctrl+C) to terminate foreground running command."""
        self.last_activity = datetime.utcnow()
        if HAVE_PTY and self.pid is not None:
            try:
                # Send Ctrl+C character (0x03)
                os.write(self.master_fd, b"\x03")
                # Also send SIGINT to child process group
                os.kill(self.pid, signal.SIGINT)
            except Exception:
                pass
        elif self.process:
            try:
                self.process.send_signal(signal.SIGINT)
            except Exception:
                pass

    def close(self):
        """Terminate session, process, and file descriptors."""
        self.active = False
        if HAVE_PTY:
            if self.pid is not None:
                try:
                    os.kill(self.pid, signal.SIGTERM)
                except Exception:
                    pass
            if self.master_fd is not None:
                try:
                    os.close(self.master_fd)
                except Exception:
                    pass
                self.master_fd = None
            try:
                rc_file = f"/tmp/df_rc_{self.session_id}"
                if os.path.exists(rc_file):
                    os.unlink(rc_file)
            except Exception:
                pass
        elif self.process:
            try:
                self.process.terminate()
                self.process.kill()
            except Exception:
                pass


class TerminalManager:
    """Manages all active user terminal sessions."""
    def __init__(self):
        self.sessions: dict[str, TerminalSession] = {}

    def create_session(
        self,
        user_id: uuid.UUID,
        project_id: uuid.UUID,
        project_name: str,
        workspace_dir: Path,
        env_vars: dict[str, str] | None = None,
    ) -> TerminalSession:
        session_id = str(uuid.uuid4())
        session = TerminalSession(
            session_id=session_id,
            user_id=user_id,
            project_id=project_id,
            project_name=project_name,
            workspace_dir=workspace_dir,
            env_vars=env_vars,
        )
        self.sessions[session_id] = session
        return session

    def get_session(self, session_id: str, user_id: uuid.UUID) -> TerminalSession | None:
        session = self.sessions.get(session_id)
        if session and session.user_id == user_id:
            return session
        return None

    def list_sessions(self, user_id: uuid.UUID, project_id: uuid.UUID | None = None) -> list[dict[str, Any]]:
        result = []
        for sid, s in list(self.sessions.items()):
            if s.user_id == user_id:
                if project_id is not None and s.project_id != project_id:
                    continue
                result.append({
                    "session_id": s.session_id,
                    "project_id": str(s.project_id),
                    "project_name": s.project_name,
                    "created_at": s.created_at.isoformat(),
                    "last_activity": s.last_activity.isoformat(),
                    "active": s.active,
                    "workspace": str(s.workspace_dir),
                })
        return result

    def close_session(self, session_id: str, user_id: uuid.UUID) -> bool:
        session = self.get_session(session_id, user_id)
        if session:
            session.close()
            self.sessions.pop(session_id, None)
            return True
        return False


# Global singleton instance
terminal_manager = TerminalManager()
