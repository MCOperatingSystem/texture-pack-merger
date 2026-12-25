# SPDX-License-Identifier: GPL-3.0-or-later
"""Texture Pack Merger's window."""

import json
import os
import re
import sys

from PyQt6.QtCore import (QAbstractListModel, QModelIndex, QSize, Qt, QThread, QTimer, QUrl,
                          pyqtSignal)
from PyQt6.QtGui import (QAction, QColor, QDesktopServices, QFont, QFontMetrics, QIcon, QImage,
                         QPainter, QPalette, QPixmap)
from PyQt6.QtWidgets import (QAbstractItemView, QApplication, QCheckBox, QComboBox, QDialog,
                             QStyle, QStyledItemDelegate, QStyleOptionViewItem,
                             QFileDialog,
                             QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListView,
                             QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
                             QProgressDialog, QPushButton, QScrollArea, QSplitter, QToolButton,
                             QVBoxLayout, QWidget)

from . import finder, formats, install, merge, modrinth, packs
from .dark_mode import apply_color_scheme

APP_NAME = "Texture Pack Merger"
THUMB = 64
BIG = 112


def config_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "texture-pack-merger", "session.json")


def theme_icon(*names):
    for n in names:
        ic = QIcon.fromTheme(n)
        if not ic.isNull():
            return ic
    return QIcon()


