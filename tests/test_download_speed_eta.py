"""下载速度与预估用时估算的回归测试（模型下载弹窗 + VAD 下载日志）。

进度条的「预估用时」已按用户要求取消：进度条百分比是阶段区间拼的，和真实总用时对不上。
"""
import os
import sys
import unittest
from types import SimpleNamespace

_stdout, _stderr = sys.stdout, sys.stderr
import app  # noqa: E402
sys.stdout, sys.stderr = _stdout, _stderr
import i18n  # noqa: E402
from PyQt5.QtCore import QRect  # noqa: E402

MB = 1024 * 1024


class TransferHelpersTests(unittest.TestCase):
    def test_format_speed_units(self):
        self.assertEqual(app._format_transfer_speed(0), '0 B/s')
        self.assertEqual(app._format_transfer_speed(512), '512 B/s')
        self.assertEqual(app._format_transfer_speed(1024 * 850), '850 KB/s')
        self.assertEqual(app._format_transfer_speed(12.34 * MB), '12.3 MB/s')

    def test_format_mb_text_keeps_decimal_only_when_small(self):
        self.assertEqual(app._format_mb_text(0), '0.0')
        self.assertEqual(app._format_mb_text(0.4 * MB), '0.4')
        self.assertEqual(app._format_mb_text(99.4 * MB), '99.4')
        self.assertEqual(app._format_mb_text(512 * MB), '512')
        self.assertEqual(app._format_mb_text(7801 * MB), '7801')

    def test_estimate_remaining_seconds(self):
        self.assertAlmostEqual(app._estimate_remaining_seconds(10 * MB, MB), 10.0)
        self.assertIsNone(app._estimate_remaining_seconds(100, 0))
        self.assertEqual(app._estimate_remaining_seconds(0, 0), 0.0)

    def test_meter_smooths_speed_and_restarts_on_source_switch(self):
        meter = app._TransferRateMeter(smoothing=0.5)
        # 第一次采样只记基线
        self.assertEqual(meter.update(1 * MB, now=10.0), 0.0)
        # 1 秒下了 2 MB → 2 MB/s
        self.assertAlmostEqual(meter.update(3 * MB, now=11.0), 2 * MB)
        # 再 1 秒下了 1 MB → 瞬时 1 MB/s，平滑后 (2+1)/2 = 1.5 MB/s
        self.assertAlmostEqual(meter.update(4 * MB, now=12.0), 1.5 * MB)
        # 剩余 10.5 MB / 1.5 MB/s = 7 秒
        self.assertAlmostEqual(meter.eta(4 * MB, 14.5 * MB), 7.0)
        # 换源重试：字节数回到 0，速度清零重新起算
        self.assertEqual(meter.update(1 * MB, now=13.0), 0.0)
        self.assertAlmostEqual(meter.update(3 * MB, now=14.0), 2 * MB)


class DownloadProgressTextTests(unittest.TestCase):
    def setUp(self):
        i18n.set_language('zh')

    def test_translation_keys_exist_in_all_languages(self):
        for lang in ('zh', 'en', 'ja'):
            table = i18n.TRANSLATIONS[lang]
            for key in ('model_setup_progress', 'vad_download_progress'):
                self.assertIn(key, table, f'{lang} 缺少 {key}')
                self.assertTrue(table[key].strip(), f'{lang} 的 {key} 为空')

    def test_progress_bar_estimate_text_is_removed(self):
        # 用户要求：进度条不再显示「预估用时」，三语都不该再有该文案 key
        for lang in ('zh', 'en', 'ja'):
            self.assertNotIn('progress_eta_elapsed', i18n.TRANSLATIONS[lang])

    def test_model_progress_label_is_multiline_with_speed_and_eta(self):
        text = i18n._('model_setup_progress', label='听写模型', percent='42', mb='512',
                      total_mb='2048', speed='12.3 MB/s', eta='3分05秒')
        lines = text.split('\n')
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0], '正在下载：听写模型')
        self.assertEqual(lines[1], '42%　已下载 512 MB / 2048 MB')
        self.assertEqual(lines[2], '速度：12.3 MB/s　预估用时：3分05秒')

    def test_vad_progress_log_includes_speed_and_eta(self):
        text = i18n._('vad_download_progress', percent='55', mb='33.0',
                      total_mb='60.0', speed='2.5 MB/s', eta='10秒')
        self.assertIn('55%', text)
        self.assertIn('2.5 MB/s', text)
        self.assertIn('预估用时 10秒', text)


class _FakeDialog:
    def __init__(self, width, height):
        self._rect = QRect(0, 0, width, height)
        self.moved_to = None

    def adjustSize(self):
        pass

    def frameGeometry(self):
        return QRect(self._rect)

    def move(self, point):
        self.moved_to = point


class CenterDialogTests(unittest.TestCase):
    def test_download_dialog_centers_on_main_window(self):
        main = SimpleNamespace(frameGeometry=lambda: QRect(100, 80, 1180, 820))
        dialog = _FakeDialog(540, 230)
        app.MainWindow._center_dialog_on_main(main, dialog)
        self.assertIsNotNone(dialog.moved_to)
        # 对话框中心 == 主窗口中心
        self.assertEqual(dialog.moved_to.x() + 270, 100 + 590)
        self.assertEqual(dialog.moved_to.y() + 115, 80 + 410)


if __name__ == '__main__':
    unittest.main()
