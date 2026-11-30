"""Focused checks for thumbnail navigation and transparent backgrounds."""

import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import shutil
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PyQt6.QtCore import QPoint, QPointF, Qt, QThreadPool
from PyQt6.QtGui import QColor
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QPushButton, QToolButton

from viewer.window import MainWindow


class BrowsingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.directory = Path(tempfile.gettempdir()) / f"redgarph-{uuid.uuid4().hex}"
        self.directory.mkdir()
        self.addCleanup(shutil.rmtree, self.directory)
        for index, color in enumerate(((255, 0, 0, 100), (0, 0, 255, 180))):
            Image.new("RGBA", (96, 96), color).save(self.directory / f"{index}.png")
        self.window = MainWindow()
        self.window.show()
        self.window.file_list.load_directory(self.directory)
        self._wait(lambda: self.window.image_panel.has_image)

    def tearDown(self):
        self.window.image_panel._set_dirty(False)
        # 延迟的 EXIF 请求不能在清理测试图片后才启动。
        self.window._exif_generation += 1
        self.window.close()
        self.app.processEvents()
        QThreadPool.globalInstance().waitForDone()
        self.window.thumbnail_strip.thumbnail_model._pool.waitForDone()
        self.app.processEvents()

    def _wait(self, condition):
        for _ in range(200):
            self.app.processEvents()
            if condition():
                return
            QTest.qWait(10)
        self.fail("Timed out waiting for UI")

    def test_thumbnail_navigation_and_cancel_preserve_selection(self):
        window = self.window
        strip = window.thumbnail_strip
        self._wait(lambda: len(strip.thumbnail_model._cache) == 2)
        self.assertEqual(strip.thumbnail_model.rowCount(), 2)
        QTest.mouseClick(strip.viewport(), Qt.MouseButton.LeftButton,
                         pos=strip.visualRect(strip.thumbnail_model.index(1, 0)).center())
        self.assertEqual(window.file_list.index, 1)
        self.assertEqual(strip.currentIndex().row(), 1)
        self._wait(lambda: window.image_panel.has_image)
        window.image_panel._set_dirty(True)
        with patch.object(window, "_confirm_pending_changes", return_value=False):
            QTest.mouseClick(strip.viewport(), Qt.MouseButton.LeftButton,
                             pos=strip.visualRect(strip.thumbnail_model.index(0, 0)).center())
        self.assertEqual(window.file_list.index, 1)
        self.assertEqual(strip.currentIndex().row(), 1)
        self.assertTrue(window.image_panel.is_dirty)
        window._act_thumbnails.setChecked(False)
        self.assertTrue(strip.isHidden())
        window._act_thumbnails.setChecked(True)
        self.assertFalse(strip.isHidden())

    def test_background_renders_without_changing_source(self):
        panel = self.window.image_panel
        before = panel.source.toImage().pixelColor(0, 0)
        panel.set_background("checker")
        self.app.processEvents()
        capture = panel.viewport().grab().toImage()
        self.assertNotEqual(capture.pixelColor(3, 3), capture.pixelColor(19, 3))
        panel.set_background("custom", QColor("#ff00ff"))
        self.app.processEvents()
        capture = panel.viewport().grab().toImage()
        self.assertEqual(capture.pixelColor(3, 3), QColor("#ff00ff"))
        self.assertEqual(panel.source.toImage().pixelColor(0, 0), before)
        self.assertFalse(panel.is_dirty)

    def test_background_choice_and_directory_change(self):
        window = self.window
        window._set_background("checker")
        with patch("viewer.window.QColorDialog.getColor", return_value=QColor()):
            window._background_actions["custom"].trigger()
        self.assertTrue(window._background_actions["checker"].isChecked())
        for theme in ("day", "deepblue", "night"):
            window._switch_theme(theme)
            self.assertEqual(window.image_panel._background_mode, "checker")
        other = self.directory / "other"
        other.mkdir()
        Image.new("RGB", (40, 40), "green").save(other / "new.png")
        window.file_list.load_directory(other)
        self.assertEqual(window.thumbnail_strip.thumbnail_model.rowCount(), 1)
        self.assertEqual(window.thumbnail_strip.currentIndex().row(), 0)
        self._wait(lambda: window.image_panel.has_image)
        self.assertEqual(window.file_list.current, other / "new.png")

    def test_sidebar_crop_cancel_apply_and_save(self):
        window = self.window
        panel = window.image_panel
        tools = window.tool_panel
        self.assertFalse(tools.save_button.isEnabled())
        window._toggle_exif()
        self.assertTrue(window.exif_panel.isHidden())
        self.assertTrue(tools.isVisible())

        QTest.mouseClick(tools.crop_button, Qt.MouseButton.LeftButton)
        self.assertTrue(panel.is_crop_mode)
        self.assertTrue(window._act_crop.isChecked())
        self.assertTrue(tools.apply_button.isVisible())
        QTest.mouseClick(tools.cancel_button, Qt.MouseButton.LeftButton)
        self.assertFalse(panel.is_crop_mode)
        self.assertFalse(tools.crop_button.isChecked())
        self.assertFalse(panel.is_dirty)

        QTest.mouseClick(tools.crop_button, Qt.MouseButton.LeftButton)
        rect = panel.mapFromScene(panel._item.sceneBoundingRect()).boundingRect()
        start = rect.topLeft() + QPoint(rect.width() // 4, rect.height() // 4)
        end = rect.topLeft() + QPoint(rect.width() * 3 // 4, rect.height() * 3 // 4)
        overlay = panel._crop_overlay
        QTest.mousePress(overlay, Qt.MouseButton.LeftButton, pos=start)
        QTest.mouseMove(overlay, end, delay=10)
        QTest.mouseRelease(overlay, Qt.MouseButton.LeftButton, pos=end)
        self.assertTrue(overlay.selection_rect().isValid())
        QTest.mouseClick(tools.apply_button, Qt.MouseButton.LeftButton)
        self.assertFalse(panel.is_crop_mode)
        self.assertTrue(panel.is_dirty)
        self.assertTrue(tools.save_button.isEnabled())
        QTest.mouseClick(tools.save_button, Qt.MouseButton.LeftButton)
        self._wait(lambda: panel.has_image and not panel.is_dirty)
        with Image.open(self.directory / "0.png") as image:
            self.assertLess(image.width, 96)
            self.assertLess(image.height, 96)
            self.assertEqual(image.getpixel((0, 0))[3], 100)

    def test_sidebar_rotation_and_view_buttons(self):
        panel = self.window.image_panel
        tools = self.window.tool_panel
        buttons = {button.text(): button for button in tools.findChildren(QPushButton)}
        QTest.mouseClick(buttons["↷  右旋转"], Qt.MouseButton.LeftButton)
        self.assertTrue(panel.is_dirty)
        self.assertEqual(panel._rotation, 90)
        self.assertTrue(tools.save_button.isEnabled())
        QTest.mouseClick(buttons["原始大小"], Qt.MouseButton.LeftButton)
        self.assertEqual(panel._zoom, 1.0)
        QTest.mouseClick(buttons["适应窗口"], Qt.MouseButton.LeftButton)
        self.assertIsNone(panel._zoom)

    def test_open_image_dialog_and_unsaved_protection(self):
        window = self.window
        target = self.directory / "1.png"
        open_button = next(button for button in window.tool_panel.findChildren(QToolButton)
                           if button.defaultAction() is window._act_open_image)
        with patch("viewer.window.QFileDialog.getOpenFileName", return_value=(str(target), "")) as dialog:
            QTest.mouseClick(open_button, Qt.MouseButton.LeftButton)
        self.assertIn("*.webp", dialog.call_args.args[3])
        self._wait(lambda: window.file_list.current == target and window.image_panel.has_image)
        window.image_panel._set_dirty(True)
        with patch("viewer.window.QFileDialog.getOpenFileName", return_value=(str(self.directory / "0.png"), "")), \
             patch.object(window, "_confirm_pending_changes", return_value=False):
            QTest.mouseClick(open_button, Qt.MouseButton.LeftButton)
        self.assertEqual(window.file_list.current, target)
        self.assertTrue(window.image_panel.is_dirty)

    def test_pixel_mode_and_actual_scale(self):
        panel = self.window.image_panel
        action = self.window._act_pixel_mode
        button = next(button for button in self.window.tool_panel.findChildren(QToolButton)
                      if button.defaultAction() is action)
        original = panel.source.toImage()
        self.assertEqual(panel._item.transformationMode(), Qt.TransformationMode.SmoothTransformation)
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        self.assertTrue(action.isChecked())
        self.assertEqual(panel._item.transformationMode(), Qt.TransformationMode.FastTransformation)
        self.assertEqual(panel.source.toImage(), original)
        self.assertFalse(panel.is_dirty)
        panel.fit_to_window()
        self.assertIn("%", panel._zoom_label.text())
        fitted = panel.transform().m11()
        panel.zoom_in()
        self.assertAlmostEqual(panel._zoom, fitted * 1.15)
        panel.actual_size()
        self.assertEqual(panel._zoom_label.text(), "100%")
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        self.assertEqual(panel._item.transformationMode(), Qt.TransformationMode.SmoothTransformation)

    def test_pixel_rendering_and_scaled_large_image_ratio(self):
        panel = self.window.image_panel
        path = self.directory / "pixels.png"
        image = Image.new("RGB", (4, 4), "red")
        for x in (2, 3):
            for y in range(4):
                image.putpixel((x, y), (0, 0, 255))
        image.save(path)
        self.assertTrue(panel.load_image(str(path)))
        panel.fit_to_window()
        boundary = panel.mapFromScene(QPointF(2, 2))
        def colors():
            self.app.processEvents()
            capture = panel.viewport().grab().toImage()
            return {capture.pixelColor(boundary.x() + x, boundary.y()).getRgb()[:3]
                    for x in range(-8, 9)}
        panel.set_pixel_mode(False)
        self.assertGreater(len(colors()), 2)
        panel.set_pixel_mode(True)
        self.assertEqual(colors(), {(255, 0, 0), (0, 0, 255)})

        large = self.directory / "large.png"
        Image.new("RGB", (4096, 64), "white").save(large)
        self.assertTrue(panel.load_image(str(large)))
        self.assertEqual(panel.source.width(), 3840)
        self.assertAlmostEqual(panel._effective_zoom(), panel.transform().m11() * 3840 / 4096)
        panel.actual_size()
        self.assertEqual(panel._zoom_label.text(), "100%")


if __name__ == "__main__":
    unittest.main()
