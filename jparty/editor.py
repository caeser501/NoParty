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

from PyQt6.QtCore import (
    QObject,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QUrl,
    pyqtSignal,
)
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer, QVideoSink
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
    QSplitter,
    QSplitterHandle,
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
    MAX_DURATION,
    MAX_KEYFRAMES,
    MAX_MULTIPLIER,
    MAX_PIXEL_SIZE,
    MAX_ZOOM,
    QUESTION_TYPES,
    SCHEMA_VERSION,
    SessionError,
    _text_problem,
    validate_session,
    write_session_json,
)


def _finite_number(value) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    try:
        return math.isfinite(float(value))
    except (OverflowError, ValueError):
        return False


def _safe_float(value, default: float = 0.0) -> float:
    if isinstance(value, bool):
        return float(default)
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return float(default)
    return number if math.isfinite(number) else float(default)


def _plain_text_value(value) -> str:
    """Return ``value`` when it is a string, otherwise blank text."""
    return value if isinstance(value, str) else ""


def _clamped_multiplier(value) -> float:
    return max(0.005, min(MAX_MULTIPLIER, _safe_float(value, 1.0)))


def _format_multiplier(value) -> str:
    try:
        return f"{_clamped_multiplier(value):g}"
    except Exception:
        return "1"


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

_PREVIEW_QTYPES = (
    "image",
    "pixel_image",
    "zoom_image",
    "video",
    "image_video_reveal",
    "audio_video_reveal",
)
_VIDEO_PREVIEW_TYPES = ("video", "audio_video_reveal")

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
        self._keyframes: list[dict] = []
        self._video_frame: QPixmap | None = None
        self.setMinimumSize(300, 200)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
        )
        self.setAccessibleName("Effect preview")

    def set_source(self, pixmap: QPixmap | None, message: str = "") -> None:
        self._source = pixmap
        self._message = message or "Choose an image to preview"
        self.update()

    def set_video_frame(self, pixmap: QPixmap | None) -> None:
        self._video_frame = pixmap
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
        keyframes: list[dict] | None = None,
    ) -> None:
        self._qtype = qtype
        self._progress = max(0.0, min(1.0, _safe_float(progress, 0.0)))
        self._pixel_size = max(
            2,
            min(
                MAX_PIXEL_SIZE,
                int(round(_safe_float(pixel_size, 40.0))),
            ),
        )
        self._start_zoom = max(1.0, min(MAX_ZOOM, _safe_float(start_zoom, 6.0)))
        self._end_zoom = max(1.0, min(MAX_ZOOM, _safe_float(end_zoom, 1.0)))
        self._focus_x = max(0.0, min(1.0, _safe_float(focus_x, 0.5)))
        self._focus_y = max(0.0, min(1.0, _safe_float(focus_y, 0.5)))
        if not isinstance(keyframes, (list, tuple)):
            keyframes = ()
        self._keyframes = [dict(k) for k in keyframes if isinstance(k, dict)]
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        content = _paint_preview_card(painter, self)
        if self._qtype in _VIDEO_PREVIEW_TYPES:
            if self._video_frame is None or self._video_frame.isNull():
                painter.setFont(theme.body_font(14))
                painter.setPen(QColor(theme.MUTED))
                painter.drawText(
                    content.toRect(),
                    int(
                        Qt.AlignmentFlag.AlignCenter
                        | Qt.TextFlag.TextWordWrap
                    ),
                    self._message,
                )
                painter.end()
                return
            available = QSize(
                max(1, int(content.width())),
                max(1, int(content.height())),
            )
            target = self._video_frame.size().scaled(
                available, Qt.AspectRatioMode.KeepAspectRatio
            )
            if target.isEmpty():
                painter.end()
                return
            x = content.x() + (content.width() - target.width()) / 2.0
            y = content.y() + (content.height() - target.height()) / 2.0
            painter.drawPixmap(
                QRectF(x, y, target.width(), target.height()),
                self._video_frame,
                QRectF(self._video_frame.rect()),
            )
            painter.end()
            return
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
        if self._qtype in ("image", "image_video_reveal"):
            target = self._source.size().scaled(
                available, Qt.AspectRatioMode.KeepAspectRatio
            )
            if target.isEmpty():
                painter.end()
                return
            x = content.x() + (content.width() - target.width()) / 2.0
            y = content.y() + (content.height() - target.height()) / 2.0
            painter.drawPixmap(
                QRectF(x, y, target.width(), target.height()),
                self._source,
                QRectF(self._source.rect()),
            )
            painter.end()
            return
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
            keyframes=self._keyframes,
        )
        x = content.x() + (content.width() - frame.width()) / 2.0
        y = content.y() + (content.height() - frame.height()) / 2.0
        painter.drawPixmap(int(round(x)), int(round(y)), frame)
        painter.end()


class _ZoomFocusPicker(QWidget):
    """Click/drag map for choosing the selected zoom keyframe's focus point."""

    focusChanged = pyqtSignal(float, float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._source: QPixmap | None = None
        self._focus_x = 0.5
        self._focus_y = 0.5
        self._start_zoom = 6.0
        self._keyframes: list[dict] = []
        self._selected_keyframe = 0
        self._message = "Choose an image in Media & options to place the zoom focus"
        self.setFixedHeight(210)
        self.setMinimumWidth(300)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setAccessibleName("Zoom keyframe focus picker")
        self.setToolTip(
            "Click or drag to choose the selected keyframe's focus. "
            "Arrow keys nudge the focus point."
        )

    def set_source(self, pixmap: QPixmap | None, message: str = "") -> None:
        self._source = pixmap
        if pixmap is None or pixmap.isNull():
            self._message = (
                message
                or "Choose an image in Media & options to place the zoom focus"
            )
        self.update()

    def set_state(
        self,
        focus_x: float,
        focus_y: float,
        start_zoom: float,
        keyframes: list[dict] | None = None,
        selected_index: int = 0,
    ) -> None:
        self._focus_x = max(0.0, min(1.0, _safe_float(focus_x, 0.5)))
        self._focus_y = max(0.0, min(1.0, _safe_float(focus_y, 0.5)))
        self._start_zoom = max(1.0, min(MAX_ZOOM, _safe_float(start_zoom, 6.0)))
        if not isinstance(keyframes, (list, tuple)):
            keyframes = ()
        self._keyframes = [dict(k) for k in keyframes if isinstance(k, dict)]
        self._selected_keyframe = int(_safe_float(selected_index, 0.0))
        self._path_cache_key = None
        self._path_cache_points = []
        self.update()

    @staticmethod
    def _clamped_center(
        zoom: float,
        focus_x: float,
        focus_y: float,
        iw: float,
        ih: float,
    ) -> tuple[float, float]:
        zoom = max(1.0, min(MAX_ZOOM, _safe_float(zoom, 1.0)))
        sw = max(1.0, min(iw, iw / zoom))
        sh = max(1.0, min(ih, ih / zoom))
        fx = max(0.0, min(1.0, _safe_float(focus_x, 0.5)))
        fy = max(0.0, min(1.0, _safe_float(focus_y, 0.5)))
        cx = min(max(fx * iw, sw / 2.0), iw - sw / 2.0)
        cy = min(max(fy * ih, sh / 2.0), ih - sh / 2.0)
        return cx, cy

    @classmethod
    def _frame_center(cls, frame: dict, iw: float, ih: float) -> tuple[float, float]:
        return cls._clamped_center(
            _safe_float(frame.get("zoom"), 1.0),
            _safe_float(frame.get("focus_x"), 0.5),
            _safe_float(frame.get("focus_y"), 0.5),
            iw,
            ih,
        )

    def _path_source_points(self, iw: float, ih: float) -> list[tuple[float, float]]:
        if not self._keyframes:
            return []
        if len(self._keyframes) == 1:
            return [self._frame_center(self._keyframes[0], iw, ih)]
        cache_key = (iw, ih, len(self._keyframes))
        if cache_key == getattr(self, "_path_cache_key", None):
            return list(self._path_cache_points)
        points: list[tuple[float, float]] = []
        steps = 12
        for segment_index, (start, end) in enumerate(
            zip(self._keyframes, self._keyframes[1:])
        ):
            a_zoom = _safe_float(start.get("zoom"), 1.0)
            b_zoom = _safe_float(end.get("zoom"), 1.0)
            a_fx = _safe_float(start.get("focus_x"), 0.5)
            b_fx = _safe_float(end.get("focus_x"), 0.5)
            a_fy = _safe_float(start.get("focus_y"), 0.5)
            b_fy = _safe_float(end.get("focus_y"), 0.5)
            easing = str(start.get("easing", "ease"))
            for step in range(steps + 1):
                if segment_index > 0 and step == 0:
                    continue
                u = step / steps
                if easing != "linear":
                    u = u * u * (3.0 - 2.0 * u)
                zoom = a_zoom + (b_zoom - a_zoom) * u
                focus_x = a_fx + (b_fx - a_fx) * u
                focus_y = a_fy + (b_fy - a_fy) * u
                points.append(
                    self._clamped_center(zoom, focus_x, focus_y, iw, ih)
                )
        self._path_cache_key = cache_key
        self._path_cache_points = list(points)
        return points

    def set_focus(self, focus_x: float, focus_y: float, emit: bool = True) -> None:
        fx = max(0.0, min(1.0, _safe_float(focus_x, 0.5)))
        fy = max(0.0, min(1.0, _safe_float(focus_y, 0.5)))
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
        focus_color = theme.BLUE if theme.is_fusion() else theme.ACCENT
        if image_rect.isEmpty():
            painter.setFont(theme.body_font(12))
            painter.setPen(QColor(theme.MUTED))
            painter.drawText(
                _preview_content_rect(self).toRect(),
                int(Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap),
                self._message,
            )
            if self.hasFocus():
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.setPen(QPen(QColor(focus_color), 3.0))
                painter.drawRoundedRect(
                    QRectF(self.rect()).adjusted(2.5, 2.5, -2.5, -2.5),
                    6.0,
                    6.0,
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
        def map_point(point: tuple[float, float]) -> QPointF:
            return QPointF(
                image_rect.x() + (point[0] / iw) * image_rect.width(),
                image_rect.y() + (point[1] / ih) * image_rect.height(),
            )

        marker_points: list[QPointF] = []
        if self._keyframes:
            for frame in self._keyframes:
                marker_points.append(map_point(self._frame_center(frame, iw, ih)))
            path_points = [
                map_point(point)
                for point in self._path_source_points(iw, ih)
            ]
        else:
            path_points = [map_point((cx, cy))]
        if len(path_points) >= 2:
            path = QPainterPath(path_points[0])
            for point in path_points[1:]:
                path.lineTo(point)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            under = QPen(QColor(theme.INK), 4.0)
            under.setCapStyle(Qt.PenCapStyle.RoundCap)
            under.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(under)
            painter.drawPath(path)
            over_color = theme.YELLOW if theme.is_fusion() else theme.ACCENT
            over = QPen(QColor(over_color), 2.0)
            over.setCapStyle(Qt.PenCapStyle.RoundCap)
            over.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(over)
            painter.drawPath(path)
        for index, point in enumerate(marker_points):
            if index == self._selected_keyframe:
                continue
            painter.setBrush(
                QColor(theme.CREAM if theme.is_fusion() else theme.PANEL)
            )
            painter.setPen(QPen(QColor(theme.INK), 2.0))
            painter.drawEllipse(point, 4.0, 4.0)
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
        if self.hasFocus():
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(focus_color), 3.0))
            painter.drawRoundedRect(
                QRectF(self.rect()).adjusted(2.5, 2.5, -2.5, -2.5),
                6.0,
                6.0,
            )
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


