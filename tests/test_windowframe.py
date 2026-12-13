"""无边框窗口组件回归测试：QT_QPA_PLATFORM=offscreen python tests/test_windowframe.py。"""

import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, QSize, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from musechrome.widgets import TitleBar, WindowResizeHandle


class WindowFrameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = QWidget()
        self.window.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        self.window.setGeometry(180, 160, 520, 360)
        self.window.setMinimumSize(220, 160)
        layout = QVBoxLayout(self.window)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.bar = TitleBar("Frame test", parent=self.window)
        layout.addWidget(self.bar)
        layout.addStretch()
        self.window.show()
        self.app.processEvents()

    def tearDown(self):
        self.window.close()
        self.window.deleteLater()
        self.app.processEvents()

    def move_mouse(self, target, global_position, buttons=Qt.MouseButton.LeftButton):
        # 指定屏幕坐标，避免窗口在拖动中移动后，测试坐标也跟着偏移。
        event = QMouseEvent(
            QEvent.Type.MouseMove,
            QPointF(target.mapFromGlobal(global_position)),
            QPointF(global_position),
            Qt.MouseButton.NoButton,
            buttons,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(target, event)
        self.app.processEvents()

    def test_maximize_button_round_trip_and_external_state_sync(self):
        normal_geometry = QRect(self.window.geometry())
        self.assertEqual(self.bar.btn_max.toolTip(), "最大化")
        self.assertEqual(self.bar.btn_max.accessibleName(), "最大化窗口")
        QTest.mouseClick(self.bar.btn_max, Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertTrue(self.window.isMaximized())
        self.assertEqual(self.bar.btn_max.toolTip(), "还原")
        self.assertEqual(self.bar.btn_max.accessibleName(), "还原窗口")
        QTest.mouseClick(self.bar.btn_max, Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertFalse(self.window.isMaximized())
        self.assertEqual(self.window.geometry(), normal_geometry)
        self.window.showMaximized()
        self.bar.sync_window_state()
        self.assertEqual(self.bar.btn_max.toolTip(), "还原")
        self.window.showNormal()
        self.bar.sync_window_state()
        self.assertEqual(self.bar.btn_max.toolTip(), "最大化")

    def test_first_show_synchronizes_initial_maximized_state(self):
        window = QWidget()
        window.setWindowFlags(Qt.WindowType.FramelessWindowHint)
        bar = TitleBar("Initially maximized", parent=window)
        try:
            window.showMaximized()
            self.app.processEvents()
            self.assertTrue(window.isMaximized())
            self.assertEqual(bar.btn_max.toolTip(), "还原")
        finally:
            window.close()
            window.deleteLater()

    def test_double_click_title_and_space_clears_drag_and_ignores_right_button(self):
        label = next(child for child in self.bar.findChildren(QLabel)
                     if child.text() == "Frame test")
        title_position = label.geometry().center()
        # 标题文字不拦截鼠标，真实命中目标应为标题栏。
        self.assertIs(self.window.childAt(self.bar.mapTo(self.window, title_position)), self.bar)
        for position in (title_position, QPoint(self.bar.width() // 2, 18)):
            with self.subTest(position=position):
                QTest.mousePress(self.bar, Qt.MouseButton.LeftButton, pos=position)
                QTest.mouseRelease(self.bar, Qt.MouseButton.LeftButton, pos=position)
                QTest.mouseDClick(self.bar, Qt.MouseButton.LeftButton, pos=position)
                self.app.processEvents()
                self.assertTrue(self.window.isMaximized())
                geometry = QRect(self.window.geometry())
                self.move_mouse(self.bar, self.bar.mapToGlobal(position) + QPoint(50, 30))
                self.assertTrue(self.window.isMaximized())
                self.assertEqual(self.window.geometry(), geometry)
                QTest.mouseRelease(self.bar, Qt.MouseButton.LeftButton, pos=position)
                QTest.mouseDClick(self.bar, Qt.MouseButton.RightButton, pos=position)
                self.assertTrue(self.window.isMaximized())
                QTest.mouseDClick(self.bar, Qt.MouseButton.LeftButton, pos=position)
                self.app.processEvents()
                self.assertFalse(self.window.isMaximized())
                QTest.mouseRelease(self.bar, Qt.MouseButton.LeftButton, pos=position)

    def test_maximized_click_waits_for_drag_then_restores_under_pointer(self):
        normal_size = QSize(self.window.size())
        self.window.showMaximized()
        self.app.processEvents()
        start = QPoint(self.bar.width() // 3, 18)
        native = Mock()
        native.startSystemMove.return_value = False
        with patch.object(self.window, "windowHandle", return_value=native):
            QTest.mouseClick(self.bar, Qt.MouseButton.LeftButton, pos=start)
            self.assertTrue(self.window.isMaximized())
            native.startSystemMove.assert_not_called()
            press_global = self.bar.mapToGlobal(start)
            QTest.mousePress(self.bar, Qt.MouseButton.LeftButton, pos=start)
            self.move_mouse(self.bar, press_global + QPoint(1, 0))
            self.assertTrue(self.window.isMaximized())
            native.startSystemMove.assert_not_called()
            cursor = press_global + QPoint(QApplication.startDragDistance() + 20, 40)
            self.move_mouse(self.bar, cursor)
            self.assertFalse(self.window.isMaximized())
            self.assertEqual(self.window.size(), normal_size)
            local = self.bar.mapFromGlobal(cursor)
            self.assertTrue(self.bar.rect().contains(local))
            self.assertEqual(local.y(), start.y())
            native.startSystemMove.assert_called_once_with()
            restored_position = QPoint(self.window.pos())
            self.move_mouse(self.bar, cursor + QPoint(16, 12))
            self.assertEqual(self.window.pos(), restored_position + QPoint(16, 12))
            QTest.mouseRelease(self.bar, Qt.MouseButton.LeftButton,
                               pos=self.bar.mapFromGlobal(cursor + QPoint(16, 12)))

    def test_system_move_preferred_with_exception_fallback(self):
        for supported in (True, False):
            with self.subTest(system_move=supported):
                native = Mock()
                native.startSystemMove.return_value = supported
                if not supported:
                    native.startSystemMove.side_effect = NotImplementedError
                with patch.object(self.window, "windowHandle", return_value=native):
                    start = QPoint(100, 18)
                    position = QPoint(self.window.pos())
                    cursor = self.bar.mapToGlobal(start)
                    QTest.mousePress(self.bar, Qt.MouseButton.LeftButton, pos=start)
                    delta = QPoint(QApplication.startDragDistance() + 20, 15)
                    self.move_mouse(self.bar, cursor + delta)
                    self.move_mouse(self.bar, cursor + delta * 2)
                    native.startSystemMove.assert_called_once_with()
                    self.assertEqual(self.window.pos(), position if supported else position + delta * 2)
                    QTest.mouseRelease(self.bar, Qt.MouseButton.LeftButton,
                                       pos=self.bar.mapFromGlobal(cursor + delta * 2))

    def test_resize_native_edges_cursors_and_left_button_only(self):
        cases = (
            (Qt.Edge.LeftEdge, Qt.CursorShape.SizeHorCursor),
            (Qt.Edge.RightEdge, Qt.CursorShape.SizeHorCursor),
            (Qt.Edge.TopEdge, Qt.CursorShape.SizeVerCursor),
            (Qt.Edge.BottomEdge, Qt.CursorShape.SizeVerCursor),
            (Qt.Edge.TopEdge | Qt.Edge.LeftEdge, Qt.CursorShape.SizeFDiagCursor),
            (Qt.Edge.BottomEdge | Qt.Edge.RightEdge, Qt.CursorShape.SizeFDiagCursor),
            (Qt.Edge.TopEdge | Qt.Edge.RightEdge, Qt.CursorShape.SizeBDiagCursor),
            (Qt.Edge.BottomEdge | Qt.Edge.LeftEdge, Qt.CursorShape.SizeBDiagCursor),
        )
        for edges, cursor in cases:
            with self.subTest(edges=edges):
                handle = WindowResizeHandle(edges, self.window)
                handle.setGeometry(0, 0, 12, 12)
                handle.show()
                native = Mock()
                native.startSystemResize.return_value = True
                geometry = QRect(self.window.geometry())
                self.assertEqual(handle.cursor().shape(), cursor)
                with patch.object(self.window, "windowHandle", return_value=native):
                    QTest.mouseClick(handle, Qt.MouseButton.RightButton)
                    native.startSystemResize.assert_not_called()
                    QTest.mousePress(handle, Qt.MouseButton.LeftButton)
                    native.startSystemResize.assert_called_once_with(edges)
                    self.move_mouse(handle, handle.mapToGlobal(QPoint(6, 6)) + QPoint(80, 80))
                    self.assertEqual(self.window.geometry(), geometry)
                    QTest.mouseRelease(handle, Qt.MouseButton.LeftButton)
                handle.hide()
                handle.deleteLater()

    def test_resize_fallback_clamps_sizes_and_keeps_opposite_sides_fixed(self):
        self.window.setMaximumSize(700, 500)
        cases = (
            (Qt.Edge.LeftEdge | Qt.Edge.TopEdge, QPoint(1000, 1000),
             QRect(480, 360, 220, 160), QRect(0, 20, 700, 500)),
            (Qt.Edge.RightEdge | Qt.Edge.BottomEdge, QPoint(-1000, -1000),
             QRect(180, 160, 220, 160), QRect(180, 160, 700, 500)),
        )
        native = Mock()
        native.startSystemResize.return_value = False
        with patch.object(self.window, "windowHandle", return_value=native):
            for edges, shrink, minimum, maximum in cases:
                with self.subTest(edges=edges):
                    initial = QRect(180, 160, 520, 360)
                    self.window.setGeometry(initial)
                    handle = WindowResizeHandle(edges, self.window)
                    handle.setGeometry(0, 0, 12, 12)
                    handle.show()
                    press_global = handle.mapToGlobal(QPoint(6, 6))
                    QTest.mousePress(handle, Qt.MouseButton.LeftButton, pos=QPoint(6, 6))
                    self.move_mouse(handle, press_global + shrink)
                    self.assertEqual(self.window.geometry(), minimum)
                    self.move_mouse(handle, press_global - shrink)
                    self.assertEqual(self.window.geometry(), maximum)
                    self.move_mouse(handle, press_global)
                    self.assertEqual(self.window.geometry(), initial)
                    QTest.mouseRelease(handle, Qt.MouseButton.LeftButton, pos=QPoint(6, 6))
                    self.move_mouse(handle, press_global + shrink)
                    self.assertEqual(self.window.geometry(), initial)
                    handle.hide()
                    handle.deleteLater()


if __name__ == "__main__":
    unittest.main(verbosity=2)
