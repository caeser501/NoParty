"""In-app PyQt session editor.

Lets the host author and edit a ``session.json`` without leaving the app:

* :class:`SessionEditorDialog` - session name, teams, boards (5×5 preview,
  multiplier, category rename), Final Question;
* :class:`QuestionEditorDialog` - per-question type, text, answer, boost flag,
  media file picking (copied into the session's ``media/`` folder) and the
  pixelation / zoom effect settings.

The dialogs operate on the plain JSON ``dict`` model
(:func:`jparty.session.session_to_dict` / :func:`jparty.session.write_session_json`)
so every save goes through the same validator as the loader.
"""

from __future__ import annotations

import copy
import math
import re
import shutil
import time
from pathlib import Path

from PyQt6.QtCore import QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PyQt6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from jparty import theme
from jparty.icons import get_icon
from jparty.utils import add_balanced_button_row, wrapped_elided_lines
from jparty.session import (
    BASE_VALUES,
    BOARD_CATEGORIES,
    BOARD_QUESTIONS,
    QUESTION_TYPES,
    SCHEMA_VERSION,
    SessionError,
    validate_session,
    write_session_json,
)


def _icon(btn, name: str, size: int = 14):
    btn.setIcon(get_icon(name))
    btn.setIconSize(QSize(size, size))
    return btn


class _FusionCatButton(QPushButton):
    """Coloured category header cell with a hard shadow (fusion editor grid)."""

    def __init__(self, text: str, fill: str, parent=None):
        super().__init__(text, parent)
        self.fill_color = fill
        self.setObjectName("boardHeaderButton")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setMinimumHeight(46)
        self.setMinimumWidth(0)
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _fit_font(self, width: int):
        for size in range(20, 11, -1):
            font = theme.display_font(size)
            if QFontMetrics(font).horizontalAdvance(self.text()) <= width:
                return font
        return theme.display_font(12)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        theme.hard_shadow_draw(
            painter, QRectF(self.rect()), self.fill_color, offset=4, border=3
        )
        body = QRectF(self.rect()).toAlignedRect()
        body = body.adjusted(3, 3, -4 - 3, -4 - 3)
        text_rect = body.adjusted(4, 0, -4, 0)
        font = self._fit_font(text_rect.width())
        painter.setPen(QColor(theme.INK))
        if QFontMetrics(font).horizontalAdvance(self.text()) <= text_rect.width():
            painter.setFont(font)
            painter.drawText(
                text_rect, int(Qt.AlignmentFlag.AlignCenter), self.text()
            )
        else:
            # Very long category names wrap (and elide) at the 12px floor.
            metrics = QFontMetrics(font)
            lines = wrapped_elided_lines(
                self.text(), metrics, text_rect.width(), text_rect.height()
            )
            line_h = max(1, metrics.lineSpacing())
            total_h = len(lines) * line_h
            y = text_rect.top() + (text_rect.height() - total_h) / 2.0
            painter.setFont(font)
            for line in lines:
                line_w = metrics.horizontalAdvance(line)
                x = text_rect.left() + (text_rect.width() - line_w) / 2.0
                baseline = y + metrics.ascent() + max(
                    0.0,
                    (line_h - (metrics.ascent() + metrics.descent())) / 2.0,
                )
                painter.drawText(int(round(x)), int(round(baseline)), line)
                y += line_h
        painter.end()


class _FusionEditCell(QPushButton):
    """Question cell: value (underlined only when boosted) + wrapped snippet."""

    def __init__(self, text: str, boosted: bool, parent=None):
        super().__init__(text, parent)
        self.boosted = bool(boosted)
        self._hover = False
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(64)
        self.setMinimumWidth(0)
        self.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed
        )

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        fill = theme.YELLOW if self._hover else theme.CREAM
        theme.hard_shadow_draw(
            painter, QRectF(self.rect()), fill, offset=4, border=3
        )
        outer = QRectF(self.rect()).toAlignedRect()
        body = outer.adjusted(3 + 10, 3 + 5, -4 - 3 - 10, -4 - 3 - 4)
        lines = self.text().split("\n")
        value = lines[0] if lines else ""
        rest = [ln for ln in lines[1:] if ln]
        value_font = theme.display_font(22)
        painter.setFont(value_font)
        painter.setPen(QColor(theme.INK))
        metrics = QFontMetrics(value_font)
        painter.drawText(
            body,
            int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop),
            value,
        )
        if self.boosted and value:
            tw = metrics.horizontalAdvance(value)
            cx = body.center().x()
            uy = body.top() + metrics.ascent() + 3
            painter.fillRect(
                int(round(cx - tw / 2)), int(round(uy)), int(tw), 3,
                QColor(theme.INK),
            )
        rest_font = theme.display_font(14)
        rest_font.setWeight(QFont.Weight.Normal)
        painter.setFont(rest_font)
        rmetrics = QFontMetrics(rest_font)
        y = body.top() + metrics.height() + 1
        for line in rest:
            if y + rmetrics.height() > body.bottom() + 3:
                break
            elided = rmetrics.elidedText(
                line, Qt.TextElideMode.ElideRight, body.width()
            )
            painter.drawText(
                body.left(), y + rmetrics.ascent(), elided
            )
            y += rmetrics.height()
        painter.end()


def _style_dialog_buttons(buttons: QDialogButtonBox):
    save = buttons.button(QDialogButtonBox.StandardButton.Save)
    cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
    if save is not None:
        _icon(save, "check")
    if cancel is not None:
        _icon(cancel, "cross")
    if theme.is_fusion():
        if save is not None:
            save.setStyleSheet(
                f"QPushButton {{ background: {theme.INK}; color: #FFFFFF;"
                f" border: 3px solid {theme.INK}; padding: 8px 24px;"
                f" font-size: 16px; font-weight: 700; }}"
                f"QPushButton:hover {{ background: {theme.YELLOW}; color: {theme.INK}; }}"
            )
            save.setMinimumHeight(42)
            save.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
            save.setIcon(get_icon("check", "#FFFFFF"))
        if cancel is not None:
            cancel.setStyleSheet(
                f"QPushButton {{ background: #FFFFFF; color: {theme.INK};"
                f" border: 3px solid {theme.INK}; padding: 8px 24px;"
                f" font-size: 16px; font-weight: 700; }}"
                f"QPushButton:hover {{ background: {theme.YELLOW}; }}"
            )
            cancel.setMinimumHeight(42)
            cancel.setLayoutDirection(Qt.LayoutDirection.LeftToRight)
        # Cancel on the left, Save on the right (mockup order), right-aligned.


def _reorder_dialog_buttons(buttons: QDialogButtonBox) -> None:
    """Place Cancel left of Save (fusion); call after the box is in a layout."""
    if not theme.is_fusion():
        return
    save = buttons.button(QDialogButtonBox.StandardButton.Save)
    cancel = buttons.button(QDialogButtonBox.StandardButton.Cancel)
    if save is None or cancel is None:
        return
    box_layout = buttons.layout()
    if box_layout is None:
        return
    box_layout.removeWidget(save)
    box_layout.removeWidget(cancel)
    box_layout.addWidget(cancel)
    box_layout.addWidget(save)

#: media fields required by each question type
_REQUIRED_MEDIA = {
    "text": (),
    "image": ("image",),
    "pixel_image": ("image",),
    "zoom_image": ("image",),
    "video": ("video",),
    "audio": ("audio",),
    "audio_video_reveal": ("audio", "video"),
    "image_video_reveal": ("image", "video"),
    "spotify": ("url",),
}

