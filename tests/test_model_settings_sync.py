import os
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_ORIGINAL_STDOUT = sys.stdout
_ORIGINAL_STDERR = sys.stderr
import app  # noqa: E402
sys.stdout = _ORIGINAL_STDOUT
sys.stderr = _ORIGINAL_STDERR

import i18n  # noqa: E402
from PyQt5.QtGui import QFont, QFontMetrics  # noqa: E402
from PyQt5.QtWidgets import QApplication, QLabel, QWidget  # noqa: E402


LLAMA_FILES = [
    'Qwen3.5-9B-Q4_K_M.gguf',
    'sakura-14b-qwen3-v1.5-iq4xs.gguf',
    'sakura-14b-qwen3-v1.5-q6k.gguf',
]
SAKURA_Q6K = 'sakura-14b-qwen3-v1.5-q6k.gguf'
SAKURA_IQ4XS = 'sakura-14b-qwen3-v1.5-iq4xs.gguf'
GENERIC_LLAMACPP = 'Qwen3.5-9B-Q4_K_M.gguf'


class LocalTranslatorModelMatchTests(unittest.TestCase):
    def test_sakura_translator_prefers_sakura_model(self):
        picked = app.pick_local_model_for_translator(
            'sakura（日语本地模型）', LLAMA_FILES,
        )
        # v1.5 只保留 iq4xs（下载组排在最前），即使目录里还有旧 Q6_K 也优先 iq4xs
        self.assertEqual(picked, SAKURA_IQ4XS)

    def test_sakura_translator_keeps_matching_manual_choice(self):
        picked = app.pick_local_model_for_translator(
            'sakura（日语本地模型）', LLAMA_FILES, current=SAKURA_IQ4XS,
        )
        self.assertEqual(picked, SAKURA_IQ4XS)

    def test_llamacpp_translator_prefers_non_sakura_model(self):
        picked = app.pick_local_model_for_translator(
            'llamacpp（通用本地模型）', LLAMA_FILES,
        )
        self.assertEqual(picked, GENERIC_LLAMACPP)

    def test_mismatched_current_is_replaced(self):
        self.assertEqual(
            app.pick_local_model_for_translator(
                'llamacpp（通用本地模型）', LLAMA_FILES, current=SAKURA_Q6K,
            ),
            GENERIC_LLAMACPP,
        )
        self.assertEqual(
            app.pick_local_model_for_translator(
                'sakura（日语本地模型）', LLAMA_FILES, current=GENERIC_LLAMACPP,
            ),
            SAKURA_IQ4XS,
        )

    def test_missing_target_keeps_none(self):
        self.assertIsNone(app.pick_local_model_for_translator(
            'sakura（日语本地模型）', [GENERIC_LLAMACPP],
        ))
        self.assertIsNone(app.pick_local_model_for_translator(
            'llamacpp（通用本地模型）', [SAKURA_Q6K, SAKURA_IQ4XS],
        ))
        self.assertIsNone(app.pick_local_model_for_translator('sakura', []))

    def test_matches_helper(self):
        self.assertTrue(app._model_matches_local_translator(
            'sakura（日语本地模型）', SAKURA_Q6K))
        self.assertFalse(app._model_matches_local_translator(
            'sakura（日语本地模型）', GENERIC_LLAMACPP))
        self.assertTrue(app._model_matches_local_translator(
            'llamacpp（通用本地模型）', GENERIC_LLAMACPP))
        self.assertFalse(app._model_matches_local_translator(
            'llamacpp（通用本地模型）', SAKURA_Q6K))

    def test_offline_model_selection_syncs_translator_back(self):
        class FakeCombo:
            def __init__(self, items, current_index=0):
                self._items = list(items)
                self._index = current_index
                self._text = self._items[current_index]

            def count(self):
                return len(self._items)

            def itemText(self, index):
                return self._items[index]

            def currentText(self):
                return self._text

            def currentIndex(self):
                return self._index

            def setCurrentIndex(self, index):
                self._index = index
                self._text = self._items[index]

            def setCurrentText(self, text):
                if text in self._items:
                    self._index = self._items.index(text)
                    self._text = text

        import types

        dummy = types.SimpleNamespace()
        dummy.local_translator_group = FakeCombo(
            list(app.LOCAL_TRANSLATOR_SUPPORTED), 1,
        )
        dummy.sakura_file = FakeCombo(
            LLAMA_FILES, LLAMA_FILES.index(GENERIC_LLAMACPP),
        )
        dummy._suppress_auto_save = False
        dummy._syncing_local_model_controls = False
        dummy._match_local_translator_to_model = types.MethodType(
            app.MainWindow._match_local_translator_to_model, dummy,
        )
        dummy._on_offline_model_changed = types.MethodType(
            app.MainWindow._on_offline_model_changed, dummy,
        )

        # 手动把离线模型切到 Sakura → 本地翻译器应同步为 sakura
        dummy.sakura_file.setCurrentText(SAKURA_IQ4XS)
        dummy._on_offline_model_changed()
        self.assertEqual(
            dummy.local_translator_group.currentText(), 'sakura（日语本地模型）',
        )

        # 再切到通用模型 → 本地翻译器应同步回 llamacpp
        dummy.sakura_file.setCurrentText(GENERIC_LLAMACPP)
        dummy._on_offline_model_changed()
        self.assertEqual(
            dummy.local_translator_group.currentText(), 'llamacpp（通用本地模型）',
        )


