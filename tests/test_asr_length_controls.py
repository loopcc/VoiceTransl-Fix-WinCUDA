"""听写句子长度「沿用参数文件」复选框的回归测试。

- 默认勾选：滑条置灰不可拖动，effective_asr_max_chars() 返回 0（不追加 --max-len，沿用 param.txt）。
- 取消勾选且开启听写时滑条才可用，长度取滑条值。
- 关闭听写时无论勾选与否滑条都不可用。
"""
import os
import sys
import unittest
from types import SimpleNamespace

_stdout, _stderr = sys.stdout, sys.stderr
import app  # noqa: E402
sys.stdout, sys.stderr = _stdout, _stderr
import i18n  # noqa: E402


class _FakeCheckBox:
    def __init__(self, checked):
        self._checked = checked
        self.tooltip = ''

    def isChecked(self):
        return self._checked

    def setToolTip(self, tip):
        self.tooltip = tip


class _FakeSlider:
    def __init__(self, value=0):
        self._value = value
        self.enabled = True
        self.tooltip = ''

    def value(self):
        return self._value

    def setEnabled(self, enabled):
        self.enabled = enabled

    def setToolTip(self, tip):
        self.tooltip = tip


class _FakeLabel:
    def __init__(self):
        self.text = ''
        self.visible = True

    def setText(self, text):
        self.text = text

    def setVisible(self, visible):
        self.visible = visible


def _make_window(use_param=True, slider_value=0, transcription=True):
    win = SimpleNamespace(
        asr_use_param_file_checkbox=_FakeCheckBox(use_param),
        asr_length_slider=_FakeSlider(slider_value),
        asr_length_value=_FakeLabel(),
        enable_transcription_checkbox=_FakeCheckBox(transcription),
    )
    win._update_asr_length_label = (
        lambda *args: app.MainWindow._update_asr_length_label(win, *args)
    )
    return win


class AsrLengthControlsTests(unittest.TestCase):
    def setUp(self):
        i18n.set_language('zh')

    def test_checked_uses_parameter_file_and_disables_slider(self):
        win = _make_window(use_param=True, slider_value=20, transcription=True)
        app.MainWindow._update_asr_length_controls(win)
        self.assertFalse(win.asr_length_slider.enabled)
        self.assertEqual(app.MainWindow.effective_asr_max_chars(win), 0)
        # 勾选时隐藏右侧数值标签，滑条让宽给行尾的勾选框
        self.assertFalse(win.asr_length_value.visible)
        self.assertEqual(
            win.asr_use_param_file_checkbox.tooltip,
            i18n.TRANSLATIONS['zh']['asr_use_param_file_tip'],
        )

    def test_unchecked_enables_slider_and_uses_its_value(self):
        win = _make_window(use_param=False, slider_value=20, transcription=True)
        app.MainWindow._update_asr_length_controls(win)
        self.assertTrue(win.asr_length_slider.enabled)
        self.assertEqual(app.MainWindow.effective_asr_max_chars(win), 20)
        self.assertEqual(win.asr_length_value.text, '约 20 字')

    def test_unchecked_zero_still_falls_back_to_parameter_file(self):
        win = _make_window(use_param=False, slider_value=0, transcription=True)
        app.MainWindow._update_asr_length_controls(win)
        self.assertTrue(win.asr_length_slider.enabled)
        self.assertEqual(app.MainWindow.effective_asr_max_chars(win), 0)
        # 滑条停在 0 时不再显示「沿用参数文件」文字，避免和行尾勾选框文案重复
        self.assertFalse(win.asr_length_value.visible)

    def test_slider_stays_disabled_when_transcription_is_off(self):
        win = _make_window(use_param=False, slider_value=20, transcription=False)
        app.MainWindow._update_asr_length_controls(win)
        self.assertFalse(win.asr_length_slider.enabled)
        win2 = _make_window(use_param=True, slider_value=20, transcription=False)
        app.MainWindow._update_asr_length_controls(win2)
        self.assertFalse(win2.asr_length_slider.enabled)

    def test_translation_keys_exist_in_all_languages(self):
        for lang in ('zh', 'en', 'ja'):
            table = i18n.TRANSLATIONS[lang]
            for key in ('asr_use_param_file_checkbox', 'asr_use_param_file_tip'):
                self.assertIn(key, table, f'{lang} 缺少 {key}')
                self.assertTrue(table[key].strip(), f'{lang} 的 {key} 为空')
        self.assertEqual(
            i18n.TRANSLATIONS['zh']['asr_use_param_file_checkbox'], '沿用参数文件')


class GrayDisabledSliderTests(unittest.TestCase):
    """滑条禁用时圆点/已填充轨道必须真的变灰（qfluentwidgets 原版仍画主题色）。"""

    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
        from PyQt5.QtWidgets import QApplication
        cls._qa = QApplication.instance() or QApplication([])

    def test_disabled_slider_turns_gray_and_restores_theme_fallback(self):
        from PyQt5.QtCore import Qt
        from PyQt5.QtGui import QColor
        slider = app._GrayDisabledSlider(Qt.Horizontal)
        # 初始启用：颜色留空（无效色）→ 绘制时跟随主题色
        self.assertFalse(slider.handle.lightHandleColor.isValid())
        self.assertFalse(slider.lightGrooveColor.isValid())

        slider.setEnabled(False)
        self.assertEqual(slider.handle.lightHandleColor, QColor(0xA6, 0xA6, 0xA6))
        self.assertEqual(slider.handle.darkHandleColor, QColor(0xA6, 0xA6, 0xA6))
        self.assertEqual(slider.lightGrooveColor, QColor(0xA6, 0xA6, 0xA6))
        self.assertEqual(slider.darkGrooveColor, QColor(0xA6, 0xA6, 0xA6))

        slider.setEnabled(True)
        self.assertFalse(slider.handle.lightHandleColor.isValid())
        self.assertFalse(slider.lightGrooveColor.isValid())
        self.assertFalse(slider.darkGrooveColor.isValid())


if __name__ == '__main__':
    unittest.main()
