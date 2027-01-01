import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_ORIGINAL_STDOUT = sys.stdout
_ORIGINAL_STDERR = sys.stderr
import app  # noqa: E402

sys.stdout = _ORIGINAL_STDOUT
sys.stderr = _ORIGINAL_STDERR

import vokra_whisper_compat as vwc  # noqa: E402
from GalTransl.Backend.PlamoTranslate import (  # noqa: E402
    build_pfml3_prompt,
    plamo_lang_code,
)


NEW_ASR_KEYS = (
    'asr-cohere-v2-q8',
)
NEW_TRANSLATION_KEY = 'plamo3-translate-8b-q6k'


class NewModelCatalogTests(unittest.TestCase):
    def test_new_models_are_catalogued_with_labels_and_groups(self):
        expected = {
            'asr-cohere-v2-q8': ('cohere-transcribe-2-q8_0.gguf', 'cstr/cohere-transcribe-2.0-GGUF', 2313732064),
            'plamo3-translate-8b-q6k': ('plamo-3-translate-8b.i1-Q6_K.gguf', 'mradermacher/plamo-3-translate-8b-i1-GGUF', 7003017056),
        }
        for key, (filename, repo, size) in expected.items():
            self.assertIn(key, app.MODEL_CATALOG)
            entry = app.MODEL_CATALOG[key]
            self.assertEqual(entry['file'], filename)
            self.assertEqual(entry['repo'], repo)
            self.assertEqual(entry['bytes'], size)
            self.assertEqual(entry['dir'], 'llama' if key == NEW_TRANSLATION_KEY else 'crispasr')
            self.assertIn(key, app.MODEL_LABELS)
            urls = app.model_download_urls(key)
            self.assertTrue(urls[0].startswith('https://hf-mirror.com/'), key)
            self.assertTrue(urls[0].endswith(filename), key)
        for key in NEW_ASR_KEYS:
            self.assertIn(key, app.MODEL_DOWNLOAD_GROUPS['asr'])
        self.assertIn(NEW_TRANSLATION_KEY, app.MODEL_DOWNLOAD_GROUPS['translation'])
        # 2027-01-01：Cohere 只保留 2.0，旧日语微调条目已去除
        self.assertNotIn('asr-cohere-ja-q8', app.MODEL_CATALOG)
        self.assertNotIn('asr-cohere-ja-q8', app.MODEL_LABELS)
        self.assertNotIn('asr-cohere-ja-q8', app.MODEL_DOWNLOAD_GROUPS['asr'])
        # 2027-01-01：kotoba-whisper-v2.2 / reazonspeech-nemo-v2 也已去除
        for removed in ('asr-kotoba-v22', 'asr-reazon-v2-f16'):
            self.assertNotIn(removed, app.MODEL_CATALOG)
            self.assertNotIn(removed, app.MODEL_LABELS)
            self.assertNotIn(removed, app.MODEL_DOWNLOAD_GROUPS['asr'])

    def test_recommended_backend_for_new_asr_models(self):
        self.assertEqual(
            app._recommended_backend_for_model('cohere-transcribe-2-q8_0.gguf'), 'cohere_v2')
        self.assertEqual(
            app._recommended_backend_for_model('cohere-transcribe-2.0-Q8_0.gguf'), 'cohere_v2')
        # 既有映射不被破坏
        self.assertEqual(app._recommended_backend_for_model('haas-ja-v1.5-f16.gguf'), 'haas')
        self.assertEqual(app._recommended_backend_for_model('qwen3-asr-1.7b-q4_k.gguf'), 'qwen3-1.7b')

    def test_plamo_runtime_defaults_ctx_and_chat_template_fallback(self):
        base = ['llama-server', '-m', 'model.gguf', '--port', '8989']
        cmd = app._apply_model_runtime_defaults(list(base), 'plamo-3-translate-8b.i1-Q6_K.gguf')
        self.assertIn('-c', cmd)
        self.assertEqual(cmd[cmd.index('-c') + 1], '8192')
        # GGUF 自带 jinja 模板缺 target_lang 会阻止 server 启动，必须绕过它
        self.assertIn('--no-jinja', cmd)
        idx = cmd.index('--chat-template')
        self.assertEqual(cmd[idx + 1], 'chatml')
        # 用户已在参数模板里显式写了 -c / --chat-template 就不覆盖
        custom = base + ['-c', '4096', '--chat-template', 'gemma']
        self.assertEqual(
            app._apply_model_runtime_defaults(list(custom), 'plamo-3-translate-8b.i1-Q6_K.gguf'),
            custom,
        )

    def test_plamo_translator_is_local_and_matches_only_plamo_models(self):
        plamo_file = 'plamo-3-translate-8b.i1-Q6_K.gguf'
        files = ['sakura-14b-qwen3-v1.5-q6k.gguf', 'Qwen3.5-9B-Q4_K_M.gguf', plamo_file]
        self.assertIn('plamo（PLaMo 本地翻译模型）', app.LOCAL_TRANSLATOR_SUPPORTED)
        self.assertEqual(
            app.pick_local_model_for_translator('plamo（PLaMo 本地翻译模型）', files),
            plamo_file,
        )
        self.assertEqual(
            app.pick_local_model_for_translator('llamacpp（通用本地模型）', files),
            'Qwen3.5-9B-Q4_K_M.gguf',
        )
        self.assertTrue(
            app._model_matches_local_translator('plamo（PLaMo 本地翻译模型）', plamo_file))
        self.assertFalse(
            app._model_matches_local_translator('llamacpp（通用本地模型）', plamo_file))
        self.assertFalse(
            app._model_matches_local_translator('plamo（PLaMo 本地翻译模型）', 'Qwen3.5-9B-Q4_K_M.gguf'))