_MEDIA_TYPES = {
    "image": ("image", ("Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp)",)),
    "pixel_image": ("image", ("Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp)",)),
    "zoom_image": ("image", ("Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp)",)),
    "video": ("video", ("Videos (*.mp4 *.webm *.mov *.mkv *.avi)",)),
    "audio": ("audio", ("Audio (*.wav *.mp3 *.ogg *.flac *.m4a)",)),
    "audio_video_reveal": (
        "audio",
        ("Audio (*.wav *.mp3 *.ogg *.flac *.m4a)",),
    ),
    "image_video_reveal": (
        "image",
        ("Images (*.png *.jpg *.jpeg *.gif *.bmp *.webp)",),
    ),
    "spotify": ("url", None),
}


def _slug(text: str, fallback: str = "item") -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")
    return slug or fallback


def _unique_id(base: str, taken: set[str]) -> str:
    if base not in taken:
        return base
    n = 2
    while f"{base}-{n}" in taken:
        n += 1
    return f"{base}-{n}"


_MEDIA_COMPARE_CHUNK = 1024 * 1024


def _files_same_content(a: Path, b: Path) -> bool:
    """Compare two files in fixed-size chunks (no full-file RAM load)."""
    try:
        if a.stat().st_size != b.stat().st_size:
            return False
        with a.open("rb") as fa, b.open("rb") as fb:
            while True:
                ca = fa.read(_MEDIA_COMPARE_CHUNK)
                cb = fb.read(_MEDIA_COMPARE_CHUNK)
                if ca != cb:
                    return False
                if not ca:
                    return True
    except OSError:
        return False


def import_media(session_dir, source_path) -> str:
    """Copy ``source_path`` into ``<session_dir>/media/`` and return the
    session-relative path (POSIX style) to store in ``session.json``."""
    session_dir = Path(session_dir)
    source = Path(source_path)
    media_dir = session_dir / "media"
    media_dir.mkdir(parents=True, exist_ok=True)
    name = re.sub(r"[^A-Za-z0-9._-]+", "_", source.name) or "media"
    dest = media_dir / name
    if dest.exists():
        if _files_same_content(source, dest):
            return f"media/{name}"
        stem, suffix = dest.stem, dest.suffix
        n = 2
        while (media_dir / f"{stem}-{n}{suffix}").exists():
            n += 1
        dest = media_dir / f"{stem}-{n}{suffix}"
    shutil.copy2(source, dest)
    return f"media/{dest.name}"


def new_session_data(name: str) -> dict:
    """Template data for a brand-new, validator-clean session."""
    boards = []
    board = {
        "id": "board-1",
        "name": "Board 1",
        "multiplier": 1.0,
        "categories": [],
    }
    for ci in range(BOARD_CATEGORIES):
        questions = []
        for qi in range(BOARD_QUESTIONS):
            questions.append(
                {
                    "id": f"b1c{ci + 1}q{qi + 1}",
                    "type": "text",
                    "question": "New question",
                    "answer": "New answer",
                    "boost": False,
                }
            )
        board["categories"].append(
            {"name": f"Category {ci + 1}", "questions": questions}
        )
    boards.append(board)
    return {
        "schema_version": SCHEMA_VERSION,
        "name": name.strip() or "New Session",
        "teams": [
            {"id": "team-1", "name": "Team 1"},
            {"id": "team-2", "name": "Team 2"},
        ],
        "boards": boards,
        "final_jeopardy": {
            "category": "Final Category",
            "question": "Final question",
            "answer": "Final answer",
        },
    }


# --------------------------------------------------------------------------
# question editor
# --------------------------------------------------------------------------




def _preview_content_rect(widget) -> QRectF:
    """Inner image area of a painted preview card for the active theme."""
    rect = QRectF(widget.rect())
    if theme.is_fusion():
        return rect.adjusted(3 + 8, 3 + 8, -(4 + 3 + 8), -(4 + 3 + 8))
    return rect.adjusted(8, 8, -8, -8)


def _paint_preview_card(painter: QPainter, widget) -> QRectF:
    rect = QRectF(widget.rect())
    if theme.is_fusion():
        theme.hard_shadow_draw(
            painter, rect, theme.PAPER, offset=4, border=3
        )
        return _preview_content_rect(widget)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QPen(QColor(theme.BORDER), 1.5))
    painter.setBrush(QColor(theme.PANEL))
    painter.drawRoundedRect(rect.adjusted(1, 1, -1, -1), 10, 10)
    return _preview_content_rect(widget)


