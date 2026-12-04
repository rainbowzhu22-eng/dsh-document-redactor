"""Bounded fault injection; no installed plugin or real document is changed."""
import http.client
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import textwrap
import threading
import unittest
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "release-prep/candidate-1.5.0"
if not PACKAGE.is_dir():
    PACKAGE = ROOT / "package" if (ROOT / "package").is_dir() else ROOT
PREFIX = "import sys;sys.path[:0]=" + repr([str(PACKAGE), str(PACKAGE / "core/scripts")]) + "\n"


def run_probe(code):
    result = subprocess.run([sys.executable, "-B", "-c", PREFIX + textwrap.dedent(code)],
                            capture_output=True, text=True, timeout=12)
    if result.returncode:
        raise AssertionError(result.stderr[-2000:])
    return json.loads(result.stdout)


class ServiceDiagnosticsTest(unittest.TestCase):
    def test_formal_runtime_health_and_fictional_text_upload(self):
        with tempfile.TemporaryDirectory(prefix="redactor-runtime-directed-") as temporary:
            root = Path(temporary)
            with (root / "stderr.log").open("w") as stderr:
                process = subprocess.Popen([sys.executable, "-B", str(PACKAGE / "runtime.py"),
                                            "serve", "--data-root", str(root)],
                                           stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                           stderr=stderr, text=True)
                ready = queue.Queue()
                threading.Thread(target=lambda: ready.put(process.stdout.readline()), daemon=True).start()
                try:
                    event = json.loads(ready.get(timeout=8))
                    port = urlsplit(event["url"]).port
                    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                    connection.request("GET", "/health")
                    health = connection.getresponse()
                    self.assertEqual(health.status, 200)
                    self.assertEqual(json.loads(health.read())["service"], "contract_app_server")
                    connection.close()
                    boundary = "directed-fictional-boundary"
                    parts = []
                    for name, value in [("mode", "redact"), ("redaction_policy", "preserve_transaction")]:
                        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n')
                    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="fictional.txt"\r\nContent-Type: text/plain\r\n\r\nContact: fictional@example.test\r\n--{boundary}--\r\n')
                    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                    connection.request("POST", "/api/upload", "".join(parts).encode(),
                                       {"Content-Type": "multipart/form-data; boundary=" + boundary})
                    response = connection.getresponse()
                    payload = json.loads(response.read())
                    self.assertEqual(response.status, 200, payload)
                    self.assertTrue(payload["ok"], payload)
                    connection.close()
                finally:
                    process.stdin.close()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=2)
                    process.stdout.close()
                self.assertEqual(process.returncode, 0, (root / "stderr.log").read_text()[-2000:])
                log = (root / "service-diagnostics.log").read_text()
                version = json.loads((PACKAGE / "package.json").read_text())["version"]
                self.assertIn('"plugin_version": ' + json.dumps(version), log)
                self.assertIn('"phase": "listening"', log)
                self.assertIn('"phase": "stopped"', log)
                self.assertNotIn("fictional@example.test", log)

    def test_healthy_service_refreshes_deadline_and_shutdown_cancels_dump(self):
        result = run_probe('''
            import tempfile, threading, time, json
            from pathlib import Path
            from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
            from runtime import ServiceDiagnostics
            class Handler(BaseHTTPRequestHandler):
                def do_GET(self):
                    body=b'{"service":"contract_app_server"}'
                    self.send_response(200);self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
                def log_message(self,*args): pass
            server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            with tempfile.TemporaryDirectory() as directory:
                root=Path(directory)
                diagnostics=ServiceDiagnostics(root,'fixture',timeout=.25,interval=.02,request_timeout=.05)
                diagnostics.monitor(server.server_port)
                time.sleep(.4);diagnostics.close();time.sleep(.3)
                log=(root/'service-diagnostics.log').read_text()
                print(json.dumps({'dumped':'Timeout (' in log,'stopped':'"phase": "stopped"' in log}))
            server.shutdown();server.server_close();thread.join()
        ''')
        self.assertEqual(result, {"dumped": False, "stopped": True})

    @unittest.skipIf(sys.platform == "win32", "POSIX native GIL fault injection; Windows backend has separate native CI")
    def test_native_gil_stall_writes_stack_without_killing_the_service(self):
        result = run_probe('''
            import ctypes, tempfile, json
            from pathlib import Path
            from runtime import ServiceDiagnostics
            with tempfile.TemporaryDirectory() as directory:
                root=Path(directory)
                diagnostics=ServiceDiagnostics(root,'fixture',timeout=.15)
                sensitive_local='SYNTHETIC_LOCAL_VALUE_MUST_NOT_APPEAR'
                # PyDLL retains the GIL during this call; a Python Timer cannot run.
                native=ctypes.PyDLL(None)
                native.sleep.argtypes=[ctypes.c_uint];native.sleep.restype=ctypes.c_uint
                native.sleep(1)
                diagnostics.close()
                log=(root/'service-diagnostics.log').read_text()
                print(json.dumps({'dumped':'Timeout (' in log and 'File "<string>"' in log,
                                  'leaked':sensitive_local in log,'continued':True}))
        ''')
        self.assertEqual(result, {"dumped": True, "leaked": False, "continued": True})

    def test_hung_ocr_worker_does_not_block_http_and_is_reaped(self):
        result = run_probe('''
            import json, tempfile, threading, http.client, time
            from pathlib import Path
            import contract_app_server as server
            from contract_pdf_win_ocr import OcrClient, OcrError
            with tempfile.TemporaryDirectory() as directory:
                server.os.environ['CONTRACT_DESENSITIZER_RULES_DIR']=str(Path(directory)/'rules')
                server.D.enforce_offline=lambda:None
                httpd=server.start_app_server('127.0.0.1',0,str(Path(directory)/'sessions'))
                serving=threading.Thread(target=httpd.serve_forever,daemon=True);serving.start()
                client=OcrClient(worker_cmd=[sys.executable,'-c','import time;time.sleep(5)'],start_timeout=.25)
                result={}
                def prewarm():
                    try:client.prewarm()
                    except OcrError:result['ocr_failed']=True
                worker=threading.Thread(target=prewarm,daemon=True);worker.start()
                connection=http.client.HTTPConnection('127.0.0.1',httpd.server_port,timeout=1)
                connection.request('GET','/health');response=connection.getresponse()
                result['http_ok']=response.status==200 and json.loads(response.read())['service']=='contract_app_server'
                connection.close();worker.join(3)
                result['prewarm_finished']=not worker.is_alive()
                result['worker_reaped']=client._process is None
                client.stop();httpd.shutdown();httpd.server_close();serving.join()
                print(json.dumps(result))
        ''')
        self.assertEqual(result, {"http_ok": True, "ocr_failed": True,
                                  "prewarm_finished": True, "worker_reaped": True})


if __name__ == "__main__":
    unittest.main()