class PlamoPromptTests(unittest.TestCase):
    def test_lang_codes(self):
        self.assertEqual(plamo_lang_code('Simplified_Chinese'), 'zh-hans')
        self.assertEqual(plamo_lang_code('Traditional_Chinese'), 'zh-hant')
        self.assertEqual(plamo_lang_code('Japanese'), 'ja')
        self.assertEqual(plamo_lang_code('zh-cn'), 'zh-hans')
        self.assertEqual(plamo_lang_code('zh-tw'), 'zh-hant')
        self.assertEqual(plamo_lang_code('en'), 'en')

    def test_prompt_matches_pfml3_layout(self):
        prompt = build_pfml3_prompt(
            'こんにちは',
            source_lang='ja',
            target_lang='zh-hans',
        )
        self.assertEqual(
            prompt,
            '<|plamo:tag|>dataset<|plamo:msg|>translation'
            '<|plamo:tag|>input<|plamo:key|>lang<|plamo:val|>ja<|plamo:msg|>こんにちは'
            '<|plamo:tag|>output<|plamo:key|>lang<|plamo:val|>zh-hans<|plamo:msg|>',
        )

    def test_prompt_with_history_glossary_context_and_escaping(self):
        prompt = build_pfml3_prompt(
            'a<|plamo:tag|>b',
            source_lang='ja',
            target_lang='en',
            context='ctx',
            history=[('前', 'before')],
            glossary=[('猫', 'cat')],
        )
        self.assertIn('<|plamo:tag|>context<|plamo:msg|>ctx', prompt)
        self.assertIn('<|plamo:tag|>input<|plamo:key|>lang<|plamo:val|>ja<|plamo:msg|>前', prompt)
        self.assertIn('<|plamo:tag|>output<|plamo:key|>lang<|plamo:val|>en<|plamo:msg|>before', prompt)
        self.assertIn('<|plamo:tag|>glossary<|plamo:index|>猫<|plamo:item|>cat', prompt)
        self.assertIn('a<| plamo:tag|>b', prompt)


class VokraWhisperCompatTests(unittest.TestCase):
    def test_map_tensor_name_covers_whisper_layout(self):
        cases = {
            'model.encoder.layers.0.self_attn.q_proj.weight': 'encoder.blocks.0.attn.query.weight',
            'model.encoder.layers.31.self_attn.k_proj.weight': 'encoder.blocks.31.attn.key.weight',
            'model.encoder.layers.3.self_attn_layer_norm.bias': 'encoder.blocks.3.attn_ln.bias',
            'model.encoder.layers.4.final_layer_norm.weight': 'encoder.blocks.4.mlp_ln.weight',
            'model.encoder.layers.5.fc1.weight': 'encoder.blocks.5.mlp.0.weight',
            'model.encoder.conv1.weight': 'encoder.conv1.weight',
            'model.encoder.layer_norm.bias': 'encoder.ln_post.bias',
            'model.encoder.embed_positions.weight': 'encoder.positional_embedding',
            'model.decoder.embed_tokens.weight': 'decoder.token_embedding.weight',
            'model.decoder.layers.0.encoder_attn.q_proj.weight': 'decoder.blocks.0.cross_attn.query.weight',
            'model.decoder.layers.0.encoder_attn.k_proj.weight': 'decoder.blocks.0.cross_attn.key.weight',
            'model.decoder.layers.1.encoder_attn_layer_norm.weight': 'decoder.blocks.1.cross_attn_ln.weight',
            'model.decoder.layers.1.fc2.bias': 'decoder.blocks.1.mlp.2.bias',
        }
        for src, dst in cases.items():
            self.assertEqual(vwc.map_tensor_name(src), dst)
        self.assertIsNone(vwc.map_tensor_name('proj_out.weight'))

    def test_mel_filterbank_shape_and_slaney_norm(self):
        filters = vwc._mel_filterbank()
        self.assertEqual(filters.shape, (128, 201))
        self.assertGreater(float(filters.max()), 0.0)
        self.assertGreaterEqual(float(filters.min()), 0.0)
        self.assertGreater(int((filters.sum(axis=1) > 0).sum()), 100)


