"""窗口状态和多账号布局回归测试；无需真实账号或网络。

运行：QT_QPA_PLATFORM=offscreen python -m unittest discover -s tests -p 'test_window*.py'
"""

from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PyQt6.QtCore import QCoreApplication, QEvent, QRect, Qt
from PyQt6.QtWidgets import QApplication, QPushButton

from musechrome import store
from musechrome.cards import ElidedLabel
from musechrome.mainwin import MainWindow


class Screen:
    def __init__(self, rect):
        self.rect = QRect(rect)

    def availableGeometry(self):
        return QRect(self.rect)


class WindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="musechrome-window-test-")
        self.addCleanup(self.tmp.cleanup)
        self.windows = []
        self.screen = Screen(QRect(0, 0, 1920, 1080))
        for p in (
            patch.object(store, "base_dir", return_value=Path(self.tmp.name)),
            patch.object(MainWindow, "_fetch_notices"),
            patch.object(MainWindow, "_fade_in_card"),
            patch.object(QApplication, "screens", return_value=[self.screen]),
            patch.object(QApplication, "primaryScreen", return_value=self.screen),
        ):
            p.start()
            self.addCleanup(p.stop)
        # 清理窗口要先于临时目录和 patch，避免退出保存写入真实数据。
        self.addCleanup(self.close_windows)
        store.save_accounts([
            {
                "id": f"account-{i}",
                "name": f"Account {i} " + "long name " * 20,
                "note": "Long account note " * 4,
                "browser": "chrome",
                "proxy": {"host": "proxy." + "long-host." * 10 + "example.com", "port": 10808, "type": "http"},
            }
            for i in range(12)
        ])

    def flush_events(self):
        for _ in range(8):
            self.app.processEvents()

    def close_windows(self):
        for window in self.windows:
            window.close()
            window.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        self.app.processEvents()

    def make_window(self, **config):
        window = MainWindow({**store.load_config(), **config})
        self.windows.append(window)
        window.show()
        self.flush_events()
        return window

    def test_resizing_reflows_existing_cards_without_overflow(self):
        window = self.make_window()
        window._launched = {window.accounts[0]["id"]}
        window._launched_at = {window.accounts[0]["id"]: 1.0}
        window._rebuild_cards()
        self.flush_events()
        cards = list(window._card_widgets.values())
        selected = window._selected_id
        for width in (1000, 1280, 1600, 1900, 1280, 1000):
            with self.subTest(width=width):
                window.resize(width, 800)
                self.flush_events()
                self.assertEqual(list(window._card_widgets.values()), cards)
                self.assertEqual(window._selected_id, selected)
                self.assertEqual(window._cards_scroll.horizontalScrollBar().maximum(), 0)
                self.assertGreaterEqual(window._cards_host.height(), window._cards_scroll.viewport().height())
                positions = [window._cards_grid.getItemPosition(i)[:2] for i in range(len(cards))]
                self.assertEqual(len(set(positions)), len(cards))
                for card in cards:
                    self.assertGreaterEqual(card.width(), 320)
                    self.assertGreaterEqual(card.height(), card.minimumSizeHint().height())
                    for label in card.findChildren(ElidedLabel):
                        self.assertEqual(label.toolTip(), label.text())
                        self.assertGreater(label.width(), 0)
                    for button in card.findChildren(QPushButton):
                        self.assertGreaterEqual(button.height(), button.minimumSizeHint().height())
                        corner = button.mapTo(card, button.rect().bottomRight())
                        self.assertTrue(card.rect().contains(corner))
                if width == 1000:
                    self.assertEqual(window._card_columns, 2)
                if width == 1900:
                    self.assertGreaterEqual(window._card_columns, 5)

    def test_filter_then_resize_does_not_leave_empty_grid_columns(self):
        window = self.make_window()
        window.resize(1900, 800)
        self.flush_events()
        old_columns = window._card_columns
        window.edt_search.setText("Account 1 long name")
        self.flush_events()
        self.assertEqual(len(window._card_widgets), 1)
        only = next(iter(window._card_widgets.values()))
        self.assertEqual(window._card_columns, 1)
        self.assertGreater(only.width(), window._cards_scroll.viewport().width() - 20)
        for column in range(1, old_columns):
            self.assertEqual(window._cards_grid.columnStretch(column), 0)
        window.edt_search.setText("no-such-account")
        self.flush_events()
        window.resize(1000, 640)
        self.flush_events()
        self.assertEqual(window._cards_grid.count(), 0)
        window.edt_search.clear()
        self.flush_events()
        self.assertEqual(len(window._card_widgets), 12)
        self.assertEqual(window._cards_scroll.horizontalScrollBar().maximum(), 0)

    def test_window_geometry_survives_settings_save_and_restart(self):
        window = self.make_window()
        window.setGeometry(120, 90, 1400, 880)
        window._save_window_state()
        expected = [120, 90, 1400, 880]
        self.assertEqual(store.load_config()["win_geo"], expected)
        window.page_settings.load(window.cfg)
        window.save_settings()
        self.assertEqual(store.load_config()["win_geo"], expected)
        restored = self.make_window()
        self.assertEqual(list(restored.geometry().getRect()), expected)
        window.showMinimized()
        self.flush_events()
        window._save_window_state()
        self.assertEqual(store.load_config()["win_geo"], expected)
        self.assertFalse(store.load_config()["win_maximized"])

    def test_update_patch_marker_survives_quit_geometry_save(self):
        window = self.make_window()
        window._save_window_state()
        window.setGeometry(110, 70, 1400, 850)
        from musechrome import __version__
        tag = f"v{__version__}.99"
        original_write = Path.write_text

        def write_text(path, content, *args, **kwargs):
            if path.suffix == ".bat":
                return len(content)
            return original_write(path, content, *args, **kwargs)

        with patch("musechrome.mainwin.QMessageBox.information"), patch("musechrome.mainwin.subprocess.Popen"), patch.object(Path, "write_text", write_text), patch.object(QApplication, "quit") as quit_app:
            window._on_download_done(True, str(Path(self.tmp.name) / "MuseChrome-Setup-test.exe"), "", tag)
        quit_app.assert_called_once()
        window._save_window_state()
        self.assertEqual(store.load_config()["patch_tag"], tag)
        self.assertEqual(store.load_config()["win_geo"], [110, 70, 1400, 850])

    def test_maximized_restart_keeps_normal_geometry(self):
        window = self.make_window()
        window.setGeometry(70, 60, 1300, 820)
        normal = list(window.geometry().getRect())
        window._title_bar.btn_max.click()
        self.flush_events()
        self.assertTrue(window.isMaximized())
        self.assertTrue(all(handle.isHidden() for handle in window._resize_handles.values()))
        window._save_window_state()
        self.assertTrue(store.load_config()["win_maximized"])
        self.assertEqual(store.load_config()["win_geo"], normal)
        window.showMinimized()
        self.flush_events()
        window._save_window_state()
        self.assertTrue(store.load_config()["win_maximized"])
        restored = self.make_window()
        self.assertTrue(restored.isMaximized())
        restored._title_bar.btn_max.click()
        self.flush_events()
        self.assertFalse(restored.isMaximized())
        self.assertEqual(list(restored.geometry().getRect()), normal)
        self.assertTrue(all(not handle.isHidden() for handle in restored._resize_handles.values()))

    def test_restoration_handles_missing_monitor_bad_and_legacy_geometry(self):
        cases = (
            {"win_geo": [8000, 5000, 9000, 9000]},
            {"win_geo": [-200, -100, 1400, 800]},
            {"win_geo": [80, 90]},
            {"win_geo": [10, 20, 0, -5]},
            {"win_geo": ["bad", None, 1200, 800]},
        )
        for config in cases:
            with self.subTest(config=config):
                window = self.make_window(**config)
                self.assertTrue(self.screen.availableGeometry().contains(window.geometry()))
                self.assertGreaterEqual(window.width(), window.minimumWidth())
                self.assertGreaterEqual(window.height(), window.minimumHeight())
                if config["win_geo"] == [80, 90]:
                    self.assertEqual(window.pos().x(), 80)
                    self.assertEqual(window.pos().y(), 90)

    def test_restoration_preserves_visible_secondary_monitor(self):
        secondary = Screen(QRect(-1600, 0, 1600, 900))
        with patch.object(QApplication, "screens", return_value=[self.screen, secondary]):
            window = self.make_window(win_geo=[-1480, 50, 1400, 800])
        self.assertEqual(list(window.geometry().getRect()), [-1480, 50, 1400, 800])


if __name__ == "__main__":
    unittest.main()