class _EffectPreviewCanvas(QWidget):
    """Preview stage showing the pixelation / zoom effect at a scrub position."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._source: QPixmap | None = None
        self._message = "Choose an image to preview"
        self._qtype = "pixel_image"
        self._progress = 0.0
        self._pixel_size = 40
        self._start_zoom = 6.0
        self._end_zoom = 1.0
        self._focus_x = 0.5
        self._focus_y = 0.5
        self.setMinimumSize(400, 250)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )

    def set_source(self, pixmap: QPixmap | None, message: str = "") -> None:
        self._source = pixmap
        self._message = message or "Choose an image to preview"
        self.update()

    def set_state(
        self,
        *,
        qtype: str,
        progress: float,
        pixel_size: int,
        start_zoom: float,
        end_zoom: float,
        focus_x: float,
        focus_y: float,
    ) -> None:
        self._qtype = qtype
        self._progress = float(progress)
        self._pixel_size = int(pixel_size)
        self._start_zoom = float(start_zoom)
        self._end_zoom = float(end_zoom)
        self._focus_x = float(focus_x)
        self._focus_y = float(focus_y)
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        content = _paint_preview_card(painter, self)
        if self._source is None or self._source.isNull():
            painter.setFont(theme.body_font(14))
            painter.setPen(QColor(theme.MUTED))
            painter.drawText(
                content.toRect(),
                int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                self._message,
            )
            painter.end()
            return
        available = QSize(
            max(1, int(content.width())), max(1, int(content.height()))
        )
        target = self._source.size().scaled(
            available, Qt.AspectRatioMode.KeepAspectRatio
        )
        if target.isEmpty():
            painter.end()
            return
        from jparty.media import render_effect_frame

        frame = render_effect_frame(
            self._source,
            target,
            self._qtype,
            self._progress,
            pixel_size=self._pixel_size,
            start_zoom=self._start_zoom,
            end_zoom=self._end_zoom,
            focus_x=self._focus_x,
            focus_y=self._focus_y,
        )
        x = content.x() + (content.width() - frame.width()) / 2.0
        y = content.y() + (content.height() - frame.height()) / 2.0
        painter.drawPixmap(int(round(x)), int(round(y)), frame)
        painter.end()


class _ZoomFocusPicker(QWidget):
    """Click/drag map for choosing the zoom image's starting focus point."""

    focusChanged = pyqtSignal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._source: QPixmap | None = None
        self._focus_x = 0.5
        self._focus_y = 0.5
        self._start_zoom = 6.0
        self.setFixedHeight(150)
        self.setMinimumWidth(390)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setToolTip(
            "Click or drag to choose where the zoom starts. "
            "Arrow keys nudge the focus point."
        )

    def set_source(self, pixmap: QPixmap | None) -> None:
        self._source = pixmap
        self.update()

    def set_state(self, focus_x: float, focus_y: float, start_zoom: float) -> None:
        self._focus_x = max(0.0, min(1.0, float(focus_x)))
        self._focus_y = max(0.0, min(1.0, float(focus_y)))
        self._start_zoom = max(1.0, float(start_zoom))
        self.update()

    def set_focus(self, focus_x: float, focus_y: float, emit: bool = True) -> None:
        fx = max(0.0, min(1.0, float(focus_x)))
        fy = max(0.0, min(1.0, float(focus_y)))
        changed = fx != self._focus_x or fy != self._focus_y
        self._focus_x, self._focus_y = fx, fy
        self.update()
        if emit and changed:
            self.focusChanged.emit(fx, fy)

    def _image_rect(self) -> QRectF:
        if self._source is None or self._source.isNull():
            return QRectF()
        content = _preview_content_rect(self)
        size = self._source.size().scaled(
            QSize(max(1, int(content.width())), max(1, int(content.height()))),
            Qt.AspectRatioMode.KeepAspectRatio,
        )
        if size.isEmpty():
            return QRectF()
        x = content.x() + (content.width() - size.width()) / 2.0
        y = content.y() + (content.height() - size.height()) / 2.0
        return QRectF(float(x), float(y), float(size.width()), float(size.height()))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        _paint_preview_card(painter, self)
        image_rect = self._image_rect()
        if image_rect.isEmpty():
            painter.setFont(theme.body_font(12))
            painter.setPen(QColor(theme.MUTED))
            painter.drawText(
                _preview_content_rect(self).toRect(),
                int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                "Choose an image to place the zoom focus",
            )
            painter.end()
            return
        source_rect = QRectF(self._source.rect())
        painter.drawPixmap(image_rect, self._source, source_rect)
        iw, ih = float(self._source.width()), float(self._source.height())
        zoom = max(1.0, min(self._start_zoom, max(iw, ih)))
        sw = max(1.0, iw / zoom)
        sh = max(1.0, ih / zoom)
        cx = min(max(self._focus_x * iw, sw / 2.0), iw - sw / 2.0)
        cy = min(max(self._focus_y * ih, sh / 2.0), ih - sh / 2.0)
        sx = image_rect.x() + ((cx - sw / 2.0) / iw) * image_rect.width()
        sy = image_rect.y() + ((cy - sh / 2.0) / ih) * image_rect.height()
        rw = (sw / iw) * image_rect.width()
        rh = (sh / ih) * image_rect.height()
        crop = QRectF(sx, sy, rw, rh)
        outside_path = QPainterPath()
        outside_path.addRect(image_rect)
        inside_path = QPainterPath()
        inside_path.addRect(crop)
        painter.fillPath(
            outside_path.subtracted(inside_path), QColor(0, 0, 0, 100)
        )
        outline = (
            QColor(theme.YELLOW) if theme.is_fusion() else QColor(theme.ACCENT)
        )
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(theme.INK), 4.0))
        painter.drawRect(crop)
        painter.setPen(QPen(outline, 2.0))
        painter.drawRect(crop)
        handle = QColor(theme.YELLOW) if theme.is_fusion() else QColor(theme.ACCENT)
        painter.setBrush(handle)
        painter.setPen(QPen(QColor(theme.INK), 2.0))
        painter.drawEllipse(crop.center(), 4.5, 4.5)
        painter.end()

    def _set_from_pos(self, pos) -> None:
        image_rect = self._image_rect()
        if image_rect.isEmpty():
            return
        fx = (pos.x() - image_rect.x()) / image_rect.width()
        fy = (pos.y() - image_rect.y()) / image_rect.height()
        self.set_focus(round(max(0.0, min(1.0, fx)), 3),
                       round(max(0.0, min(1.0, fy)), 3))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._set_from_pos(event.position())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            self._set_from_pos(event.position())
            event.accept()
            return
        super().mouseMoveEvent(event)

    def keyPressEvent(self, event):
        step = 0.02
        fx, fy = self._focus_x, self._focus_y
        if event.key() == Qt.Key.Key_Left:
            fx -= step
        elif event.key() == Qt.Key.Key_Right:
            fx += step
        elif event.key() == Qt.Key.Key_Up:
            fy -= step
        elif event.key() == Qt.Key.Key_Down:
            fy += step
        else:
            super().keyPressEvent(event)
            return
        self.set_focus(round(max(0.0, min(1.0, fx)), 3),
                       round(max(0.0, min(1.0, fy)), 3))
        event.accept()