def _write_tiny_vokra_gguf(path: Path, weights: dict):
    """构造最小 Vokra GGUF：metadata + 指定名字/形状的 F32 张量。"""
    def enc_str(text):
        raw = text.encode('utf-8')
        return struct.pack('<Q', len(raw)) + raw

    kvs = [
        ('vokra.model.arch', 'kotoba-whisper'),
        ('vokra.whisper.n_vocab', 51866),
        ('vokra.whisper.n_audio_ctx', 1500),
        ('vokra.whisper.n_audio_state', 1280),
        ('vokra.whisper.n_audio_head', 20),
        ('vokra.whisper.n_audio_layer', 32),
        ('vokra.whisper.n_text_ctx', 448),
        ('vokra.whisper.n_text_state', 1280),
        ('vokra.whisper.n_text_head', 20),
        ('vokra.whisper.n_text_layer', 2),
        ('vokra.whisper.n_mels', 128),
    ]
    header = bytearray(b'GGUF')
    header += struct.pack('<IQQ', 3, len(weights), len(kvs))
    for key, value in kvs:
        header += enc_str(key)
        if isinstance(value, str):
            header += struct.pack('<I', 8) + enc_str(value)
        else:
            header += struct.pack('<II', 4, int(value))
    offset = 0
    payload = bytearray()
    for name, dims in weights.items():
        header += enc_str(name)
        header += struct.pack('<I', len(dims))
        header += struct.pack('<' + 'Q' * len(dims), *dims)
        header += struct.pack('<I', 0)  # F32
        header += struct.pack('<Q', offset)
        count = 1
        for d in dims:
            count *= d
        blob = struct.pack('<' + 'f' * count, *([0.5] * count))
        payload += blob
        offset += len(blob)
    pad = (32 - (len(header) % 32)) % 32
    path.write_bytes(bytes(header) + b'\x00' * pad + bytes(payload))


class VokraWhisperConvertTests(unittest.TestCase):
    def test_detect_and_convert_tiny_vokra_gguf(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            src = temp / 'tiny.gguf'
            _write_tiny_vokra_gguf(src, {
                'model.encoder.layers.0.self_attn.q_proj.weight': (2, 2),
                'model.encoder.conv1.bias': (4,),
            })
            self.assertTrue(vwc._is_vokra_whisper(src))
            dst = temp / 'out.ggml'
            vocab = ['tok'] * 51866
            vwc.convert_vokra_whisper_to_ggml(src, dst, vocab)
            data = dst.read_bytes()
            self.assertEqual(struct.unpack_from('<i', data, 0)[0], vwc.GGML_MAGIC)
            hparams = struct.unpack_from('<11i', data, 4)
            self.assertEqual(hparams[0], 51866)
            self.assertEqual(hparams[10], 1)
            self.assertGreater(len(data), 51866 * 5)

            # 缓存路径：首次转换后命中 sidecar，不重复转换
            import json
            (src.parent / (src.name + '.vocab.json')).write_text(
                json.dumps(vocab), encoding='utf-8')
            cache_dir = temp / 'cache'
            converted = vwc.ensure_whisper_compatible_model(src, cache_dir=cache_dir)
            self.assertTrue(converted.is_file())
            self.assertEqual(converted.name, 'tiny.whispercpp.gguf')
            again = vwc.ensure_whisper_compatible_model(src, cache_dir=cache_dir)
            self.assertEqual(again, converted)


if __name__ == '__main__':
    unittest.main()
