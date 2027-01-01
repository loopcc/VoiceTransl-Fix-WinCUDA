import os
import sys
import tempfile
import unittest
from pathlib import Path

_ORIGINAL_STDOUT = sys.stdout
_ORIGINAL_STDERR = sys.stderr
import app  # noqa: E402
sys.stdout = _ORIGINAL_STDOUT
sys.stderr = _ORIGINAL_STDERR

from asr_segment_post import (  # noqa: E402
    postprocess_cohere_srt,
    segments_from_crispasr_json,
    split_text_sentences,
)


PARAM_TEMPLATE = (
    '$crispasr_executable --backend $backend --model $model_file '
    '--aligner-model $aligner_file --force-aligner --language $language '
    '--output-srt --output-file $output_file --file $input_file '
    '--split-on-punct --vad --vad-model firered --vad-threshold 0.3 '
    '--vad-min-silence-duration-ms 200 --max-new-tokens 96 --frequency-penalty 0.8'
)


class CohereCommandTests(unittest.TestCase):
    def _build(self, backend):
        old_cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as temp_dir:
            try:
                os.chdir(temp_dir)
                fake_dir = Path(temp_dir) / 'crispasr'
                fake_dir.mkdir()
                (fake_dir / ('crispasr.exe' if os.name == 'nt' else 'crispasr')).write_bytes(b'stub')
                (fake_dir / 'qwen3-forced-aligner-0.6b-f16.gguf').write_bytes(b'stub')
                return app._build_crispasr_command(
                    Path(temp_dir) / 'input.wav',
                    Path(temp_dir) / 'transcript',
                    'cohere-transcribe-2-q8_0.gguf' if backend == 'cohere_v2' else 'qwen3-asr-1.7b-q8_0.gguf',
                    'ja',
                    PARAM_TEMPLATE,
                    aligner_file='qwen3-forced-aligner-0.6b-f16.gguf',
                    backend=backend,
                )
            finally:
                os.chdir(old_cwd)

    def test_cohere_disables_split_on_punct_and_requests_full_json(self):
        for backend in ('cohere_v2', 'cohere'):
            command = self._build(backend)
            self.assertNotIn('--split-on-punct', command)
            self.assertNotIn('-sp', command)
            self.assertIn('--output-json-full', command)

    def test_other_backends_keep_default_split_on_punct(self):
        command = self._build('qwen3-1.7b')
        self.assertIn('--split-on-punct', command)
        self.assertNotIn('--output-json-full', command)


class SentenceRebuildTests(unittest.TestCase):
    def test_uses_word_timestamps_for_sentence_boundaries(self):
        payload = {
            'transcription': [
                {
                    'text': 'うん。ねえなでなでして。',
                    'offsets': {'from': 18920, 'to': 26280},
                    'words': [
                        {'text': 'うん。', 'offsets': {'from': 18920, 'to': 19000}},
                        {'text': 'ねえ', 'offsets': {'from': 23720, 'to': 24200}},
                        {'text': 'な', 'offsets': {'from': 25240, 'to': 25400}},
                        {'text': 'でなで', 'offsets': {'from': 25800, 'to': 25960}},
                        {'text': 'し', 'offsets': {'from': 25960, 'to': 26120}},
                        {'text': 'て。', 'offsets': {'from': 26120, 'to': 26280}},
                    ],
                },
                {
                    'text': '気持ちいい。',
                    'offsets': {'from': 12000, 'to': 13760},
                    'words': [
                        {'text': '気', 'offsets': {'from': 12000, 'to': 12080}},
                        {'text': '持ちいい。', 'offsets': {'from': 13440, 'to': 13760}},
                    ],
                },
            ]
        }
        rows = segments_from_crispasr_json(payload)
        self.assertEqual([r['text'] for r in rows], ['気持ちいい。', 'うん。', 'ねえなでなでして。'])
        self.assertAlmostEqual(rows[1]['start'], 18.92, places=2)
        self.assertAlmostEqual(rows[1]['end'], 19.00, places=2)
        self.assertAlmostEqual(rows[2]['start'], 23.72, places=2)
        self.assertAlmostEqual(rows[2]['end'], 26.28, places=2)

    def test_word_with_multiple_sentences_is_split(self):
        payload = {
            'transcription': [{
                'text': 'あ。い。',
                'offsets': {'from': 0, 'to': 1000},
                'words': [{'text': 'あ。い。', 'offsets': {'from': 0, 'to': 1000}}],
            }]
        }
        rows = segments_from_crispasr_json(payload)
        self.assertEqual([r['text'] for r in rows], ['あ。', 'い。'])
        self.assertAlmostEqual(rows[0]['start'], 0.0, places=2)
        self.assertAlmostEqual(rows[1]['start'], 0.5, places=2)
        self.assertAlmostEqual(rows[1]['end'], 1.0, places=2)

    def test_text_fallback_splits_proportionally(self):
        rows = split_text_sentences('ああ。いい?', 10.0, 14.0)
        self.assertEqual([r['text'] for r in rows], ['ああ。', 'いい?'])
        self.assertAlmostEqual(rows[0]['end'], 12.0, places=2)
        self.assertAlmostEqual(rows[1]['start'], 12.0, places=2)

    def test_postprocess_prefers_json_and_writes_srt(self):
        payload = {
            'transcription': [{
                'text': 'うん。ねえ。',
                'offsets': {'from': 1000, 'to': 3000},
                'words': [
                    {'text': 'うん。', 'offsets': {'from': 1000, 'to': 1500}},
                    {'text': 'ねえ。', 'offsets': {'from': 2500, 'to': 3000}},
                ],
            }]
        }
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            srt = temp / 'out.srt'
            js = temp / 'out.json'
            srt.write_text('1\n00:00:01,000 --> 00:00:03,000\nうん。ねえ。\n', encoding='utf-8')
            js.write_text(
                __import__('json').dumps(payload, ensure_ascii=False), encoding='utf-8')
            count = postprocess_cohere_srt(srt, js)
            self.assertEqual(count, 2)
            content = srt.read_text(encoding='utf-8')
            self.assertIn('00:00:01,000 --> 00:00:01,500', content)
            self.assertIn('00:00:02,500 --> 00:00:03,000', content)
            self.assertIn('うん。', content)
            self.assertIn('ねえ。', content)


if __name__ == '__main__':
    unittest.main()