class _ZoomKeyframeTimeline(QWidget):
    """Timeline strip with selectable, draggable zoom keyframe markers."""

    keyframeSelected = pyqtSignal(int)
    keyframeMoved = pyqtSignal(int, float)
    keyframeDeleteRequested = pyqtSignal()
    playheadScrubbed = pyqtSignal(float)
    keyframeAddRequested = pyqtSignal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._keyframes: list[dict] = []
        self._selected = 0
        self._progress = 0.0
        self._drag_index: int | None = None
        self._drag_offset = 0.0
        self._scrub_playhead = False
        self.setFixedHeight(40)
        self.setMinimumWidth(300)
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Keyframe timeline")
        self.setToolTip(
            "Click a marker to select and jump to a keyframe; drag a marker to "
            "move its time. Click or drag empty space to scrub. Double-click "
            "empty space to add a keyframe. Left/Right nudge by 0.5%; "
            "Up/Down or PageUp/PageDown select; Home/End jump to first/last; "
            "Delete removes."
        )

    def set_state(
        self, keyframes: list[dict], selected: int, progress: float | None = None
    ) -> None:
        if not isinstance(keyframes, (list, tuple)):
            keyframes = ()
        self._keyframes = [dict(k) for k in keyframes if isinstance(k, dict)]
        if self._keyframes:
            self._selected = max(
                0,
                min(
                    len(self._keyframes) - 1,
                    int(_safe_float(selected, 0.0)),
                ),
            )
        else:
            self._selected = 0
        if progress is not None:
            self._progress = max(0.0, min(1.0, _safe_float(progress, 0.0)))
        self.update()

    def set_progress(self, progress: float) -> None:
        value = max(0.0, min(1.0, _safe_float(progress, 0.0)))
        if value != self._progress:
            self._progress = value
            self.update()

    def _track_rect(self) -> QRectF:
        rect = QRectF(self.rect())
        if theme.is_fusion():
            rect = rect.adjusted(2, 2, -2, -2)
        else:
            rect = rect.adjusted(1, 1, -1, -1)
        return rect.adjusted(14, 0, -14, 0)

    def _marker_x(self, index: int) -> float:
        track = self._track_rect()
        if not self._keyframes or not (0 <= index < len(self._keyframes)):
            return track.left()
        percent = max(
            0.0,
            min(
                100.0,
                _safe_float(self._keyframes[index].get("percent"), 0.0),
            ),
        )
        return track.left() + (percent / 100.0) * max(1.0, track.width())

    def _hit_index(self, x: float, radius: float = 12.0) -> int | None:
        nearest: int | None = None
        nearest_dist = radius
        for index in range(len(self._keyframes)):
            dist = abs(self._marker_x(index) - x)
            if dist <= nearest_dist:
                nearest = index
                nearest_dist = dist
        return nearest

    def _marker_style_metrics(
        self, index: int, positions: list[float]
    ) -> tuple[float, float]:
        selected = index == self._selected
        base_radius = 7.0 if selected else 5.0
        radius = base_radius
        x = positions[index]
        nearest = None
        if index > 0:
            nearest = abs(x - positions[index - 1])
        if index + 1 < len(positions):
            right = abs(positions[index + 1] - x)
            nearest = right if nearest is None else min(nearest, right)
        if nearest is not None:
            budget = max(0.08, nearest * 0.42)
            radius = min(base_radius, budget / 1.75)
            if radius >= 4.0 / 3.0:
                radius = min(base_radius, budget - 1.0)
            radius = max(0.04, radius)
        return radius, max(0.1, min(2.0, radius * 1.5))

    def _fraction_at(self, x: float) -> float:
        track = self._track_rect()
        fraction = (float(x) - track.left()) / max(1.0, track.width())
        return max(0.0, min(1.0, fraction))

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        bg = theme.CREAM if theme.is_fusion() else theme.PANEL
        edge = theme.INK if theme.is_fusion() else theme.BORDER
        painter.setBrush(QColor(bg))
        painter.setPen(QPen(QColor(edge), 2.0 if theme.is_fusion() else 1.0))
        if theme.is_fusion():
            painter.drawRect(rect)
        else:
            painter.drawRoundedRect(rect, 6.0, 6.0)
        track = self._track_rect()
        cy = rect.center().y()
        hold_color = QColor(theme.MUTED)
        hold_color.setAlpha(120)
        hold_pen = QPen(hold_color, 2.0)
        hold_pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(hold_pen)
        painter.drawLine(
            QPointF(track.left(), cy), QPointF(track.right(), cy)
        )
        if self._keyframes:
            first_x = self._marker_x(0)
            last_x = self._marker_x(len(self._keyframes) - 1)
            painter.setPen(QPen(QColor(theme.MUTED), 2.0))
            painter.drawLine(QPointF(first_x, cy), QPointF(last_x, cy))
            needle_x = track.left() + max(
                0.0, min(1.0, self._progress)
            ) * max(1.0, track.width())
            needle_color = theme.BLUE if theme.is_fusion() else theme.ACCENT
            painter.setPen(QPen(QColor(needle_color), 2.0))
            painter.drawLine(
                QPointF(needle_x, rect.top() + 3),
                QPointF(needle_x, rect.bottom() - 3),
            )
            triangle = QPainterPath(QPointF(needle_x - 5.0, rect.top() + 2))
            triangle.lineTo(needle_x + 5.0, rect.top() + 2)
            triangle.lineTo(needle_x, rect.top() + 9.0)
            triangle.closeSubpath()
            painter.setBrush(QColor(needle_color))
            painter.setPen(QPen(QColor(theme.INK), 1.2))
            painter.drawPath(triangle)
        positions = [
            self._marker_x(index) for index in range(len(self._keyframes))
        ]
        for index, frame in enumerate(self._keyframes):
            x = positions[index]
            selected = index == self._selected
            radius, pen_width = self._marker_style_metrics(index, positions)
            path = QPainterPath(QPointF(x, cy - radius))
            path.lineTo(x + radius, cy)
            path.lineTo(x, cy + radius)
            path.lineTo(x - radius, cy)
            path.closeSubpath()
            if selected:
                fill = theme.YELLOW if theme.is_fusion() else theme.ACCENT
            else:
                fill = theme.CREAM if theme.is_fusion() else theme.PANEL
            painter.setBrush(QColor(fill))
            painter.setPen(QPen(QColor(theme.INK), pen_width))
            painter.drawPath(path)
        if self.hasFocus():
            focus_color = theme.BLUE if theme.is_fusion() else theme.ACCENT
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(focus_color), 3.0))
            painter.drawRoundedRect(
                QRectF(self.rect()).adjusted(2.5, 2.5, -2.5, -2.5),
                5.0,
                5.0,
            )
        painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            x = event.position().x()
            hit = self._hit_index(x)
            if hit is not None:
                self._selected = hit
                self._drag_index = hit
                self._drag_offset = x - self._marker_x(hit)
                self._scrub_playhead = False
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                self.update()
                self.keyframeSelected.emit(hit)
                event.accept()
                return
            track = self._track_rect()
            if track.left() - 8 <= x <= track.right() + 8 and self._keyframes:
                self._drag_index = None
                self._scrub_playhead = True
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                self.playheadScrubbed.emit(self._fraction_at(x))
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            if self._drag_index is not None:
                percent = 100.0 * self._fraction_at(
                    event.position().x() - self._drag_offset
                )
                self.keyframeMoved.emit(self._drag_index, percent)
                event.accept()
                return
            if self._scrub_playhead:
                self.playheadScrubbed.emit(
                    self._fraction_at(event.position().x())
                )
                event.accept()
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_index = None
            self._drag_offset = 0.0
            self._scrub_playhead = False
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self._keyframes
            and self._hit_index(event.position().x()) is None
        ):
            track = self._track_rect()
            if track.left() - 8 <= event.position().x() <= track.right() + 8:
                self._drag_index = None
                self._drag_offset = 0.0
                self._scrub_playhead = False
                self.setFocus(Qt.FocusReason.MouseFocusReason)
                self.keyframeAddRequested.emit(
                    self._fraction_at(event.position().x())
                )
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event):
        if self._keyframes:
            key = event.key()
            if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
                delta = -0.5 if key == Qt.Key.Key_Left else 0.5
                current = float(self._keyframes[self._selected]["percent"])
                self.keyframeMoved.emit(self._selected, current + delta)
                event.accept()
                return
            if key in (
                Qt.Key.Key_Up,
                Qt.Key.Key_Down,
                Qt.Key.Key_PageUp,
                Qt.Key.Key_PageDown,
            ):
                step = -1 if key in (Qt.Key.Key_Up, Qt.Key.Key_PageUp) else 1
                self._selected = (self._selected + step) % len(self._keyframes)
                self.update()
                self.keyframeSelected.emit(self._selected)
                event.accept()
                return
            if key == Qt.Key.Key_Home:
                self._selected = 0
                self.update()
                self.keyframeSelected.emit(0)
                event.accept()
                return
            if key == Qt.Key.Key_End:
                self._selected = len(self._keyframes) - 1
                self.update()
                self.keyframeSelected.emit(self._selected)
                event.accept()
                return
            if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                self.keyframeDeleteRequested.emit()
                event.accept()
                return
        super().keyPressEvent(event)


class _VideoPreviewController(QObject):
    """Small QMediaPlayer wrapper that exposes decoded frames as pixmaps."""

    frameReady = pyqtSignal(object)
    durationChanged = pyqtSignal(int)
    positionChanged = pyqtSignal(int)
    playingChanged = pyqtSignal(bool)
    finished = pyqtSignal()
    errorChanged = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.player.setAudioOutput(self.audio)
        self.sink = QVideoSink(self)
        self.player.setVideoSink(self.sink)
        self.sink.videoFrameChanged.connect(self._on_frame)
        self.player.durationChanged.connect(
            lambda ms: self.durationChanged.emit(int(ms))
        )
        self.player.positionChanged.connect(
            lambda ms: self.positionChanged.emit(int(ms))
        )
        self.player.playbackStateChanged.connect(self._on_state)
        self.player.mediaStatusChanged.connect(self._on_status)
        self.player.errorOccurred.connect(self._on_error)
        self._path_key: str | None = None
        self._seek_timer = QTimer(self)
        self._seek_timer.setSingleShot(True)
        self._seek_timer.timeout.connect(self._flush_seek)
        self._pending_seek_ms: int | None = None
        self._last_seek = 0.0
        self._prime_on_frame = False

    def load(self, path) -> None:
        self.player.stop()
        self._seek_timer.stop()
        self._pending_seek_ms = None
        self._last_seek = 0.0
        self._path_key = str(path)
        self.player.setSource(QUrl.fromLocalFile(str(path)))
        # Preroll muted so a paused preview has a real frame to show and
        # paused seeks work on native backends that only decode after play.
        self._prime_on_frame = True
        self.audio.setVolume(0.0)
        self.player.play()

    def clear(self) -> None:
        self._seek_timer.stop()
        self._pending_seek_ms = None
        self._last_seek = 0.0
        self._prime_on_frame = False
        self.player.stop()
        self.player.setSource(QUrl())
        self.audio.setVolume(1.0)
        self._path_key = None

    def play(self) -> None:
        if self._pending_seek_ms is not None:
            self._flush_seek()
        self._prime_on_frame = False
        self.audio.setVolume(1.0)
        if (
            self.player.playbackState()
            != QMediaPlayer.PlaybackState.PlayingState
        ):
            self.player.play()

    def pause(self) -> None:
        if self._prime_on_frame:
            # Let the muted first frame arrive, then pause and restore volume.
            return
        self.audio.setVolume(1.0)
        if (
            self.player.playbackState()
            == QMediaPlayer.PlaybackState.PlayingState
        ):
            self.player.pause()

    def _flush_seek(self) -> None:
        self._seek_timer.stop()
        if self._pending_seek_ms is None:
            return
        target = self._pending_seek_ms
        self._pending_seek_ms = None
        self.player.setPosition(max(0, int(target)))
        self._last_seek = time.monotonic()

    def seek(self, ms: int) -> None:
        target = max(0, int(ms))
        if self._prime_on_frame:
            self._pending_seek_ms = target
            return
        now = time.monotonic()
        if self._last_seek == 0.0 or now - self._last_seek >= 0.04:
            self._pending_seek_ms = target
            self._flush_seek()
            return
        self._pending_seek_ms = target
        if not self._seek_timer.isActive():
            delay = max(1, int((0.04 - (now - self._last_seek)) * 1000))
            self._seek_timer.start(delay)

    def _on_frame(self, frame) -> None:
        try:
            if frame is None or not frame.isValid():
                return
            image = frame.toImage()
            if image.isNull():
                return
            if not (self._prime_on_frame and self._pending_seek_ms is not None):
                self.frameReady.emit(QPixmap.fromImage(image))
        except Exception:
            pass
        if self._prime_on_frame:
            self._prime_on_frame = False
            self.player.pause()
            self.audio.setVolume(1.0)
            if self._pending_seek_ms is not None:
                self._flush_seek()

    def _on_state(self, state) -> None:
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        if playing and self._prime_on_frame:
            return
        self.playingChanged.emit(playing)

    def _on_status(self, status) -> None:
        if status == QMediaPlayer.MediaStatus.EndOfMedia:
            self._prime_on_frame = False
            self.audio.setVolume(1.0)
            self._seek_timer.stop()
            self._pending_seek_ms = None
            self.finished.emit()

    def _on_error(self, *_args) -> None:
        self._prime_on_frame = False
        self.audio.setVolume(1.0)
        self._seek_timer.stop()
        self._pending_seek_ms = None
        self.errorChanged.emit("Video unavailable")


