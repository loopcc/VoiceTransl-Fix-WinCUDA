"""faster-whisper（CTranslate2）听写引擎支持相关测试。

覆盖：模型目录发现/后端推断、多文件模型的完整性校验与下载流程、worker 命令行构造、
进度行解析、以及目录型模型体积统计（显存让位逻辑用）。
"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import app


class FasterWhisperCatalogTests(unittest.TestCase):
    def test_ct2_models_are_catalogued_and_listed_for_download(self):
        for key, repo, dirname in (
            ('asr-fw-large-v3', 'Systran/faster-whisper-large-v3', 'faster-whisper-large-v3'),
            ('asr-fw-turbo', 'mobiuslabsgmbh/faster-whisper-large-v3-turbo',
             'faster-whisper-large-v3-turbo'),
        ):
            entry = app.MODEL_CATALOG[key]
            self.assertIn(key, app.MODEL_DOWNLOAD_GROUPS['asr'])
            self.assertIn(key, app.MODEL_LABELS)
            self.assertEqual(entry['dir'], 'faster_whisper/models')
            self.assertEqual(entry['file'], dirname)
            self.assertEqual(entry['repo'], repo)
            self.assertEqual(entry['ms_repo'], repo)
            self.assertEqual(entry['bytes'], sum(size for _, size in entry['files']))
            urls = app.model_download_urls(key)
            self.assertTrue(urls[0].startswith('https://www.modelscope.cn/models/'))
            self.assertTrue(urls[0].endswith('/model.bin'))

    def test_directory_model_is_discovered_and_maps_to_faster_whisper_backend(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / 'models'
            model_dir = root / 'faster-whisper-large-v3-turbo'
            model_dir.mkdir(parents=True)
            (model_dir / 'model.bin').write_bytes(b'x' * 2048)
            with mock.patch.object(app, 'FW_MODEL_ROOT', root):
                self.assertEqual(app._list_faster_whisper_models(), ['faster-whisper-large-v3-turbo'])
                self.assertTrue(app._is_faster_whisper_model('faster-whisper-large-v3-turbo'))
                self.assertFalse(app._is_faster_whisper_model('whisper-large-v3-turbo-F16.gguf'))
                self.assertFalse(app._is_faster_whisper_model('不存在的模型'))
                self.assertEqual(
                    app._recommended_backend_for_model('faster-whisper-large-v3-turbo'),
                    'faster-whisper',
                )
                self.assertEqual(app._list_asr_models(), ['faster-whisper-large-v3-turbo'])

    def test_model_present_requires_every_file_of_ct2_directory(self):
        key = '__test_fw_present__'
        files = [('config.json', 10), ('tokenizer.json', 20), ('model.bin', 600 * 1024)]
        app.MODEL_CATALOG[key] = {
            'file': 'fw-demo', 'dir': 'faster_whisper/models', 'repo': 'o/r',
            'bytes': sum(size for _, size in files), 'files': files,
        }
        try:
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                base = root / 'fw-demo'
                base.mkdir()
                with mock.patch.object(app, 'FW_MODEL_ROOT', root):
                    self.assertFalse(app.model_present(key))
                    for name, size in files:
                        (base / name).write_bytes(b'x' * size)
                    self.assertTrue(app.model_present(key))
                    (base / 'config.json').write_bytes(b'x' * 5)
                    self.assertFalse(app.model_present(key))
        finally:
            app.MODEL_CATALOG.pop(key, None)

    def test_download_ct2_directory_fetches_all_files_with_offset_progress(self):
        key = '__test_fw_download__'
        files = [('config.json', 10), ('model.bin', 600 * 1024)]
        entry = {
            'file': 'fw-demo', 'dir': 'faster_whisper/models', 'repo': 'owner/repo',
            'ms_repo': 'mirror/repo', 'bytes': sum(size for _, size in files), 'files': files,
        }
        app.MODEL_CATALOG[key] = entry
        calls = []
        progress = []

        def fake_download(url, dest, on_progress=None, timeout=30, use_proxy=True, cancel=None):
            size = dict(files)[Path(dest).name]
            calls.append((url, Path(dest).name))
            Path(dest).parent.mkdir(parents=True, exist_ok=True)
            Path(dest).write_bytes(b'x' * size)
            if on_progress:
                on_progress(size, size)

        try:
            with tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                with mock.patch.object(app, 'FW_MODEL_ROOT', root), \
                        mock.patch.object(app, '_download_to', fake_download):
                    result = app.download_catalog_model(
                        key, on_progress=lambda done, total: progress.append((done, total)),
                    )
                self.assertTrue(result.is_file())
                self.assertEqual(result.name, 'model.bin')
                self.assertEqual({name for _, name in calls}, {'config.json', 'model.bin'})
                self.assertTrue(all(url.startswith('https://www.modelscope.cn/') for url, _ in calls))
                self.assertTrue(progress)
                self.assertEqual(progress[-1][0], entry['bytes'])
                self.assertEqual(progress[-1][1], entry['bytes'])
                self.assertEqual((root / 'fw-demo' / 'config.json').stat().st_size, 10)
        finally:
            app.MODEL_CATALOG.pop(key, None)

    def test_worker_command_and_progress_regex(self):
        cmd = app._build_fw_asr_command(
            'in.wav', 'out.srt', 'faster-whisper-large-v3-turbo', 'ja', max_chars=30,
        )
        joined = ' '.join(cmd)
        self.assertIn('fw_asr', joined)
        self.assertIn('--model', cmd)
        self.assertEqual(cmd[cmd.index('--language') + 1], 'ja')
        self.assertEqual(cmd[cmd.index('--max-chars') + 1], '30')
        plain = app._build_fw_asr_command('in.wav', 'out.srt', 'faster-whisper-large-v3', 'auto')
        self.assertNotIn('--max-chars', plain)
        match = app._FW_PROGRESS_RE.search('FWASR_PROGRESS 37%')
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), '37')

    def test_model_size_for_directory_counts_all_files(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            model_dir = root / 'fw-demo'
            model_dir.mkdir()
            (model_dir / 'model.bin').write_bytes(b'x' * (2 * 1024 * 1024))
            (model_dir / 'config.json').write_bytes(b'x' * 1024)
            with mock.patch.object(app, 'FW_MODEL_ROOT', root):
                self.assertEqual(app._model_mb('fw-demo'), 2)


if __name__ == '__main__':
    unittest.main()
