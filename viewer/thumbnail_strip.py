"""按需异步加载的文件缩略图栏。"""

from collections import OrderedDict, deque
from pathlib import Path

from PyQt6.QtCore import (
    QAbstractListModel, QModelIndex, QObject, QPoint, QRunnable, QSize, Qt,
    QThreadPool, pyqtSignal,
)
from PyQt6.QtGui import QIcon, QImage, QImageReader, QPixmap
from PyQt6.QtWidgets import QAbstractItemView, QListView


class _Signals(QObject):
    finished = pyqtSignal(int, str, object)


class _ThumbnailTask(QRunnable):
    def __init__(self, generation: int, path: str):
        super().__init__()
        self.generation = generation
        self.path = path
        self.signals = _Signals()

    def run(self):
        image = QImage()
        try:
            reader = QImageReader(self.path)
            reader.setAutoTransform(True)
            size = reader.size()
            if size.isValid():
                reader.setScaledSize(size.scaled(88, 72, Qt.AspectRatioMode.KeepAspectRatio))
            image = reader.read()
            if not image.isNull():
                image = image.scaled(88, 72, Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation)
        except Exception:
            pass
        self.signals.finished.emit(self.generation, self.path, image)


class ThumbnailModel(QAbstractListModel):
    """只为视图请求的项目解码，限制并发和缓存，切换目录时丢弃旧结果。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._files: list[Path] = []
        self._generation = 0
        self._cache: OrderedDict[str, QIcon] = OrderedDict()
        self._queue = deque()
        self._requested: set[str] = set()
        self._active: dict[tuple[int, str], _ThumbnailTask] = {}
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)
        placeholder = QPixmap(88, 72)
        placeholder.fill(Qt.GlobalColor.transparent)
        self._placeholder = QIcon(placeholder)

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self._files)

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or not 0 <= index.row() < len(self._files):
            return None
        path = self._files[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return path.name
        if role == Qt.ItemDataRole.ToolTipRole:
            return str(path)
        if role == Qt.ItemDataRole.DecorationRole:
            key = str(path)
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
            return self._placeholder
        return None

    def request_visible(self, rows):
        visible = [str(self._files[row]) for row in rows if 0 <= row < len(self._files)]
        visible_set = set(visible)
        # 滚动后放弃尚未开始的旧请求，优先显示当前屏幕。
        self._queue = deque(path for path in self._queue if path in visible_set)
        active = {path for generation, path in self._active if generation == self._generation}
        self._requested = active | set(self._queue)
        for path in visible:
            if path not in self._cache and path not in self._requested:
                self._requested.add(path)
                self._queue.append(path)
        self._start_pending()

    def set_files(self, files):
        self.beginResetModel()
        self._generation += 1
        self._files = list(files)
        self._cache.clear()
        self._queue.clear()
        self._requested.clear()
        self.endResetModel()

    def invalidate(self, path):
        key = str(path)
        self._cache.pop(key, None)
        # 旧的同路径任务不能覆盖保存后的新缩略图。
        self.set_files(self._files)

    def _start_pending(self):
        while self._queue and len(self._active) < 2:
            path = self._queue.popleft()
            task = _ThumbnailTask(self._generation, path)
            self._active[(self._generation, path)] = task
            task.signals.finished.connect(self._finished)
            self._pool.start(task)

    def _finished(self, generation, path, image):
        self._active.pop((generation, path), None)
        if generation == self._generation:
            self._requested.discard(path)
            self._cache[path] = QIcon(QPixmap.fromImage(image)) if not image.isNull() else self._placeholder
            while len(self._cache) > 256:
                self._cache.popitem(last=False)
            try:
                row = self._files.index(Path(path))
            except ValueError:
                pass
            else:
                index = self.index(row, 0)
                self.dataChanged.emit(index, index, [Qt.ItemDataRole.DecorationRole])
        self._start_pending()


class ThumbnailStrip(QListView):
    imageSelected = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("thumbnailStrip")
        self.thumbnail_model = ThumbnailModel(self)
        self.setModel(self.thumbnail_model)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(False)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setIconSize(QSize(88, 72))
        self.setGridSize(QSize(112, 112))
        self.setFixedHeight(138)
        self.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.clicked.connect(lambda index: self.imageSelected.emit(index.row()))

    def set_files(self, files, selected):
        self.thumbnail_model.set_files(files)
        self.set_current(selected)

    def set_current(self, row):
        index = self.thumbnail_model.index(row, 0)
        self.setCurrentIndex(index)
        if index.isValid():
            self.scrollTo(index, QAbstractItemView.ScrollHint.EnsureVisible)

    def paintEvent(self, event):
        super().paintEvent(event)
        # 每半格采样，覆盖部分露出的项目；QListView 的布局会查询所有行，
        # 不能在 data() 中直接启动解码。
        width = self.viewport().width()
        rows = {self.indexAt(QPoint(x, 30)).row() for x in range(0, width, 56)}
        rows.add(self.indexAt(QPoint(max(0, width - 1), 30)).row())
        self.thumbnail_model.request_visible(sorted(rows))
