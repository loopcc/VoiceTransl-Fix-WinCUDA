import os
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_ORIGINAL_STDOUT = sys.stdout
_ORIGINAL_STDERR = sys.stderr
import app  # noqa: E402
sys.stdout = _ORIGINAL_STDOUT
sys.stderr = _ORIGINAL_STDERR

import i18n  # noqa: E402
from PyQt5.QtCore import Qt  # noqa: E402
from PyQt5.QtWidgets import QApplication  # noqa: E402


class SubProgressElapsedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.qapp = QApplication.instance() or QApplication([])
        i18n.set_language("zh")

    def test_sub_progress_bars_show_elapsed_and_total_time(self):
        clock = {"t": 1000.0}
        original_time = app.time
        app.time = lambda: clock["t"]
        board = app.TaskProgressBoard()
        try:
            board.reset(2)

            # 运行中的子进度条：每秒刷新「已用时：X」
            board.start_task("a", "a.mp4", state="prepare")
            row_a = board._rows["a"]
            self.assertEqual(row_a.duration_label.text(), "已用时：0秒")
            clock["t"] += 65
            board._refresh_elapsed()
            self.assertEqual(row_a.duration_label.text(), "已用时：1分05秒")

            # 正常完成：冻结为「总用时：X」
            board.set_state("a", "done", 100)
            self.assertEqual(row_a.duration_label.text(), "总用时：1分05秒")
            clock["t"] += 50
            board._refresh_elapsed()
            self.assertEqual(row_a.duration_label.text(), "总用时：1分05秒")

            # 第二个任务：失败/取消按「已用时：X」冻结，不再随后续时间变化
            board.start_task("b", "b.mp4", state="prepare")
            row_b = board._rows["b"]
            clock["t"] += 30
            board._refresh_elapsed()
            self.assertEqual(row_b.duration_label.text(), "已用时：30秒")
            board.set_state("b", "cancelled")
            self.assertEqual(row_b.duration_label.text(), "已用时：30秒")
            clock["t"] += 40
            board._refresh_elapsed()
            self.assertEqual(row_b.duration_label.text(), "已用时：30秒")

            # 跳过（正常收尾）按「总用时：X」
            board.reset(1)
            board.start_task("c", "c.mp4", state="prepare")
            clock["t"] += 5
            board.set_state("c", "skipped")
            self.assertEqual(board._rows["c"].duration_label.text(), "总用时：5秒")
        finally:
            board._elapsed_timer.stop()
            app.time = original_time
            board.setParent(None)
            board.deleteLater()

    def test_progress_bars_no_longer_show_estimated_total(self):
        """预估用时误差太大已取消：即使有进度百分比，进度条也只显示「已用时」/「总用时」。"""
        clock = {"t": 1000.0}
        original_time = app.time
        app.time = lambda: clock["t"]
        board = app.TaskProgressBoard()
        try:
            board.reset(1)
            board.start_task("a", "a.mp4", state="prepare")
            row = board._rows["a"]
            clock["t"] += 65
            board.set_percent("a", 25)
            self.assertEqual(row.duration_label.text(), "已用时：1分05秒")
            self.assertEqual(board.elapsed_label.text(), "已用时：1分05秒")
            self.assertNotIn("预估", row.duration_label.text())
            self.assertNotIn("预估", board.elapsed_label.text())
            board.set_state("a", "done", 100)
            self.assertEqual(row.duration_label.text(), "总用时：1分05秒")
            self.assertEqual(board.elapsed_label.text(), "总用时：1分05秒")
        finally:
            board._elapsed_timer.stop()
            app.time = original_time
            board.setParent(None)
            board.deleteLater()

    def test_time_column_hugs_text_without_trailing_blank(self):
        """用时列宽度按最长文案实测收缩且文字右对齐，右侧和中间都不再留大片空白。"""
        self.assertEqual(app.PROGRESS_TIME_WIDTH, 146)
        qapp = QApplication.instance() or QApplication([])
        board = app.TaskProgressBoard()
        board.resize(1079, 200)
        board.show()
        board.reset(1)
        board.start_task("a", "a.mp4", state="prepare")
        row = board._rows["a"]
        try:
            for _ in range(5):
                qapp.processEvents()
            # 短文案「已用时：0秒」→ 用时列收缩到文字宽度+4，远小于 146 上限
            self.assertLess(row.duration_label.width(), 100)
            for label in (row.duration_label, board.elapsed_label):
                self.assertTrue(label.alignment() & Qt.AlignRight)
                right = label.mapTo(board, label.rect().topLeft()).x() + label.width()
                self.assertGreaterEqual(right, board.width() - 16)
                # 列宽只比文字多 4px 余量，不再有右侧/中间的大段空白
                tw = label.fontMetrics().horizontalAdvance(label.text())
                self.assertLessEqual(label.width() - tw, 8)
            # 全局行与子任务行共用同一列宽，百分比与用时之间的空隙只有布局间距 8px
            row_right = row.duration_label.mapTo(board, row.duration_label.rect().topLeft()).x()
            self.assertEqual(row_right - board.elapsed_label.mapTo(board, board.elapsed_label.rect().topLeft()).x(), 0)
            # 超长文案（12 小时）仍不超过 146px 上限
            row.duration_label.setText("已用时：12小时34分")
            board.elapsed_label.setText("总用时：12小时34分")
            board._sync_time_column_width()
            self.assertEqual(row.duration_label.width(), app.PROGRESS_TIME_WIDTH)
        finally:
            board.reset(0)
            board.close()
            board.setParent(None)
            board.deleteLater()


if __name__ == "__main__":
    unittest.main()
