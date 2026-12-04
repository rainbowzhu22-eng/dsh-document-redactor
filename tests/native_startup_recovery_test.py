"""Cold-process native loading and real persisted PDF recovery, with synthetic input."""
import http.client
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
CANDIDATE = Path(os.environ.get('REDACTOR_TEST_PACKAGE_DIR', ROOT / 'release-prep/candidate-1.5.0'))
SID = 'abcdef123456'


class NativeStartupRecovery(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='redactor-native-recovery-')
        self.root = Path(self.temporary.name)
        self.process = None
        self.log = None

    def tearDown(self):
        if self.process:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=4)
            except subprocess.TimeoutExpired:
                if os.name == 'nt':
                    subprocess.run(['taskkill', '/PID', str(self.process.pid), '/T', '/F'], capture_output=True, timeout=5)
                else:
                    self.process.kill()
                self.process.wait(timeout=3)
            self.process.stdout.close()
        if self.log:
            self.log.close()
        self.temporary.cleanup()

    def seed_pdf(self):
        code = '''
import sys
from pathlib import Path
sys.path.insert(0,sys.argv[1]+'/core/scripts')
from reportlab.pdfgen import canvas
import contract_pdf_project as P
root=Path(sys.argv[2]);source=root/'synthetic.pdf'
c=canvas.Canvas(str(source),pagesize=(300,220))
for i in range(18):
 c.drawString(24,150,'Synthetic recovery page %d. Public content.'%(i+1));c.showPage()
c.save()
p=P.create(str(root/'sessions'),'abcdef123456',str(source),'synthetic.pdf')
assert p['stage']=='processing' and p['done']==0 and len(p['pages'])==18
'''
        subprocess.run([sys.executable, '-B', '-c', code, str(CANDIDATE), str(self.root)],
                       check=True, capture_output=True, timeout=10)
        self.source = (self.root/'sessions'/SID/'private/original.pdf').read_bytes()

    def launch(self, package, allow_unready=False):
        # Observe import ordering without replacing NumPy, OCR, PDF processing,
        # recovery, or any production function.
        audit = self.root/'audit'; audit.mkdir()
        audit_file = self.root/'native-import.jsonl'
        hook = '''import sys, threading, json, os, traceback
class NativeAudit:
 def find_spec(self,name,path=None,target=None):
  if name=='numpy' and os.path.basename(sys.argv[0])=='runtime.py':
   with open(AUDIT,'a') as stream:
    stream.write(json.dumps({'pid':os.getpid(),'module':name,'thread':threading.current_thread().name,'main':threading.current_thread() is threading.main_thread(),'diagnostics_exists':os.path.exists(DIAGNOSTICS),'threads':[t.name for t in threading.enumerate()],'callers':[(os.path.basename(f.filename),f.name) for f in traceback.extract_stack(limit=12)]})+'\\n')
  return None
sys.meta_path.insert(0,NativeAudit())
'''
        (audit/'sitecustomize.py').write_text('AUDIT='+repr(str(audit_file))+'\nDIAGNOSTICS='+repr(str(self.root/'service-diagnostics.log'))+'\n'+hook)
        env = dict(os.environ, PYTHONPATH=str(audit), PYTHONDONTWRITEBYTECODE='1')
        self.log = (self.root/'service.log').open('w')
        self.process = subprocess.Popen([sys.executable, '-B', str(package/'runtime.py'), 'serve', '--data-root', str(self.root)],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log, text=True, env=env)
        ready = queue.Queue()
        threading.Thread(target=lambda: ready.put(self.process.stdout.readline()), daemon=True).start()
        try:
            line = ready.get(timeout=15)
        except queue.Empty:
            if allow_unready and audit_file.exists() and self.process.poll() is None:
                # The old startup may itself get stuck after the worker begins
                # importing. Its audit still proves the unsafe import ordering.
                return audit_file
            raise
        self.assertTrue(line, (self.root/'service.log').read_text()[-2000:])
        event = json.loads(line)
        self.port = urlsplit(event['url']).port
        return audit_file

    def test_released_dev6_cold_numpy_load_occurs_after_service_threads_start(self):
        self.seed_pdf()
        package = Path(os.environ.get('REDACTOR_TEST_BASELINE_DIR', self.root/'baseline/package'))
        if 'REDACTOR_TEST_BASELINE_DIR' not in os.environ:
            with tarfile.open(ROOT/'dist/dsh-document-redactor-1.5.0-dev.6-release.tgz') as archive:
                for member in archive.getmembers():
                    relative = Path(member.name)
                    self.assertTrue(member.isfile() and not relative.is_absolute() and '..' not in relative.parts)
                    path = self.root/'baseline'/relative
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(archive.extractfile(member).read()); path.chmod(member.mode)
        audit = self.launch(package, allow_unready=True)
        deadline = time.monotonic()+15
        while not audit.exists() and time.monotonic()<deadline:
            time.sleep(.05)
        self.assertTrue(audit.exists())
        event = json.loads(audit.read_text().splitlines()[0])
        self.assertEqual(event['pid'], self.process.pid)
        # Which thread wins the first import is a race: Windows prewarm can win
        # instead of PDF recovery. The unsafe invariant is loading AFTER the
        # diagnostic/service threads are already allowed to start.
        self.assertTrue(event['diagnostics_exists'], event)
        # ServiceDiagnostics creates a CPython native watchdog before serve().
        # That watchdog is not listed by threading.enumerate(). Newer Windows
        # dependencies can load NumPy during serve() imports before Python job
        # threads start, so requiring a particular Python thread would be wrong.
        print('released ordering evidence:', json.dumps(event), flush=True)

    def test_corrected_cold_start_recovers_18_pages_while_health_stays_responsive(self):
        self.seed_pdf()
        audit = self.launch(CANDIDATE)
        event = json.loads(audit.read_text().splitlines()[0])
        self.assertEqual(event['pid'], self.process.pid)
        self.assertTrue(event['main'], event)
        self.assertFalse(event['diagnostics_exists'], event)
        self.assertFalse(any(name.startswith(('pdf-job-', 'service-health-watch', 'pdf-ocr-'))
                             for name in event['threads']), event)
        sys.path.insert(0, str(CANDIDATE/'core/scripts'))
        from contract_pdf_project import load as load_project
        deadline = time.monotonic()+45
        health_checks = 0
        while time.monotonic()<deadline:
            connection = http.client.HTTPConnection('127.0.0.1', self.port, timeout=2)
            try:
                connection.request('GET','/health'); response=connection.getresponse()
                self.assertEqual(response.status,200)
                self.assertEqual(json.loads(response.read())['service'],'contract_app_server')
                health_checks+=1
            finally:
                connection.close()
            # Use the same bounded transient Windows file-lock retry as the app.
            # Persistent read errors remain failures.
            project=load_project(str(self.root/'sessions'), SID)
            if project['stage'] not in ('pending','processing'):
                break
            time.sleep(.05)
        self.assertEqual(project['stage'],'review',project.get('error'))
        self.assertEqual(project['done'],18)
        failed_pixels = [dict(page=p['page'], pixel_detection=p.get('pixel_detection'),
                              pixel_error=p.get('pixel_error'), ocr=p.get('ocr'),
                              ocr_error=p.get('error'), supplement_error=p.get('supplement_error'))
                         for p in project['pages'] if p.get('pixel_detection') not in ('complete','partial')]
        print('recovery diagnostics:',json.dumps(dict(native=event,done=project['done'],
              stage=project['stage'],health_checks=health_checks,
              failed_pixel_pages=failed_pixels[:3],failed_pixel_count=len(failed_pixels))),flush=True)
        self.assertFalse(failed_pixels, failed_pixels[:3])
        self.assertEqual((self.root/'sessions'/SID/'private/original.pdf').read_bytes(),self.source)
        print('corrected recovery evidence:',json.dumps(dict(native=event,done=project['done'],stage=project['stage'],health_checks=health_checks,original_preserved=True)),flush=True)

    def test_native_init_failure_prevents_binding_and_recovery(self):
        code = '''
import sys,tempfile
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,sys.argv[1]+'/core/scripts')
import contract_app_server as S
with tempfile.TemporaryDirectory() as directory:
 with patch('importlib.import_module',side_effect=ImportError('controlled native init failure')):
  with patch.object(S,'ContractHTTPServer') as binding,patch.object(S,'_recover_pdf_jobs') as recovery:
   try:S.start_app_server('127.0.0.1',0,directory)
   except ImportError:pass
   else:raise AssertionError('startup accepted failed native initialization')
   binding.assert_not_called();recovery.assert_not_called()
   assert not (Path(directory)/'service-state.json').exists()
'''
        subprocess.run([sys.executable,'-B','-c',code,str(CANDIDATE)],check=True,capture_output=True,timeout=10)


if __name__ == '__main__':
    unittest.main()