class QuestionEditorDialog(QDialog):
    """Edit one question's JSON dict."""

    def __init__(self, data: dict, session_dir, parent=None):
        super().__init__(parent)
        self.session_dir = Path(session_dir)
        self.data = copy.deepcopy(data)
        self.focus_x = self._safe_focus_value("focus_x")
        self.focus_y = self._safe_focus_value("focus_y")
        self.setWindowTitle(f"Edit question - {self.data.get('id', '')}")
        self.setMinimumWidth(620)

        root = QVBoxLayout(self)
        main_row = QHBoxLayout()
        main_row.setSpacing(16)
        left = QVBoxLayout()
        left.setSpacing(6)

        top = QFormLayout()
        self.type_combo = QComboBox()
        self.type_combo.addItems(QUESTION_TYPES)
        current_type = self.data.get("type", "text")
        if current_type in QUESTION_TYPES:
            self.type_combo.setCurrentText(current_type)
        self.type_combo.currentTextChanged.connect(self._sync_type)
        top.addRow("Type", self.type_combo)

        self.boost_check = QCheckBox("Boost question (captain wagers on phone)")
        self.boost_check.setChecked(bool(self.data.get("boost", False)))
        top.addRow("", self.boost_check)
        left.addLayout(top)

        left.addWidget(QLabel("Question"))
        self.question_edit = QPlainTextEdit(self.data.get("question", ""))
        self.question_edit.setFixedHeight(90)
        left.addWidget(self.question_edit)

        left.addWidget(QLabel("Answer"))
        self.answer_edit = QPlainTextEdit(self.data.get("answer", ""))
        self.answer_edit.setFixedHeight(64)
        left.addWidget(self.answer_edit)

        # ---- media rows ---------------------------------------------------
        self.media_group = QGroupBox("Media & options")
        media_lay = QVBoxLayout(self.media_group)

        self.image_row = self._file_row(media_lay, "Image", "image")
        self.audio_row = self._file_row(media_lay, "Audio", "audio")
        self.video_row = self._file_row(media_lay, "Video", "video")

        self.url_row = QWidget()
        url_lay = QHBoxLayout(self.url_row)
        url_lay.setContentsMargins(0, 0, 0, 0)
        url_lay.addWidget(QLabel("Spotify link"))
        self.url_edit = QLineEdit(self.data.get("url", "") or "")
        self.url_edit.setPlaceholderText("https://open.spotify.com/track/…")
        url_lay.addWidget(self.url_edit, 1)
        media_lay.addWidget(self.url_row)

        effect_form = QFormLayout()
        self.effect_form = effect_form
        self.pixel_size_spin = QSpinBox()
        self.pixel_size_spin.setRange(2, 1_000_000)
        self.pixel_size_spin.setValue(int(self.data.get("pixel_size", 40)))
        self.pixel_size_row = self._form_row(
            effect_form, "Start pixel size (px)", self.pixel_size_spin
        )

        self.duration_spin = QDoubleSpinBox()
        self.duration_spin.setRange(0.01, 1_000_000.0)
        self.duration_spin.setSingleStep(0.5)
        self.duration_spin.setDecimals(2)
        self.duration_spin.setValue(float(self.data.get("duration", 12.0)))
        self.duration_row = self._form_row(
            effect_form, "Reveal duration (s)", self.duration_spin
        )

        self.start_zoom_spin = QDoubleSpinBox()
        self.start_zoom_spin.setRange(1.0, 1_000_000.0)
        self.start_zoom_spin.setSingleStep(0.1)
        self.start_zoom_spin.setDecimals(2)
        self.start_zoom_spin.setValue(float(self.data.get("start_zoom", 6.0)))
        self.start_zoom_row = self._form_row(
            effect_form, "Start zoom", self.start_zoom_spin
        )

        self.end_zoom_spin = QDoubleSpinBox()
        self.end_zoom_spin.setRange(1.0, 1_000_000.0)
        self.end_zoom_spin.setSingleStep(0.1)
        self.end_zoom_spin.setDecimals(2)
        self.end_zoom_spin.setValue(float(self.data.get("end_zoom", 1.0)))
        self.end_zoom_row = self._form_row(
            effect_form, "End zoom", self.end_zoom_spin
        )

        # ---- effect preview workspace ------------------------------------
        self._preview_playing = False
        self._preview_progress = 0.0
        self._preview_source_key: str | None = None
        self._preview_pixmap: QPixmap | None = None
        self._preview_syncing_slider = False
        self._preview_last_tick = time.monotonic()
        self._preview_timer = QTimer(self)
        self._preview_timer.setInterval(40)
        self._preview_timer.timeout.connect(self._preview_tick)

        self.preview_canvas = _EffectPreviewCanvas(self)
        self.preview_play_btn = _icon(QPushButton("Play"), "play", 14)
        self.preview_play_btn.setToolTip("Play effect preview")
        self.preview_play_btn.setMinimumHeight(32)
        self.preview_play_btn.clicked.connect(self._toggle_preview_play)
        self.preview_slider = QSlider(Qt.Orientation.Horizontal)
        self.preview_slider.setRange(0, 1000)
        self.preview_slider.setValue(0)
        self.preview_slider.setToolTip("Drag to scrub the effect preview")
        if theme.is_fusion():
            self.preview_slider.setStyleSheet(
                f"QSlider {{ min-height: 24px; }}"
                f"QSlider::groove:horizontal {{ height: 8px; background: {theme.PAPER}; border: 2px solid {theme.INK}; }}"
                f"QSlider::sub-page:horizontal {{ background: {theme.YELLOW}; border: 2px solid {theme.INK}; margin: -2px; }}"
                f"QSlider::handle:horizontal {{ width: 16px; background: {theme.INK}; border: 2px solid {theme.INK}; margin: -7px 0; }}"
            )
        else:
            self.preview_slider.setStyleSheet(
                "QSlider { min-height: 22px; }"
                f"QSlider::groove:horizontal {{ height: 8px; background: {theme.PANEL}; border: 1px solid {theme.BORDER}; border-radius: 4px; }}"
                f"QSlider::sub-page:horizontal {{ background: {theme.ACCENT}; border-radius: 4px; }}"
                f"QSlider::handle:horizontal {{ width: 16px; background: {theme.TEXT}; border: 1px solid {theme.BORDER}; border-radius: 8px; margin: -5px 0; }}"
            )
        self.preview_slider.valueChanged.connect(self._on_preview_slider_changed)
        self.preview_slider.sliderPressed.connect(self._pause_preview)
        self.preview_time_label = QLabel("0.00 / 12.00 s")
        self.preview_time_label.setMinimumWidth(112)
        self.preview_time_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        timeline = QHBoxLayout()
        timeline.setSpacing(8)
        timeline.addWidget(self.preview_play_btn)
        timeline.addWidget(self.preview_slider, 1)
        timeline.addWidget(self.preview_time_label)

        media_lay.addLayout(effect_form)

        self.focus_panel = QWidget(self)
        self.focus_panel.setMinimumWidth(0)
        focus_lay = QVBoxLayout(self.focus_panel)
        focus_lay.setContentsMargins(0, 0, 0, 0)
        focus_lay.setSpacing(5)
        focus_title = QLabel("Zoom start focus")
        title_font = focus_title.font()
        title_font.setBold(True)
        focus_title.setFont(title_font)
        title_color = theme.INK if theme.is_fusion() else theme.TEXT
        focus_title.setStyleSheet(
            f"color: {title_color}; font-weight: 700;"
        )
        focus_lay.addWidget(focus_title)
        self.focus_picker = _ZoomFocusPicker(self)
        self.focus_picker.focusChanged.connect(self._on_focus_changed)
        focus_lay.addWidget(self.focus_picker)
        focus_controls = QHBoxLayout()
        focus_controls.setContentsMargins(0, 0, 0, 0)
        self.focus_readout = QLabel("50%, 50%")
        self.focus_readout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.focus_reset_btn = QPushButton("Center")
        self.focus_reset_btn.setToolTip("Reset zoom start focus to the image center")
        self.focus_reset_btn.clicked.connect(lambda: self._set_focus(0.5, 0.5))
        focus_controls.addWidget(self.focus_readout, 1)
        focus_controls.addWidget(self.focus_reset_btn)
        focus_lay.addLayout(focus_controls)
        focus_hint = QLabel(
            "Click or drag on the image to choose where the zoom starts."
        )
        focus_hint.setWordWrap(True)
        focus_hint.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px;")
        focus_lay.addWidget(focus_hint)
        focus_lay.addStretch(1)

        self.effect_side_panel = QFrame(self)
        self.effect_side_panel.setObjectName("effectPreviewSide")
        self.effect_side_panel.setFrameShape(QFrame.Shape.NoFrame)
        self.effect_side_panel.setMinimumWidth(460)
        if theme.is_fusion():
            self.effect_side_panel.setStyleSheet(
                f"QFrame#effectPreviewSide {{ background: transparent;"
                f" border-left: 3px solid {theme.INK}; }}"
            )
        else:
            self.effect_side_panel.setStyleSheet(
                f"QFrame#effectPreviewSide {{ background: transparent;"
                f" border-left: 1px solid {theme.BORDER}; }}"
            )
        side_lay = QVBoxLayout(self.effect_side_panel)
        side_lay.setContentsMargins(16, 0, 0, 0)
        side_lay.setSpacing(8)
        side_lay.addWidget(self.preview_canvas, 1)
        side_lay.addLayout(timeline)
        side_lay.addWidget(self.focus_panel)
        self.effect_editor = self.effect_side_panel
        left.addWidget(self.media_group)

        self.image_edit.textChanged.connect(self._refresh_preview_image)
        for spin in (
            self.pixel_size_spin,
            self.duration_spin,
            self.start_zoom_spin,
            self.end_zoom_spin,
        ):
            spin.valueChanged.connect(self._on_effect_settings_changed)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons = buttons
        _style_dialog_buttons(buttons)
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        left.addWidget(buttons)
        _reorder_dialog_buttons(buttons)
        main_row.addLayout(left, 1)
        main_row.addWidget(self.effect_side_panel, 0)
        root.addLayout(main_row)

        self._sync_type(self.type_combo.currentText())
        self.question_edit.setFocus()

    # ------------------------------------------------------------------
    # construction helpers
    # ------------------------------------------------------------------

    def _file_row(self, parent_layout, label: str, field: str) -> QWidget:
        row = QWidget()
        lay = QHBoxLayout(row)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(QLabel(label))
        edit = QLineEdit(self.data.get(field, "") or "")
        edit.setPlaceholderText(f"media/… (or pick a file)")
        lay.addWidget(edit, 1)
        browse = _icon(QPushButton("Browse…"), "folder")
        browse.clicked.connect(lambda _=False, f=field: self._browse_media(f))
        lay.addWidget(browse)
        parent_layout.addWidget(row)
        setattr(self, f"{field}_row", row)
        setattr(self, f"{field}_edit", edit)
        setattr(self, f"{field}_browse", browse)
        return row

    def _form_row(self, form: QFormLayout, label: str, widget) -> QWidget:
        holder = QWidget()
        form.addRow(label, widget)
        # QFormLayout doesn't expose a row widget; return the field so callers
        # can hide it and its label via setRowVisible.
        holder._field = widget  # type: ignore[attr-defined]
        return widget

    # ------------------------------------------------------------------
    # behaviour
    # ------------------------------------------------------------------

    def _safe_focus_value(self, key: str) -> float:
        value = self.data.get(key, 0.5)
        if isinstance(value, bool):
            return 0.5
        try:
            number = float(value)
        except (TypeError, ValueError):
            return 0.5
        if not math.isfinite(number):
            return 0.5
        return max(0.0, min(1.0, number))

    def _sync_type(self, qtype: str):
        required = _REQUIRED_MEDIA.get(qtype, ())
        is_effect = qtype in ("pixel_image", "zoom_image")
        self.image_row.setVisible("image" in required)
        self.audio_row.setVisible("audio" in required)
        self.video_row.setVisible("video" in required)
        self.url_row.setVisible(qtype == "spotify")
        self.pixel_size_spin.setVisible(qtype == "pixel_image")
        self.duration_spin.setVisible(is_effect)
        self.start_zoom_spin.setVisible(qtype == "zoom_image")
        self.end_zoom_spin.setVisible(qtype == "zoom_image")
        self.effect_editor.setVisible(is_effect)
        self.focus_panel.setVisible(qtype == "zoom_image")
        self._hide_form_labels(qtype)
        target_min = 1080 if is_effect else 620
        self.setMinimumWidth(target_min)
        if not is_effect:
            self._pause_preview()
        self._refresh_preview_image()
        if self.isVisible():
            if is_effect and self.width() < target_min:
                self.resize(target_min, self.height())
            elif not is_effect and self.width() > 720:
                self.resize(640, self.height())

    def _hide_form_labels(self, qtype: str):
        # hide labels paired with the effect spin boxes
        form = self._effect_form()
        if form is None:
            return
        for row in range(form.rowCount()):
            label_item = form.itemAt(row, QFormLayout.ItemRole.LabelRole)
            field_item = form.itemAt(row, QFormLayout.ItemRole.FieldRole)
            if label_item is None or field_item is None:
                continue
            widget = field_item.widget()
            label = label_item.widget()
            if widget is not None and label is not None:
                label.setVisible(not widget.isHidden())

    def _effect_form(self) -> QFormLayout | None:
        return getattr(self, "effect_form", None)

    # ---- effect preview / timeline ------------------------------------

    def _preview_duration(self) -> float:
        return max(0.01, float(self.duration_spin.value()))

    def _update_focus_readout(self) -> None:
        self.focus_readout.setText(
            f"{int(round(self.focus_x * 100))}%, "
            f"{int(round(self.focus_y * 100))}%"
        )

    def _push_preview_state(self) -> None:
        qtype = self.type_combo.currentText()
        self.preview_canvas.set_state(
            qtype=qtype,
            progress=self._preview_progress,
            pixel_size=int(self.pixel_size_spin.value()),
            start_zoom=float(self.start_zoom_spin.value()),
            end_zoom=float(self.end_zoom_spin.value()),
            focus_x=self.focus_x,
            focus_y=self.focus_y,
        )
        self.focus_picker.set_state(
            self.focus_x,
            self.focus_y,
            float(self.start_zoom_spin.value()),
        )
        self._update_focus_readout()
        duration = self._preview_duration()
        elapsed = self._preview_progress * duration
        self.preview_time_label.setText(f"{elapsed:.2f} / {duration:.2f} s")

    def _preview_source_path(self) -> tuple[Path | None, str]:
        rel = (self.image_edit.text() or "").strip()
        if not rel:
            return None, "Choose an image to preview"
        path = Path(rel)
        if path.is_absolute() or ".." in path.parts:
            return None, "Image unavailable"
        base = self.session_dir.resolve()
        candidate = (base / path).resolve()
        try:
            candidate.relative_to(base)
        except ValueError:
            return None, "Image unavailable"
        if not candidate.is_file():
            return None, "Image unavailable"
        return candidate, ""

    def _refresh_preview_image(self, *_args) -> None:
        if not hasattr(self, "preview_canvas"):
            return
        path, message = self._preview_source_path()
        key = str(path) if path is not None else None
        if key == self._preview_source_key and self._preview_pixmap is not None:
            self._push_preview_state()
            return
        if path is not None:
            pixmap = QPixmap(str(path))
            if pixmap.isNull():
                key, message = None, "Image unavailable"
            else:
                self._preview_source_key = key
                self._preview_pixmap = pixmap
                self.preview_canvas.set_source(pixmap)
                self.focus_picker.set_source(pixmap)
                self._push_preview_state()
                return
        self._preview_source_key = None
        self._preview_pixmap = None
        self.preview_canvas.set_source(None, message)
        self.focus_picker.set_source(None)
        self._push_preview_state()

    def _on_effect_settings_changed(self, *_args) -> None:
        if hasattr(self, "preview_canvas"):
            self._push_preview_state()

    def _pause_preview(self) -> None:
        if hasattr(self, "_preview_timer"):
            self._preview_timer.stop()
            self._preview_playing = False
            self._update_play_button()

    def _update_play_button(self) -> None:
        if not hasattr(self, "preview_play_btn"):
            return
        if self._preview_playing:
            text, icon, tip = "Pause", "pause", "Pause effect preview"
        elif self._preview_progress >= 1.0:
            text, icon, tip = "Replay", "replay", "Replay effect preview"
        else:
            text, icon, tip = "Play", "play", "Play effect preview"
        if self.preview_play_btn.text() != text:
            self.preview_play_btn.setText(text)
            self.preview_play_btn.setIcon(get_icon(icon))
            self.preview_play_btn.setToolTip(tip)

    def _set_preview_progress(self, progress: float) -> None:
        self._preview_progress = max(0.0, min(1.0, float(progress)))
        self._preview_syncing_slider = True
        self.preview_slider.setValue(int(round(self._preview_progress * 1000)))
        self._preview_syncing_slider = False
        self._push_preview_state()
        self._update_play_button()

    def _on_preview_slider_changed(self, value: int) -> None:
        if self._preview_syncing_slider:
            return
        self._pause_preview()
        self._preview_progress = max(0.0, min(1.0, value / 1000.0))
        self._push_preview_state()
        self._update_play_button()

    def _preview_tick(self) -> None:
        now = time.monotonic()
        dt = max(0.0, now - self._preview_last_tick)
        self._preview_last_tick = now
        nxt = self._preview_progress + dt / self._preview_duration()
        if nxt >= 1.0:
            self._set_preview_progress(1.0)
            self._pause_preview()
        else:
            self._set_preview_progress(nxt)

    def _toggle_preview_play(self) -> None:
        if self._preview_playing:
            self._pause_preview()
            return
        if self._preview_progress >= 1.0:
            self._set_preview_progress(0.0)
        self._preview_playing = True
        self._preview_last_tick = time.monotonic()
        self._preview_timer.start()
        self._update_play_button()

    def _on_focus_changed(self, focus_x: float, focus_y: float) -> None:
        self._set_focus(focus_x, focus_y, update_picker=False)

    def _set_focus(self, focus_x: float, focus_y: float, update_picker: bool = True) -> None:
        self.focus_x = round(max(0.0, min(1.0, float(focus_x))), 3)
        self.focus_y = round(max(0.0, min(1.0, float(focus_y))), 3)
        if update_picker:
            self.focus_picker.set_focus(
                self.focus_x, self.focus_y, emit=False
            )
        else:
            self.focus_picker.set_state(
                self.focus_x,
                self.focus_y,
                float(self.start_zoom_spin.value()),
            )
        self._push_preview_state()

    def hideEvent(self, event):
        self._pause_preview()
        super().hideEvent(event)

    def _browse_media(self, field: str):
        qtype = self.type_combo.currentText()
        if qtype in ("audio_video_reveal", "image_video_reveal") and field == "video":
            filt = "Videos (*.mp4 *.webm *.mov *.mkv *.avi)"
        else:
            _, filters = _MEDIA_TYPES.get(qtype, ("image", ("All files (*)",)))
            filt = filters[0] if filters else "All files (*)"
        start_dir = str(self.session_dir)
        path, _ = QFileDialog.getOpenFileName(self, f"Choose {field}", start_dir, filt)
        if not path:
            return
        try:
            rel = import_media(self.session_dir, path)
        except OSError as e:
            QMessageBox.warning(self, "Could not import media", str(e))
            return
        getattr(self, f"{field}_edit").setText(rel)

    def collect(self) -> dict:
        """Build the updated question dict from the form."""
        qtype = self.type_combo.currentText()
        d = copy.deepcopy(self.data)
        d["type"] = qtype
        d["question"] = self.question_edit.toPlainText().strip()
        d["answer"] = self.answer_edit.toPlainText().strip()
        d["boost"] = self.boost_check.isChecked()
        # drop type-specific fields that no longer belong to this type
        for key in (
            "image", "audio", "video", "url",
            "pixel_size", "duration", "start_zoom", "end_zoom",
            "focus_x", "focus_y",
        ):
            d.pop(key, None)
        if qtype in (
            "image", "pixel_image", "zoom_image", "image_video_reveal"
        ):
            d["image"] = self.image_edit.text().strip()
        if qtype in ("video", "audio_video_reveal", "image_video_reveal"):
            d["video"] = self.video_edit.text().strip()
        if qtype in ("audio", "audio_video_reveal"):
            d["audio"] = self.audio_edit.text().strip()
        if qtype == "spotify":
            d["url"] = self.url_edit.text().strip()
        if qtype == "pixel_image":
            d["pixel_size"] = int(self.pixel_size_spin.value())
            d["duration"] = float(self.duration_spin.value())
        if qtype == "zoom_image":
            d["duration"] = float(self.duration_spin.value())
            d["start_zoom"] = float(self.start_zoom_spin.value())
            d["end_zoom"] = float(self.end_zoom_spin.value())
            d["focus_x"] = round(float(self.focus_x), 3)
            d["focus_y"] = round(float(self.focus_y), 3)
        return d

    def validate_collected(self, d: dict) -> list[str]:
        errs = []
        if not d.get("question"):
            errs.append("Question text is required.")
        if not d.get("answer"):
            errs.append("Answer text is required.")
        for key in _REQUIRED_MEDIA.get(d["type"], ()):
            if not d.get(key):
                errs.append(f"'{key}' is required for type {d['type']!r}.")
        if d["type"] == "spotify" and d.get("url"):
            url = d["url"]
            if not (
                url.startswith("https://open.spotify.com/")
                or url.startswith("spotify:")
            ):
                errs.append(
                    "Spotify URL should start with https://open.spotify.com/ "
                    "or spotify:"
                )
        if d["type"] == "zoom_image":
            if not (d.get("start_zoom", 0) > d.get("end_zoom", 0) >= 1.0):
                errs.append("Zoom requires start zoom > end zoom >= 1.0.")
            for key in ("focus_x", "focus_y"):
                if key not in d:
                    continue
                value = d[key]
                if (
                    not isinstance(value, (int, float))
                    or isinstance(value, bool)
                    or not math.isfinite(value)
                    or not (0.0 <= float(value) <= 1.0)
                ):
                    errs.append(f"{key} must be between 0 and 1.")
        if d["type"] in ("pixel_image", "zoom_image") and d.get("duration", 0) <= 0:
            errs.append("Reveal duration must be greater than 0.")
        return errs

    def _on_save(self):
        d = self.collect()
        errs = self.validate_collected(d)
        if errs:
            QMessageBox.warning(self, "Incomplete question", "\n".join(f"• {e}" for e in errs))
            return
        self.data = d
        self.accept()