class _FullscreenPreviewStage(QWidget):
    """Paints media at the player display's final 16:9 stage geometry."""

    def __init__(
        self,
        *,
        mode: str,
        qtype: str,
        source: QPixmap | None = None,
        pixel_size: int = 40,
        start_zoom: float = 6.0,
        end_zoom: float = 1.0,
        focus_x: float = 0.5,
        focus_y: float = 0.5,
        keyframes: list[dict] | None = None,
        video_path: Path | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.mode = mode
        self.qtype = qtype
        self.source = source
        self.pixel_size = int(pixel_size)
        self.start_zoom = float(start_zoom)
        self.end_zoom = float(end_zoom)
        self.focus_x = float(focus_x)
        self.focus_y = float(focus_y)
        self.keyframes = [dict(k) for k in (keyframes or [])]
        self.progress = 0.0
        self._video_frame: QPixmap | None = None
        self._message = "Loading video..."
        self.video_controller: _VideoPreviewController | None = None
        if mode == "video" and video_path is not None:
            self.video_controller = _VideoPreviewController(self)
            self.video_controller.frameReady.connect(self._on_video_frame)
            self.video_controller.errorChanged.connect(self._on_video_error)
            self.video_controller.load(video_path)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def set_progress(self, progress: float) -> None:
        self.progress = max(0.0, min(1.0, float(progress)))
        self.update()

    def _on_video_frame(self, pixmap) -> None:
        self._video_frame = pixmap
        self.update()

    def _on_video_error(self, message: str) -> None:
        self._video_frame = None
        self._message = message or "Video unavailable"
        self.update()

    def _stage_rect(self) -> QRectF:
        width = max(1, self.width())
        height = max(1, self.height())
        scale = min(width / 1920.0, height / 1080.0)
        w = 1920.0 * scale
        h = 1080.0 * scale
        return QRectF((width - w) / 2.0, (height - h) / 2.0, w, h)

    def paintEvent(self, event):
        theme.paint_page_background(self)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        stage = self._stage_rect()
        if stage.isEmpty():
            painter.end()
            return
        s = stage.width() / 1920.0
        card = QRectF(
            stage.x() + 48.0 * s,
            stage.y() + 132.0 * s,
            1824.0 * s,
            716.0 * s,
        )
        if theme.is_fusion():
            theme.hard_shadow_draw(
                painter,
                card,
                theme.YELLOW,
                offset=max(2, int(round(10 * s))),
                border=max(2, int(round(4 * s))),
            )
        else:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            radius = max(8.0, card.height() * 0.14)
            painter.setBrush(QColor(theme.CARD_TOP))
            painter.setPen(QPen(QColor(255, 255, 255, 70), 1.5))
            painter.drawRoundedRect(card, radius, radius)
            painter.restore()
        media = QRectF(
            stage.x() + 82.0 * s,
            stage.y() + 162.0 * s,
            1756.0 * s,
            656.0 * s,
        )
        painter.save()
        painter.setClipRect(media)
        if self.mode == "video":
            if self._video_frame is not None and not self._video_frame.isNull():
                target = self._video_frame.size().scaled(
                    media.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio
                )
                x = media.x() + (media.width() - target.width()) / 2.0
                y = media.y() + (media.height() - target.height()) / 2.0
                painter.drawPixmap(
                    QRectF(x, y, target.width(), target.height()),
                    self._video_frame,
                    QRectF(self._video_frame.rect()),
                )
            else:
                painter.setFont(theme.display_font(max(16, int(48 * s))))
                painter.setPen(QColor(theme.INK))
                painter.drawText(
                    media.toRect(),
                    int(Qt.AlignmentFlag.AlignCenter),
                    self._message,
                )
        elif self.source is not None and not self.source.isNull():
            target = self.source.size().scaled(
                media.size().toSize(), Qt.AspectRatioMode.KeepAspectRatio
            )
            if not target.isEmpty():
                x = media.x() + (media.width() - target.width()) / 2.0
                y = media.y() + (media.height() - target.height()) / 2.0
                if self.mode == "effect":
                    from jparty.media import render_effect_frame

                    frame = render_effect_frame(
                        self.source,
                        target,
                        self.qtype,
                        self.progress,
                        pixel_size=self.pixel_size,
                        start_zoom=self.start_zoom,
                        end_zoom=self.end_zoom,
                        focus_x=self.focus_x,
                        focus_y=self.focus_y,
                        keyframes=self.keyframes,
                    )
                    painter.drawPixmap(int(round(x)), int(round(y)), frame)
                else:
                    painter.drawPixmap(
                        QRectF(x, y, target.width(), target.height()),
                        self.source,
                        QRectF(self.source.rect()),
                    )
        painter.restore()
        painter.end()


class _FullscreenPreviewDialog(QDialog):
    """Fullscreen in-game media preview with transport controls."""

    closed = pyqtSignal()

    def __init__(
        self,
        *,
        mode: str,
        qtype: str,
        source: QPixmap | None = None,
        duration: float = 5.0,
        pixel_size: int = 40,
        start_zoom: float = 6.0,
        end_zoom: float = 1.0,
        focus_x: float = 0.5,
        focus_y: float = 0.5,
        keyframes: list[dict] | None = None,
        video_path: Path | None = None,
        initial_progress: float = 0.0,
        initial_position_ms: int = 0,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("In-game preview")
        # Borderless topmost fullscreen covers the Windows taskbar; a plain
        # parented QDialog keeps dialog/non-client flags and can sit under it.
        self.setWindowFlags(
            Qt.WindowType.Window
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.mode = mode
        self.qtype = qtype
        self.duration = max(0.01, float(duration)) if mode != "video" else 0.01
        self.progress = max(0.0, min(1.0, float(initial_progress)))
        self._duration_ms = (
            int(round(self.duration * 1000.0)) if mode != "video" else 0
        )
        self._position_ms = max(0, int(initial_position_ms))
        self._pending_seek_ms = (
            self._position_ms if mode == "video" else None
        )
        self._syncing_slider = False
        self._last_tick = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)
        self.stage = _FullscreenPreviewStage(
            mode=mode,
            qtype=qtype,
            source=source,
            pixel_size=pixel_size,
            start_zoom=start_zoom,
            end_zoom=end_zoom,
            focus_x=focus_x,
            focus_y=focus_y,
            keyframes=keyframes,
            video_path=video_path,
            parent=self,
        )
        self.stage.set_progress(self.progress)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.stage)
        self.controls = QFrame(self.stage)
        self.controls.setObjectName("fullscreenControls")
        button_focus = "#2196F3"
        slider_focus = theme.BLUE if theme.is_fusion() else theme.ACCENT
        self.controls.setStyleSheet(
            "QFrame#fullscreenControls { background: rgba(16, 16, 20, 232);"
            " border: 2px solid #FFFBF0; border-radius: 8px; }"
            "QPushButton { background: #FFFBF0; color: #101014;"
            " border: 2px solid #101014; padding: 5px 10px;"
            " font-weight: 700; }"
            "QPushButton:hover { background: #FFD23F; }"
            f"QPushButton:focus {{ border: 2px solid {button_focus}; }}"
            "QLabel { color: #FFFBF0; font-weight: 700; }"
            "QSlider { min-height: 24px; border: 2px solid transparent;"
            " border-radius: 4px; }"
            f"QSlider:focus {{ border-color: {slider_focus}; }}"
            "QSlider::groove:horizontal { height: 8px; background: #FFFBF0;"
            " border: 2px solid #101014; }"
            "QSlider::sub-page:horizontal { background: #FFD23F;"
            " border: 2px solid #101014; margin: -2px; }"
            "QSlider::handle:horizontal { width: 16px; background: #FFFBF0;"
            " border: 2px solid #101014; margin: -7px 0; }"
        )
        bar = QHBoxLayout(self.controls)
        bar.setContentsMargins(12, 8, 12, 8)
        bar.setSpacing(8)
        self.play_btn = QPushButton("Play")
        self.play_btn.setIcon(get_icon("play", "#101014"))
        self.play_btn.setIconSize(QSize(14, 14))
        self.play_btn.setMinimumHeight(34)
        self.play_btn.clicked.connect(self._toggle_play)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(0, 1000)
        self.slider.setValue(int(round(self.progress * 1000)))
        self.slider.setAccessibleName("Fullscreen preview position")
        self.slider.valueChanged.connect(self._on_slider_changed)
        self.time_label = QLabel("")
        self.time_label.setMinimumWidth(128)
        self.time_label.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.exit_btn = QPushButton()
        self.exit_btn.setIcon(get_icon("exit_fullscreen", "#101014"))
        self.exit_btn.setIconSize(QSize(14, 14))
        self.exit_btn.setMinimumHeight(34)
        self.exit_btn.setFixedWidth(38)
        self.exit_btn.setToolTip("Exit fullscreen")
        self.exit_btn.setAccessibleName("Exit fullscreen preview")
        self.exit_btn.clicked.connect(self.close)
        bar.addWidget(self.play_btn)
        bar.addWidget(self.slider, 1)
        bar.addWidget(self.time_label)
        bar.addWidget(self.exit_btn)
        if mode == "video":
            controller = self.stage.video_controller
            if controller is not None:
                controller.durationChanged.connect(self._on_video_duration)
                controller.positionChanged.connect(self._on_video_position)
                controller.playingChanged.connect(self._on_video_playing)
                controller.finished.connect(self._on_video_finished)
        self._update_time_label()
        self._update_play_button()

    def showEvent(self, event):
        super().showEvent(event)
        self.stage.setFocus()
        self._position_controls()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_controls()

    def _position_controls(self) -> None:
        width = max(1, self.stage.width())
        height = max(1, self.stage.height())
        scale = min(width / 1920.0, height / 1080.0)
        bar_w = min(max(360, int(round(1240 * scale))), max(240, width - 24))
        bar_h = max(54, int(round(64 * scale)))
        self.controls.setFixedHeight(bar_h)
        x = (width - bar_w) // 2
        y = height - bar_h - max(12, int(round(24 * scale)))
        self.controls.setGeometry(x, y, bar_w, bar_h)
        self.controls.raise_()

    def _duration_seconds(self) -> float:
        if self.mode == "video":
            return max(0.01, self._duration_ms / 1000.0)
        return max(0.01, self.duration)

    def _update_time_label(self) -> None:
        if self.mode == "video":
            elapsed = self._position_ms / 1000.0
            total = self._duration_ms / 1000.0
        else:
            elapsed = self.progress * self._duration_seconds()
            total = self._duration_seconds()
        self.time_label.setText(f"{elapsed:.2f} / {total:.2f} s")

    def _sync_slider(self) -> None:
        self._syncing_slider = True
        self.slider.setValue(int(round(self.progress * 1000)))
        self._syncing_slider = False

    def _update_play_button(self) -> None:
        if self.mode == "video":
            controller = self.stage.video_controller
            playing = bool(
                controller is not None
                and controller.player.playbackState()
                == QMediaPlayer.PlaybackState.PlayingState
            )
            at_end = (
                self._duration_ms > 0
                and self._position_ms >= self._duration_ms - 40
            )
        else:
            playing = self._timer.isActive()
            at_end = self.progress >= 0.999
        if playing:
            text, icon, tip = "Pause", "pause", "Pause preview"
        elif at_end:
            text, icon, tip = "Replay", "replay", "Replay preview"
        else:
            text, icon, tip = "Play", "play", "Play preview"
        if self.play_btn.text() != text:
            self.play_btn.setText(text)
            self.play_btn.setIcon(get_icon(icon, "#101014"))
        self.play_btn.setToolTip(tip)
        self.play_btn.setAccessibleName(tip)

    def _pause(self) -> None:
        self._timer.stop()
        if self.mode == "video":
            controller = self.stage.video_controller
            if controller is not None:
                controller.pause()
        self._update_play_button()

    def _set_progress(self, progress: float, *, seek: bool = True) -> None:
        self.progress = max(0.0, min(1.0, float(progress)))
        self.stage.set_progress(self.progress)
        self._sync_slider()
        if self.mode == "video":
            if seek and self._duration_ms > 0:
                self._position_ms = int(
                    round(self.progress * self._duration_ms)
                )
                controller = self.stage.video_controller
                if controller is not None:
                    controller.seek(self._position_ms)
        self._update_time_label()
        self._update_play_button()

    def _tick(self) -> None:
        now = time.monotonic()
        dt = max(0.0, now - self._last_tick)
        self._last_tick = now
        nxt = self.progress + dt / self._duration_seconds()
        if nxt >= 1.0:
            self._timer.stop()
            self._set_progress(1.0)
        else:
            self._set_progress(nxt, seek=False)

    def _toggle_play(self) -> None:
        if self.mode == "video":
            controller = self.stage.video_controller
            if controller is None:
                return
            if (
                controller.player.playbackState()
                == QMediaPlayer.PlaybackState.PlayingState
            ):
                controller.pause()
                return
            if (
                self._duration_ms > 0
                and self._position_ms >= self._duration_ms - 40
            ):
                self._set_progress(0.0)
            controller.play()
            return
        if self._timer.isActive():
            self._pause()
            return
        if self.progress >= 0.999:
            self._set_progress(0.0, seek=False)
        self._last_tick = time.monotonic()
        self._timer.start()
        self._update_play_button()

    def _on_slider_changed(self, value: int) -> None:
        if self._syncing_slider:
            return
        self._pause()
        self._set_progress(value / 1000.0)

    def _on_video_duration(self, ms: int) -> None:
        self._duration_ms = max(0, int(ms))
        if self._pending_seek_ms is not None and self._duration_ms > 0:
            seek_ms = max(
                0, min(self._duration_ms, self._pending_seek_ms)
            )
            self._pending_seek_ms = None
            self._position_ms = seek_ms
            controller = self.stage.video_controller
            if controller is not None:
                controller.seek(seek_ms)
        if self._duration_ms > 0:
            self.progress = max(
                0.0, min(1.0, self._position_ms / self._duration_ms)
            )
            self.stage.set_progress(self.progress)
            self._sync_slider()
        self._update_time_label()
        self._update_play_button()

    def _on_video_position(self, ms: int) -> None:
        self._position_ms = max(0, int(ms))
        if self._duration_ms > 0:
            self.progress = max(
                0.0, min(1.0, self._position_ms / self._duration_ms)
            )
        self.stage.set_progress(self.progress)
        self._sync_slider()
        self._update_time_label()
        self._update_play_button()

    def _on_video_playing(self, _playing: bool) -> None:
        self._update_play_button()

    def _on_video_finished(self) -> None:
        self.progress = 1.0
        self._position_ms = self._duration_ms
        self._set_progress(1.0, seek=False)
        self._update_play_button()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        self._timer.stop()
        self.closed.emit()
        if self.stage.video_controller is not None:
            self.stage.video_controller.clear()
        super().closeEvent(event)


class _EditorSplitterHandle(QSplitterHandle):
    def paintEvent(self, event):
        painter = QPainter(self)
        rect = self.rect()
        painter.fillRect(rect, QColor(theme.PAPER))
        line_color = QColor(theme.INK) if theme.is_fusion() else QColor(theme.MUTED)
        x = rect.center().x()
        painter.setPen(QPen(line_color, 2.0 if theme.is_fusion() else 1.5))
        painter.drawLine(x, rect.top() + 10, x, rect.bottom() - 10)
        for offset in (-14, 0, 14):
            y = rect.center().y() + offset
            painter.drawLine(x - 3, y, x + 3, y)
        painter.end()


class _EditorSplitter(QSplitter):
    def createHandle(self):
        return _EditorSplitterHandle(self.orientation(), self)


class QuestionEditorDialog(QDialog):
    """Edit one question's JSON dict."""

    def __init__(self, data: dict, session_dir, parent=None):
        super().__init__(parent)
        self.session_dir = Path(session_dir)
        self.data = copy.deepcopy(data)
        self._keyframes = self._initial_keyframes()
        self._selected_keyframe = 0
        self._pixel_keyframes = self._initial_pixel_keyframes()
        self._selected_pixel_keyframe = 0
        self._syncing_keyframes = False
        self.focus_x = float(self._keyframes[0]["focus_x"])
        self.focus_y = float(self._keyframes[0]["focus_y"])
        self.setWindowTitle(f"Edit question - {self.data.get('id', '')}")
        self.setMinimumWidth(620)

        root = QVBoxLayout(self)
        self._splitter_sized = False
        self.left_panel = QWidget(self)
        left = QVBoxLayout(self.left_panel)
        left.setContentsMargins(0, 0, 0, 0)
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

        self.language_tabs = QTabWidget()
        self.language_tabs.setObjectName("questionLanguageTabs")
        translations = self.data.get("translations")
        if not isinstance(translations, dict):
            translations = {}
        german = translations.get("de")
        if not isinstance(german, dict):
            german = {}
        english_page = QWidget()
        english_lay = QVBoxLayout(english_page)
        english_lay.setContentsMargins(0, 4, 0, 0)
        english_lay.setSpacing(4)
        english_lay.addWidget(QLabel("Question"))
        self.question_edit = QPlainTextEdit(
            _plain_text_value(self.data.get("question"))
        )
        self.question_edit.setAccessibleName("English question")
        self.question_edit.setFixedHeight(76)
        english_lay.addWidget(self.question_edit)
        english_lay.addWidget(QLabel("Answer"))
        self.answer_edit = QPlainTextEdit(
            _plain_text_value(self.data.get("answer"))
        )
        self.answer_edit.setAccessibleName("English answer")
        self.answer_edit.setFixedHeight(54)
        english_lay.addWidget(self.answer_edit)
        english_lay.addStretch(1)
        self.language_tabs.addTab(english_page, "English")
        german_page = QWidget()
        german_lay = QVBoxLayout(german_page)
        german_lay.setContentsMargins(0, 4, 0, 0)
        german_lay.setSpacing(4)
        german_lay.addWidget(QLabel("Question"))
        self.question_edit_de = QPlainTextEdit(
            _plain_text_value(german.get("question"))
        )
        self.question_edit_de.setAccessibleName("German question")
        self.question_edit_de.setFixedHeight(76)
        german_lay.addWidget(self.question_edit_de)
        german_lay.addWidget(QLabel("Answer"))
        self.answer_edit_de = QPlainTextEdit(
            _plain_text_value(german.get("answer"))
        )
        self.answer_edit_de.setAccessibleName("German answer")
        self.answer_edit_de.setFixedHeight(54)
        german_lay.addWidget(self.answer_edit_de)
        german_lay.addStretch(1)
        self.language_tabs.addTab(german_page, "Deutsch")
        left.addWidget(self.language_tabs)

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
        self.pixel_size_spin.setRange(2, MAX_PIXEL_SIZE)
        self.pixel_size_spin.setValue(
            max(
                2,
                min(
                    MAX_PIXEL_SIZE,
                    int(
                        round(
                            self._number_or(
                                self.data.get("pixel_size"), 40.0
                            )
                        )
                    ),
                ),
            )
        )
        self.pixel_size_spin.setToolTip(
            "Pixel block size in source-image pixels"
        )
        self.pixel_size_row = self._form_row(
            effect_form, "Start pixel size (source px)", self.pixel_size_spin
        )

        self.duration_spin = QDoubleSpinBox()
        self.duration_spin.setRange(0.01, MAX_DURATION)
        self.duration_spin.setSingleStep(0.5)
        self.duration_spin.setDecimals(2)
        self.duration_spin.setValue(
            max(
                0.01,
                min(
                    MAX_DURATION,
                    self._number_or(self.data.get("duration"), 12.0),
                ),
            )
        )
        self.duration_row = self._form_row(
            effect_form, "Reveal duration (s)", self.duration_spin
        )

        # ---- effect preview workspace ------------------------------------
        self._preview_playing = False
        self._preview_progress = 0.0
        self._preview_source_key: str | None = None
        self._preview_pixmap: QPixmap | None = None
        self._preview_syncing_slider = False
        self._preview_has_source = False
        self._preview_last_tick = time.monotonic()
        self._preview_timer = QTimer(self)
        self._preview_timer.setInterval(40)
        self._preview_timer.timeout.connect(self._preview_tick)
        self._video_controller: _VideoPreviewController | None = None
        self._preview_video_key: str | None = None
        self._preview_video_duration_ms = 0
        self._preview_video_position_ms = 0
        self._preview_video_frame: QPixmap | None = None
        self._fullscreen_dialog: _FullscreenPreviewDialog | None = None

        self.preview_canvas = _EffectPreviewCanvas(self)
        self.preview_play_btn = _icon(QPushButton("Play"), "play", 14)
        self.preview_play_btn.setToolTip("Play effect preview")
        self.preview_play_btn.setAccessibleName("Play effect preview")
        self.preview_play_btn.setMinimumHeight(32)
        self.preview_play_btn.clicked.connect(self._toggle_preview_play)
        self.preview_slider = QSlider(Qt.Orientation.Horizontal)
        self.preview_slider.setRange(0, 1000)
        self.preview_slider.setValue(0)
        self.preview_slider.setToolTip("Drag to scrub the effect preview")
        self.preview_slider.setAccessibleName("Preview position")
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
        self.preview_fullscreen_btn = _icon(
            QPushButton(), "fullscreen", 14
        )
        self.preview_fullscreen_btn.setToolTip("Fullscreen preview")
        self.preview_fullscreen_btn.setAccessibleName("Fullscreen preview")
        self.preview_fullscreen_btn.setMinimumHeight(32)
        self.preview_fullscreen_btn.setFixedWidth(38)
        self.preview_fullscreen_btn.clicked.connect(
            self._open_fullscreen_preview
        )
        timeline = QHBoxLayout()
        timeline.setSpacing(8)
        timeline.addWidget(self.preview_play_btn)
        timeline.addWidget(self.preview_slider, 1)
        timeline.addWidget(self.preview_time_label)
        timeline.addWidget(self.preview_fullscreen_btn)

        media_lay.addLayout(effect_form)

        self.focus_panel = QWidget(self)
        self.focus_panel.setMinimumWidth(0)
        focus_lay = QVBoxLayout(self.focus_panel)
        focus_lay.setContentsMargins(0, 0, 0, 0)
        focus_lay.setSpacing(5)
        key_header = QHBoxLayout()
        key_header.setContentsMargins(0, 0, 0, 0)
        self.keyframe_title_label = QLabel("Keyframes")
        title_font = self.keyframe_title_label.font()
        title_font.setBold(True)
        self.keyframe_title_label.setFont(title_font)
        title_color = theme.INK if theme.is_fusion() else theme.TEXT
        self.keyframe_title_label.setStyleSheet(
            f"color: {title_color}; font-weight: 700;"
        )
        key_header.addWidget(self.keyframe_title_label, 1)
        self.keyframe_add_btn = QPushButton("Add keyframe")
        self.keyframe_add_btn.setToolTip(
            "Add a keyframe at the current preview time"
        )
        self.keyframe_add_btn.clicked.connect(self._on_add_keyframe)
        key_header.addWidget(self.keyframe_add_btn)
        self.keyframe_remove_btn = QPushButton("Remove")
        self.keyframe_remove_btn.setToolTip("Remove the selected keyframe")
        self.keyframe_remove_btn.clicked.connect(self._on_remove_keyframe)
        key_header.addWidget(self.keyframe_remove_btn)
        focus_lay.addLayout(key_header)
        self.keyframe_timeline = _ZoomKeyframeTimeline(self)
        self.keyframe_timeline.keyframeSelected.connect(
            self._on_keyframe_selected
        )
        self.keyframe_timeline.keyframeMoved.connect(self._on_keyframe_moved)
        self.keyframe_timeline.keyframeDeleteRequested.connect(
            self._on_remove_keyframe
        )
        self.keyframe_timeline.playheadScrubbed.connect(
            self._on_playhead_scrubbed
        )
        self.keyframe_timeline.keyframeAddRequested.connect(
            self._on_timeline_add_requested
        )
        focus_lay.addWidget(self.keyframe_timeline)

        key_fields = QGridLayout()
        key_fields.setContentsMargins(0, 0, 0, 0)
        key_fields.setHorizontalSpacing(8)
        key_fields.setVerticalSpacing(4)
        self.keyframe_time_spin = QDoubleSpinBox()
        self.keyframe_time_spin.setRange(0.0, 1_000_000.0)
        self.keyframe_time_spin.setSingleStep(0.1)
        self.keyframe_time_spin.setDecimals(2)
        self.keyframe_time_spin.setSuffix(" s")
        self.keyframe_time_spin.setToolTip("Selected keyframe time in seconds")
        self.keyframe_time_spin.setAccessibleName("Keyframe time in seconds")
        self.keyframe_time_spin.valueChanged.connect(
            self._on_keyframe_time_changed
        )
        self.keyframe_zoom_spin = QDoubleSpinBox()
        self.keyframe_zoom_spin.setRange(1.0, 1_000_000.0)
        self.keyframe_zoom_spin.setSingleStep(0.1)
        self.keyframe_zoom_spin.setDecimals(2)
        self.keyframe_zoom_spin.setToolTip("Selected keyframe zoom factor")
        self.keyframe_zoom_spin.setAccessibleName("Keyframe zoom factor")
        self.keyframe_zoom_spin.valueChanged.connect(
            self._on_keyframe_zoom_changed
        )
        self.keyframe_easing_combo = QComboBox()
        self.keyframe_easing_combo.addItem("Ease (smooth)", "ease")
        self.keyframe_easing_combo.addItem("Linear", "linear")
        self.keyframe_easing_combo.setToolTip(
            "Easing to the next keyframe; the last keyframe has no next segment."
        )
        self.keyframe_easing_combo.setAccessibleName("Keyframe easing")
        self.keyframe_easing_combo.currentIndexChanged.connect(
            self._on_keyframe_easing_changed
        )
        time_label = QLabel("Time")
        time_label.setBuddy(self.keyframe_time_spin)
        self.keyframe_zoom_label = QLabel("Zoom")
        self.keyframe_zoom_label.setBuddy(self.keyframe_zoom_spin)
        self.keyframe_easing_label = QLabel("Easing")
        self.keyframe_easing_label.setBuddy(self.keyframe_easing_combo)
        self.keyframe_easing_label.setMinimumWidth(
            self.keyframe_easing_label.fontMetrics().horizontalAdvance(
                "Easing (last)"
            )
            + 4
        )
        key_fields.addWidget(time_label, 0, 0)
        key_fields.addWidget(self.keyframe_time_spin, 0, 1)
        key_fields.addWidget(self.keyframe_zoom_label, 0, 2)
        key_fields.addWidget(self.keyframe_zoom_spin, 0, 3)
        key_fields.setColumnStretch(1, 1)
        key_fields.setColumnStretch(3, 1)
        key_fields.addWidget(self.keyframe_easing_label, 1, 0)
        key_fields.addWidget(self.keyframe_easing_combo, 1, 1, 1, 3)
        focus_lay.addLayout(key_fields)

        self.focus_picker = _ZoomFocusPicker(self)
        self.focus_picker.focusChanged.connect(self._on_focus_changed)
        focus_lay.addWidget(self.focus_picker)
        focus_controls = QHBoxLayout()
        focus_controls.setContentsMargins(0, 0, 0, 0)
        self.focus_readout = QLabel("50%, 50%")
        self.focus_readout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.focus_reset_btn = QPushButton("Center")
        self.focus_reset_btn.setToolTip(
            "Reset the selected keyframe's focus to the image center"
        )
        self.focus_reset_btn.setAccessibleName(
            "Center selected keyframe focus"
        )
        self.focus_reset_btn.clicked.connect(lambda: self._set_focus(0.5, 0.5))
        focus_controls.addWidget(self.focus_readout, 1)
        focus_controls.addWidget(self.focus_reset_btn)
        focus_lay.addLayout(focus_controls)
        self.focus_hint = QLabel(
            "Click or drag on the image to set the selected keyframe's focus."
        )
        self.focus_hint.setWordWrap(True)
        self.focus_hint.setStyleSheet(f"color: {theme.MUTED}; font-size: 12px;")
        focus_lay.addWidget(self.focus_hint)
        focus_lay.addStretch(1)

        self.effect_side_panel = QFrame(self)
        self.effect_side_panel.setObjectName("effectPreviewSide")
        self.effect_side_panel.setFrameShape(QFrame.Shape.NoFrame)
        self.effect_side_panel.setMinimumWidth(360)
        self.effect_side_panel.setStyleSheet(
            "QFrame#effectPreviewSide { background: transparent; border: none; }"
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
        self.video_edit.textChanged.connect(self._refresh_preview_image)
        for spin in (
            self.pixel_size_spin,
            self.duration_spin,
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
        self.main_splitter = _EditorSplitter(Qt.Orientation.Horizontal, self)
        self.main_splitter.setChildrenCollapsible(False)
        self.main_splitter.setHandleWidth(12)
        self.main_splitter.addWidget(self.left_panel)
        self.main_splitter.addWidget(self.effect_side_panel)
        self.main_splitter.setStretchFactor(0, 1)
        self.main_splitter.setStretchFactor(1, 1)
        self.main_splitter.handle(1).setToolTip(
            "Drag to resize the preview sidebar"
        )
        root.addWidget(self.main_splitter)

        self._sync_type(self.type_combo.currentText())
        self.question_edit.setFocus()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._splitter_sized:
            self._splitter_sized = True
            total = max(1, self.main_splitter.width())
            first = total // 2
            self.main_splitter.setSizes([first, total - first])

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

    @staticmethod
    def _number_or(value, default: float) -> float:
        if isinstance(value, bool):
            return float(default)
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return float(default)
        return number if math.isfinite(number) else float(default)

    def _safe_focus_value(self, key: str) -> float:
        number = self._number_or(self.data.get(key, 0.5), 0.5)
        return max(0.0, min(1.0, number))

    def _initial_keyframes(self) -> list[dict]:
        raw = self.data.get("keyframes")
        frames: list[dict] = []
        if isinstance(raw, list) and self.data.get("type") == "zoom_image":
            for item in raw[:MAX_KEYFRAMES]:
                if not isinstance(item, dict):
                    continue
                easing = str(item.get("easing", "ease"))
                if easing not in ("ease", "linear"):
                    easing = "ease"
                frames.append(
                    {
                        "percent": max(
                            0.0,
                            min(
                                100.0,
                                self._number_or(item.get("percent"), 0.0),
                            ),
                        ),
                        "zoom": max(
                            1.0,
                            min(
                                MAX_ZOOM,
                                self._number_or(item.get("zoom"), 1.0),
                            ),
                        ),
                        "focus_x": max(
                            0.0,
                            min(
                                1.0,
                                self._number_or(item.get("focus_x"), 0.5),
                            ),
                        ),
                        "focus_y": max(
                            0.0,
                            min(
                                1.0,
                                self._number_or(item.get("focus_y"), 0.5),
                            ),
                        ),
                        "easing": easing,
                    }
                )
        if len(frames) >= 2:
            frames.sort(key=lambda frame: float(frame["percent"]))
            return frames
        start_zoom = max(
            1.0,
            min(MAX_ZOOM, self._number_or(self.data.get("start_zoom"), 6.0)),
        )
        end_zoom = max(
            1.0,
            min(MAX_ZOOM, self._number_or(self.data.get("end_zoom"), 1.0)),
        )
        focus_x = self._safe_focus_value("focus_x")
        focus_y = self._safe_focus_value("focus_y")
        legacy_easing = (
            "linear"
            if self.data.get("type") == "zoom_image"
            or any(
                key in self.data
                for key in ("start_zoom", "end_zoom", "focus_x", "focus_y")
            )
            else "ease"
        )
        return [
            {
                "percent": 0.0,
                "zoom": start_zoom,
                "focus_x": focus_x,
                "focus_y": focus_y,
                "easing": legacy_easing,
            },
            {
                "percent": 100.0,
                "zoom": end_zoom,
                "focus_x": focus_x,
                "focus_y": focus_y,
                "easing": legacy_easing,
            },
        ]

    def _initial_pixel_keyframes(self) -> list[dict]:
        raw = self.data.get("keyframes")
        frames: list[dict] = []
        if isinstance(raw, list) and self.data.get("type") == "pixel_image":
            for item in raw[:MAX_KEYFRAMES]:
                if not isinstance(item, dict):
                    continue
                easing = str(item.get("easing", "ease"))
                if easing not in ("ease", "linear"):
                    easing = "ease"
                frames.append(
                    {
                        "percent": max(
                            0.0,
                            min(
                                100.0,
                                self._number_or(item.get("percent"), 0.0),
                            ),
                        ),
                        "pixel_size": max(
                            1,
                            min(
                                MAX_PIXEL_SIZE,
                                int(
                                    round(
                                        self._number_or(
                                            item.get("pixel_size"), 1.0
                                        )
                                    )
                                ),
                            ),
                        ),
                        "easing": easing,
                    }
                )
        if len(frames) >= 2:
            frames.sort(key=lambda frame: float(frame["percent"]))
            return frames
        start_size = max(
            1,
            min(
                MAX_PIXEL_SIZE,
                int(
                    round(
                        self._number_or(self.data.get("pixel_size"), 40.0)
                    )
                ),
            ),
        )
        legacy_easing = (
            "linear"
            if self.data.get("type") == "pixel_image"
            or "pixel_size" in self.data
            else "ease"
        )
        return [
            {
                "percent": 0.0,
                "pixel_size": start_size,
                "easing": legacy_easing,
            },
            {
                "percent": 100.0,
                "pixel_size": 1,
                "easing": legacy_easing,
            },
        ]

    def _pixel_mode(self) -> bool:
        combo = getattr(self, "type_combo", None)
        return combo is not None and combo.currentText() == "pixel_image"

    def _active_keyframes(self) -> list[dict]:
        return self._pixel_keyframes if self._pixel_mode() else self._keyframes

    def _active_selected(self) -> int:
        return (
            self._selected_pixel_keyframe
            if self._pixel_mode()
            else self._selected_keyframe
        )

    def _set_active_selected(self, index: int) -> int:
        frames = self._active_keyframes()
        clamped = max(0, min(max(0, len(frames) - 1), int(index)))
        if self._pixel_mode():
            self._selected_pixel_keyframe = clamped
        else:
            self._selected_keyframe = clamped
        return clamped

    def _selected_frame(self) -> dict:
        frames = self._active_keyframes()
        if not frames:
            if self._pixel_mode():
                self._pixel_keyframes = self._initial_pixel_keyframes()
            else:
                self._keyframes = self._initial_keyframes()
            frames = self._active_keyframes()
        self._set_active_selected(self._active_selected())
        return frames[self._active_selected()]

    def _sync_type(self, qtype: str):
        required = _REQUIRED_MEDIA.get(qtype, ())
        is_effect = qtype in ("pixel_image", "zoom_image")
        is_visual = qtype in _PREVIEW_QTYPES
        self.image_row.setVisible("image" in required)
        self.audio_row.setVisible("audio" in required)
        self.video_row.setVisible("video" in required)
        self.url_row.setVisible(qtype == "spotify")
        self.pixel_size_spin.setVisible(False)
        self.duration_spin.setVisible(is_effect)
        self.effect_editor.setVisible(is_visual)
        self.focus_panel.setVisible(is_effect)
        is_zoom = qtype == "zoom_image"
        self.focus_picker.setVisible(is_zoom)
        self.focus_readout.setVisible(is_zoom)
        self.focus_reset_btn.setVisible(is_zoom)
        self._update_focus_hint()
        self._hide_form_labels(qtype)
        target_min = 1080 if is_visual else 620
        self.setMinimumWidth(target_min)
        if not is_visual:
            self._pause_preview()
            self._stop_preview_video()
        self._refresh_preview_image()
        self._sync_keyframe_controls()
        if self.isVisible():
            if is_visual and self.width() < target_min:
                self.resize(target_min, self.height())
            elif not is_visual and self.width() > 720:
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
        qtype = self.type_combo.currentText()
        if qtype in ("image", "image_video_reveal"):
            return 5.0
        if qtype in _VIDEO_PREVIEW_TYPES:
            return max(0.01, self._preview_video_duration_ms / 1000.0)
        return max(0.01, float(self.duration_spin.value()))

    def _update_focus_readout(self) -> None:
        self.focus_readout.setText(
            f"{int(round(self.focus_x * 100))}%, "
            f"{int(round(self.focus_y * 100))}%"
        )

    def _update_focus_hint(self) -> None:
        if not hasattr(self, "focus_hint"):
            return
        if self._pixel_mode():
            self.focus_hint.setText(
                "Pixel keyframes set the block size at each time. "
                "Larger sizes are more pixelated; 1 is clear."
            )
            return
        if not self._preview_has_source:
            self.focus_hint.setText(
                "Choose an image in Media & options to place the zoom focus."
            )
            return
        self.focus_hint.setText(
            "Click or drag on the image to set the selected keyframe's focus."
        )

    def _sync_keyframe_controls(self) -> None:
        if not hasattr(self, "keyframe_timeline"):
            return
        frames = self._active_keyframes()
        selected = self._active_selected()
        frame = self._selected_frame()
        pixel_mode = self._pixel_mode()
        if not pixel_mode:
            self.focus_x = float(frame["focus_x"])
            self.focus_y = float(frame["focus_y"])
        self.keyframe_title_label.setText(
            f"Keyframe {selected + 1} of {len(frames)}"
        )
        self.keyframe_timeline.set_state(
            frames,
            selected,
            self._preview_progress,
        )
        duration = self._preview_duration()
        self._syncing_keyframes = True
        try:
            self.keyframe_time_spin.setRange(0.0, max(0.01, duration))
            self.keyframe_time_spin.setValue(
                duration * float(frame["percent"]) / 100.0
            )
            if pixel_mode:
                self.keyframe_zoom_label.setText("Pixel size")
                self.keyframe_zoom_spin.setDecimals(0)
                self.keyframe_zoom_spin.setSingleStep(1.0)
                self.keyframe_zoom_spin.setToolTip(
                    "Selected keyframe pixel block size in source-image "
                    "pixels (1 = clear)"
                )
                self.keyframe_zoom_spin.setAccessibleName(
                    "Keyframe pixel size"
                )
                self.keyframe_zoom_spin.setValue(
                    float(frame["pixel_size"])
                )
            else:
                self.keyframe_zoom_label.setText("Zoom")
                self.keyframe_zoom_spin.setDecimals(2)
                self.keyframe_zoom_spin.setSingleStep(0.1)
                self.keyframe_zoom_spin.setToolTip(
                    "Selected keyframe zoom factor"
                )
                self.keyframe_zoom_spin.setAccessibleName("Keyframe zoom factor")
                self.keyframe_zoom_spin.setValue(float(frame["zoom"]))
            easing_index = self.keyframe_easing_combo.findData(
                frame.get("easing", "ease")
            )
            if easing_index >= 0:
                self.keyframe_easing_combo.setCurrentIndex(easing_index)
        finally:
            self._syncing_keyframes = False
        is_last = selected == len(frames) - 1
        self.keyframe_easing_combo.setEnabled(not is_last)
        self.keyframe_easing_label.setText(
            "Easing (last)" if is_last else "Easing"
        )
        self.keyframe_remove_btn.setEnabled(len(frames) > 2)
        can_add = len(frames) < MAX_KEYFRAMES
        self.keyframe_add_btn.setEnabled(can_add)
        self.keyframe_add_btn.setToolTip(
            "Add a keyframe at the current preview time"
            if can_add
            else f"Keyframe limit reached ({MAX_KEYFRAMES})"
        )
        self._push_preview_state()

    def _push_preview_state(self) -> None:
        qtype = self.type_combo.currentText()
        pixel_mode = self._pixel_mode()
        frame = self._selected_frame()
        frames = [dict(k) for k in self._active_keyframes()]
        selected = self._active_selected()
        is_zoom = qtype == "zoom_image"
        if is_zoom:
            self.focus_x = float(frame["focus_x"])
            self.focus_y = float(frame["focus_y"])
        self.preview_canvas.set_state(
            qtype=qtype,
            progress=self._preview_progress,
            pixel_size=int(self.pixel_size_spin.value()),
            start_zoom=(
                1.0
                if pixel_mode or not is_zoom
                else float(frames[0]["zoom"])
            ),
            end_zoom=(
                1.0
                if pixel_mode or not is_zoom
                else float(frames[-1]["zoom"])
            ),
            focus_x=self.focus_x,
            focus_y=self.focus_y,
            keyframes=frames,
        )
        self.keyframe_timeline.set_progress(self._preview_progress)
        if is_zoom:
            self.focus_picker.set_state(
                self.focus_x,
                self.focus_y,
                float(frame["zoom"]),
                keyframes=frames,
                selected_index=selected,
            )
            self._update_focus_readout()
        if qtype in _VIDEO_PREVIEW_TYPES:
            self.preview_time_label.setText(
                f"{self._preview_video_position_ms / 1000.0:.2f} / "
                f"{self._preview_video_duration_ms / 1000.0:.2f} s"
            )
        else:
            duration = self._preview_duration()
            elapsed = self._preview_progress * duration
            self.preview_time_label.setText(
                f"{elapsed:.2f} / {duration:.2f} s"
            )

    def _preview_source_path(self) -> tuple[Path | None, str]:
        rel = (self.image_edit.text() or "").strip()
        if not rel:
            return None, "Choose an image in Media & options"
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

    def _preview_video_path(self) -> tuple[Path | None, str]:
        rel = (self.video_edit.text() or "").strip()
        if not rel:
            return None, "Choose a video in Media & options"
        path = Path(rel)
        if path.is_absolute() or ".." in path.parts:
            return None, "Video unavailable"
        base = self.session_dir.resolve()
        candidate = (base / path).resolve()
        try:
            candidate.relative_to(base)
        except ValueError:
            return None, "Video unavailable"
        if not candidate.is_file():
            return None, "Video unavailable"
        return candidate, ""

    def _ensure_video_controller(self) -> _VideoPreviewController:
        if self._video_controller is None:
            controller = _VideoPreviewController(self)
            controller.frameReady.connect(self._on_preview_video_frame)
            controller.durationChanged.connect(
                self._on_preview_video_duration
            )
            controller.positionChanged.connect(
                self._on_preview_video_position
            )
            controller.playingChanged.connect(self._on_preview_video_playing)
            controller.finished.connect(self._on_preview_video_finished)
            controller.errorChanged.connect(self._on_preview_video_error)
            self._video_controller = controller
        return self._video_controller

    def _stop_preview_video(self) -> None:
        if self._video_controller is not None:
            self._video_controller.pause()
            self._video_controller.clear()
        self._preview_video_key = None
        self._preview_video_duration_ms = 0
        self._preview_video_position_ms = 0
        self._preview_video_frame = None
        if hasattr(self, "preview_canvas"):
            self.preview_canvas.set_video_frame(None)

    def _refresh_preview_video(self) -> None:
        path, message = self._preview_video_path()
        key = str(path) if path is not None else None
        if (
            key is not None
            and key == self._preview_video_key
            and self._video_controller is not None
        ):
            self._preview_has_source = True
            self.preview_play_btn.setEnabled(True)
            self.preview_fullscreen_btn.setEnabled(True)
            self._push_preview_state()
            return
        if key is None:
            self._pause_preview()
            self._stop_preview_video()
            self._preview_source_key = None
            self._preview_pixmap = None
            self._preview_has_source = False
            self.preview_canvas.set_video_frame(None)
            self.preview_canvas.set_source(None, message)
            self.focus_picker.set_source(None, message)
            self.focus_reset_btn.setEnabled(False)
            self.preview_play_btn.setEnabled(False)
            self.preview_fullscreen_btn.setEnabled(False)
            self._update_focus_hint()
            self._push_preview_state()
            self._update_play_button()
            return
        self._pause_preview()
        self._stop_preview_video()
        self._preview_source_key = None
        self._preview_pixmap = None
        self._preview_has_source = True
        self._preview_video_key = key
        self._preview_video_duration_ms = 0
        self._preview_video_position_ms = 0
        self._preview_progress = 0.0
        self._preview_syncing_slider = True
        self.preview_slider.setValue(0)
        self._preview_syncing_slider = False
        self.preview_canvas.set_video_frame(None)
        self.preview_canvas.set_source(None, "Loading video...")
        self.preview_play_btn.setEnabled(True)
        self.preview_fullscreen_btn.setEnabled(True)
        self.focus_reset_btn.setEnabled(False)
        self._update_focus_hint()
        controller = self._ensure_video_controller()
        controller.load(path)
        self._push_preview_state()

    def _on_preview_video_frame(self, pixmap) -> None:
        self._preview_video_frame = pixmap
        self.preview_canvas.set_video_frame(pixmap)

    def _on_preview_video_duration(self, ms: int) -> None:
        self._preview_video_duration_ms = max(0, int(ms))
        self._sync_video_time_ui()

    def _on_preview_video_position(self, ms: int) -> None:
        self._preview_video_position_ms = max(0, int(ms))
        self._sync_video_time_ui()

    def _sync_video_time_ui(self) -> None:
        if self.type_combo.currentText() not in _VIDEO_PREVIEW_TYPES:
            return
        duration = self._preview_video_duration_ms
        position = self._preview_video_position_ms
        progress = (position / duration) if duration > 0 else 0.0
        self._preview_progress = max(0.0, min(1.0, progress))
        self._preview_syncing_slider = True
        self.preview_slider.setValue(int(round(self._preview_progress * 1000)))
        self._preview_syncing_slider = False
        self.keyframe_timeline.set_progress(self._preview_progress)
        self.preview_time_label.setText(
            f"{position / 1000.0:.2f} / {duration / 1000.0:.2f} s"
        )
        self._update_play_button()

    def _on_preview_video_playing(self, playing: bool) -> None:
        self._preview_playing = bool(playing)
        self._update_play_button()

    def _on_preview_video_finished(self) -> None:
        self._preview_playing = False
        if self._preview_video_duration_ms > 0:
            self._preview_video_position_ms = self._preview_video_duration_ms
            self._sync_video_time_ui()
        else:
            self._update_play_button()

    def _on_preview_video_error(self, message: str) -> None:
        self._preview_has_source = False
        self._preview_playing = False
        self.preview_canvas.set_video_frame(None)
        self.preview_canvas.set_source(None, message or "Video unavailable")
        self.preview_play_btn.setEnabled(False)
        self.preview_fullscreen_btn.setEnabled(False)
        self._update_play_button()

    def _refresh_preview_image(self, *_args) -> None:
        if not hasattr(self, "preview_canvas"):
            return
        qtype = self.type_combo.currentText()
        if qtype in _VIDEO_PREVIEW_TYPES:
            self._refresh_preview_video()
            return
        if qtype not in _PREVIEW_QTYPES:
            self._pause_preview()
            self._stop_preview_video()
            self._preview_has_source = False
            self.preview_play_btn.setEnabled(False)
            self.preview_fullscreen_btn.setEnabled(False)
            return
        self._stop_preview_video()
        path, message = self._preview_source_path()
        key = str(path) if path is not None else None
        if key == self._preview_source_key and self._preview_pixmap is not None:
            self._preview_has_source = True
            self.preview_play_btn.setEnabled(True)
            self.preview_fullscreen_btn.setEnabled(True)
            self.focus_reset_btn.setEnabled(qtype == "zoom_image")
            self._update_focus_hint()
            self._push_preview_state()
            self._update_play_button()
            return
        if path is not None:
            pixmap = QPixmap(str(path))
            if pixmap.isNull():
                key, message = None, "Image unavailable"
            else:
                self._preview_source_key = key
                self._preview_pixmap = pixmap
                self._preview_has_source = True
                self.preview_canvas.set_source(pixmap)
                self.focus_picker.set_source(pixmap)
                self.focus_reset_btn.setEnabled(qtype == "zoom_image")
                self.preview_play_btn.setEnabled(True)
                self.preview_fullscreen_btn.setEnabled(True)
                self._update_focus_hint()
                self._push_preview_state()
                self._update_play_button()
                return
        self._pause_preview()
        self._preview_source_key = None
        self._preview_pixmap = None
        self._preview_has_source = False
        self.preview_canvas.set_source(None, message)
        self.focus_picker.set_source(None, message)
        self.focus_reset_btn.setEnabled(False)
        self.preview_play_btn.setEnabled(False)
        self.preview_fullscreen_btn.setEnabled(False)
        self._update_focus_hint()
        self._push_preview_state()
        self._update_play_button()

    def _on_effect_settings_changed(self, *_args) -> None:
        if hasattr(self, "preview_canvas"):
            self._sync_keyframe_controls()

    def _pause_preview(self) -> None:
        if hasattr(self, "_preview_timer"):
            self._preview_timer.stop()
            if (
                self.type_combo.currentText() in _VIDEO_PREVIEW_TYPES
                and self._video_controller is not None
            ):
                self._video_controller.pause()
        self._preview_playing = False
        if hasattr(self, "preview_play_btn"):
            self._update_play_button()

    def _update_play_button(self) -> None:
        if not hasattr(self, "preview_play_btn"):
            return
        qtype = self.type_combo.currentText()
        if qtype in _VIDEO_PREVIEW_TYPES:
            controller = self._video_controller
            playing = bool(
                controller is not None
                and controller.player.playbackState()
                == QMediaPlayer.PlaybackState.PlayingState
            )
            at_end = (
                self._preview_video_duration_ms > 0
                and self._preview_video_position_ms
                >= self._preview_video_duration_ms - 40
            )
            noun = "video"
        else:
            playing = bool(self._preview_playing)
            at_end = self._preview_progress >= 1.0
            noun = "image" if qtype in ("image", "image_video_reveal") else "effect"
        if playing:
            text, icon, tip = "Pause", "pause", f"Pause {noun} preview"
        elif at_end:
            text, icon, tip = "Replay", "replay", f"Replay {noun} preview"
        else:
            text, icon, tip = "Play", "play", f"Play {noun} preview"
        if self.preview_play_btn.text() != text:
            self.preview_play_btn.setText(text)
            self.preview_play_btn.setIcon(get_icon(icon))
        if self.preview_play_btn.toolTip() != tip:
            self.preview_play_btn.setToolTip(tip)
        if self.preview_play_btn.accessibleName() != tip:
            self.preview_play_btn.setAccessibleName(tip)

    def _set_preview_progress(self, progress: float) -> None:
        self._preview_progress = max(0.0, min(1.0, float(progress)))
        qtype = self.type_combo.currentText()
        if qtype in _VIDEO_PREVIEW_TYPES:
            duration = self._preview_video_duration_ms
            if duration > 0:
                self._preview_video_position_ms = int(
                    round(self._preview_progress * duration)
                )
                if self._video_controller is not None:
                    self._video_controller.seek(
                        self._preview_video_position_ms
                    )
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
        if self.type_combo.currentText() in _VIDEO_PREVIEW_TYPES:
            duration = self._preview_video_duration_ms
            if duration > 0:
                self._preview_video_position_ms = int(
                    round(self._preview_progress * duration)
                )
                if self._video_controller is not None:
                    self._video_controller.seek(
                        self._preview_video_position_ms
                    )
        self._push_preview_state()
        self._update_play_button()

    def _preview_tick(self) -> None:
        if self.type_combo.currentText() in _VIDEO_PREVIEW_TYPES:
            return
        now = time.monotonic()
        dt = max(0.0, now - self._preview_last_tick)
        self._preview_last_tick = now
        nxt = self._preview_progress + dt / self._preview_duration()
        if nxt >= 1.0:
            self._set_preview_progress(1.0)
            self._pause_preview()
        else:
            self._set_preview_progress(nxt)

    def _jump_preview_to_selected(self) -> None:
        self._pause_preview()
        frame = self._selected_frame()
        self._set_preview_progress(float(frame["percent"]) / 100.0)

    def _on_playhead_scrubbed(self, progress: float) -> None:
        self._pause_preview()
        self._set_preview_progress(progress)

    def _on_timeline_add_requested(self, progress: float) -> None:
        self._pause_preview()
        self._set_preview_progress(progress)
        self._on_add_keyframe()

    def _toggle_preview_play(self) -> None:
        if not self._preview_has_source:
            return
        if self.type_combo.currentText() in _VIDEO_PREVIEW_TYPES:
            controller = self._video_controller
            if controller is None:
                return
            if (
                controller.player.playbackState()
                == QMediaPlayer.PlaybackState.PlayingState
            ):
                controller.pause()
                return
            if (
                self._preview_video_duration_ms > 0
                and self._preview_video_position_ms
                >= self._preview_video_duration_ms - 40
            ):
                self._preview_video_position_ms = 0
                self._preview_progress = 0.0
                controller.seek(0)
            controller.play()
            return
        if self._preview_playing:
            self._pause_preview()
            return
        if self._preview_progress >= 1.0:
            self._set_preview_progress(0.0)
        self._preview_playing = True
        self._preview_last_tick = time.monotonic()
        self._preview_timer.start()
        self._update_play_button()

    def _open_fullscreen_preview(self) -> None:
        qtype = self.type_combo.currentText()
        if qtype not in _PREVIEW_QTYPES or not self._preview_has_source:
            return
        if self._fullscreen_dialog is not None:
            self._fullscreen_dialog.close()
        dialog: _FullscreenPreviewDialog
        if qtype in _VIDEO_PREVIEW_TYPES:
            path, message = self._preview_video_path()
            if path is None:
                self.preview_canvas.set_source(None, message)
                return
            self._pause_preview()
            dialog = _FullscreenPreviewDialog(
                mode="video",
                qtype=qtype,
                video_path=path,
                initial_position_ms=self._preview_video_position_ms,
                parent=self,
            )
        elif qtype in ("pixel_image", "zoom_image"):
            if self._preview_pixmap is None:
                return
            self._pause_preview()
            zoom_frames = self._keyframes
            if qtype == "pixel_image":
                frames = [dict(k) for k in self._pixel_keyframes]
                pixel_size = (
                    int(frames[0]["pixel_size"]) if frames else 40
                )
            else:
                frames = [dict(k) for k in zoom_frames]
                pixel_size = int(self.pixel_size_spin.value())
            first = zoom_frames[0]
            last = zoom_frames[-1]
            dialog = _FullscreenPreviewDialog(
                mode="effect",
                qtype=qtype,
                source=self._preview_pixmap,
                duration=self._preview_duration(),
                pixel_size=pixel_size,
                start_zoom=float(first["zoom"]),
                end_zoom=float(last["zoom"]),
                focus_x=float(self.focus_x),
                focus_y=float(self.focus_y),
                keyframes=frames,
                initial_progress=self._preview_progress,
                parent=self,
            )
        else:
            if self._preview_pixmap is None:
                return
            self._pause_preview()
            dialog = _FullscreenPreviewDialog(
                mode="image",
                qtype=qtype,
                source=self._preview_pixmap,
                duration=5.0,
                initial_progress=self._preview_progress,
                parent=self,
            )
        self._fullscreen_dialog = dialog
        dialog.closed.connect(
            lambda d=dialog: self._on_fullscreen_closed(d)
        )
        dialog.showFullScreen()
        dialog.raise_()
        dialog.activateWindow()
        dialog.stage.setFocus()

    def _on_fullscreen_closed(self, dialog: _FullscreenPreviewDialog) -> None:
        qtype = self.type_combo.currentText()
        if dialog.mode == "video" and qtype in _VIDEO_PREVIEW_TYPES:
            self._preview_video_position_ms = dialog._position_ms
            self._preview_progress = dialog.progress
            if self._video_controller is not None:
                self._video_controller.seek(dialog._position_ms)
            self._sync_video_time_ui()
        elif dialog.mode in ("image", "effect") and qtype in _PREVIEW_QTYPES:
            self._set_preview_progress(dialog.progress)
        if self._fullscreen_dialog is dialog:
            self._fullscreen_dialog = None
        dialog.deleteLater()

    def _on_focus_changed(self, focus_x: float, focus_y: float) -> None:
        self._set_focus(focus_x, focus_y, update_picker=False)

    def _set_focus(self, focus_x: float, focus_y: float, update_picker: bool = True) -> None:
        frame = self._selected_frame()
        frame["focus_x"] = round(max(0.0, min(1.0, float(focus_x))), 3)
        frame["focus_y"] = round(max(0.0, min(1.0, float(focus_y))), 3)
        self._sync_keyframe_controls()
        self._jump_preview_to_selected()

    def _clamp_keyframe_percent(self, index: int, percent: float) -> float:
        frames = self._active_keyframes()
        value = max(0.0, min(100.0, float(percent)))
        lower = (
            0.0
            if index <= 0
            else float(frames[index - 1]["percent"])
        )
        upper = (
            100.0
            if index >= len(frames) - 1
            else float(frames[index + 1]["percent"])
        )
        span = upper - lower
        if span <= 0.000001:
            return max(
                0.0, min(100.0, float(frames[index]["percent"]))
            )
        margin = min(0.1, span / 3.0)
        lo = lower if index <= 0 else lower + margin
        hi = upper if index >= len(frames) - 1 else upper - margin
        return max(lo, min(hi, value))

    def _on_keyframe_selected(self, index: int) -> None:
        self._set_active_selected(index)
        self._sync_keyframe_controls()
        self._jump_preview_to_selected()

    def _on_keyframe_moved(self, index: int, percent: float) -> None:
        frames = self._active_keyframes()
        if not (0 <= index < len(frames)):
            return
        frames[index]["percent"] = self._clamp_keyframe_percent(
            index, percent
        )
        self._set_active_selected(index)
        self._sync_keyframe_controls()
        self._jump_preview_to_selected()

    def _on_keyframe_time_changed(self, value: float) -> None:
        if self._syncing_keyframes:
            return
        frame = self._selected_frame()
        duration = self._preview_duration()
        percent = (float(value) / duration) * 100.0
        frame["percent"] = self._clamp_keyframe_percent(
            self._active_selected(), percent
        )
        self._sync_keyframe_controls()
        self._jump_preview_to_selected()

    def _on_keyframe_zoom_changed(self, value: float) -> None:
        if self._syncing_keyframes:
            return
        frame = self._selected_frame()
        if self._pixel_mode():
            frame["pixel_size"] = max(1, int(round(float(value))))
        else:
            frame["zoom"] = round(max(1.0, float(value)), 3)
        self._sync_keyframe_controls()
        self._jump_preview_to_selected()

    def _on_keyframe_easing_changed(self, _index: int) -> None:
        if self._syncing_keyframes:
            return
        easing = self.keyframe_easing_combo.currentData()
        if not easing:
            return
        frame = self._selected_frame()
        frame["easing"] = str(easing)
        self._sync_keyframe_controls()
        self._jump_preview_to_selected()

    def _on_add_keyframe(self) -> None:
        from jparty.media import sample_pixel_keyframes, sample_zoom_keyframes

        frames = self._active_keyframes()
        if len(frames) >= MAX_KEYFRAMES:
            return
        progress = max(0.0, min(1.0, self._preview_progress))
        percent = progress * 100.0
        for index, frame in enumerate(frames):
            if abs(float(frame["percent"]) - percent) <= 0.25:
                self._set_active_selected(index)
                self._sync_keyframe_controls()
                self._jump_preview_to_selected()
                return
        index = 0
        while (
            index < len(frames)
            and float(frames[index]["percent"]) < percent
        ):
            index += 1
        inherited_easing = str(
            frames[max(0, index - 1)].get("easing", "ease")
        )
        if self._pixel_mode():
            sampled_size = sample_pixel_keyframes(frames, progress)
            if sampled_size is None:
                return
            new_frame = {
                "percent": round(percent, 3),
                "pixel_size": max(1, int(sampled_size)),
                "easing": inherited_easing,
            }
        else:
            sampled = sample_zoom_keyframes(frames, progress)
            if sampled is None:
                return
            zoom, focus_x, focus_y = sampled
            new_frame = {
                "percent": round(percent, 3),
                "zoom": round(max(1.0, zoom), 3),
                "focus_x": round(focus_x, 3),
                "focus_y": round(focus_y, 3),
                "easing": inherited_easing,
            }
        frames.insert(index, new_frame)
        self._set_active_selected(index)
        self._sync_keyframe_controls()
        self._jump_preview_to_selected()

    def _on_remove_keyframe(self) -> None:
        frames = self._active_keyframes()
        if len(frames) <= 2:
            return
        index = max(0, min(len(frames) - 1, self._active_selected()))
        del frames[index]
        self._set_active_selected(min(index, len(frames) - 1))
        self._sync_keyframe_controls()
        self._jump_preview_to_selected()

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
        translations = (
            dict(d.get("translations"))
            if isinstance(d.get("translations"), dict)
            else {}
        )
        de_question = self.question_edit_de.toPlainText().strip()
        de_answer = self.answer_edit_de.toPlainText().strip()
        if de_question or de_answer:
            translations["de"] = {
                "question": de_question,
                "answer": de_answer,
            }
        else:
            translations.pop("de", None)
        if translations:
            d["translations"] = translations
        else:
            d.pop("translations", None)
        # drop type-specific fields that no longer belong to this type
        for key in (
            "image", "audio", "video", "url",
            "pixel_size", "duration", "start_zoom", "end_zoom",
            "focus_x", "focus_y", "keyframes",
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
            d["duration"] = float(self.duration_spin.value())
            d["keyframes"] = [
                {
                    "percent": float(frame["percent"]),
                    "pixel_size": max(1, int(frame["pixel_size"])),
                    "easing": str(frame.get("easing", "ease")),
                }
                for frame in self._pixel_keyframes
            ]
        if qtype == "zoom_image":
            d["duration"] = float(self.duration_spin.value())
            d["keyframes"] = [
                {
                    "percent": float(frame["percent"]),
                    "zoom": round(float(frame["zoom"]), 3),
                    "focus_x": round(float(frame["focus_x"]), 3),
                    "focus_y": round(float(frame["focus_y"]), 3),
                    "easing": str(frame.get("easing", "ease")),
                }
                for frame in self._keyframes
            ]
        return d

    def validate_collected(self, d: dict) -> list[str]:
        errs = []
        for key, label in (("question", "Question"), ("answer", "Answer")):
            value = d.get(key)
            if not value:
                errs.append(f"{label} text is required.")
            else:
                problem = _text_problem(value)
                if problem:
                    errs.append(f"{label} text {problem}.")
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
            frames = d.get("keyframes")
            if not isinstance(frames, list) or len(frames) < 2:
                errs.append("Zoom needs at least 2 keyframes.")
            elif len(frames) > MAX_KEYFRAMES:
                errs.append(
                    f"Zoom supports at most {MAX_KEYFRAMES} keyframes."
                )
            else:
                previous: float | None = None
                for index, frame in enumerate(frames):
                    if not isinstance(frame, dict):
                        errs.append(f"Keyframe {index + 1} is invalid.")
                        continue
                    percent = frame.get("percent")
                    if (
                        not _finite_number(percent)
                        or not (0.0 <= float(percent) <= 100.0)
                    ):
                        errs.append(
                            "Keyframe times must be between 0 and 100%."
                        )
                    elif previous is not None and float(percent) <= previous:
                        errs.append(
                            "Keyframe times must be in ascending order."
                        )
                    if _finite_number(percent):
                        previous = float(percent)
                    zoom = frame.get("zoom")
                    if (
                        not _finite_number(zoom)
                        or not (1.0 <= float(zoom) <= MAX_ZOOM)
                    ):
                        errs.append(
                            f"Keyframe zoom must be between 1 and "
                            f"{MAX_ZOOM:g}."
                        )
                    for key in ("focus_x", "focus_y"):
                        value = frame.get(key)
                        if not _finite_number(value) or not (
                            0.0 <= float(value) <= 1.0
                        ):
                            errs.append(f"{key} must be between 0 and 1.")
                    if str(frame.get("easing", "ease")) not in (
                        "ease",
                        "linear",
                    ):
                        errs.append(
                            "Keyframe easing must be ease or linear."
                        )
        if d["type"] == "pixel_image":
            frames = d.get("keyframes")
            if not isinstance(frames, list) or len(frames) < 2:
                errs.append("Pixel effect needs at least 2 keyframes.")
            elif len(frames) > MAX_KEYFRAMES:
                errs.append(
                    f"Pixel effect supports at most {MAX_KEYFRAMES} keyframes."
                )
            else:
                previous: float | None = None
                for index, frame in enumerate(frames):
                    if not isinstance(frame, dict):
                        errs.append(f"Keyframe {index + 1} is invalid.")
                        continue
                    percent = frame.get("percent")
                    if (
                        not _finite_number(percent)
                        or not (0.0 <= float(percent) <= 100.0)
                    ):
                        errs.append(
                            "Keyframe times must be between 0 and 100%."
                        )
                    elif previous is not None and float(percent) <= previous:
                        errs.append(
                            "Keyframe times must be in ascending order."
                        )
                    if _finite_number(percent):
                        previous = float(percent)
                    size = frame.get("pixel_size")
                    if (
                        not isinstance(size, int)
                        or isinstance(size, bool)
                        or not (1 <= size <= MAX_PIXEL_SIZE)
                    ):
                        errs.append(
                            "Keyframe pixel size must be an integer between "
                            f"1 and {MAX_PIXEL_SIZE}."
                        )
                    if str(frame.get("easing", "ease")) not in (
                        "ease",
                        "linear",
                    ):
                        errs.append(
                            "Keyframe easing must be ease or linear."
                        )
        if d["type"] in ("pixel_image", "zoom_image"):
            duration = d.get("duration")
            if not _finite_number(duration) or float(duration) <= 0:
                errs.append("Reveal duration must be greater than 0.")
            elif float(duration) > MAX_DURATION:
                errs.append(
                    f"Reveal duration must be at most {MAX_DURATION:g} seconds."
                )
        translations = d.get("translations")
        if isinstance(translations, dict):
            for language, block in translations.items():
                if language == "en" or language not in ("de",):
                    errs.append(f"Unsupported translation language {language!r}.")
                    continue
                if not isinstance(block, dict):
                    errs.append(f"Translation {language} must be an object.")
                    continue
                de_question = block.get("question")
                de_answer = block.get("answer")
                if (
                    not isinstance(de_question, str)
                    or not de_question.strip()
                    or not isinstance(de_answer, str)
                    or not de_answer.strip()
                ):
                    errs.append(
                        "German question and answer must both be filled in."
                    )
                else:
                    for key, label in (
                        ("question", "German question"),
                        ("answer", "German answer"),
                    ):
                        problem = _text_problem(block.get(key))
                        if problem:
                            errs.append(f"{label} text {problem}.")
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
        self.multiplier_spin.setRange(0.01, MAX_MULTIPLIER)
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
                    f"{board['name']}  (×{_format_multiplier(board.get('multiplier'))})"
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
            self.multiplier_spin.setValue(
                _clamped_multiplier(board.get("multiplier"))
            )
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
            item.setText(
                f"{board['name']}  (×{_format_multiplier(board.get('multiplier'))})"
            )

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
                value = round(
                    BASE_VALUES[qi]
                    * _clamped_multiplier(board.get("multiplier"))
                )
                qtype = q.get("type", "text")
                if qtype == "text":
                    snippet_source = q.get("question")
                else:
                    snippet_source = q.get("answer") or q.get("question")
                snippet = str(snippet_source or "").strip().replace("\n", " ")
                if len(snippet) > 22:
                    snippet = snippet[:21] + "…"
                boost = bool(q.get("boost"))
                tag = ""
                if boost and not theme.is_fusion():
                    tag = "★ "
                type_tag = "" if qtype == "text" else f"\n[{qtype}]"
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
        try:
            if dlg.exec() == QDialog.DialogCode.Accepted:
                category["questions"][qi] = dlg.data
                self._refresh_grid()
        finally:
            dlg.deleteLater()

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
        self.final_language_tabs = QTabWidget()
        self.final_language_tabs.setObjectName("finalLanguageTabs")
        fj_translations = fj.get("translations")
        if not isinstance(fj_translations, dict):
            fj_translations = {}
        fj_german = fj_translations.get("de")
        if not isinstance(fj_german, dict):
            fj_german = {}
        fj_english_page = QWidget()
        fj_english_lay = QVBoxLayout(fj_english_page)
        fj_english_lay.setContentsMargins(0, 4, 0, 0)
        fj_english_lay.setSpacing(4)
        fj_english_lay.addWidget(QLabel("Question"))
        self.fj_question_edit = QPlainTextEdit(
            _plain_text_value(fj.get("question"))
        )
        self.fj_question_edit.setAccessibleName(
            "Final Question prompt (English)"
        )
        self.fj_question_edit.setFixedHeight(90)
        self.fj_question_edit.textChanged.connect(
            lambda: self.data["final_jeopardy"].__setitem__(
                "question", self.fj_question_edit.toPlainText()
            )
        )
        fj_english_lay.addWidget(self.fj_question_edit)
        fj_english_lay.addWidget(QLabel("Answer"))
        self.fj_answer_edit = QPlainTextEdit(
            _plain_text_value(fj.get("answer"))
        )
        self.fj_answer_edit.setAccessibleName(
            "Final Question answer (English)"
        )
        self.fj_answer_edit.setFixedHeight(64)
        self.fj_answer_edit.textChanged.connect(
            lambda: self.data["final_jeopardy"].__setitem__(
                "answer", self.fj_answer_edit.toPlainText()
            )
        )
        fj_english_lay.addWidget(self.fj_answer_edit)
        fj_english_lay.addStretch(1)
        self.final_language_tabs.addTab(fj_english_page, "English")
        fj_german_page = QWidget()
        fj_german_lay = QVBoxLayout(fj_german_page)
        fj_german_lay.setContentsMargins(0, 4, 0, 0)
        fj_german_lay.setSpacing(4)
        fj_german_lay.addWidget(QLabel("Question"))
        self.fj_question_edit_de = QPlainTextEdit(
            _plain_text_value(fj_german.get("question"))
        )
        self.fj_question_edit_de.setAccessibleName(
            "Final Question prompt (German)"
        )
        self.fj_question_edit_de.setFixedHeight(90)
        fj_german_lay.addWidget(self.fj_question_edit_de)
        fj_german_lay.addWidget(QLabel("Answer"))
        self.fj_answer_edit_de = QPlainTextEdit(
            _plain_text_value(fj_german.get("answer"))
        )
        self.fj_answer_edit_de.setAccessibleName(
            "Final Question answer (German)"
        )
        self.fj_answer_edit_de.setFixedHeight(64)
        fj_german_lay.addWidget(self.fj_answer_edit_de)
        fj_german_lay.addStretch(1)
        self.final_language_tabs.addTab(fj_german_page, "Deutsch")
        form.addRow(self.final_language_tabs)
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
        fj = self.data["final_jeopardy"]
        fj_translations = (
            dict(fj.get("translations"))
            if isinstance(fj.get("translations"), dict)
            else {}
        )
        de_question = self.fj_question_edit_de.toPlainText().strip()
        de_answer = self.fj_answer_edit_de.toPlainText().strip()
        if de_question or de_answer:
            fj_translations["de"] = {
                "question": de_question,
                "answer": de_answer,
            }
        else:
            fj_translations.pop("de", None)
        if fj_translations:
            fj["translations"] = fj_translations
        else:
            fj.pop("translations", None)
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