class DownloadCatalogTests(unittest.TestCase):
    def test_download_groups_cover_catalog(self):
        expected_dirs = {'asr': {'crispasr', 'crispasr/faster_whisper/models'},
                         'aligner': {'crispasr'},
                         'translation': {'llama'}}
        for category, keys in app.MODEL_DOWNLOAD_GROUPS.items():
            self.assertTrue(keys, category)
            for key in keys:
                self.assertIn(key, app.MODEL_CATALOG)
                self.assertIn(app.MODEL_CATALOG[key]['dir'], expected_dirs[category])
        self.assertIn('asr-haas-f16', app.MODEL_DOWNLOAD_GROUPS['asr'])
        self.assertIn('sakura-iq4xs', app.MODEL_DOWNLOAD_GROUPS['translation'])
        self.assertIn('llamacpp-qwen35-9b', app.MODEL_DOWNLOAD_GROUPS['translation'])

    def test_sakura_q6k_variants_removed_only_iq4xs_kept(self):
        for removed in ('sakura-q6k', 'sakura-v2-q6k'):
            self.assertNotIn(removed, app.MODEL_CATALOG)
            self.assertNotIn(removed, app.MODEL_LABELS)
            self.assertNotIn(removed, app.MODEL_DOWNLOAD_GROUPS['translation'])
            self.assertNotIn(removed, app.TRANSLATION_CHRF_SCORES)
            self.assertNotIn(removed, app.TRANSLATION_MODEL_DISPLAY_NAMES)
            self.assertNotIn(removed, app.TRANSLATION_DOWNLOAD_ORDER)
        self.assertIn('sakura-iq4xs', app.MODEL_CATALOG)
        self.assertEqual(
            app.MODEL_CATALOG['sakura-iq4xs']['file'],
            'sakura-14b-qwen3-v1.5-iq4xs.gguf',
        )
        self.assertEqual(app.TRANSLATION_CHRF_SCORES['sakura-iq4xs'], {'ja': 26.65})
        self.assertIn('sakura-v2-iq4xs', app.MODEL_DOWNLOAD_GROUPS['translation'])
        self.assertEqual(
            app.MODEL_CATALOG['sakura-v2-iq4xs']['file'],
            'sakura-14b-qwen3-v2.0beta1-iq4xs.gguf',
        )
        self.assertEqual(app.TRANSLATION_CHRF_SCORES['sakura-v2-iq4xs'], {'ja': 27.55})

    def test_qwen35_llamacpp_model_is_in_catalog_with_mirror_url(self):
        entry = app.MODEL_CATALOG['llamacpp-qwen35-9b']
        self.assertEqual(entry['file'], GENERIC_LLAMACPP)
        self.assertEqual(entry['dir'], 'llama')
        self.assertEqual(entry['repo'], 'unsloth/Qwen3.5-9B-GGUF')
        self.assertTrue(entry['download_url'].startswith('https://hf-mirror.com/'))
        self.assertTrue(entry['download_url'].endswith(entry['file']))
        self.assertGreater(entry['bytes'], 5 * 1024 ** 3)
        self.assertIn('llamacpp-qwen35-9b', app.MODEL_LABELS)

    def test_sakura_v2_iq4xs_is_catalogued_with_mirror_url(self):
        self.assertIn('sakura-v2-iq4xs', app.MODEL_DOWNLOAD_GROUPS['translation'])
        self.assertNotIn('sakura-v2-q6k', app.MODEL_DOWNLOAD_GROUPS['translation'])
        key = 'sakura-v2-iq4xs'
        entry = app.MODEL_CATALOG[key]
        self.assertEqual(entry['file'], 'sakura-14b-qwen3-v2.0beta1-iq4xs.gguf')
        self.assertEqual(entry['dir'], 'llama')
        self.assertEqual(entry['repo'], 'SakuraLLM/Sakura-14B-Qwen3-v2.0beta1-GGUF')
        self.assertEqual(entry['bytes'], 8180360480)
        self.assertIn(key, app.MODEL_LABELS)
        self.assertIn('日语→中文', app.MODEL_LABELS[key][0])
        urls = app.model_download_urls(key)
        self.assertTrue(urls[0].startswith('https://hf-mirror.com/SakuraLLM/'))
        self.assertTrue(urls[0].endswith(entry['file']))
        v2_file = entry['file']
        self.assertEqual(
            app.pick_local_model_for_translator('sakura（日语本地模型）', [v2_file]),
            v2_file,
        )
        self.assertTrue(app._model_matches_local_translator('sakura（日语本地模型）', v2_file))

    def test_modelscope_is_preferred_domestic_source(self):
        keys = (
            'sakura-iq4xs', 'llamacpp-qwen35-9b',
            'hy-mt3-1.8b-q8', 'hy-mt3-7b-q4',
            'translategemma-4b-q4', 'translategemma-12b-q4',
            'asr-qwen3-q8',
            'asr-haas-v15-f16',
            'aligner-f16', 'aligner-q4',
        )
        for key in keys:
            urls = app.model_download_urls(key)
            entry = app.MODEL_CATALOG[key]
            source_file = entry.get('url_file') or entry['file']
            self.assertTrue(
                urls[0].startswith('https://www.modelscope.cn/models/'), key,
            )
            self.assertIn('/resolve/master/', urls[0])
            self.assertTrue(urls[0].endswith(source_file), key)
        # Haas 的 GGUF 目前只有 HF 镜像，仍以 hf-mirror 打头
        haas_urls = app.model_download_urls('asr-haas-f16')
        self.assertTrue(haas_urls[0].startswith('https://hf-mirror.com/'))

    def test_multilingual_asr_models_are_in_recommended_list(self):
        self.assertIn('asr-qwen3-q8', app.MODEL_DOWNLOAD_GROUPS['asr'])
        # 2027-01-01：只保留常规版 Qwen3-ASR 1.7B Q8，其他变体（动画微调 q4/q8、通用 q4）已去除
        for removed in ('asr-q8', 'asr-q4', 'asr-qwen3-q4'):
            self.assertNotIn(removed, app.MODEL_CATALOG)
            self.assertNotIn(removed, app.MODEL_LABELS)
            self.assertNotIn(removed, app.MODEL_DOWNLOAD_GROUPS['asr'])
        # 旧 whisper.cpp ggml 版已下线（由同权重、更快的 faster-whisper 取代）
        self.assertNotIn('asr-whisper-turbo-f16', app.MODEL_CATALOG)
        self.assertNotIn('asr-whisper-turbo-f16', app.MODEL_DOWNLOAD_GROUPS['asr'])
        self.assertIsNone(app._recommended_backend_for_model('whisper-large-v3-turbo-F16.gguf'))

    def test_recommended_labels_note_language_specialty(self):
        haas = app.MODEL_LABELS['asr-haas-f16'][0]
        self.assertIn('日语专家', haas)
        self.assertNotIn('日文专用', haas)
        self.assertNotIn('asr-whisper-turbo-f16', app.MODEL_LABELS)
        self.assertIn('30 种语言', app.MODEL_LABELS['asr-qwen3-q8'][0])
        self.assertIn('日语→中文', app.MODEL_LABELS['sakura-iq4xs'][0])
        self.assertIn('多语言', app.MODEL_LABELS['llamacpp-qwen35-9b'][0])
        self.assertIn('11 种语言', app.MODEL_LABELS['aligner-f16'][0])

    def test_asr_download_list_shows_fleurs_scores_and_sorts_by_language(self):
        keys = app.asr_download_keys()
        # 默认按日语 FLEURS 分数升序（越低越好）：Cohere < Haas v1.5 < Haas v1.0 < large-v3 < turbo < Qwen
        self.assertEqual(keys, [
            'asr-cohere-v2-q8', 'asr-haas-v15-f16', 'asr-haas-f16',
            'asr-fw-large-v3', 'asr-fw-turbo', 'asr-qwen3-q8',
        ])
        self.assertEqual(
            [app.ASR_MODEL_DISPLAY_NAMES[k] for k in keys],
            [
                'Cohere Transcribe 2.0 Q8_0',
                'Haas-ja-v1.5 F16',
                'Haas-ja-v1.0 F16',
                'faster-whisper large-v3 F16',
                'faster-whisper large-v3-turbo F16',
                'Qwen3-ASR 1.7B Q8_0',
            ],
        )
        # 默认按日语排序（sort_lang None 也回落到日语）
        self.assertEqual(app.asr_download_sorted(None), keys)
        self.assertEqual(app.asr_download_sorted('ja'), keys)
        self.assertAlmostEqual(app.asr_combined_score('asr-cohere-v2-q8'), 3.203, places=3)
        self.assertAlmostEqual(app.asr_combined_score('asr-haas-v15-f16'), 3.942, places=3)
        self.assertAlmostEqual(app.asr_combined_score('asr-qwen3-q8'), 4.337, places=3)
        self.assertAlmostEqual(app.asr_combined_score('asr-fw-large-v3'), 4.421, places=3)
        self.assertAlmostEqual(app.asr_combined_score('asr-fw-turbo'), 4.640, places=3)
        # 日语：Cohere 2.0 最好，排最前
        self.assertEqual(app.asr_download_sorted('ja')[0], 'asr-cohere-v2-q8')
        # 英语：Qwen Q8 最好；无英语成绩的 Haas 两个排最后
        self.assertEqual(app.asr_download_sorted('en'), [
            'asr-qwen3-q8', 'asr-cohere-v2-q8', 'asr-fw-large-v3',
            'asr-fw-turbo', 'asr-haas-v15-f16', 'asr-haas-f16',
        ])
        # 韩语：Cohere 2.0 最好；Haas 排最后
        self.assertEqual(app.asr_download_sorted('ko'), [
            'asr-cohere-v2-q8', 'asr-qwen3-q8', 'asr-fw-large-v3',
            'asr-fw-turbo', 'asr-haas-v15-f16', 'asr-haas-f16',
        ])
        # 转写速度：越快越靠前（x 实时，FLEURS 日语实测）
        self.assertEqual(app.asr_download_sorted('speed'), [
            'asr-haas-v15-f16', 'asr-haas-f16', 'asr-fw-turbo',
            'asr-cohere-v2-q8', 'asr-qwen3-q8', 'asr-fw-large-v3',
        ])
        self.assertAlmostEqual(app.ASR_SPEED_SCORES['asr-haas-v15-f16'], 73.84)
        self.assertAlmostEqual(app.ASR_SPEED_SCORES['asr-fw-large-v3'], 16.47)
        self.assertEqual(set(app.ASR_SPEED_SCORES), set(keys))
        # FLEURS 分数与最终评测报告一致
        self.assertAlmostEqual(app.ASR_FLEURS_SCORES['asr-cohere-v2-q8']['ja'], 2.285)
        self.assertAlmostEqual(app.ASR_FLEURS_SCORES['asr-cohere-v2-q8']['en'], 3.318)
        self.assertAlmostEqual(app.ASR_FLEURS_SCORES['asr-cohere-v2-q8']['ko'], 4.005)
        self.assertAlmostEqual(app.ASR_FLEURS_SCORES['asr-qwen3-q8']['en'], 3.181)
        self.assertNotIn('en', app.ASR_FLEURS_SCORES['asr-haas-v15-f16'])
        self.assertNotIn('ko', app.ASR_FLEURS_SCORES['asr-haas-f16'])
        self.assertEqual(set(app.ASR_FLEURS_SCORES), set(keys))

    def test_translation_download_list_shows_flores_scores_and_sorts(self):
        keys = app.translation_download_keys()
        # 默认按日语 chrF 降序（越高越好）：PLaMo > TG12 > Hy7 > Sakura v2 IQ4_XS > Qwen3.5 > Sakura v1.5 > Hy1.8 > TG4
        self.assertEqual(keys, [
            'plamo3-translate-8b-q6k', 'translategemma-12b-q4', 'hy-mt3-7b-q4',
            'sakura-v2-iq4xs', 'llamacpp-qwen35-9b', 'sakura-iq4xs',
            'hy-mt3-1.8b-q8', 'translategemma-4b-q4',
        ])
        self.assertEqual(
            [app.TRANSLATION_MODEL_DISPLAY_NAMES[k] for k in keys],
            [
                'PLaMo 3 Translate 8B Q6_K', 'TranslateGemma 12B Q4_K_M', 'Hy-MT3 7B Q4_K_M',
                'Sakura-14B v2.0beta1 IQ4_XS', 'Qwen3.5 9B Q4_K_M', 'Sakura-14B v1.5 IQ4_XS',
                'Hy-MT3 1.8B Q8_0', 'TranslateGemma 4B Q4_K_M',
            ],
        )
        self.assertAlmostEqual(app.translation_combined_score('plamo3-translate-8b-q6k'), 33.16, places=2)
        self.assertAlmostEqual(app.translation_combined_score('translategemma-12b-q4'), 32.23, places=2)
        self.assertAlmostEqual(app.translation_combined_score('hy-mt3-7b-q4'), 31.42, places=2)
        self.assertAlmostEqual(app.translation_combined_score('sakura-v2-iq4xs'), 27.55, places=2)
        self.assertAlmostEqual(app.translation_combined_score('sakura-iq4xs'), 26.65, places=2)
        # 默认按日语排序（越高越好，sort_lang None 也回落到日语）
        self.assertEqual(app.translation_download_sorted(None), keys)
        self.assertEqual(app.translation_download_sorted('ja'), keys)
        # 英语：PLaMo 第一，Sakura 两个（缺分）排最后
        self.assertEqual(app.translation_download_sorted('en')[:6], [
            'plamo3-translate-8b-q6k', 'hy-mt3-7b-q4', 'translategemma-12b-q4',
            'hy-mt3-1.8b-q8', 'llamacpp-qwen35-9b', 'translategemma-4b-q4',
        ])
        self.assertEqual(app.translation_download_sorted('en')[6:], [
            'sakura-iq4xs', 'sakura-v2-iq4xs',
        ])
        # 日语：PLaMo 第一，Sakura v2 iq4xs 第四
        self.assertEqual(app.translation_download_sorted('ja')[:4], [
            'plamo3-translate-8b-q6k', 'translategemma-12b-q4',
            'hy-mt3-7b-q4', 'sakura-v2-iq4xs',
        ])
        # 韩语：PLaMo 第一，Sakura 排最后
        self.assertEqual(app.translation_download_sorted('ko')[0], 'plamo3-translate-8b-q6k')
        self.assertEqual(app.translation_download_sorted('ko')[-2:], [
            'sakura-iq4xs', 'sakura-v2-iq4xs',
        ])
        # 生成速度：越快越靠前（单流 tok/s）
        self.assertEqual(app.translation_download_sorted('speed'), [
            'hy-mt3-1.8b-q8', 'translategemma-4b-q4', 'llamacpp-qwen35-9b',
            'hy-mt3-7b-q4', 'plamo3-translate-8b-q6k', 'translategemma-12b-q4',
            'sakura-iq4xs', 'sakura-v2-iq4xs',
        ])
        self.assertAlmostEqual(app.TRANSLATION_SPEED_SCORES['hy-mt3-1.8b-q8'], 239.3)
        self.assertAlmostEqual(app.TRANSLATION_SPEED_SCORES['sakura-v2-iq4xs'], 70.1)
        self.assertEqual(set(app.TRANSLATION_SPEED_SCORES), set(keys))
        # Sakura 仅测日语，不编造英/韩成绩
        for sak in ('sakura-iq4xs', 'sakura-v2-iq4xs'):
            self.assertEqual(set(app.TRANSLATION_CHRF_SCORES[sak]), {'ja'})
        self.assertNotIn('sakura-q6k', app.TRANSLATION_CHRF_SCORES)
        self.assertNotIn('sakura-v2-q6k', app.TRANSLATION_CHRF_SCORES)

    def test_download_list_best_values_per_column(self):
        asr_best = app._asr_best_values(app.asr_download_keys())
        self.assertNotIn('combined', asr_best)
        self.assertAlmostEqual(asr_best['ja'], 2.285)
        self.assertAlmostEqual(asr_best['en'], 3.181)   # 英语最优是 Qwen 不是 Cohere
        self.assertAlmostEqual(asr_best['ko'], 4.005)
        self.assertAlmostEqual(asr_best['speed'], 73.84)  # 最快是 Haas v1.5
        mt_best = app._translation_best_values(app.translation_download_keys())
        self.assertNotIn('combined', mt_best)
        self.assertAlmostEqual(mt_best['ja'], 30.00)
        self.assertAlmostEqual(mt_best['en'], 38.46)
        self.assertAlmostEqual(mt_best['ko'], 31.01)
        self.assertAlmostEqual(mt_best['speed'], 239.3)  # 最快是 Hy-MT3 1.8B
        # 相对速度百分比：最快模型 100%，其余按比例递减（不是绝对 tok/s / x 速率）
        asr_pct = app._speed_percentages(app.asr_download_keys(), app.ASR_SPEED_SCORES)
        self.assertAlmostEqual(asr_pct['asr-haas-v15-f16'], 100.0, places=3)
        self.assertAlmostEqual(asr_pct['asr-cohere-v2-q8'], 62.22 / 73.84 * 100, places=3)
        self.assertAlmostEqual(asr_pct['asr-fw-large-v3'], 16.47 / 73.84 * 100, places=3)
        mt_pct = app._speed_percentages(app.translation_download_keys(), app.TRANSLATION_SPEED_SCORES)
        self.assertAlmostEqual(mt_pct['hy-mt3-1.8b-q8'], 100.0, places=3)
        self.assertAlmostEqual(mt_pct['plamo3-translate-8b-q6k'], 79.2 / 239.3 * 100, places=3)
        self.assertAlmostEqual(mt_pct['sakura-v2-iq4xs'], 70.1 / 239.3 * 100, places=3)
        self.assertEqual(app._speed_percentages(['a', 'b'], {'a': 1.0}), {'a': 100.0})
        self.assertTrue(app._is_best_score(3.181, 3.181))
        self.assertFalse(app._is_best_score(3.318, 3.181))
        self.assertFalse(app._is_best_score(None, 3.181))

    def test_hy_mt3_and_translategemma_are_in_recommended_translation_list(self):
        expected = {
            'hy-mt3-1.8b-q8': (
                'Hy-MT3-1.8B-Q8_0.gguf', 'Tencent-Hunyuan/Hy-MT3-1.8B-GGUF',
                'tencent/Hy-MT3-1.8B-GGUF', 1908528448, '102',
            ),
            'hy-mt3-7b-q4': (
                'Hy-MT3-7B-Q4_K_M.gguf', 'Tencent-Hunyuan/Hy-MT3-7B-GGUF',
                'tencent/Hy-MT3-7B-GGUF', 5145531232, '102',
            ),
            'translategemma-4b-q4': (
                'translategemma-4b-it-Q4_K_M.gguf',
                '42ailab/TranslateGemma-4B-GGUF',
                '42ailab/TranslateGemma-4B-GGUF', 2489909312, '55',
            ),
            'translategemma-12b-q4': (
                'translategemma-12b-it-Q4_K_M.gguf',
                '42ailab/TranslateGemma-12B-GGUF',
                '42ailab/TranslateGemma-12B-GGUF', 7300793664, '55',
            ),
        }
        for key, (filename, ms_repo, hf_repo, size, language_count) in expected.items():
            self.assertIn(key, app.MODEL_DOWNLOAD_GROUPS['translation'], key)
            entry = app.MODEL_CATALOG[key]
            self.assertEqual(entry['file'], filename, key)
            self.assertEqual(entry['dir'], 'llama', key)
            self.assertEqual(entry['ms_repo'], ms_repo, key)
            self.assertEqual(entry['repo'], hf_repo, key)
            self.assertEqual(entry['bytes'], size, key)
            label, size_gb = app.MODEL_LABELS[key]
            self.assertIn(language_count + ' 种语言', label, key)
            self.assertGreater(size_gb, 0, key)
            urls = app.model_download_urls(key)
            self.assertTrue(urls[0].startswith('https://www.modelscope.cn/models/'), key)
            self.assertTrue(urls[0].endswith(filename), key)

    def test_translation_model_prompt_is_jsonl_and_keeps_galtransl_placeholders(self):
        prompt = app.build_jsonl_translation_prompt('zh-cn')
        self.assertIn('简体中文', prompt)
        self.assertNotIn('__TARGET_LANG__', prompt)
        self.assertNotIn('<input>', prompt)
        self.assertIn('禁止输出 src 字段', prompt)
        self.assertIn('英文半角逗号', prompt)
        for placeholder in ('[Input]', '[Glossary]', '[translation_guideline]',
                            '[history_result]'):
            self.assertIn(placeholder, prompt)
        english = app.build_jsonl_translation_prompt('en')
        self.assertIn('英语', english)
        self.assertNotIn('简体中文', english)
        self.assertTrue(app.uses_jsonl_translation_prompt('Hy-MT3-1.8B-Q8_0.gguf'))
        self.assertTrue(app.uses_jsonl_translation_prompt('Hy-MT3-7B-Q4_K_M.gguf'))
        self.assertTrue(app.uses_jsonl_translation_prompt('translategemma-4b-it-Q4_K_M.gguf'))
        self.assertTrue(app.uses_jsonl_translation_prompt('translategemma-12b-it-Q4_K_M.gguf'))
        self.assertFalse(app.uses_jsonl_translation_prompt('sakura-14b-qwen3-v1.5-q6k.gguf'))
        self.assertFalse(app.uses_jsonl_translation_prompt('Qwen3.5-9B-Q4_K_M.gguf'))

    def test_translategemma_runtime_args_add_gemma_template_and_ctx_cap(self):
        cmd = app._apply_model_runtime_defaults(
            ['llama-server', '-m', 'model.gguf', '--port', '8989'],
            'translategemma-4b-it-Q4_K_M.gguf',
        )
        self.assertIn('--no-jinja', cmd)
        idx = cmd.index('--chat-template')
        self.assertEqual(cmd[idx + 1], 'gemma')
        idx = cmd.index('-c')
        self.assertEqual(cmd[idx + 1], '8192')

    def test_hy_mt3_runtime_args_only_cap_context(self):
        base = ['llama-server', '-m', 'model.gguf', '--port', '8989']
        cmd = app._apply_model_runtime_defaults(base, 'Hy-MT3-7B-Q4_K_M.gguf')
        self.assertNotIn('--chat-template', cmd)
        self.assertNotIn('--no-jinja', cmd)
        idx = cmd.index('-c')
        self.assertEqual(cmd[idx + 1], '8192')

    def test_other_models_and_user_overrides_are_not_touched(self):
        base = ['llama-server', '-m', 'model.gguf', '--port', '8989']
        self.assertEqual(
            app._apply_model_runtime_defaults(list(base), 'sakura-14b-qwen3-v1.5-q6k.gguf'),
            base,
        )
        self.assertEqual(
            app._apply_model_runtime_defaults(list(base), 'Qwen3.5-9B-Q4_K_M.gguf'),
            base,
        )
        custom = ['llama-server', '-m', 'model.gguf', '--port', '8989',
                  '--chat-template', 'chatml', '-c', '4096']
        self.assertEqual(
            app._apply_model_runtime_defaults(list(custom), 'translategemma-12b-it-Q4_K_M.gguf'),
            custom,
        )

    def test_haas_v15_is_in_recommended_asr_list(self):
        self.assertIn('asr-haas-v15-f16', app.MODEL_DOWNLOAD_GROUPS['asr'])
        entry = app.MODEL_CATALOG['asr-haas-v15-f16']
        self.assertEqual(entry['file'], 'haas-ja-v1.5-f16.gguf')
        self.assertEqual(entry['dir'], 'crispasr')
        self.assertEqual(entry['ms_repo'], 'third-intelligence/Haas-ja-v1.5-GGUF')
        self.assertEqual(entry['bytes'], 1235063584)
        self.assertIn('日语专家', app.MODEL_LABELS['asr-haas-v15-f16'][0])
        self.assertEqual(
            app._recommended_backend_for_model(entry['file']), 'haas',
        )
        self.assertTrue(
            app.model_download_urls('asr-haas-v15-f16')[0].startswith(
                'https://www.modelscope.cn/models/'
            )
        )

    def test_model_present_rejects_wrong_size_file(self):
        import tempfile
        from pathlib import Path

        key = '__test_present_size__'
        app.MODEL_CATALOG[key] = {
            'file': 'size.gguf', 'dir': 'llama', 'repo': 'o/r',
            'bytes': 3 * 1024 * 1024,
        }
        original_model_path = app.model_path
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'size.gguf'
            app.model_path = lambda k: path
            try:
                path.write_bytes(b'x' * (3 * 1024 * 1024))
                self.assertTrue(app.model_present(key))
                path.write_bytes(b'x' * (1024 * 1024))
                self.assertFalse(app.model_present(key))
            finally:
                app.model_path = original_model_path
                app.MODEL_CATALOG.pop(key, None)

    def test_download_tries_domestic_url_direct_first(self):
        import tempfile
        from pathlib import Path

        key = '__test_modelscope_key__'
        entry = {
            'file': 'demo.gguf', 'dir': 'llama', 'repo': 'owner/repo',
            'ms_repo': 'mirror/repo', 'bytes': 1000,
        }
        app.MODEL_CATALOG[key] = entry
        calls = []
        original_download = app._download_to
        original_model_path = app.model_path

        def fake_download(url, dest, on_progress=None, timeout=30, use_proxy=True,
                          cancel=None):
            calls.append((url, use_proxy))
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(b'x' * 1000)

        with tempfile.TemporaryDirectory() as temp:
            app.model_path = lambda k: Path(temp) / app.MODEL_CATALOG[k]['file']
            app._download_to = fake_download
            try:
                result = app.download_catalog_model(key)
                result_ok = result.is_file() and result.stat().st_size == 1000
            finally:
                app._download_to = original_download
                app.model_path = original_model_path
                app.MODEL_CATALOG.pop(key, None)
        self.assertTrue(result_ok)
        self.assertEqual(
            calls[0][0],
            'https://www.modelscope.cn/models/mirror/repo/resolve/master/demo.gguf',
        )
        self.assertFalse(calls[0][1])

    def test_single_model_thread_reports_progress_and_done(self):
        original = app.download_catalog_model
        calls = []

        def fake_download(key, on_progress=None, timeout=60, cancel=None):
            calls.append(key)
            if on_progress:
                on_progress(25, 100)
                on_progress(100, 100)

        app.download_catalog_model = fake_download
        try:
            state = {}
            thread = app._LocalModelSetupThread(['aligner-q4'], state)
            thread.run()
        finally:
            app.download_catalog_model = original
        self.assertEqual(calls, ['aligner-q4'])
        self.assertEqual(state['phase'], 'done')
        self.assertEqual(state['done'], 1)
        self.assertEqual(state['total'], 1)

    def test_new_download_i18n_keys_exist_in_all_languages(self):
        keys = (
            'download_model_btn', 'download_model_item',
            'download_model_present_tag', 'download_model_exists',
            'download_model_done', 'download_model_busy',
            'download_model_failed',
            'download_model_cancel_btn', 'download_model_cancelling',
            'download_model_cancelled',
            'asr_score_header_ja', 'asr_score_header_en', 'asr_score_header_ko',
            'asr_score_header_tip', 'asr_score_tooltip',
            'asr_score_combined_note', 'asr_score_combined_tip',
            'asr_score_default_note', 'mt_score_default_note',
            'asr_score_default_note_tip', 'mt_score_default_note_tip',
            'mt_score_header_tip', 'mt_score_tooltip',
            'mt_score_combined_note', 'mt_score_combined_tip',
            'download_status_header', 'download_status_downloaded',
            'download_status_not_downloaded', 'score_header_combined',
            'score_header_size',
            'asr_score_speed_header', 'asr_score_speed_header_tip', 'asr_speed_tooltip',
            'mt_score_speed_header', 'mt_score_speed_header_tip', 'mt_speed_tooltip',
            'speed_rank_item',
            'asr_combined_tooltip', 'mt_combined_tooltip',
        )
        for lang in ('zh', 'en', 'ja'):
            table = i18n.TRANSLATIONS[lang]
            for key in keys:
                self.assertIn(key, table, f'{lang} missing {key}')
                self.assertTrue(table[key], f'{lang} empty {key}')

    def test_thread_reports_cancelled_phase(self):
        original = app.download_catalog_model

        def fake_download(key, on_progress=None, timeout=60, cancel=None):
            raise app._DownloadCancelled()

        app.download_catalog_model = fake_download
        try:
            state = {}
            thread = app._LocalModelSetupThread(['aligner-q4'], state)
            thread.run()
        finally:
            app.download_catalog_model = original
        self.assertEqual(state['phase'], 'cancelled')

    def test_startup_auto_recommendation_is_removed(self):
        self.assertFalse(hasattr(app.MainWindow, '_check_local_models'))
        self.assertTrue(hasattr(app.MainWindow, '_build_model_download_menu'))
        self.assertTrue(hasattr(app.MainWindow, '_start_model_download'))


