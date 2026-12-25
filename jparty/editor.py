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
import re
import shutil
from pathlib import Path

from PyQt6.QtCore import QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPainter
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


class QuestionEditorDialog(QDialog):
    """Edit one question's JSON dict."""

    def __init__(self, data: dict, session_dir, parent=None):
        super().__init__(parent)
        self.session_dir = Path(session_dir)
        self.data = copy.deepcopy(data)
        self.setWindowTitle(f"Edit question - {self.data.get('id', '')}")
        self.setMinimumWidth(620)

        root = QVBoxLayout(self)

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
        root.addLayout(top)

        root.addWidget(QLabel("Question"))
        self.question_edit = QPlainTextEdit(self.data.get("question", ""))
        self.question_edit.setFixedHeight(90)
        root.addWidget(self.question_edit)

        root.addWidget(QLabel("Answer"))
        self.answer_edit = QPlainTextEdit(self.data.get("answer", ""))
        self.answer_edit.setFixedHeight(64)
        root.addWidget(self.answer_edit)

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
        media_lay.addLayout(effect_form)
        root.addWidget(self.media_group)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )
        self.buttons = buttons
        _style_dialog_buttons(buttons)
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        _reorder_dialog_buttons(buttons)

        self._sync_type(self.type_combo.currentText())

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

    def _sync_type(self, qtype: str):
        required = _REQUIRED_MEDIA.get(qtype, ())
        self.image_row.setVisible("image" in required)
        self.audio_row.setVisible("audio" in required)
        self.video_row.setVisible("video" in required)
        self.url_row.setVisible(qtype == "spotify")
        self.pixel_size_spin.setVisible(qtype == "pixel_image")
        self.duration_spin.setVisible(qtype in ("pixel_image", "zoom_image"))
        self.start_zoom_spin.setVisible(qtype == "zoom_image")
        self.end_zoom_spin.setVisible(qtype == "zoom_image")
        self._hide_form_labels(qtype)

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
        lay = self.media_group.layout()
        if lay is None:
            return None
        for i in range(lay.count()):
            item = lay.itemAt(i)
            if isinstance(item.layout(), QFormLayout):
                return item.layout()
        return None

    def _browse_media(self, field: str):
        qtype = self.type_combo.currentText()
        if qtype == "audio_video_reveal" and field == "video":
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
        ):
            d.pop(key, None)
        if qtype in ("image", "pixel_image", "zoom_image"):
            d["image"] = self.image_edit.text().strip()
        if qtype in ("video", "audio_video_reveal"):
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