def texture_pixmap(data, size):
    """A texture as a square-ish pixmap: animated strips show their first frame, pixels
    stay sharp."""
    img = QImage.fromData(data)
    if img.isNull():
        return None
    w, h = img.width(), img.height()
    if h > w and w and h % w == 0:
        img = img.copy(0, 0, w, w)
    w, h = img.width(), img.height()
    scaled = img.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                        Qt.TransformationMode.FastTransformation
                        if max(w, h) <= size * 4 else Qt.TransformationMode.SmoothTransformation)
    # on a checkerboard, so white or see-through textures can be seen
    out = QPixmap(size, size)
    out.fill(QColor(0, 0, 0, 0))
    p = QPainter(out)
    x, y = (size - scaled.width()) // 2, (size - scaled.height()) // 2
    cell = max(4, size // 8)
    for cy in range(0, scaled.height(), cell):
        for cx in range(0, scaled.width(), cell):
            dark = (cx // cell + cy // cell) % 2
            p.fillRect(x + cx, y + cy, min(cell, scaled.width() - cx), min(cell, scaled.height() - cy),
                       QColor(150, 150, 150) if dark else QColor(185, 185, 185))
    p.drawImage(x, y, scaled)
    p.end()
    return out


class Thumbs:
    """Cached pictures of textures."""

    def __init__(self):
        self.cache = {}

    def get(self, pack, tex, size, fmt):
        k = (pack.id, tex, size)
        if k in self.cache:
            return self.cache[k]
        pm = None
        e = pack.effective(fmt)
        if tex in e:
            try:
                pm = texture_pixmap(pack.read_key(e[tex]), size)
            except (OSError, KeyError):
                pm = None
        ic = QIcon(pm) if pm is not None else None
        if len(self.cache) > 6000:
            self.cache.clear()
        self.cache[k] = ic
        return ic

    def clear(self):
        self.cache.clear()


SUB_ROLE = Qt.ItemDataRole.UserRole + 1   # second line of a list row
WARN_ROLE = Qt.ItemDataRole.UserRole + 2  # second line in warning colour
WARN = QColor("#e08a00")


def _dim(pal):
    c = pal.color(QPalette.ColorRole.Text)
    c.setAlpha(160)
    return c


class TwoLineDelegate(QStyledItemDelegate):
    """A list row: icon, a title line and a smaller second line, each cut with … to fit
    (the whole text is in the tooltip), so long names never wrap into a jumble."""

    def __init__(self, parent, icon=32):
        super().__init__(parent)
        self.icon = icon

    def sizeHint(self, option, index):
        fm = option.fontMetrics
        return QSize(100, max(self.icon, fm.height() * 2 + 2) + 10)

    def paint(self, p, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        title, sub = opt.text, index.data(SUB_ROLE) or ""
        opt.text = ""
        opt.icon = QIcon()
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, p, opt.widget)
        r = opt.rect.adjusted(5, 5, -5, -5)
        ic = index.data(Qt.ItemDataRole.DecorationRole)
        x = r.left()
        if isinstance(ic, QIcon) and not ic.isNull():
            ic.paint(p, x, r.top() + (r.height() - self.icon) // 2, self.icon, self.icon)
            x += self.icon + 8
        w = r.right() - x
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        pal = opt.palette
        text = pal.color(QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text)
        f = QFont(opt.font)
        if not (index.flags() & Qt.ItemFlag.ItemIsEnabled):
            text = _dim(pal)
        f.setBold(bool(index.flags() & Qt.ItemFlag.ItemIsEnabled))
        fm = QFontMetrics(f)
        p.save()
        p.setFont(f)
        p.setPen(text)
        top = r.top() + (r.height() - (fm.height() + QFontMetrics(opt.font).height())) // 2
        if not sub:
            top = r.top() + (r.height() - fm.height()) // 2
        p.drawText(x, top, w, fm.height(), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(title, Qt.TextElideMode.ElideRight, w))
        if sub:
            f2 = QFont(opt.font)
            fm2 = QFontMetrics(f2)
            p.setFont(f2)
            p.setPen(text if selected else (WARN if index.data(WARN_ROLE) else _dim(pal)))
            p.drawText(x, top + fm.height(), w, fm2.height(),
                       Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                       fm2.elidedText(sub, Qt.TextElideMode.ElideRight, w))
        p.restore()


class TileDelegate(QStyledItemDelegate):
    """A texture tile: picture, then its name and the pack it comes from on their own lines,
    each cut with … to fit."""

    def sizeHint(self, option, index):
        return QSize(THUMB + 56, THUMB + 12 + option.fontMetrics.height() * 2 + 6)

    def paint(self, p, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ""
        opt.icon = QIcon()
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        pal = opt.palette
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if selected or opt.state & QStyle.StateFlag.State_MouseOver:
            c = pal.color(QPalette.ColorRole.Highlight)
            if not selected:
                c.setAlpha(60)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(opt.rect.adjusted(1, 1, -1, -1), 5, 5)
        p.restore()
        r = opt.rect.adjusted(3, 4, -3, -2)
        ic = index.data(Qt.ItemDataRole.DecorationRole)
        if isinstance(ic, QIcon) and not ic.isNull():
            ic.paint(p, r.left() + (r.width() - THUMB) // 2, r.top(), THUMB, THUMB)
        name, src = (index.data(Qt.ItemDataRole.DisplayRole) or "\n").split("\n", 1)
        picked = bool(index.data(Qt.ItemDataRole.FontRole))
        if picked:
            src = "✔ " + src
        text = pal.color(QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text)
        f = QFont(opt.font)
        f.setBold(bool(index.data(Qt.ItemDataRole.FontRole)))
        fm = QFontMetrics(f)
        y = r.top() + THUMB + 4
        p.save()
        p.setFont(f)
        p.setPen(text)
        p.drawText(r.left(), y, r.width(), fm.height(), Qt.AlignmentFlag.AlignCenter,
                   fm.elidedText(name, Qt.TextElideMode.ElideRight, r.width()))
        f2 = QFont(opt.font)
        fm2 = QFontMetrics(f2)
        p.setFont(f2)
        p.setPen(text if selected else (pal.color(QPalette.ColorRole.Highlight) if picked else _dim(pal)))
        p.drawText(r.left(), y + fm.height(), r.width(), fm2.height(), Qt.AlignmentFlag.AlignCenter,
                   fm2.elidedText(src, Qt.TextElideMode.ElideMiddle, r.width()))
        p.restore()


class TextureModel(QAbstractListModel):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.rows = []

    def set_rows(self, rows):
        self.beginResetModel()
        self.rows = rows
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def refresh(self):
        if self.rows:
            self.dataChanged.emit(self.index(0), self.index(len(self.rows) - 1))

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        tex = self.rows[index.row()]
        pr = self.win.project
        if role == Qt.ItemDataRole.DisplayRole:
            w = pr.winner(tex)
            return f"{merge.nice_name(tex)}\n{w.name if w else 'Default'}"
        if role == Qt.ItemDataRole.DecorationRole:
            w = pr.winner(tex)
            src = w or pr.vanilla
            if src is None:
                return None
            return self.win.thumbs.get(src, tex, THUMB, pr.fmt)
        if role == Qt.ItemDataRole.ToolTipRole:
            w = pr.winner(tex)
            n = len(pr.candidates(tex))
            return (f"{tex}\nUsing: {w.name if w else 'Minecraft default'}"
                    f"\n{n} of your packs have this texture")
        if role == Qt.ItemDataRole.FontRole and pr.is_picked(tex):
            f = QFont()
            f.setBold(True)
            return f
        if role == Qt.ItemDataRole.UserRole:
            return tex
        return None


class Worker(QThread):
    progress = pyqtSignal(int, int)
    finished_ok = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.cancel = False

    def run(self):
        try:
            res = self.fn(lambda d, t: self.progress.emit(d, t), lambda: self.cancel)
        except InterruptedError:
            self.failed.emit("")
            return
        except Exception as e:  # shown to the player
            self.failed.emit(str(e) or e.__class__.__name__)
            return
        self.finished_ok.emit(res)


class VariantButton(QToolButton):
    def __init__(self, text, icon, tip):
        super().__init__()
        self.setCheckable(True)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.setIconSize(QSize(BIG, BIG))
        self.setFixedWidth(BIG + 24)
        self.setText(_elide(text, 18))
        self.setToolTip(tip)
        if icon is not None:
            self.setIcon(icon)
        self.setStyleSheet("QToolButton{padding:4px;border:2px solid transparent;border-radius:6px}"
                           "QToolButton:checked{border:3px solid palette(highlight);"
                           "background:palette(alternate-base)}"
                           "QToolButton:hover{border:2px solid palette(mid)}")


def _elide(s, n):
    return s if len(s) <= n else s[: n - 1] + "…"


class FlowBox(QWidget):
    """Buttons in rows that wrap."""

    def __init__(self, cols=2):
        super().__init__()
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.cols = cols
        self.items = []

    def clear(self):
        for w in self.items:
            w.hide()
            w.setParent(None)
            w.deleteLater()
        self.items = []

    def add(self, w):
        i = len(self.items)
        self.grid.addWidget(w, i // self.cols, i % self.cols, Qt.AlignmentFlag.AlignLeft)
        self.items.append(w)


def _count(n):
    for size, unit in ((1_000_000_000, "B"), (1_000_000, "M"), (1_000, "K")):
        if n >= size:
            v = n / size
            return f"{v:.1f}".rstrip("0").rstrip(".") + unit
    return str(n)


class IconLoader(QThread):
    """Fetches pack icons one after another."""
    ready = pyqtSignal(str, bytes)

    def __init__(self):
        super().__init__()
        self.queue = []
        self.stop = False

    def want(self, urls):
        self.queue = [u for u in urls if u] + self.queue
        if not self.isRunning():
            self.start()

    def run(self):
        while self.queue and not self.stop:
            u = self.queue.pop(0)
            data = modrinth.icon(u)
            if data:
                self.ready.emit(u, data)


class ModrinthDialog(QDialog):
    """Search Modrinth's resource packs and add them to the merge."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Get packs from Modrinth")
        self.resize(720, 640)
        self.hits, self.total, self.req = [], 0, 0
        self.icons = {}
        self.added = set()
        self.busy = None
        self.workers = []
        v = QVBoxLayout(self)
        row = QHBoxLayout()
        self.q = QLineEdit()
        self.q.setPlaceholderText("Search resource packs on Modrinth, e.g. faithful")
        self.q.setClearButtonEnabled(True)
        self.q.textChanged.connect(lambda: self.timer.start())
        self.q.returnPressed.connect(self.new_search)
        row.addWidget(self.q, 2)
        self.size = QComboBox()
        for label, cats in modrinth.SIZES:
            self.size.addItem(label, cats)
        self.size.currentIndexChanged.connect(self.new_search)
        row.addWidget(self.size)
        self.sort = QComboBox()
        for label, key in modrinth.SORTS:
            self.sort.addItem(label, key)
        self.sort.currentIndexChanged.connect(self.new_search)
        row.addWidget(self.sort)
        v.addLayout(row)
        self.only = QCheckBox()
        self.only.setChecked(True)
        self.only.toggled.connect(self.new_search)
        v.addWidget(self.only)
        self.list = QListWidget()
        self.list.setIconSize(QSize(48, 48))
        self.list.setWordWrap(True)
        self.list.setSpacing(2)
        self.list.itemDoubleClicked.connect(lambda _: self.add())
        self.list.currentItemChanged.connect(lambda *_: self.update_buttons())
        v.addWidget(self.list, 1)
        self.status = QLabel()
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        row = QHBoxLayout()
        self.more = QPushButton("Show more")
        self.more.clicked.connect(lambda: self.run_search(len(self.hits)))
        row.addWidget(self.more)
        row.addStretch(1)
        self.add_btn = QPushButton(theme_icon("download", "list-add"), "Add to my packs")
        self.add_btn.setDefault(True)
        self.add_btn.clicked.connect(self.add)
        row.addWidget(self.add_btn)
        close = QPushButton("Done")
        close.clicked.connect(self.accept)
        row.addWidget(close)
        v.addLayout(row)
        self.timer = QTimer(self, singleShot=True, interval=450, timeout=self.new_search)
        self.loader = IconLoader()
        self.loader.ready.connect(self.icon_ready)
        self.refresh_version()
        self.new_search()

    def refresh_version(self):
        self.only.setText(f"Only packs made for Minecraft {self.win.project.version}")

    def new_search(self):
        self.timer.stop()
        self.run_search(0)

    def run_search(self, offset):
        self.req += 1
        req = self.req
        q = self.q.text()
        ver = self.win.project.version if self.only.isChecked() else None
        sort = self.sort.currentData()
        sizes = self.size.currentData()
        self.status.setText("Searching Modrinth…")
        self.more.setEnabled(False)
        wk = Worker(lambda prog, cancel: modrinth.search(q, ver, sort, offset, sizes))
        wk.finished_ok.connect(lambda res: self.got(req, offset, res))
        wk.failed.connect(lambda msg: self.req == req and self.status.setText(msg))
        self._keep(wk)
        wk.start()

    def _keep(self, wk):
        self.workers = [w for w in self.workers if w.isRunning()] + [wk]

    def got(self, req, offset, res):
        if req != self.req:
            return  # an older search
        hits, total = res
        if offset == 0:
            self.hits = []
            self.list.clear()
        self.hits += hits
        self.total = total
        for h in hits:
            it = QListWidgetItem()
            it.setData(Qt.ItemDataRole.UserRole, len(self.list))
            self.list.addItem(it)
            self.paint(it, h)
        self.loader.want([h.get("icon_url") for h in hits if h.get("icon_url") not in self.icons])
        if not self.hits:
            self.status.setText("No packs found. Try other words, or untick the version box.")
        else:
            self.status.setText(f"{_count(total)} packs. Double-click one (or select it and press "
                                "\"Add to my packs\") to download it and add it.")
        self.more.setEnabled(len(self.hits) < total)
        if offset == 0 and self.list.count():
            self.list.setCurrentRow(0)
        self.update_buttons()

    def paint(self, it, h):
        pid = h.get("project_id")
        done = pid in self.added
        desc = (h.get("description") or "").strip().replace("\n", " ")
        if len(desc) > 140:
            desc = desc[:139] + "…"
        mark = "✓ Added   " if done else ""
        it.setText(f"{mark}{h.get('title', '?')}\nby {h.get('author', '?')} · "
                   f"{_count(int(h.get('downloads', 0)))} downloads\n{desc}")
        it.setToolTip(f"https://modrinth.com/resourcepack/{h.get('slug', '')}")
        ic = self.icons.get(h.get("icon_url"))
        it.setIcon(ic if ic is not None else theme_icon("package-x-generic", "image-x-generic"))
        if done:
            f = it.font()
            f.setBold(True)
            it.setFont(f)

    def icon_ready(self, url, data):
        img = QImage.fromData(data)
        if img.isNull():
            return
        ic = QIcon(QPixmap.fromImage(img.scaled(
            48, 48, Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.FastTransformation if img.width() <= 64 else
            Qt.TransformationMode.SmoothTransformation)))
        self.icons[url] = ic
        for i, h in enumerate(self.hits):
            if h.get("icon_url") == url and i < self.list.count():
                self.list.item(i).setIcon(ic)

    def current_hit(self):
        r = self.list.currentRow()
        return self.hits[r] if 0 <= r < len(self.hits) else None

    def update_buttons(self):
        h = self.current_hit()
        self.add_btn.setEnabled(h is not None and self.busy is None and
                                h.get("project_id") not in self.added)

    def add(self):
        h = self.current_hit()
        if h is None or self.busy is not None or h.get("project_id") in self.added:
            return
        ver = self.win.project.version
        title = h.get("title", "the pack")
        self.busy = h.get("project_id")
        self.update_buttons()
        self.status.setText(f"Downloading {title}…")
        wk = Worker(lambda prog, cancel: modrinth.download(h, ver, prog, cancel))
        wk.progress.connect(lambda d, t: self.status.setText(
            f"Downloading {title}… {int(d * 100 / t)}%" if t else f"Downloading {title}…"))

        def ok(res):
            path, exact, v = res
            self.busy = None
            n = self.win.add_paths([path])
            if n or any(p.path == path for p in self.win.project.packs):
                self.added.add(h.get("project_id"))
                msg = f"Added {title}."
                if not exact:
                    made = ", ".join(v.get("game_versions", [])[-3:]) or "another version"
                    msg += (f" It has no file for {ver}, so you got its newest one "
                            f"(made for {made}). Some textures may be off.")
                self.status.setText(msg)
            else:
                self.status.setText(f"{title} couldn't be added.")
            for i, hh in enumerate(self.hits):
                if hh is h:
                    self.paint(self.list.item(i), h)
            self.update_buttons()

        def bad(msg):
            self.busy = None
            self.status.setText(msg or "Stopped.")
            self.update_buttons()

        wk.finished_ok.connect(ok)
        wk.failed.connect(bad)
        self._keep(wk)
        wk.start()

    def done(self, r):
        self.loader.stop = True
        for w in self.workers:
            w.cancel = True
        super().done(r)


class Window(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(theme_icon("applications-graphics", "image-x-generic"))
        self.resize(1300, 820)
        self.setAcceptDrops(True)
        self.project = merge.Project()
        self.thumbs = Thumbs()
        self.instances = []
        self.jars = {}
        self.current = None
        self._worker = None
        self._save_timer = QTimer(self, singleShot=True, interval=800, timeout=self.save_session)

        split = QSplitter()
        split.addWidget(self._left())
        split.addWidget(self._center())
        split.addWidget(self._right())
        split.setSizes([300, 640, 360])
        split.setChildrenCollapsible(False)
        root = QWidget()
        lay = QVBoxLayout(root)
        lay.addWidget(split, 1)
        lay.addWidget(self._bottom())
        self.setCentralWidget(root)

        self.scan()
        self.load_session()
        self.refresh_all()

    # ---------- building the window ----------

    def _left(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(QLabel("<b>1. Your packs</b><br><small>The top one wins. Drag to reorder.</small>"))
        self.pack_list = QListWidget()
        self.pack_list.setIconSize(QSize(32, 32))
        self.pack_list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.pack_list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.pack_list.model().rowsMoved.connect(self.packs_reordered)
        self.pack_list.setItemDelegate(TwoLineDelegate(self.pack_list))
        self.pack_list.setUniformItemSizes(True)
        self.pack_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.pack_list.customContextMenuRequested.connect(self.pack_menu)
        v.addWidget(self.pack_list, 3)
        self.mismatch = QLabel()
        self.mismatch.setWordWrap(True)
        self.mismatch.setStyleSheet(f"color: {WARN.name()}")
        self.mismatch.hide()
        v.addWidget(self.mismatch)
        row = QHBoxLayout()
        add = QPushButton(theme_icon("list-add"), "Add pack")
        m = QMenu(add)
        m.addAction("A pack file (.zip)…", self.add_files)
        m.addAction("A pack folder…", self.add_folder)
        m.addAction("From Modrinth…", self.open_modrinth)
        add.setMenu(m)
        row.addWidget(add)
        self.btn_up = QPushButton(theme_icon("go-up"), "Up")
        self.btn_up.setToolTip("Move up (wins over the ones below)")
        self.btn_up.clicked.connect(lambda: self.move_pack(-1))
        self.btn_down = QPushButton(theme_icon("go-down"), "Down")
        self.btn_down.setToolTip("Move down")
        self.btn_down.clicked.connect(lambda: self.move_pack(1))
        self.btn_remove = QPushButton(theme_icon("list-remove"), "Remove")
        self.btn_remove.clicked.connect(self.remove_pack)
        for b in (self.btn_up, self.btn_down, self.btn_remove):
            row.addWidget(b)
        v.addLayout(row)
        mr = QPushButton(theme_icon("download", "internet-web-browser"), "Get packs from Modrinth…")
        mr.clicked.connect(self.open_modrinth)
        v.addWidget(mr)
        v.addWidget(QLabel("<b>Packs on this computer</b><br>"
                           "<small>Double-click one to add it.</small>"))
        self.found_list = QListWidget()
        self.found_list.setItemDelegate(TwoLineDelegate(self.found_list, 0))
        self.found_list.setUniformItemSizes(True)
        self.found_list.itemDoubleClicked.connect(self.add_found)
        v.addWidget(self.found_list, 2)
        row2 = QHBoxLayout()
        b = QPushButton(theme_icon("list-add"), "Add")
        b.clicked.connect(lambda: self.add_found(self.found_list.currentItem()))
        row2.addWidget(b)
        b = QPushButton(theme_icon("view-refresh"), "Look again")
        b.clicked.connect(lambda: (self.scan(), self.refresh_found()))
        row2.addWidget(b)
        v.addLayout(row2)
        return w

    def _center(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        v.addWidget(QLabel("<b>2. Pick textures</b><br><small>Click a texture, then click the one "
                           "you want on the right. ✔ = you picked it.</small>"))
        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search, e.g. diamond")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(lambda: self._filter_timer.start())
        self._filter_timer = QTimer(self, singleShot=True, interval=200, timeout=self.refresh_grid)
        row.addWidget(self.search, 2)
        self.cat = QComboBox()
        self.cat.currentIndexChanged.connect(self.refresh_grid)
        row.addWidget(self.cat, 1)
        v.addLayout(row)
        self.only_diff = QCheckBox("Only textures that more than one pack changes")
        self.only_diff.toggled.connect(self.refresh_grid)
        v.addWidget(self.only_diff)
        self.grid = QListView()
        self.grid.setViewMode(QListView.ViewMode.IconMode)
        self.grid.setResizeMode(QListView.ResizeMode.Adjust)
        self.grid.setMovement(QListView.Movement.Static)
        self.grid.setUniformItemSizes(True)
        self.grid.setIconSize(QSize(THUMB, THUMB))
        self.grid.setItemDelegate(TileDelegate(self.grid))
        self.grid.setSpacing(4)
        self.grid.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.grid.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.grid.customContextMenuRequested.connect(self.grid_menu)
        self.model = TextureModel(self)
        self.grid.setModel(self.model)
        self.grid.selectionModel().currentChanged.connect(self.show_current)
        self.grid.clicked.connect(self.show_current)
        v.addWidget(self.grid, 1)
        self.empty = QLabel()
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        v.addWidget(self.empty)
        self.count_label = QLabel()
        v.addWidget(self.count_label)
        return w

    def _right(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(0, 0, 0, 0)
        self.title = QLabel("<b>Click a texture</b>")
        self.title.setWordWrap(True)
        self.title.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        v.addWidget(self.title)
        self.variants = FlowBox(2)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        holder = QWidget()
        hv = QVBoxLayout(holder)
        hv.addWidget(self.variants)
        hv.addStretch(1)
        sc.setWidget(holder)
        sc.setFrameShape(QFrame.Shape.NoFrame)
        v.addWidget(sc, 1)
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        v.addWidget(line)
        v.addWidget(QLabel("<b>Everything shown in the middle at once</b>"))
        row = QHBoxLayout()
        self.bulk = QComboBox()
        row.addWidget(self.bulk, 1)
        b = QPushButton("Use it")
        b.clicked.connect(self.bulk_pick)
        row.addWidget(b)
        v.addLayout(row)
        b = QPushButton(theme_icon("edit-undo"), "Forget my picks for everything shown")
        b.clicked.connect(self.bulk_unpick)
        v.addWidget(b)
        v.addWidget(QLabel("<b>Pack icon</b>"))
        self.icon_combo = QComboBox()
        self.icon_combo.setIconSize(QSize(24, 24))
        self.icon_combo.activated.connect(self.icon_chosen)
        v.addWidget(self.icon_combo)
        return w

    def _bottom(self):
        w = QFrame()
        w.setFrameShape(QFrame.Shape.StyledPanel)
        h = QHBoxLayout(w)
        h.addWidget(QLabel("<b>3. Make the pack</b>"))
        h.addWidget(QLabel("Name:"))
        self.name = QLineEdit("My merged pack")
        self.name.setMaxLength(60)
        self.name.setMinimumWidth(160)
        self.name.textChanged.connect(lambda: self._save_timer.start())
        h.addWidget(self.name)
        h.addWidget(QLabel("Minecraft:"))
        self.version = QComboBox()
        self.version.currentIndexChanged.connect(self.version_changed)
        h.addWidget(self.version)
        h.addWidget(QLabel("Put it in:"))
        self.target = QComboBox()
        self.target.setMinimumWidth(220)
        self.target.currentIndexChanged.connect(self.target_changed)
        h.addWidget(self.target, 1)
        self.make_btn = QPushButton(theme_icon("document-save"), "Make pack")
        self.make_btn.setMinimumHeight(36)
        f = self.make_btn.font()
        f.setBold(True)
        self.make_btn.setFont(f)
        self.make_btn.clicked.connect(self.make)
        h.addWidget(self.make_btn)
        self.vanilla_label = QLabel()
        self.vanilla_label.setOpenExternalLinks(False)
        self.vanilla_label.linkActivated.connect(lambda _: self.download_default())
        self.statusBar().addPermanentWidget(self.vanilla_label)
        return w

    # ---------- finding things ----------

    def scan(self):
        self.instances = finder.instances()
        self.jars = finder.client_jars()
        # versions this app's list doesn't know yet (newer Minecraft): format from the jar
        self.extra_formats = {}
        known = {v for v, _ in formats.VERSIONS}
        for v, jar in self.jars.items():
            if v not in known:
                f = finder.jar_format(jar)
                if f:
                    self.extra_formats[v] = f
        cur_v = self.version.currentData()
        self.version.blockSignals(True)
        self.version.clear()
        allv = sorted(set(self.extra_formats) | known, key=formats.version_key, reverse=True)
        for v in allv:
            self.version.addItem(v, v)
        if cur_v and self.version.findData(cur_v) >= 0:
            self.version.setCurrentIndex(self.version.findData(cur_v))
        self.version.blockSignals(False)
        self.found = finder.installed_packs(self.instances)
        cur = self.target.currentData() if self.target.count() else None
        self.target.blockSignals(True)
        self.target.clear()
        self.target.addItem(theme_icon("document-save-as"), "Just save the file…", None)
        for i, inst in enumerate(self.instances):
            self.target.addItem(theme_icon("applications-games"), inst.label, i)
        if cur is not None and cur < len(self.instances):
            self.target.setCurrentIndex(cur + 1)
        self.target.blockSignals(False)

    def refresh_found(self):
        self.found_list.clear()
        have = {p.id for p in self.project.packs}
        for path, where in self.found:
            if os.path.realpath(path) in have or install.is_ours(path):
                continue  # packs this app made aren't offered as ingredients
            name = packs.pretty_name(path)
            inside = "in " + ", ".join(where)
            it = QListWidgetItem(name)
            it.setData(SUB_ROLE, inside)
            it.setData(Qt.ItemDataRole.UserRole, path)
            it.setToolTip(f"{name}\n{inside}\n\n{path}")
            self.found_list.addItem(it)
        if not self.found_list.count():
            it = QListWidgetItem("All of them are added" if self.found else "None found")
            if not self.found:
                it.setData(SUB_ROLE, "Packs in your Minecraft instances show up here.")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.found_list.addItem(it)

    # ---------- packs ----------

    def add_paths(self, paths, quiet=False):
        errors, added = [], 0
        have = {p.id for p in self.project.packs}
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            for path in paths:
                try:
                    for p in packs.open_packs(path):
                        if p.id in have:
                            continue
                        if not any(merge.TEXTURE_RE.match(t) or t.startswith("assets/")
                                   for t in p.effective(self.project.fmt)):
                            errors.append(f"{p.name} has nothing in it that this app can use.")
                            continue
                        self.project.packs.append(p)
                        have.add(p.id)
                        added += 1
                except packs.NotAPack as e:
                    errors.append(str(e))
                except OSError as e:
                    errors.append(f"{packs.pretty_name(path)}: {e.strerror or e}")
        finally:
            QApplication.restoreOverrideCursor()
        if added:
            self.project.changed()
            self.refresh_all()
        if errors and not quiet:
            QMessageBox.warning(self, APP_NAME, "\n\n".join(errors))
        return added

    def add_files(self):
        start = os.path.expanduser("~/Downloads")
        files, _ = QFileDialog.getOpenFileNames(
            self, "Add resource packs", start if os.path.isdir(start) else os.path.expanduser("~"),
            "Resource packs (*.zip);;All files (*)")
        if files:
            self.add_paths(files)

    def add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Add a resource pack folder", os.path.expanduser("~"))
        if d:
            self.add_paths([d])

    def open_modrinth(self):
        if getattr(self, "_modrinth", None) is None:
            self._modrinth = ModrinthDialog(self)
        else:
            self._modrinth.refresh_version()
            if self._modrinth.only.isChecked():
                self._modrinth.new_search()
        self._modrinth.show()
        self._modrinth.raise_()
        self._modrinth.activateWindow()

    def add_found(self, item):
        if item is None:
            return
        path = item.data(Qt.ItemDataRole.UserRole)
        if path:
            self.add_paths([path])

    def selected_pack(self):
        it = self.pack_list.currentItem()
        return self.project.pack(it.data(Qt.ItemDataRole.UserRole)) if it else None

    def remove_pack(self):
        p = self.selected_pack()
        if p is None:
            return
        self.project.packs.remove(p)
        self.project.changed()
        self.refresh_all()

    def move_pack(self, d):
        row = self.pack_list.currentRow()
        new = row + d
        if row < 0 or not (0 <= new < len(self.project.packs)):
            return
        ps = self.project.packs
        ps[row], ps[new] = ps[new], ps[row]
        self.project.changed()
        self.refresh_packs()
        self.pack_list.setCurrentRow(new)
        self.after_pick()

    def packs_reordered(self, *a):
        order = [self.pack_list.item(i).data(Qt.ItemDataRole.UserRole)
                 for i in range(self.pack_list.count())]
        self.project.packs.sort(key=lambda p: order.index(p.id) if p.id in order else 999)
        self.project.changed()
        QTimer.singleShot(0, lambda: (self.refresh_packs(), self.after_pick()))

    def pack_menu(self, pos):
        p = self.selected_pack()
        if p is None:
            return
        m = QMenu(self)
        m.addAction(f"Use {p.name} for every texture", lambda: self._pick_all(p.id))
        m.addAction("Move to the top", lambda: self._to_top(p))
        m.addAction("Show the file", lambda: QDesktopServices.openUrl(
            QUrl.fromLocalFile(os.path.dirname(p.path.split("!/")[0]))))
        m.addSeparator()
        m.addAction("Remove", self.remove_pack)
        m.exec(self.pack_list.mapToGlobal(pos))

    def _pick_all(self, pid):
        self.project.pick_many(self.project.textures(), pid)
        self.after_pick()

    def _to_top(self, p):
        self.project.packs.remove(p)
        self.project.packs.insert(0, p)
        self.project.changed()
        self.refresh_packs()
        self.after_pick()

    # ---------- refreshing ----------

    def refresh_all(self):
        self.load_vanilla()
        self.refresh_packs()
        self.refresh_found()
        self.refresh_cats()
        self.refresh_grid()
        self.refresh_side()
        self._save_timer.start()

    def refresh_packs(self):
        cur = self.selected_pack()
        self.pack_list.blockSignals(True)
        self.pack_list.clear()
        off = 0
        for i, p in enumerate(self.project.packs):
            fits = p.fits(self.project.fmt)
            sub = f"for Minecraft {p.made_for}" if p.made_for else "no Minecraft version given"
            if not fits:
                sub = "⚠ " + sub
                off += 1
            it = QListWidgetItem(f"{i + 1}. {p.name}")
            it.setData(SUB_ROLE, sub)
            it.setData(WARN_ROLE, not fits)
            it.setData(Qt.ItemDataRole.UserRole, p.id)
            pm = QPixmap()
            if p.icon and pm.loadFromData(p.icon):
                it.setIcon(QIcon(pm))
            else:
                it.setIcon(theme_icon("package-x-generic", "folder"))
            tip = f"{p.name}\n{sub}"
            if p.description:
                tip += "\n\n" + p.description
            it.setToolTip(tip + "\n\n" + p.path)
            self.pack_list.addItem(it)
            if cur is not None and p.id == cur.id:
                self.pack_list.setCurrentItem(it)
        self.mismatch.setText(
            f"⚠ {'This pack was' if off == 1 else f'{off} packs were'} made for another Minecraft "
            f"version than {self.project.version}: some of their textures may look wrong or be "
            "missing in the game.")
        self.mismatch.setVisible(off > 0)
        if not self.project.packs:
            it = QListWidgetItem("No packs yet")
            it.setData(SUB_ROLE, "Use \"Add pack\" or pick one below.")
            it.setFlags(Qt.ItemFlag.NoItemFlags)
            self.pack_list.addItem(it)
        self.pack_list.blockSignals(False)
        self.bulk.clear()
        for p in self.project.packs:
            self.bulk.addItem(f"Use {p.name}", p.id)
        self.bulk.addItem("Use Minecraft's default", merge.DEFAULT)
        self.icon_combo.clear()
        for p in self.project.packs:
            pm = QPixmap()
            if p.icon and pm.loadFromData(p.icon):
                self.icon_combo.addItem(QIcon(pm), p.name, p.id)
        self.icon_combo.addItem("No icon", merge.DEFAULT)
        ip = self.project.icon_pack()
        idx = self.icon_combo.findData(ip.id if ip else merge.DEFAULT)
        self.icon_combo.setCurrentIndex(max(idx, 0))

    def refresh_cats(self):
        cur = self.cat.currentData()
        texs = self.project.textures()
        counts = {}
        for t in texs:
            c = merge.category(t)
            counts[c] = counts.get(c, 0) + 1
        self.cat.blockSignals(True)
        self.cat.clear()
        self.cat.addItem(f"Everything ({len(texs)})", None)
        for c in merge.CATEGORIES:
            if counts.get(c):
                self.cat.addItem(f"{c} ({counts[c]})", c)
        i = self.cat.findData(cur)
        self.cat.setCurrentIndex(max(i, 0))
        self.cat.blockSignals(False)

    def shown(self):
        q = self.search.text().strip().lower()
        words = q.replace("_", " ").split()
        cat = self.cat.currentData()
        out = []
        for t in self.project.textures():
            if cat and merge.category(t) != cat:
                continue
            if words:
                hay = t.lower().replace("_", " ")
                if not all(w in hay for w in words):
                    continue
            if self.only_diff.isChecked() and not self.project.differs(t):
                continue
            out.append(t)
        return out

    def refresh_grid(self):
        cur = self.current
        rows = self.shown()
        self.model.set_rows(rows)
        if not self.project.packs:
            self.empty.setText("Add some packs on the left to start.")
        elif not rows:
            self.empty.setText("Nothing matches.")
        else:
            self.empty.setText("")
        self.empty.setVisible(bool(self.empty.text()))
        self.count_label.setText(f"{len(rows)} textures shown")
        if cur in rows:
            self.grid.setCurrentIndex(self.model.index(rows.index(cur)))

    def after_pick(self):
        self.model.refresh()
        self.refresh_side()
        self._save_timer.start()

    # ---------- the picked texture ----------

    def show_current(self, index, *a):
        if index is None or not index.isValid():
            return
        self.current = self.model.rows[index.row()]
        self.refresh_side()

    def refresh_side(self):
        self.variants.clear()
        tex = self.current
        pr = self.project
        if not tex or tex not in set(pr.textures()):
            self.title.setText("<b>Click a texture</b> in the middle to see every pack's version of it.")
            self.current = None
            return
        w = pr.winner(tex)
        self.title.setText(f"<b>{merge.nice_name(tex)}</b><br><small>{tex}</small><br>"
                           f"Click the one you want:")
        group = []
        for p in pr.candidates(tex):
            ic = self.thumbs.get(p, tex, BIG, pr.fmt)
            b = VariantButton(p.name, ic, f"{p.name}\n{_res(p, tex, pr.fmt)}")
            b.setChecked(w is p)
            b.clicked.connect(lambda _, pid=p.id: self.pick(pid))
            group.append(b)
        ic = self.thumbs.get(pr.vanilla, tex, BIG, pr.fmt) if pr.vanilla else None
        name = "Minecraft default"
        tip = ("Minecraft's own texture (it is left out of your pack, so Minecraft uses its own)"
               if pr.vanilla is None or ic is not None else
               "Minecraft has no texture by this name in this version")
        b = VariantButton(name, ic, tip)
        if ic is None:
            b.setIcon(theme_icon("edit-clear", "dialog-cancel"))
        b.setChecked(w is None)
        b.clicked.connect(lambda _: self.pick(merge.DEFAULT))
        group.append(b)
        for b in group:
            self.variants.add(b)

    def pick(self, pid):
        if self.current:
            self.project.pick(self.current, pid)
            self.after_pick()

    def selected_textures(self):
        return [self.model.rows[i.row()] for i in self.grid.selectionModel().selectedIndexes()]

    def grid_menu(self, pos):
        texs = self.selected_textures()
        if not texs:
            return
        m = QMenu(self)
        n = len(texs)
        label = f"these {n}" if n > 1 else "this"
        for p in self.project.packs:
            m.addAction(f"Use {p.name} for {label}", lambda pid=p.id: self._pick_these(texs, pid))
        m.addAction(f"Use Minecraft's default for {label}",
                    lambda: self._pick_these(texs, merge.DEFAULT))
        m.addSeparator()
        m.addAction("Forget my pick", lambda: (self.project.unpick(texs), self.after_pick()))
        m.exec(self.grid.viewport().mapToGlobal(pos))

    def _pick_these(self, texs, pid):
        self.project.pick_many(texs, pid)
        self.after_pick()

    def bulk_pick(self):
        pid = self.bulk.currentData()
        texs = self.shown()
        if not pid or not texs:
            return
        n = self.project.pick_many(texs, pid)
        self.after_pick()
        name = "Minecraft's default" if pid == merge.DEFAULT else self.project.pack(pid).name
        self.statusBar().showMessage(f"{name} is used for {n} textures.", 5000)

    def bulk_unpick(self):
        self.project.unpick(self.shown())
        self.after_pick()

    def icon_chosen(self, i):
        self.project.icon_from = self.icon_combo.itemData(i)
        self._save_timer.start()

    # ---------- Minecraft version and default textures ----------

    def version_changed(self):
        v = self.version.currentData()
        if not v or v == self.project.version:
            return
        self.project.set_version(v, self.extra_formats.get(v))
        self.thumbs.clear()
        self.refresh_all()

    def target_changed(self):
        i = self.target.currentData()
        if i is None:
            return
        inst = self.instances[i]
        if inst.version and self.version.findData(inst.version) >= 0:
            self.version.setCurrentIndex(self.version.findData(inst.version))
        self._save_timer.start()

    def load_vanilla(self):
        pr = self.project
        v, jar = finder.best_jar(pr.version, self.jars)
        if pr.vanilla is not None and pr.vanilla.path == jar:
            pass
        else:
            pr.vanilla = None
            if jar:
                try:
                    pr.vanilla = packs.VanillaPack(jar, v)
                except (packs.NotAPack, OSError):
                    pr.vanilla = None
        if pr.vanilla is not None:
            self.vanilla_label.setText(f"Default textures from your Minecraft {pr.vanilla.version}")
            if pr.vanilla.version != pr.version:
                self.vanilla_label.setText(
                    f"Default textures from your Minecraft {pr.vanilla.version} "
                    f"(<a href='get'>get {pr.version}'s</a>)")
        else:
            self.vanilla_label.setText(
                f"Minecraft's default textures aren't shown: <a href='get'>get them for "
                f"{pr.version}</a> (downloads the game from Mojang)")

    def download_default(self):
        v = self.project.version
        dlg = QProgressDialog(f"Getting Minecraft {v} from Mojang…", "Stop", 0, 100, self)
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(0)
        wk = Worker(lambda prog, cancel: finder.download_client_jar(
            v, lambda d, t: prog(d, t) if not cancel() else (_ for _ in ()).throw(InterruptedError())))
        wk.progress.connect(lambda d, t: dlg.setValue(int(d * 100 / t) if t else 0))
        dlg.canceled.connect(lambda: setattr(wk, "cancel", True))

        def ok(_):
            dlg.close()
            self.jars = finder.client_jars()
            self.project.vanilla = None
            self.thumbs.clear()
            self.refresh_all()

        def bad(msg):
            dlg.close()
            if msg:
                QMessageBox.warning(self, APP_NAME, f"Couldn't get Minecraft {v}: {msg}")

        wk.finished_ok.connect(ok)
        wk.failed.connect(bad)
        self._worker = wk
        wk.start()

    # ---------- making the pack ----------

    def make(self):
        pr = self.project
        if not pr.packs:
            QMessageBox.information(self, APP_NAME, "Add at least one pack first (on the left).")
            return
        name = self.name.text().strip() or "My merged pack"
        fname = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "", name).strip(". ") or "merged pack"
        fname += ".zip"
        i = self.target.currentData()
        inst = self.instances[i] if i is not None else None
        if inst is None:
            start = finder.home()
            for d in ("~/Downloads", "~/Desktop"):
                if os.path.isdir(os.path.expanduser(d)):
                    start = os.path.expanduser(d)
                    break
            out, _ = QFileDialog.getSaveFileName(self, "Save the pack", os.path.join(start, fname),
                                                 "Resource pack (*.zip)")
            if not out:
                return
            if not out.lower().endswith(".zip"):
                out += ".zip"
        else:
            if inst.version and inst.version != pr.version:
                r = QMessageBox.question(
                    self, APP_NAME, f"{inst.name} plays Minecraft {inst.version}, but the pack is "
                    f"set to {pr.version}. Make it for {inst.version} instead?")
                if r == QMessageBox.StandardButton.Yes:
                    self.version.setCurrentIndex(self.version.findData(inst.version))
            out = os.path.join(inst.resourcepacks, fname)
            if os.path.exists(out) and not install.is_ours(out):
                r = QMessageBox.question(
                    self, APP_NAME, f"{inst.name} already has a pack called {fname} that this app "
                    "didn't make. Replace it?")
                if r != QMessageBox.StandardButton.Yes:
                    return
            os.makedirs(inst.resourcepacks, exist_ok=True)
        for p in pr.packs:
            if os.path.realpath(p.path) == os.path.realpath(out):
                QMessageBox.warning(self, APP_NAME, f"That would write over {p.name}, one of the "
                                    "packs you're merging. Pick another name.")
                return
        dlg = QProgressDialog("Making your pack…", "Stop", 0, 100, self)
        dlg.setWindowModality(Qt.WindowModality.WindowModal)
        dlg.setMinimumDuration(300)
        wk = Worker(lambda prog, cancel: pr.write(out, name, prog, cancel))
        wk.progress.connect(lambda d, t: dlg.setValue(int(d * 100 / t) if t else 0))
        dlg.canceled.connect(lambda: setattr(wk, "cancel", True))

        def ok(res):
            dlg.close()
            if inst is not None:
                try:
                    install.enable(inst.mcdir, os.path.basename(out))
                except OSError as e:
                    QMessageBox.warning(self, APP_NAME, f"The pack is in {inst.name}, but turning it "
                                        f"on failed ({e}). Turn it on in Minecraft's Resource Packs.")
                    return
                msg = (f"Done! <b>{name}</b> is in <b>{inst.name}</b> and turned on.<br><br>"
                       "Start Minecraft and it's there. (If the game is already open, it "
                       "shows up in Options → Resource Packs.)")
            else:
                msg = f"Done! Saved <b>{os.path.basename(out)}</b>."
            mb = QMessageBox(self)
            mb.setWindowTitle(APP_NAME)
            mb.setTextFormat(Qt.TextFormat.RichText)
            mb.setText(msg + f"<br><br><small>{res['files']} files from "
                       f"{len(res['packs'])} packs.</small>")
            show = mb.addButton("Show the file", QMessageBox.ButtonRole.ActionRole)
            mb.addButton(QMessageBox.StandardButton.Ok)
            mb.exec()
            if mb.clickedButton() is show:
                QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(out)))

        def bad(msg):
            dlg.close()
            if msg:
                QMessageBox.warning(self, APP_NAME, f"Making the pack failed: {msg}")

        wk.finished_ok.connect(ok)
        wk.failed.connect(bad)
        self._worker = wk
        wk.start()

    # ---------- drag and drop ----------

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        paths = [u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()]
        if paths:
            self.add_paths(paths)

    # ---------- remembering ----------

    def save_session(self):
        d = self.project.to_json()
        d["name"] = self.name.text()
        i = self.target.currentData()
        d["target"] = self.instances[i].mcdir if i is not None else None
        p = config_path()
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p + ".part", "w") as f:
                json.dump(d, f, indent=1)
            os.replace(p + ".part", p)
        except OSError:
            pass

    def load_session(self):
        try:
            with open(config_path()) as f:
                d = json.load(f)
        except (OSError, ValueError):
            d = {}
        if not isinstance(d, dict):
            d = {}
        v = d.get("version")
        if v and self.version.findData(v) >= 0:
            self.version.blockSignals(True)
            self.version.setCurrentIndex(self.version.findData(v))
            self.version.blockSignals(False)
            self.project.set_version(v, self.extra_formats.get(v))
        else:
            # newest version that an instance here plays
            vs = [i.version for i in self.instances if i.version and self.version.findData(i.version) >= 0]
            if vs:
                v = max(vs, key=formats.version_key)
                if self.version.findData(v) >= 0:
                    self.version.blockSignals(True)
                    self.version.setCurrentIndex(self.version.findData(v))
                    self.version.blockSignals(False)
                    self.project.set_version(v, self.extra_formats.get(v))
        for path in d.get("packs") or []:
            if isinstance(path, str) and os.path.exists(path.split("!/")[0]):
                try:
                    for p in packs.open_packs(path.split("!/")[0]):
                        if p.path == path or "!/" not in path:
                            if not self.project.pack(p.id):
                                self.project.packs.append(p)
                except (packs.NotAPack, OSError):
                    pass
        ch = d.get("choices")
        if isinstance(ch, dict):
            self.project.choices = {k: v for k, v in ch.items() if isinstance(v, str)}
        if isinstance(d.get("icon_from"), str):
            self.project.icon_from = d["icon_from"]
        if isinstance(d.get("name"), str) and d["name"].strip():
            self.name.setText(d["name"])
        t = d.get("target")
        for i, inst in enumerate(self.instances):
            if inst.mcdir == t:
                self.target.blockSignals(True)
                self.target.setCurrentIndex(i + 1)
                self.target.blockSignals(False)
        v = self.version.currentData()
        if v and v != self.project.version:
            self.project.set_version(v, self.extra_formats.get(v))
        self.project.changed()

    def closeEvent(self, e):
        self.save_session()
        if self._worker is not None and self._worker.isRunning():
            self._worker.cancel = True
            self._worker.wait(5000)
        super().closeEvent(e)


def _res(pack, tex, fmt):
    try:
        img = QImage.fromData(pack.read_key(pack.effective(fmt)[tex]))
        if img.isNull():
            return ""
        w, h = img.width(), img.height()
        if h > w and w and h % w == 0:
            return f"{w}x{w}, animated ({h // w} frames)"
        return f"{w}x{h}"
    except (OSError, KeyError):
        return ""


def main(argv=None, packs=None):
    app = QApplication(sys.argv if argv is None else argv)
    apply_color_scheme(app)
    app.setApplicationName(APP_NAME)
    app.setDesktopFileName("texture-pack-merger")
    w = Window()
    w.show()
    if packs:
        QTimer.singleShot(0, lambda: w.add_paths(packs))
    return app.exec()
