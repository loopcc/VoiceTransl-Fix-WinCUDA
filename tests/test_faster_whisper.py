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
            self.assertEqual(entry['dir'], 'crispasr/faster_whisper/models')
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
            'file': 'fw-demo', 'dir': 'crispasr/faster_whisper/models', 'repo': 'o/r',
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
            'file': 'fw-demo', 'dir': 'crispasr/faster_whisper/models', 'repo': 'owner/repo',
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


class LegacyModelRootMigrationTests(unittest.TestCase):
    def test_legacy_faster_whisper_models_move_under_crispasr(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            legacy = base / 'faster_whisper' / 'models'
            new_root = base / 'crispasr' / 'faster_whisper' / 'models'
            old_model = legacy / 'fw-demo' / 'model.bin'
            old_model.parent.mkdir(parents=True)
            old_model.write_bytes(b'x')
            with mock.patch.object(app, 'FW_MODEL_ROOT', new_root), \
                    mock.patch.object(app, 'FW_MODEL_ROOT_LEGACY', legacy):
                moved = app._migrate_legacy_fw_models()
                self.assertEqual(moved, ['fw-demo'])
                self.assertTrue((new_root / 'fw-demo' / 'model.bin').is_file())
                self.assertFalse(legacy.exists())
                self.assertFalse(legacy.parent.exists())

    def test_migration_does_not_overwrite_existing_new_model(self):
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            legacy = base / 'faster_whisper' / 'models'
            new_root = base / 'crispasr' / 'faster_whisper' / 'models'
            (legacy / 'fw-demo').mkdir(parents=True)
            (legacy / 'fw-demo' / 'model.bin').write_bytes(b'old')
            (new_root / 'fw-demo').mkdir(parents=True)
            (new_root / 'fw-demo' / 'model.bin').write_bytes(b'new')
            with mock.patch.object(app, 'FW_MODEL_ROOT', new_root), \
                    mock.patch.object(app, 'FW_MODEL_ROOT_LEGACY', legacy):
                moved = app._migrate_legacy_fw_models()
                self.assertEqual(moved, [])
                self.assertEqual((new_root / 'fw-demo' / 'model.bin').read_bytes(), b'new')
                self.assertTrue((legacy / 'fw-demo' / 'model.bin').is_file())


class FwAsrSegmentCleanTests(unittest.TestCase):
    def test_drops_silence_window_hallucinations(self):
        import fw_asr
        segs = [(i * 30.0, i * 30.0 + 30.0, 'ご視聴ありがとうございました') for i in range(7)]
        segs.append((210.0, 213.5, 'すごい格好してるじゃん'))          # 3.5s 正常短句保留
        segs.append((250.0, 252.0, 'ご視聴ありがとうございました'))    # 2s 真说了同样的话保留
        segs.append((300.0, 330.0, 'これは普通に長い台詞なので三十秒あっても消してはいけない文章です'))  # >25 字保留
        out = fw_asr._clean_segments(segs)
        self.assertEqual([t for _, _, t in out], [
            'すごい格好してるじゃん',
            'ご視聴ありがとうございました',
            'これは普通に長い台詞なので三十秒あっても消してはいけない文章です',
        ])
        self.assertEqual(out[0][0], 210.0)

    def test_drops_stock_phrase_over_long_span(self):
        import fw_asr
        segs = [
            (0.0, 30.0, 'おやすみなさい'),
            (30.0, 45.0, '最後までご視聴ありがとうございました'),
            (50.0, 53.0, 'おやすみなさい'),   # 3s 真实道晚安保留
        ]
        out = fw_asr._clean_segments(segs)
        self.assertEqual([(s, e, t) for s, e, t in out], [(50.0, 53.0, 'おやすみなさい')])

    def test_collapses_consecutive_repetition_loops(self):
        import fw_asr
        segs = [(36.0 + i, 37.0 + i, 'ん?') for i in range(11)]          # 11 连「ん?」→ 1 条
        segs += [(60.0 + i, 61.0 + i, 'いいですか?') for i in range(3)]   # 3 连长句 → 1 条
        segs += [(80.0, 82.0, '気持ちいいね'), (82.0, 84.0, '気持ちいいね')]  # 长句只 2 连 → 保留 2 条
        segs += [(90.0, 91.0, 'ん'), (95.0, 96.0, 'ん')]                 # 间隔 4s → 不合并
        out = fw_asr._clean_segments(segs)
        self.assertEqual(len(out), 1 + 1 + 2 + 2)
        self.assertEqual(out[0], (36.0, 47.0, 'ん?'))
        self.assertEqual(out[1], (60.0, 63.0, 'いいですか?'))
        self.assertEqual([t for _, _, t in out[2:4]], ['気持ちいいね', '気持ちいいね'])
        self.assertEqual([s for s, _, _ in out[4:]], [90.0, 95.0])

    def test_punctuation_and_space_variants_count_as_same_line(self):
        import fw_asr
        segs = [(0.0, 1.0, 'ん?'), (1.0, 2.0, 'ん？'), (2.0, 3.0, ' ん ? ')]
        out = fw_asr._clean_segments(segs)
        self.assertEqual(out, [(0.0, 3.0, 'ん?')])


class FwAsrHallucinationRecoveryTests(unittest.TestCase):
    def test_recovers_real_speech_from_hallucinated_window(self):
        import fw_asr

        class FakeModel:
            def __init__(self):
                self.calls = []

            def transcribe(self, audio, **kwargs):
                import types
                self.calls.append(len(audio))
                segs = [
                    types.SimpleNamespace(start=1.0, end=4.0, text='本当の台詞です'),
                    types.SimpleNamespace(start=5.0, end=8.0, text='もう一言'),
                ]
                return iter(segs), types.SimpleNamespace(language='ja')

        model = FakeModel()
        audio = [0.0] * (30 * fw_asr._SAMPLE_RATE)
        spans = [(0.0, 30.0)]
        recovered = fw_asr._recover_hallucinated_spans(
            model, audio, fw_asr._SAMPLE_RATE, spans,
            dict(language='ja', task='transcribe', beam_size=5, vad_filter=False,
                 condition_on_previous_text=False, without_timestamps=False),
        )
        self.assertEqual(recovered, [(1.0, 4.0, '本当の台詞です'), (5.0, 8.0, 'もう一言')])
        self.assertEqual(len(model.calls), 1)

    def test_hallucination_spans_only_targets_junk_windows(self):
        import fw_asr
        segs = [
            (0.0, 30.0, 'ご視聴ありがとうございました'),
            (30.0, 33.0, '普通の台詞です'),
            (33.0, 48.0, 'おやすみなさい'),
            (60.0, 90.0, 'これは長い台詞なので三十秒かかっても幻聴ではないと判断されるべき文章です'),
        ]
        self.assertEqual(fw_asr._hallucination_spans(segs), [(0.0, 30.0), (33.0, 48.0)])


class FwAsrWorkerVadTests(unittest.TestCase):
    def test_worker_disables_vad_without_a_switch(self):
        import types
        import wave
        import fw_asr

        parser = fw_asr._build_parser()
        self.assertNotIn('--no-vad', parser._option_string_actions)

        captured = {}

        class FakeModel:
            def transcribe(self, audio, **kwargs):
                captured.update(kwargs)
                return iter(()), types.SimpleNamespace(language='ja')

        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            model_dir = base / 'model'
            model_dir.mkdir()
            (model_dir / 'model.bin').write_bytes(b'x')
            wav_path = base / 'in.wav'
            with wave.open(str(wav_path), 'wb') as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(16000)
                handle.writeframes(b'\x00\x00' * 16000)
            out_path = base / 'out.srt'
            with mock.patch.object(fw_asr, '_load_model',
                                   return_value=(FakeModel(), 'cpu', 'int8')):
                rc = fw_asr.main([
                    '--model', str(model_dir),
                    '--input', str(wav_path),
                    '--output', str(out_path),
                    '--language', 'ja',
                ])
            self.assertEqual(rc, 0)
            self.assertTrue(out_path.is_file())
        self.assertIs(captured.get('vad_filter'), False)

    def test_worker_srt_output_applies_hallucination_and_loop_cleanup(self):
        import types
        import wave
        import fw_asr

        class FakeSeg:
            def __init__(self, start, end, text):
                self.start, self.end, self.text = start, end, text

        class FakeModel:
            def transcribe(self, audio, **kwargs):
                if len(audio) < 500000:
                    # 单窗重解码（30s 切片）：返回被整窗幻听吞掉的真实台词
                    segs = [FakeSeg(0.5, 3.0, '本物の台詞です')]
                else:
                    segs = [
                        FakeSeg(0.0, 30.0, 'ご視聴ありがとうございました'),
                        FakeSeg(30.0, 31.0, 'ん?'),
                        FakeSeg(31.0, 32.0, 'ん?'),
                        FakeSeg(32.0, 33.0, 'ん?'),
                        FakeSeg(40.0, 43.0, '普通の台詞です'),
                    ]
                return iter(segs), types.SimpleNamespace(language='ja')

        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            model_dir = base / 'model'
            model_dir.mkdir()
            (model_dir / 'model.bin').write_bytes(b'x')
            wav_path = base / 'in.wav'
            with wave.open(str(wav_path), 'wb') as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(16000)
                handle.writeframes(b'\x00\x00' * (35 * 16000))
            out_path = base / 'out.srt'
            with mock.patch.object(fw_asr, '_load_model',
                                   return_value=(FakeModel(), 'cpu', 'int8')):
                rc = fw_asr.main([
                    '--model', str(model_dir),
                    '--input', str(wav_path),
                    '--output', str(out_path),
                    '--language', 'ja',
                ])
            self.assertEqual(rc, 0)
            body = out_path.read_text(encoding='utf-8')
        self.assertNotIn('ご視聴ありがとうございました', body)
        self.assertEqual(body.count('ん?'), 1)
        self.assertIn('00:00:30,000 --> 00:00:33,000', body)
        self.assertIn('普通の台詞です', body)
        self.assertIn('本物の台詞です', body)      # 从整窗幻听里重解码找回
        self.assertIn('00:00:00,500 --> 00:00:03,000', body)


class RepetitionCleanTests(unittest.TestCase):
    def test_collapses_inline_char_and_unit_loops(self):
        import repetition_clean as rc
        self.assertEqual(rc.collapse_repetitions('あ' * 8 + ' ' + 'あ' * 5), 'ああああ ああああ')
        self.assertEqual(rc.collapse_repetitions('おいっこいっこいっこいっこいっこ'), 'おいっこいっこいっこいっこ')
        self.assertEqual(rc.collapse_repetitions('喂' * 191), '喂喂喂喂')
        self.assertEqual(rc.collapse_repetitions('あ、あ、あ、あ、あ、あ'), 'あ、あ、あ')
        self.assertEqual(rc.collapse_repetitions('はっはっはっはっはっはっ'), 'はっはっはっはっ')
        self.assertEqual(rc.collapse_repetitions('啊啊啊啊啊啊啊啊 啊啊啊啊啊'), '啊啊啊啊 啊啊啊啊')

    def test_keeps_normal_text_unchanged(self):
        import repetition_clean as rc
        for text in ('これは普通の台詞です', 'そうだね', '哈哈哈', 'だめだめ', '呵呵呵呵',
                     '喂喂喂喂', '等等等等', '不行不行不行不行', '嗯，好的。', ''):
            self.assertEqual(rc.collapse_repetitions(text), text)

    def test_clean_segments_applies_inline_collapse(self):
        import fw_asr
        segs = [
            (0.0, 2.0, 'おいっこいっこいっこいっこいっこ'),
            (2.0, 3.0, 'ああああああああ あああああ'),
        ]
        out = fw_asr._clean_segments(segs)
        self.assertEqual([t for _, _, t in out], ['おいっこいっこいっこいっこ', 'ああああ ああああ'])

    def test_prompt2srt_make_srt_sanitizes_message(self):
        import json
        import prompt2srt
        with tempfile.TemporaryDirectory() as temp:
            src = Path(temp) / 'in.json'
            out = Path(temp) / 'out.srt'
            src.write_text(json.dumps([{'start': 0.0, 'end': 2.0, 'message': '喂' * 50}], ensure_ascii=False),
                           encoding='utf-8')
            prompt2srt.make_srt(str(src), str(out))
            body = out.read_text(encoding='utf-8')
        self.assertIn('喂喂喂喂', body)
        self.assertNotIn('喂' * 5, body)


if __name__ == '__main__':
    unittest.main()
