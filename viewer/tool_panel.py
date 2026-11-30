"""右侧常用工具，操作由主窗口连接到现有编辑管线。"""

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QGridLayout, QLabel, QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget


class ToolPanel(QWidget):
    cropRequested = pyqtSignal()
    applyCropRequested = pyqtSignal()
    cancelCropRequested = pyqtSignal()
    saveRequested = pyqtSignal()
    saveAsRequested = pyqtSignal()
    copyRequested = pyqtSignal()
    rotateLeftRequested = pyqtSignal()
    rotateRightRequested = pyqtSignal()
    fitRequested = pyqtSignal()
    actualSizeRequested = pyqtSignal()
    zoomInRequested = pyqtSignal()
    zoomOutRequested = pyqtSignal()

    def __init__(self, background_menu, thumbnail_action, pixel_action,
                 open_image_action, open_folder_action, parent=None):
        super().__init__(parent)
        self.setObjectName("toolPanel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 4, 12, 12)
        layout.setSpacing(8)
        title = QLabel("常用工具")
        title.setObjectName("toolTitle")
        title.setFixedHeight(30)
        layout.addWidget(title)

        open_grid = self._section(layout, "打开")
        for column, action in enumerate((open_image_action, open_folder_action)):
            button = QToolButton()
            button.setDefaultAction(action)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            open_grid.addWidget(button, 0, column)

        self._image_buttons = []
        self._edit_buttons = []
        edit = self._section(layout, "编辑")
        self.crop_button = self._button(edit, "裁剪", 0, 0, self.cropRequested, "Ctrl+Shift+C")
        self.crop_button.setCheckable(True)
        self.save_button = self._button(edit, "保存", 0, 1, self.saveRequested, "Ctrl+S")
        self.save_button.setObjectName("toolSave")
        self.apply_button = self._button(edit, "确认裁剪", 1, 0, self.applyCropRequested, "Enter")
        self.cancel_button = self._button(edit, "取消裁剪", 1, 1, self.cancelCropRequested, "Esc")
        self._button(edit, "↶  左旋转", 2, 0, self.rotateLeftRequested, "Shift+R")
        self._button(edit, "↷  右旋转", 2, 1, self.rotateRightRequested, "R")
        self._button(edit, "复制图片", 3, 0, self.copyRequested, "Ctrl+C")
        self._button(edit, "另存为", 3, 1, self.saveAsRequested, "Ctrl+Shift+S")
        self._edit_buttons = list(self._image_buttons)

        view = self._section(layout, "查看")
        self._button(view, "适应窗口", 0, 0, self.fitRequested, "Ctrl+0")
        self._button(view, "原始大小", 0, 1, self.actualSizeRequested, "Ctrl+1")
        self._button(view, "−  缩小", 1, 0, self.zoomOutRequested, "−")
        self._button(view, "+  放大", 1, 1, self.zoomInRequested, "+")

        background = QToolButton()
        background.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        background.setText("图片背景 ▾")
        background.setToolTip("切换棋盘格、深浅色或自定义背景")
        background.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        background.setMenu(background_menu)
        view.addWidget(background, 2, 0)
        thumbnails = QToolButton()
        thumbnails.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        thumbnails.setDefaultAction(thumbnail_action)
        thumbnails.setText("缩略图")
        thumbnails.setToolTip("显示或隐藏缩略图栏 (Ctrl+T)")
        view.addWidget(thumbnails, 2, 1)
        pixels = QToolButton()
        pixels.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        pixels.setDefaultAction(pixel_action)
        pixels.setToolTip("关闭平滑插值，放大时显示清晰的像素边界")
        view.addWidget(pixels, 3, 0, 1, 2)
        layout.addStretch(1)
        self.update_state(False, False, False)

    @staticmethod
    def _section(layout, name):
        label = QLabel(name)
        label.setObjectName("toolSection")
        layout.addWidget(label)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)
        layout.addLayout(grid)
        return grid

    def _button(self, grid, text, row, column, signal, shortcut):
        button = QPushButton(text)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setToolTip(f"{text} ({shortcut})")
        button.clicked.connect(lambda checked=False: signal.emit())
        grid.addWidget(button, row, column)
        self._image_buttons.append(button)
        return button

    def set_image_state(self, has_image, dirty):
        for button in self._image_buttons:
            button.setEnabled(has_image)
        self.save_button.setEnabled(has_image and dirty)
        self.apply_button.setEnabled(has_image and self.crop_button.isChecked())
        self.cancel_button.setEnabled(has_image and self.crop_button.isChecked())

    def set_crop_mode(self, enabled):
        self.crop_button.setChecked(enabled)
        self.apply_button.setVisible(enabled)
        self.cancel_button.setVisible(enabled)
        self.apply_button.setEnabled(enabled and self._has_image)
        self.cancel_button.setEnabled(enabled and self._has_image)
        # Avoid rotating or saving while a selection is in progress.
        for button in self._edit_buttons:
            if button not in (self.crop_button, self.apply_button, self.cancel_button):
                button.setEnabled(not enabled and self._has_image)
        if not enabled:
            self.save_button.setEnabled(self._has_image and self._dirty)

    def update_state(self, has_image, dirty, cropping):
        self._has_image = has_image
        self._dirty = dirty
        self.set_image_state(has_image, dirty)
        self.set_crop_mode(cropping)
