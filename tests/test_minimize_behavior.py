"""最小化/关闭行为回归测试。

- 最小化：按普通程序留在任务栏，不隐藏进托盘（不再弹「程序已最小化到托盘」）。
- 关闭：仍由「点关闭时最小化到托盘」开关决定收进托盘或真正退出。
"""
import sys
import unittest

_ORIGINAL_STDOUT = sys.stdout
_ORIGINAL_STDERR = sys.stderr
import app  # noqa: E402
sys.stdout = _ORIGINAL_STDOUT
sys.stderr = _ORIGINAL_STDERR

from PyQt5.QtCore import QEvent  # noqa: E402


class _TrayStub:
    def __init__(self):
        self.messages = []
        self.shown = 0

    def showMessage(self, *args):
        self.messages.append(args)

    def show(self):
        self.shown += 1


class _CheckBoxStub:
    def __init__(self, checked):
        self._checked = checked

    def isChecked(self):
        return self._checked


class _EventStub:
    def __init__(self):
        self.accepted = False
        self.ignored = False

    def accept(self):
        self.accepted = True

    def ignore(self):
        self.ignored = True


class _DummyWindow:
    def __init__(self, active=False, minimized=False):
        self.active = active
        self.minimized = minimized
        self.hide_calls = 0
        self.save_calls = 0
        self.exit_calls = 0
        self.config_saves = 0
        self.tray_icon = _TrayStub()

    def isActiveWindow(self):
        return self.active

    def isMinimized(self):
        return self.minimized

    def hide(self):
        self.hide_calls += 1

    def _schedule_auto_save(self):
        self.save_calls += 1

    def save_config(self, silent=False):
        self.config_saves += 1

    def _exit_application(self, event):
        self.exit_calls += 1
        event.accept()


class MinimizeAndCloseBehaviorTests(unittest.TestCase):
    def test_minimize_stays_on_taskbar_without_hiding_to_tray(self):
        window = _DummyWindow(minimized=True)
        event = QEvent(QEvent.WindowStateChange)
        app.MainWindow._handle_window_state_event(window, event)
        self.assertEqual(window.hide_calls, 0)
        self.assertEqual(window.tray_icon.messages, [])
        self.assertEqual(window.save_calls, 0)

    def test_deactivation_still_schedules_auto_save(self):
        window = _DummyWindow(active=False)
        app.MainWindow._handle_window_state_event(window, QEvent(QEvent.ActivationChange))
        self.assertEqual(window.save_calls, 1)
        window.active = True
        app.MainWindow._handle_window_state_event(window, QEvent(QEvent.ActivationChange))
        self.assertEqual(window.save_calls, 1)

    def test_close_to_tray_toggle_still_controls_close_behavior(self):
        window = _DummyWindow()
        window.close_to_tray_checkbox = _CheckBoxStub(True)
        event = _EventStub()
        app.MainWindow.closeEvent(window, event)
        self.assertEqual(window.hide_calls, 1)
        self.assertEqual(window.config_saves, 1)
        self.assertEqual(window.tray_icon.shown, 1)
        self.assertEqual(len(window.tray_icon.messages), 1)
        self.assertTrue(event.ignored)
        self.assertEqual(window.exit_calls, 0)

        window2 = _DummyWindow()
        window2.close_to_tray_checkbox = _CheckBoxStub(False)
        event2 = _EventStub()
        app.MainWindow.closeEvent(window2, event2)
        self.assertEqual(window2.hide_calls, 0)
        self.assertEqual(window2.exit_calls, 1)
        self.assertTrue(event2.accepted)


if __name__ == '__main__':
    unittest.main()