class DownloadCancelTests(unittest.TestCase):
    def test_cancel_aborts_streaming_download_and_removes_partial_file(self):
        import http.server
        import tempfile
        import threading
        import time
        from pathlib import Path

        class SlowHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.send_header('Content-Length', str(8 * 1024 * 1024))
                self.end_headers()
                try:
                    for _ in range(128):
                        self.wfile.write(b'x' * 65536)
                        self.wfile.flush()
                        time.sleep(0.02)
                except (BrokenPipeError, ConnectionResetError, OSError):
                    pass

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), SlowHandler)
        server.daemon_threads = True
        server_thread = threading.Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        try:
            with tempfile.TemporaryDirectory() as temp:
                dest = Path(temp) / 'demo.gguf'
                partial = dest.with_suffix(dest.suffix + '.part')
                cancel = app.DownloadCancellation()
                result = {}
                started = threading.Event()

                def on_progress(done, total):
                    result['progress'] = done
                    if done >= 256 * 1024:
                        started.set()

                def worker():
                    try:
                        app._download_to(
                            f'http://127.0.0.1:{server.server_port}/demo.gguf',
                            dest, on_progress=on_progress, timeout=5,
                            use_proxy=False, cancel=cancel,
                        )
                        result['ok'] = True
                    except BaseException as exc:
                        result['exc'] = exc

                worker_thread = threading.Thread(target=worker, daemon=True)
                worker_thread.start()
                self.assertTrue(started.wait(5))
                started_at = time.time()
                cancel.cancel()
                worker_thread.join(5)
                elapsed = time.time() - started_at
                self.assertFalse(worker_thread.is_alive())
                self.assertIsInstance(result.get('exc'), app._DownloadCancelled)
                self.assertLess(elapsed, 3.0)
                self.assertFalse(dest.exists())
                self.assertFalse(partial.exists())
        finally:
            server.shutdown()
            server.server_close()

    def test_cancel_before_start_skips_network(self):
        calls = []
        original = app._download_to

        def fake_download(*args, **kwargs):
            calls.append(args)

        app._download_to = fake_download
        cancel = app.DownloadCancellation()
        cancel.cancel()
        try:
            with self.assertRaises(app._DownloadCancelled):
                app.download_catalog_model('aligner-q4', cancel=cancel)
        finally:
            app._download_to = original
        self.assertEqual(calls, [])


class DownloadPopupStatusAndBestScoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    @staticmethod
    def _row_labels(row):
        return [(label.objectName(), label.text()) for label in row.findChildren(QLabel)]

    def test_asr_popup_status_column_before_name_and_green_best_scores(self):
        downloaded = {'asr-cohere-v2-q8', 'asr-haas-f16'}
        original = app.model_present
        app.model_present = lambda key: key in downloaded
        try:
            popup = app._AsrDownloadPopup()
            try:
                rows = [popup._rows_layout.itemAt(i).widget()
                        for i in range(popup._rows_layout.count())]
                self.assertEqual(len(rows), 6)
                self.assertEqual(popup._sort_lang, 'ja')
                self.assertEqual(popup._header_labels['ja'].objectName(), 'asrHeaderActive')
                self.assertIn('↑', popup._header_labels['ja'].text())
                note = popup.findChild(QLabel, 'asrDefaultNote')
                self.assertIsNotNone(note)
                self.assertEqual(note.text(), app._('asr_score_default_note'))
                self.assertIsInstance(note, app._ClickableLabel)
                self.assertEqual(note.toolTip(), app._('asr_score_default_note_tip'))
                self.assertIn('text-decoration: underline', popup.styleSheet())
                opened = []
                with mock.patch.object(
                    app, 'QtGui',
                    SimpleNamespace(QDesktopServices=SimpleNamespace(
                        openUrl=lambda url: opened.append(url.toString()))),
                ):
                    note.clicked.emit()
                self.assertEqual(opened, [app.EVAL_REPORT_URL + '#asr'])
                row0_names = [row0.objectName() for row0 in [
                    rows[0].layout().itemAt(i).widget() for i in range(rows[0].layout().count())
                ]]
                self.assertEqual(
                    row0_names,
                    ['asrStatusDownloaded', 'asrModelName', 'asrModelSize',
                     'asrScoreBest', 'asrScoreValue', 'asrScoreBest', 'asrSpeedValue'],
                )
                size_header = popup.findChild(QLabel, 'asrSizeHeader')
                self.assertIsNotNone(size_header)
                self.assertEqual(size_header.text(), app._('score_header_size'))
                by_key = {row._key: self._row_labels(row) for row in rows}
                done_text = app._('download_status_downloaded')
                missing_text = app._('download_status_not_downloaded')
                cohere = by_key['asr-cohere-v2-q8']
                self.assertIn(('asrStatusDownloaded', done_text), cohere)
                self.assertIn(('asrModelSize', '2.4 GB'), cohere)
                self.assertIn(('asrModelSize', '2.5 GB'), by_key['asr-qwen3-q8'])
                self.assertIn(('asrSpeedValue', '84.3%'), cohere)
                self.assertIn(('asrSpeedBest', '100%'), by_key['asr-haas-v15-f16'])
                # 日语/韩语两列最优是 Cohere，英语最优是 Qwen；综合列已去掉
                self.assertNotIn(
                    'Combined',
                    ' '.join(name for labels in by_key.values() for name, _ in labels),
                )
                self.assertIn(('asrScoreBest', '2.285%'), cohere)
                self.assertIn(('asrScoreBest', '4.005%'), cohere)
                self.assertEqual(sum(1 for name, _ in cohere if name.endswith('Best')), 2)
                qwen = by_key['asr-qwen3-q8']
                self.assertIn(('asrStatusMissing', missing_text), qwen)
                self.assertEqual(
                    [item for item in qwen if item[0].endswith('Best')],
                    [('asrScoreBest', '3.181%')],
                )
                self.assertIn(('asrStatusDownloaded', done_text), by_key['asr-haas-f16'])
                self.assertEqual(sum(
                    1 for labels in by_key.values() for name, _ in labels
                    if name.endswith('Best')), 4)
                # 点击速度表头：按转写速度降序（越快越靠前）
                popup._set_sort('speed')
                self.assertEqual(popup._sort_lang, 'speed')
                rows = [popup._rows_layout.itemAt(i).widget()
                        for i in range(popup._rows_layout.count())]
                self.assertEqual(rows[0]._key, 'asr-haas-v15-f16')
                self.assertEqual(popup._speed_header.objectName(), 'asrHeaderActive')
                self.assertIn('↓', popup._speed_header.text())
                self.assertEqual(popup._header_labels['ja'].objectName(), 'asrHeader')
            finally:
                popup.close()
        finally:
            app.model_present = original

    def test_translation_popup_status_column_before_name_and_green_best_scores(self):
        downloaded = {'plamo3-translate-8b-q6k'}
        original = app.model_present
        app.model_present = lambda key: key in downloaded
        saved_score = app.TRANSLATION_CHRF_SCORES.pop('sakura-iq4xs')
        try:
            popup = app._TranslationDownloadPopup()
            try:
                rows = [popup._rows_layout.itemAt(i).widget()
                        for i in range(popup._rows_layout.count())]
                self.assertEqual(len(rows), 8)
                self.assertEqual(popup._sort_lang, 'ja')
                self.assertEqual(popup._header_labels['ja'].objectName(), 'mtHeaderActive')
                self.assertIn('↓', popup._header_labels['ja'].text())
                note = popup.findChild(QLabel, 'mtDefaultNote')
                self.assertIsNotNone(note)
                self.assertEqual(note.text(), app._('mt_score_default_note'))
                self.assertIsInstance(note, app._ClickableLabel)
                self.assertEqual(note.toolTip(), app._('mt_score_default_note_tip'))
                self.assertIn('text-decoration: underline', popup.styleSheet())
                opened = []
                with mock.patch.object(
                    app, 'QtGui',
                    SimpleNamespace(QDesktopServices=SimpleNamespace(
                        openUrl=lambda url: opened.append(url.toString()))),
                ):
                    note.clicked.emit()
                self.assertEqual(opened, [app.EVAL_REPORT_URL + '#mt'])
                row0_names = [widget.objectName() for widget in [
                    rows[0].layout().itemAt(i).widget() for i in range(rows[0].layout().count())
                ]]
                self.assertEqual(
                    row0_names,
                    ['mtStatusDownloaded', 'mtModelName', 'mtModelSize',
                     'mtScoreBest', 'mtScoreBest', 'mtScoreBest', 'mtSpeedValue'],
                )
                size_header = popup.findChild(QLabel, 'mtSizeHeader')
                self.assertIsNotNone(size_header)
                self.assertEqual(size_header.text(), app._('score_header_size'))
                by_key = {row._key: self._row_labels(row) for row in rows}
                done_text = app._('download_status_downloaded')
                missing_text = app._('download_status_not_downloaded')
                plamo = by_key['plamo3-translate-8b-q6k']
                self.assertIn(('mtStatusDownloaded', done_text), plamo)
                self.assertIn(('mtModelSize', '7.0 GB'), plamo)
                self.assertIn(('mtModelSize', '8.2 GB'), by_key['sakura-iq4xs'])
                self.assertIn(('mtModelSize', '8.2 GB'), by_key['sakura-v2-iq4xs'])
                self.assertIn(('mtScoreValue', '27.55'), by_key['sakura-v2-iq4xs'])
                self.assertIn(('mtSpeedValue', '29.3%'), by_key['sakura-v2-iq4xs'])
                self.assertIn(('mtSpeedBest', '100%'), by_key['hy-mt3-1.8b-q8'])
                self.assertNotIn('sakura-q6k', by_key)
                self.assertNotIn('sakura-v2-q6k', by_key)
                self.assertNotIn(
                    'Combined',
                    ' '.join(name for labels in by_key.values() for name, _ in labels),
                )
                # 日/英/韩三列最优全部是 PLaMo；综合列已去掉
                self.assertIn(('mtScoreBest', '30.00'), plamo)
                self.assertIn(('mtScoreBest', '38.46'), plamo)
                self.assertIn(('mtScoreBest', '31.01'), plamo)
                self.assertEqual(sum(1 for name, _ in plamo if name.endswith('Best')), 3)
                # 临时移除分数后：三语均显示灰色 '-'，不参与最优
                sakura = by_key['sakura-iq4xs']
                self.assertIn(('mtStatusMissing', missing_text), sakura)
                self.assertEqual(
                    [item for item in sakura if item == ('mtScoreDash', '-')], 3 * [('mtScoreDash', '-')])
                self.assertEqual([item for item in sakura if item[0].endswith('Best')], [])
                self.assertEqual(sum(
                    1 for labels in by_key.values() for name, _ in labels
                    if name.endswith('Best')), 4)
                # 点击速度表头：按生成速度降序（越快越靠前）
                popup._set_sort('speed')
                self.assertEqual(popup._sort_lang, 'speed')
                rows = [popup._rows_layout.itemAt(i).widget()
                        for i in range(popup._rows_layout.count())]
                self.assertEqual(rows[0]._key, 'hy-mt3-1.8b-q8')
                self.assertEqual(popup._speed_header.objectName(), 'mtHeaderActive')
                self.assertIn('↓', popup._speed_header.text())
                self.assertEqual(popup._header_labels['ja'].objectName(), 'mtHeader')
            finally:
                popup.close()
        finally:
            app.TRANSLATION_CHRF_SCORES['sakura-iq4xs'] = saved_score
            app.model_present = original


class WindowCenterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])

    def test_widget_is_centered_on_primary_screen(self):
        widget = QWidget()
        widget.resize(240, 120)
        widget.show()
        QApplication.processEvents()
        try:
            app._center_widget_on_screen(widget)
            frame_center = widget.frameGeometry().center()
            screen_center = QApplication.primaryScreen().availableGeometry().center()
            self.assertLessEqual(abs(frame_center.x() - screen_center.x()), 2)
            self.assertLessEqual(abs(frame_center.y() - screen_center.y()), 2)
        finally:
            widget.close()

    def test_oversized_window_is_fitted_into_available_screen(self):
        widget = QWidget()
        widget.resize(4000, 3000)
        widget.show()
        QApplication.processEvents()
        try:
            app._fit_window_to_screen(widget)
            QApplication.processEvents()
            available = QApplication.primaryScreen().availableGeometry()
            self.assertLessEqual(widget.width(), available.width())
            self.assertLessEqual(widget.height(), available.height())
            self.assertLessEqual(widget.minimumWidth(), widget.width())
            self.assertLessEqual(widget.minimumHeight(), widget.height())
        finally:
            widget.close()

    def test_center_keeps_oversized_window_edges_on_screen(self):
        widget = QWidget()
        widget.resize(4000, 3000)
        widget.show()
        QApplication.processEvents()
        try:
            app._center_widget_on_screen(widget)
            available = QApplication.primaryScreen().availableGeometry()
            frame = widget.frameGeometry()
            self.assertGreaterEqual(frame.left(), available.left())
            self.assertGreaterEqual(frame.top(), available.top())
        finally:
            widget.close()

    def test_tiny_default_font_is_replaced_by_readable_size(self):
        qapp = QApplication.instance()
        original = QFont(qapp.font())
        try:
            tiny = QFont(original)
            tiny.setPointSizeF(3.0)
            qapp.setFont(tiny)
            self.assertLess(QFontMetrics(qapp.font()).height(), 10)
            app._ensure_readable_default_font(qapp)
            self.assertGreaterEqual(QFontMetrics(qapp.font()).height(), 10)
        finally:
            qapp.setFont(original)