# --------------------------------------------------------------------------
# session editor
# --------------------------------------------------------------------------


class SessionEditorDialog(QDialog):
    """Edit a whole session (teams, boards, Final Question) and save it."""

    def __init__(self, data: dict, session_dir, parent=None):
        super().__init__(parent)
        self.session_dir = Path(session_dir)
        self.data = copy.deepcopy(data)
        self.saved_path: Path | None = None
        self._current_board = 0
        self._loading_board = False
        self.cell_buttons: dict[tuple[int, int], QPushButton] = {}
        self.category_buttons: list[QPushButton] = []

        self.setWindowTitle(f"Edit session - {self.data.get('name', '')}")
        if theme.is_fusion():
            self.resize(*self._fit_dialog_size(1480, 940))
        else:
            self.resize(1040, 760)

        root = QVBoxLayout(self)
        if theme.is_fusion():
            root.setContentsMargins(22, 16, 22, 16)
            root.setSpacing(12)
            title_row = QHBoxLayout()
            title_row.setSpacing(14)
            edit_tag = QLabel("EDIT")
            edit_tag.setObjectName("editorEditTag")
            edit_tag.setAlignment(Qt.AlignmentFlag.AlignCenter)
            title_row.addWidget(edit_tag, 0, Qt.AlignmentFlag.AlignVCenter)
            title_lbl = QLabel(f"Edit session - {self.data.get('name', '')}")
            title_lbl.setObjectName("editorTitle")
            title_row.addWidget(title_lbl, 1, Qt.AlignmentFlag.AlignVCenter)
            root.addLayout(title_row)

        name_row = QHBoxLayout()
        name_row.addWidget(QLabel("Session name"))
        self.name_edit = QLineEdit(str(self.data.get("name", "")))
        self.name_edit.textChanged.connect(
            lambda text: self.data.__setitem__("name", text)
        )
        name_row.addWidget(self.name_edit, 1)
        root.addLayout(name_row)

        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self.teams_tab = self._build_teams_tab()
        boards_page = self._build_boards_tab()
        self.boards_tab = (
            self._wrap_scroll(boards_page)
            if theme.is_fusion()
            else boards_page
        )
        self.final_tab = self._build_final_tab()
        self.tabs.addTab(self.teams_tab, "Teams")
        self.tabs.addTab(self.boards_tab, "Boards")
        self.tabs.addTab(self.final_tab, "Final Question")
        if theme.is_fusion():
            self.tabs.setCurrentIndex(1)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        _style_dialog_buttons(self.buttons)
        self.buttons.accepted.connect(self._on_save)
        self.buttons.rejected.connect(self.reject)
        root.addWidget(self.buttons)
        _reorder_dialog_buttons(self.buttons)

        self._refresh_teams()
        self._refresh_boards_combo()
        self._load_board(0)

    def _fit_dialog_size(self, width: int, height: int) -> tuple[int, int]:
        screen = self.screen() or QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            width = min(width, max(820, avail.width() - 48))
            height = min(height, max(520, avail.height() - 64))
        return width, height

    @staticmethod
    def _wrap_scroll(page: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        scroll.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        scroll.setStyleSheet(
            f"QScrollArea {{ background: {theme.CREAM}; border: none; }}"
            f"QScrollArea > QWidget > QWidget {{ background: {theme.CREAM}; }}"
        )
        scroll.viewport().setAutoFillBackground(True)
        scroll.setWidget(page)
        return scroll

    # ------------------------------------------------------------------
    # teams tab
    # ------------------------------------------------------------------

    def _build_teams_tab(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)
        hint = QLabel("Teams can also be edited during the game from the host panel.")
        hint.setWordWrap(True)
        lay.addWidget(hint)

        self.teams_list = QListWidget()
        self.teams_list.currentRowChanged.connect(self._on_team_selected)
        lay.addWidget(self.teams_list, 1)

        row = QHBoxLayout()
        self.team_edit = QLineEdit()
        self.team_edit.setPlaceholderText("Team name")
        self.team_edit.returnPressed.connect(self._on_add_team)
        row.addWidget(self.team_edit, 1)
        self.add_team_btn = _icon(QPushButton("Add team"), "add")
        self.add_team_btn.clicked.connect(self._on_add_team)
        row.addWidget(self.add_team_btn)
        self.rename_team_btn = _icon(QPushButton("Rename"), "edit")
        self.rename_team_btn.clicked.connect(self._on_rename_team)
        row.addWidget(self.rename_team_btn)
        self.remove_team_btn = _icon(QPushButton("Remove"), "remove")
        self.remove_team_btn.clicked.connect(self._on_remove_team)
        row.addWidget(self.remove_team_btn)
        lay.addLayout(row)
        return page

    def _refresh_teams(self, select: int | None = None):
        if select is None:
            select = self.teams_list.currentRow()
        self.teams_list.blockSignals(True)
        self.teams_list.clear()
        for team in self.data["teams"]:
            self.teams_list.addItem(team["name"])
        self.teams_list.blockSignals(False)
        if self.data["teams"]:
            row = max(0, min(select, len(self.data["teams"]) - 1))
            self.teams_list.setCurrentRow(row)
            self.team_edit.setText(self.data["teams"][row]["name"])
        else:
            self.team_edit.clear()

    def _on_team_selected(self, row: int):
        if 0 <= row < len(self.data["teams"]):
            self.team_edit.setText(self.data["teams"][row]["name"])

    def _on_add_team(self):
        name = self.team_edit.text().strip()
        if not name:
            return
        taken = {t["id"] for t in self.data["teams"]}
        tid = _unique_id(_slug(name, "team"), taken)
        self.data["teams"].append({"id": tid, "name": name})
        self._refresh_teams(select=len(self.data["teams"]) - 1)
        self.team_edit.clear()

    def _on_rename_team(self):
        row = self.teams_list.currentRow()
        name = self.team_edit.text().strip()
        if not (0 <= row < len(self.data["teams"])) or not name:
            return
        self.data["teams"][row]["name"] = name
        self._refresh_teams(select=row)
        self.team_edit.clear()

    def _on_remove_team(self):
        if len(self.data["teams"]) <= 1:
            QMessageBox.information(
                self, "Cannot remove", "A session needs at least one team."
            )
            return
        row = self.teams_list.currentRow()
        if not (0 <= row < len(self.data["teams"])):
            return
        del self.data["teams"][row]
        self._refresh_teams(select=min(row, len(self.data["teams"]) - 1))

    # ------------------------------------------------------------------
    # boards tab
    # ------------------------------------------------------------------

    def _build_boards_tab(self) -> QWidget:
        page = QWidget()
        lay = QHBoxLayout(page)

        left = QVBoxLayout()
        self.board_list = QListWidget()
        if theme.is_fusion():
            self.board_list.setObjectName("editorBoardList")
            self.board_list.setFixedHeight(236)
        self.board_list.currentRowChanged.connect(self._on_board_selected)
        if theme.is_fusion():
            left.addWidget(self.board_list, 0)
        else:
            left.addWidget(self.board_list, 1)
        self.add_board_btn = _icon(QPushButton("Add board"), "add")
        self.add_board_btn.clicked.connect(self._on_add_board)
        self.remove_board_btn = _icon(QPushButton("Remove"), "remove")
        self.remove_board_btn.clicked.connect(self._on_remove_board)
        self.remove_board_btn.setMinimumWidth(
            self.add_board_btn.minimumSizeHint().width()
        )
        add_balanced_button_row(left, self.add_board_btn, self.remove_board_btn)
        if theme.is_fusion():
            self.remove_board_btn.setStyleSheet(
                f"QPushButton {{ background: {theme.CORAL}; color: {theme.INK};"
                f" border: 3px solid {theme.INK}; font-weight: 700; }}"
                f"QPushButton:hover {{ background: #FF7B7B; }}"
                f"QPushButton:disabled {{ background: {theme.CREAM}; color: #7A7480; border-color: {theme.INK}; }}"
            )
            legend = QLabel("Underlined value = boosted question")
            legend.setWordWrap(True)
            legend.setStyleSheet(
                f"background: {theme.CREAM}; color: {theme.INK};"
                f" border: 3px solid {theme.INK}; padding: 14px 12px;"
                f" font-size: 16px; font-weight: 700;"
            )
            left.addSpacing(8)
            left.addWidget(legend)
            left.addStretch(1)
        left_w = QWidget()
        left_w.setLayout(left)
        left_w.setFixedWidth(340 if theme.is_fusion() else 258)
        lay.addWidget(left_w)

        right = QVBoxLayout()
        self.board_name_edit = QLineEdit()
        self.board_name_edit.textEdited.connect(self._on_board_name_changed)
        self.multiplier_spin = QDoubleSpinBox()
        self.multiplier_spin.setRange(0.01, 1_000_000.0)
        self.multiplier_spin.setSingleStep(0.25)
        self.multiplier_spin.setDecimals(2)
        self.multiplier_spin.setValue(1.0)
        if theme.is_fusion():
            self.multiplier_spin.setButtonSymbols(
                QAbstractSpinBox.ButtonSymbols.NoButtons
            )
        self.multiplier_spin.valueChanged.connect(self._on_multiplier_changed)
        if theme.is_fusion():
            meta_row = QHBoxLayout()
            meta_row.setSpacing(14)
            name_col = QVBoxLayout()
            name_col.setSpacing(6)
            name_col.addWidget(QLabel("Board name"))
            name_col.addWidget(self.board_name_edit)
            mult_col = QVBoxLayout()
            mult_col.setSpacing(6)
            mult_col.addWidget(QLabel("Multiplier"))
            self.multiplier_spin.setFixedWidth(160)
            mult_col.addWidget(self.multiplier_spin)
            meta_row.addLayout(name_col, 1)
            meta_row.addLayout(mult_col, 0)
            right.addLayout(meta_row)
        else:
            meta = QFormLayout()
            meta.addRow("Board name", self.board_name_edit)
            meta.addRow("Multiplier", self.multiplier_spin)
            right.addLayout(meta)
        hint = QLabel("Click a category name to rename it, or a question to edit it.")
        hint.setWordWrap(True)
        if theme.is_fusion():
            hint.setStyleSheet(
                f"background: {theme.CREAM}; color: {theme.INK};"
                f" border: 3px solid {theme.INK}; padding: 12px 14px;"
                f" font-size: 16px; font-weight: 700;"
            )
        right.addWidget(hint)
        right.addSpacing(4)

        self.grid_widget = QWidget()
        self.grid = QGridLayout(self.grid_widget)
        self.grid.setSpacing(10 if theme.is_fusion() else 6)
        if theme.is_fusion():
            for col in range(BOARD_CATEGORIES):
                self.grid.setColumnStretch(col, 1)
        right.addWidget(self.grid_widget, 1)
        lay.setSpacing(24 if theme.is_fusion() else 6)
        lay.addLayout(right, 1)
        return page

    def _refresh_boards_combo(self, select: int | None = None):
        if select is not None:
            self._current_board = select
        # Keep signals blocked while repopulating AND selecting the row so a
        # spurious currentRowChanged cannot collect stale fields into the new
        # board (see _on_board_selected).
        self.board_list.blockSignals(True)
        try:
            self.board_list.clear()
            for board in self.data["boards"]:
                self.board_list.addItem(
                    f"{board['name']}  (×{board['multiplier']:g})"
                )
            if self.data["boards"]:
                self._current_board = max(
                    0, min(self._current_board, len(self.data["boards"]) - 1)
                )
                self.board_list.setCurrentRow(self._current_board)
        finally:
            self.board_list.blockSignals(False)

    def _on_board_selected(self, row: int):
        if self._loading_board or not (0 <= row < len(self.data["boards"])):
            return
        self._collect_board_fields()
        self._current_board = row
        self._load_board(row)

    def _load_board(self, row: int):
        if not (0 <= row < len(self.data["boards"])):
            return
        self._loading_board = True
        try:
            board = self.data["boards"][row]
            self.board_name_edit.setText(board["name"])
            self.multiplier_spin.setValue(float(board["multiplier"]))
            self._refresh_grid()
        finally:
            self._loading_board = False

    def _collect_board_fields(self):
        if not (0 <= self._current_board < len(self.data["boards"])):
            return
        board = self.data["boards"][self._current_board]
        name = self.board_name_edit.text().strip()
        if name:
            board["name"] = name
        board["multiplier"] = float(self.multiplier_spin.value())
        item = self.board_list.item(self._current_board)
        if item is not None:
            item.setText(f"{board['name']}  (×{board['multiplier']:g})")

    def _on_board_name_changed(self, text: str):
        if self._loading_board:
            return
        if text.strip():
            self._collect_board_fields()

    def _on_multiplier_changed(self, _value):
        if self._loading_board:
            return
        self._collect_board_fields()
        self._refresh_grid()

    def _refresh_grid(self):
        while self.grid.count():
            item = self.grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.cell_buttons = {}
        self.category_buttons = []
        if not (0 <= self._current_board < len(self.data["boards"])):
            return
        board = self.data["boards"][self._current_board]
        for ci in range(BOARD_CATEGORIES):
            category = board["categories"][ci]
            header = QPushButton(category["name"])
            if theme.is_fusion():
                colors = theme.CAT_COLORS or [theme.YELLOW]
                header = _FusionCatButton(
                    category["name"], colors[ci % len(colors)]
                )
            else:
                header = QPushButton(category["name"])
                header.setObjectName("boardHeaderButton")
            header.clicked.connect(
                lambda _=False, c=ci: self._rename_category(c)
            )
            self.grid.addWidget(header, 0, ci)
            self.category_buttons.append(header)
            for qi in range(BOARD_QUESTIONS):
                q = category["questions"][qi]
                value = round(BASE_VALUES[qi] * float(board["multiplier"]))
                snippet = (q.get("question") or "").strip().replace("\n", " ")
                if len(snippet) > 22:
                    snippet = snippet[:21] + "…"
                boost = bool(q.get("boost"))
                tag = ""
                if boost and not theme.is_fusion():
                    tag = "★ "
                type_tag = "" if q.get("type", "text") == "text" else f"\n[{q.get('type')}]"
                cell_text = f"{tag}{value}\n{snippet}{type_tag}"
                if theme.is_fusion():
                    btn = _FusionEditCell(cell_text, boost)
                else:
                    btn = QPushButton(cell_text)
                    if boost:
                        font = btn.font()
                        font.setUnderline(True)
                        btn.setFont(font)
                btn.setObjectName("editCellButton") if theme.is_fusion() else None
                btn.setMinimumHeight(64)
                btn.setProperty("played", False)
                btn.clicked.connect(
                    lambda _=False, c=ci, r=qi: self._edit_question(c, r)
                )
                self.grid.addWidget(btn, qi + 1, ci)
                self.cell_buttons[(ci, qi)] = btn

    def _rename_category(self, ci: int):
        board = self.data["boards"][self._current_board]
        category = board["categories"][ci]
        name, ok = QInputDialog.getText(
            self, "Rename category", "Category name:", text=category["name"]
        )
        if not ok or not name.strip():
            return
        category["name"] = name.strip()
        self._refresh_grid()

    def _edit_question(self, ci: int, qi: int):
        board = self.data["boards"][self._current_board]
        category = board["categories"][ci]
        dlg = QuestionEditorDialog(category["questions"][qi], self.session_dir, self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            category["questions"][qi] = dlg.data
            self._refresh_grid()

    def _on_add_board(self):
        taken = {b["id"] for b in self.data["boards"]}
        board_id = _unique_id(f"board-{len(self.data['boards']) + 1}", taken)
        n = len(self.data["boards"]) + 1
        taken_qids = {
            q["id"]
            for b in self.data["boards"]
            for c in b["categories"]
            for q in c["questions"]
        }
        categories = []
        for ci in range(BOARD_CATEGORIES):
            questions = []
            for qi in range(BOARD_QUESTIONS):
                qid = _unique_id(f"b{n}c{ci + 1}q{qi + 1}", taken_qids)
                taken_qids.add(qid)
                questions.append(
                    {
                        "id": qid,
                        "type": "text",
                        "question": "New question",
                        "answer": "New answer",
                        "boost": False,
                    }
                )
            categories.append({"name": f"Category {ci + 1}", "questions": questions})
        self.data["boards"].append(
            {"id": board_id, "name": f"Board {n}", "multiplier": 1.0, "categories": categories}
        )
        self._refresh_boards_combo(select=len(self.data["boards"]) - 1)
        self._load_board(self._current_board)

    def _on_remove_board(self):
        if len(self.data["boards"]) <= 1:
            QMessageBox.information(
                self, "Cannot remove", "A session needs at least one board."
            )
            return
        row = self.board_list.currentRow()
        if not (0 <= row < len(self.data["boards"])):
            return
        del self.data["boards"][row]
        self._refresh_boards_combo(select=min(row, len(self.data["boards"]) - 1))
        self._load_board(self._current_board)

    # ------------------------------------------------------------------
    # final question tab
    # ------------------------------------------------------------------

    def _build_final_tab(self) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        fj = self.data["final_jeopardy"]
        self.fj_category_edit = QLineEdit(fj.get("category", ""))
        self.fj_category_edit.textChanged.connect(
            lambda t: self.data["final_jeopardy"].__setitem__("category", t)
        )
        form.addRow("Category", self.fj_category_edit)
        self.fj_question_edit = QPlainTextEdit(fj.get("question", ""))
        self.fj_question_edit.setFixedHeight(110)
        self.fj_question_edit.textChanged.connect(
            lambda: self.data["final_jeopardy"].__setitem__(
                "question", self.fj_question_edit.toPlainText()
            )
        )
        form.addRow("Question", self.fj_question_edit)
        self.fj_answer_edit = QPlainTextEdit(fj.get("answer", ""))
        self.fj_answer_edit.setFixedHeight(80)
        self.fj_answer_edit.textChanged.connect(
            lambda: self.data["final_jeopardy"].__setitem__(
                "answer", self.fj_answer_edit.toPlainText()
            )
        )
        form.addRow("Answer", self.fj_answer_edit)
        return page

    # ------------------------------------------------------------------
    # save
    # ------------------------------------------------------------------

    def collect(self) -> dict:
        self._collect_board_fields()
        self.data["name"] = self.name_edit.text().strip()
        self.data["final_jeopardy"]["category"] = self.fj_category_edit.text().strip()
        self.data["final_jeopardy"]["question"] = (
            self.fj_question_edit.toPlainText().strip()
        )
        self.data["final_jeopardy"]["answer"] = self.fj_answer_edit.toPlainText().strip()
        return self.data

    def _missing_media_errors(self) -> list[str]:
        errs = []
        for board in self.data["boards"]:
            for category in board["categories"]:
                for q in category["questions"]:
                    for key in ("image", "video"):
                        rel = q.get(key)
                        if not rel:
                            continue
                        p = (self.session_dir / rel).resolve()
                        try:
                            p.relative_to(self.session_dir.resolve())
                        except ValueError:
                            errs.append(f"{q['id']}: '{key}' leaves the session folder")
                            continue
                        if not p.is_file():
                            errs.append(f"{q['id']}: missing media file {rel}")
        return errs

    def save(self) -> bool:
        data = self.collect()
        errors = validate_session(data)
        if not errors:
            errors = self._missing_media_errors()
        if errors:
            QMessageBox.warning(
                self,
                "Session is not valid yet",
                "\n".join(f"• {e}" for e in errors[:16]),
            )
            return False
        try:
            self.saved_path = write_session_json(self.session_dir, data)
        except SessionError as e:
            QMessageBox.warning(self, "Could not save", str(e))
            return False
        except OSError as e:
            QMessageBox.warning(self, "Could not save", str(e))
            return False
        return True

    def _on_save(self):
        if self.save():
            self.accept()
