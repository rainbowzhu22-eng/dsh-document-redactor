# -*- coding: utf-8 -*-
"""束完整性：package.json 声明的入口/补丁/文件清单必须自洽。

起因：发布包里曾混进 __pycache__（files 白名单优先于 .gitignore），说明
"包里到底有什么"从来没有被验证过。这里不跑 DSH，只证明束的元数据与文件
是一致的——DSH 按 name 解析插件、按 bundle.patch 插入行、按 main 加载入口，
任何一处对不上，装上去就是静默不生效。
"""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

# 宿主实际会碰到的文件，任何一个掉出 files 白名单，安装后就缺件
REQUIRED_ENTRIES = [
    'index.js', 'service.js', 'runtime.js', 'runtime.py', 'client.js',
    'rules_check.py', 'presentation.py', 'workbench.js', 'workbench.css',
    'cordis.patch.yml', 'core',
]


class BundleManifest(unittest.TestCase):
    def setUp(self):
        self.pkg = json.loads((ROOT / 'package.json').read_text(encoding='utf-8'))

    def test_main_entry_exists(self):
        main = self.pkg.get('main')
        self.assertTrue(main, 'package.json 缺少 main')
        self.assertTrue((ROOT / main).is_file(), f'main 不存在：{main}')

    def test_bundle_patch_exists_and_names_the_package(self):
        patch = self.pkg['dsh']['bundle']['patch']
        path = ROOT / patch
        self.assertTrue(path.is_file(), f'补丁文件不存在：{patch}')
        text = path.read_text(encoding='utf-8')
        self.assertIn(self.pkg['name'], text,
                      f'补丁里没有包名 {self.pkg["name"]}，DSH 将无法解析该行')

    def test_required_entries_are_packaged(self):
        files = self.pkg.get('files') or []
        for entry in REQUIRED_ENTRIES:
            self.assertIn(entry, files, f'{entry} 不在 files 白名单里，安装后会缺件')

    def test_declared_files_exist_on_disk(self):
        for entry in self.pkg.get('files') or []:
            self.assertTrue((ROOT / entry).exists(), f'files 里的 {entry} 在仓库里不存在')

    def test_client_declaration_is_complete(self):
        client = self.pkg['dsh']['client']
        self.assertEqual(client['platform'], 'web')
        self.assertTrue(client.get('inject'), 'client.inject 为空，客户端插件不会挂载')

    def test_engine_files_are_packaged_with_core(self):
        """core 目录整体入包，因此引擎与 _vault 都在包里；单独钉一下 _vault。"""
        self.assertIn('core', self.pkg['files'])
        self.assertTrue((ROOT / 'core/scripts/_vault.py').is_file())


if __name__ == '__main__':
    unittest.main()