class AppIconHighDpiTests(unittest.TestCase):
    def test_app_icon_ships_multiple_sizes_for_high_dpi_title_bar(self):
        icon = app._app_icon()
        self.assertFalse(icon.isNull())
        sizes = {s.width() for s in icon.availableSizes()}
        self.assertIn(16, sizes)
        self.assertIn(48, sizes)   # 300% 缩放标题栏 ICON_SMALL 需要 48px
        self.assertIn(96, sizes)

    def test_high_dpi_attributes_include_high_dpi_pixmaps(self):
        import inspect
        src = inspect.getsource(app._enable_high_dpi_attributes)
        self.assertIn('AA_EnableHighDpiScaling', src)
        self.assertIn('AA_UseHighDpiPixmaps', src)

    def test_title_bar_starts_at_left_and_icon_aligns_with_first_tab_text(self):
        from PyQt5.QtGui import QIcon
        from qfluentwidgets import FluentWindow
        qapp = QApplication.instance() or QApplication([])

        class _Win(FluentWindow):
            def resizeEvent(self, event):
                super().resizeEvent(event)
                app._align_fluent_title_bar(self)

        w = _Win()
        w.setWindowTitle('title')
        w.setWindowIcon(QIcon('icon.png'))
        w.resize(900, 600)
        w.show()
        qapp.processEvents()
        try:
            self.assertEqual(w.titleBar.x(), 0)
            self.assertEqual(w.titleBar.width(), w.width())
            self.assertEqual(w.titleBar.hBoxLayout.contentsMargins().left(), app.TITLE_BAR_ICON_LEFT)
            icon_x = w.titleBar.iconLabel.mapTo(w, w.titleBar.iconLabel.rect().topLeft()).x()
            self.assertEqual(icon_x, app.TITLE_BAR_ICON_LEFT)   # 与 TabItem 文字左缘（15+10=25）一致
            w.resize(1020, 640)
            qapp.processEvents()
            self.assertEqual(w.titleBar.x(), 0)
            self.assertEqual(w.titleBar.width(), w.width())
        finally:
            w.close()


if __name__ == '__main__':
    unittest.main()
