"""DSH adapter: private environment and the local document service."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import faulthandler
import http.client
from datetime import datetime


class ServiceDiagnostics:
    """Capture one stack per stalled period without depending on the GIL or stderr pipe."""

    def __init__(self, root, version, timeout=30, interval=10, request_timeout=2):
        self.timeout = timeout
        self.interval = interval
        self.request_timeout = request_timeout
        self._stop = threading.Event()
        self._thread = None
        self._stream = None
        self._unhealthy = False
        try:
            descriptor = os.open(str(root / "service-diagnostics.log"),
                                 os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            self._stream = os.fdopen(descriptor, "a", encoding="utf-8", buffering=1)
            self._event("starting", plugin_version=version)
            # CPython's native watchdog can write this even when another thread
            # holds the GIL. A Python Timer or HTTP heartbeat alone cannot.
            self._arm()
        except (OSError, RuntimeError):
            self.close()

    def _event(self, phase, **values):
        if self._stream:
            row = {"at": datetime.now().astimezone().isoformat(timespec="seconds"),
                   "pid": os.getpid(), "phase": phase}
            row.update(values)
            self._stream.write(json.dumps(row, ensure_ascii=False) + "\n")
            self._stream.flush()

    def _arm(self):
        faulthandler.dump_traceback_later(self.timeout, repeat=False,
                                        file=self._stream, exit=False)

    def monitor(self, port):
        if not self._stream:
            return
        self._event("listening", port=port)

        def run():
            while not self._stop.is_set():
                connection = http.client.HTTPConnection("127.0.0.1", port,
                                                        timeout=self.request_timeout)
                healthy = False
                try:
                    connection.request("GET", "/health")
                    response = connection.getresponse()
                    body = response.read(4097)
                    healthy = (response.status == 200 and len(body) <= 4096
                               and json.loads(body).get("service") == "contract_app_server")
                except (OSError, ValueError, http.client.HTTPException, AttributeError):
                    pass
                finally:
                    connection.close()
                if self._stop.is_set():
                    return
                try:
                    if healthy:
                        if self._unhealthy:
                            self._event("health-restored")
                        self._unhealthy = False
                        self._arm()
                    elif not self._unhealthy:
                        self._unhealthy = True
                        self._event("health-unresponsive")
                    # A failed probe must not reset the native dump deadline.
                except (OSError, RuntimeError):
                    return
                self._stop.wait(self.interval)

        self._thread = threading.Thread(target=run, name="service-health-watch", daemon=True)
        self._thread.start()

    def close(self):
        self._stop.set()
        if self._stream:
            faulthandler.cancel_dump_traceback_later()
        if self._thread and self._thread is not threading.current_thread():
            self._thread.join(self.request_timeout + 1)
        if self._stream:
            faulthandler.cancel_dump_traceback_later()
        if self._stream and not (self._thread and self._thread.is_alive()):
            try:
                self._event("stopped")
            except OSError:
                pass
            try:
                self._stream.close()
            except OSError:
                pass
            self._stream = None

DOWNLOAD_SOURCES = {
    "default": None,
    "pypi": "https://pypi.org/simple",
    "tuna": "https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple",
}


def _progress(stage):
    print(json.dumps({"type": "preparation", "stage": stage}), flush=True)


def _environment_valid(python, core, windows):
    if not python.is_file():
        return False
    check = "import docx,pdfplumber,pypdf,reportlab,pypdfium2,PIL,regex,numpy; from lxml import etree"
    if windows:
        check += ("; import importlib,onnxruntime; "
                  "[importlib.import_module('winrt.windows.' + m) for m in "
                  "('media.ocr','graphics.imaging','storage','foundation',"
                  "'foundation.collections','storage.streams')]; "
                  "import sys; sys.path.insert(0, " + repr(str(core / 'scripts')) + "); "
                  "from contract_pdf_win_ocr import _rapid_engine; _rapid_engine()")
    try:
        return subprocess.run([str(python), "-c", check], stdout=sys.stderr,
                              stderr=sys.stderr, timeout=120 if windows else 30).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def prepare_environment(root, package, source="default"):
    """Repair in the stable venv path; keep installed packages and pip's cache on failure."""
    if source not in DOWNLOAD_SOURCES:
        raise ValueError("INVALID_DOWNLOAD_SOURCE")
    core = package / "core"
    environment = root / "environment"
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    _progress("checking")
    if _environment_valid(python, core, os.name == "nt"):
        _progress("ready")
        return
    _progress("environment")
    # No --clear: interrupted installs retain their packages, cache and stable paths.
    # A valid existing environment returned above is never recreated.
    subprocess.run([sys.executable, "-m", "venv", str(environment)], check=True,
                   stdout=sys.stderr, stderr=sys.stderr)
    subprocess.run([str(python), "-m", "ensurepip", "--upgrade"], check=True,
                   stdout=sys.stderr, stderr=sys.stderr)
    _progress("installing")
    command = [str(python), "-m", "pip", "install", "--disable-pip-version-check",
               "--no-input", "--timeout", "60", "--retries", "3", "-r",
               str(core / "scripts/requirements.txt"), "-c", str(package / "constraints.txt"),
               "reportlab<5; python_version < '3.10'"]
    if DOWNLOAD_SOURCES[source]:
        command.extend(["--index-url", DOWNLOAD_SOURCES[source]])
    subprocess.run(command, check=True, stdout=sys.stderr, stderr=sys.stderr)
    _progress("validating")
    if not _environment_valid(python, core, os.name == "nt"):
        raise RuntimeError("ENVIRONMENT_VALIDATION_FAILED")
    _progress("ready")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["prepare", "serve"])
    parser.add_argument("--data-root", required=True)
    parser.add_argument("--source", choices=tuple(DOWNLOAD_SOURCES), default="default")
    args = parser.parse_args()
    root = Path(args.data_root).resolve()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    package = Path(__file__).resolve().parent
    core = package / "core"
    if args.action == "prepare":
        prepare_environment(root, package, args.source)
        return
    os.environ["CONTRACT_DESENSITIZER_RULES_DIR"] = str(root / "rules")
    sys.path.insert(0, str(core / "scripts"))
    # Do this before ServiceDiagnostics: its native watchdog is also a thread.
    # Environment validation uses another process and cannot preload this one.
    import contract_app_server as server
    server._prepare_native_dependencies()
    version = json.loads((package / "package.json").read_text(encoding="utf-8"))["version"]
    diagnostics = ServiceDiagnostics(root, version)
    try:
        serve(root, diagnostics)
    finally:
        diagnostics.close()


def serve(root, diagnostics):
    import contract_app_server as server
    import presentation
    presentation.install(server)
    server.D.enforce_offline = lambda: None  # Same loopback startup behavior as R99 main().
    httpd = server.start_app_server("127.0.0.1", 0, str(root / "sessions"))
    diagnostics.monitor(httpd.server_port)
    server._prewarm_pdf_ocr()
    # The private stdin pipe is held only by our owner. EOF also covers an owner
    # crash or direct termination, where plugin disposal cannot run.
    def stop_when_owner_exits():
        try:
            while sys.stdin.buffer.read(1):
                pass
        except (OSError, ValueError):
            pass
        httpd.shutdown()

    threading.Thread(target=stop_when_owner_exits, daemon=True).start()
    print(json.dumps({"type": "ready", "url": "http://127.0.0.1:%s/" % httpd.server_port,
                      "revision": server.APP_REVISION}), flush=True)
    server._serve_until_stopped(httpd)


if __name__ == "__main__":
    main()
