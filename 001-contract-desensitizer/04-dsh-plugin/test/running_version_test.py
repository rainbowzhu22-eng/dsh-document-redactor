"""The visible version must identify the service that rendered the page."""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

PLUGIN = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(PLUGIN), str(PLUGIN / 'core/scripts')]
import contract_app_ui as ui
import contract_pdf_ui as pdf_ui
import contract_xlsx_ui as xlsx_ui
import presentation


class RunningVersionTest(unittest.TestCase):
    def setUp(self):
        self.previous = ui.APP_VERSION

    def tearDown(self):
        ui.APP_VERSION = self.previous

    def renderer(self, version):
        class Handler:
            def _send_html(self, body, code=200):
                return body, code
        presentation.install(SimpleNamespace(APP_VERSION=version, AppHandler=Handler))
        return Handler()

    def test_all_document_pages_show_the_running_service_version(self):
        handler = self.renderer('9.8.7-rc.2')
        pages = [ui.build_upload_page(), pdf_ui.page('synthetic'),
                 xlsx_ui.page('synthetic', {}), ui.build_history_page({'items': []})]
        for page in pages:
            with self.subTest(page=page[:60]):
                rendered, code = handler._send_html(page)
                self.assertEqual(code, 200)
                self.assertEqual(rendered.count('id="redactor-running-version"'), 1)
                self.assertIn('当前运行 v9.8.7-rc.2', rendered)
                self.assertIn('data-running-version="9.8.7-rc.2"', rendered)

    def test_footer_does_not_keep_the_legacy_template_version(self):
        handler = self.renderer('9.8.7')
        rendered, _ = handler._send_html(ui.build_upload_page())
        self.assertIn('<b>v9.8.7</b>', rendered)
        self.assertNotIn('<b>v1.3.0</b>', rendered)

    def test_unknown_version_is_explicit_and_never_fabricated(self):
        handler = self.renderer('<untrusted-version>')
        rendered, code = handler._send_html('<html><body class="review"><main>review</main></body></html>', 404)
        self.assertEqual(code, 404)
        self.assertIn('运行版本未确认', rendered)
        self.assertNotIn('<untrusted-version>', rendered)
        self.assertIn('<body class="review"><div id="redactor-running-version"', rendered)


if __name__ == '__main__':
    unittest.main()
