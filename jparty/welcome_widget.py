"""Welcome / lobby widgets.

* :class:`WelcomeScreen` — the player-facing lobby screen (room code, QR,
  join URLs and team names).
* :class:`SessionSetupWidget` — the host-side lobby panel: pick a session
  folder, review its teams, check/reorder/skip boards and start the game.
"""

from __future__ import annotations

from pathlib import Path

import segno
from PyQt6.QtCore import QSize, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QGroupBox,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from jparty import theme
from jparty.editor import (
    SessionEditorDialog,
    _slug,
    new_session_data,
)
from jparty.icons import get_icon
from jparty.session import (
    SessionError,
    default_sessions_root,
    list_sessions,
    load_session,
    read_session_data,
    session_to_dict,
)


def _icon(btn, name: str, size: int = 14, tint: str | None = None):
    btn.setIcon(get_icon(name, tint))
    btn.setIconSize(QSize(size, size))
    return btn


def make_qr_pixmap(data: str, size: int = 300) -> QPixmap:
    """Render ``data`` as a crisp QR code (no external image files)."""
    qr = segno.make(data, error="m")
    matrix = qr.matrix
    border = 3
    n = len(matrix) + 2 * border
    img = QImage(n, n, QImage.Format.Format_RGB32)
    img.fill(QColor("#fbf6e9"))
    painter = QPainter(img)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#150f2b"))
    for r, row in enumerate(matrix):
        for c, val in enumerate(row):
            if val:
                painter.drawRect(c + border, r + border, 1, 1)
    painter.end()
    img = img.scaled(
        size,
        size,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.FastTransformation,
    )
    return QPixmap.fromImage(img)


class WelcomeScreen(QWidget):
    """Passive lobby/waiting screen shown on the player display."""

    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.game = game
        self.setObjectName("welcomePage")
        self._qr_url = None
        self._qr_size = 300
        self._qr_px_size = None
        self._scale = 1.0

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 12, 32, 12)
        root.setSpacing(4)
        root.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self.title_label = QLabel("NoParty")
        self.title_label.setObjectName("welcomeTitle")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.title_label)

        self.session_label = QLabel("")
        self.session_label.setTextFormat(Qt.TextFormat.PlainText)
        self.session_label.setObjectName("welcomeSubtitle")
        self.session_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.session_label.setWordWrap(True)
        root.addWidget(self.session_label)

        root.addSpacing(8)

        self.room_label = QLabel("ROOM CODE")
        self.room_label.setObjectName("metaLabel")
        self.room_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.room_label)

        self.code_label = QLabel("----")
        self.code_label.setObjectName("roomCode")
        self.code_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.code_label)

        self.qr_label = QLabel()
        self.qr_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr_label.setFixedSize(300, 300)
        root.addWidget(
            self.qr_label, 1, Qt.AlignmentFlag.AlignHCenter
        )

        self.url_label = QLabel("")
        self.url_label.setObjectName("metaLabel")
        self.url_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.url_label.setWordWrap(False)
        self.url_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        root.addWidget(self.url_label)

        self.fallback_label = QLabel("")
        self.fallback_label.setObjectName("welcomeSubtitle")
        self.fallback_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.fallback_label.setWordWrap(True)
        self.fallback_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        root.addWidget(self.fallback_label)

        self.hint_label = QLabel("Scan to join")
        self.hint_label.setObjectName("welcomeSubtitle")
        self.hint_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint_label.setWordWrap(True)
        root.addWidget(self.hint_label)

        self.teams_label = QLabel("")
        self.teams_label.setTextFormat(Qt.TextFormat.PlainText)
        self.teams_label.setObjectName("welcomeSubtitle")
        self.teams_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.teams_label.setWordWrap(True)
        root.addWidget(self.teams_label)

        game.session_changed.connect(lambda *_: self.refresh())
        game.teams_changed.connect(self.refresh)
        game.phase_changed.connect(lambda *_: self.refresh())
        self.refresh()

    def paintEvent(self, event):
        theme.paint_page_background(self)

    def set_scale(self, scale: float):
        self._scale = scale
        root = self.layout()
        root.setContentsMargins(
            int(round(32 * scale)),
            int(round(12 * scale)),
            int(32 * scale),
            int(round(12 * scale)),
        )
        root.setSpacing(max(2, int(round(4 * scale))))
        self.setStyleSheet(
            f"""
QLabel#welcomeTitle {{ font-size: {int(round(40 * scale))}px; color: {theme.ACCENT}; font-weight: 900; }}
QLabel#roomCode {{ font-size: {int(round(30 * scale))}px; color: {theme.ACCENT}; }}
QLabel#metaLabel {{ font-size: {int(round(16 * scale))}px; color: {theme.MUTED}; }}
QLabel#welcomeSubtitle {{ font-size: {int(round(15 * scale))}px; color: {theme.MUTED}; }}
"""
        )
        qr_size = max(160, int(round(300 * scale)))
        if qr_size != self._qr_size:
            self._qr_size = qr_size
            self.qr_label.setFixedSize(qr_size, qr_size)
            self._qr_px_size = None
            self.refresh()

    def refresh(self):
        session = self.game.session
        self.session_label.setText(
            f"{session.name}" if getattr(session, "boards", None) else "No session loaded"
        )

        controller = self.game.controller
        code = getattr(controller, "room_code", "----")
        self.code_label.setText(code)

        urls = []
        if hasattr(controller, "join_urls"):
            try:
                urls = controller.join_urls()
            except Exception:
                urls = []
        if urls:
            primary = urls[0][1]
            self.url_label.setText(primary)
            if len(urls) > 1:
                self.fallback_label.setText(f"Local fallback: {urls[1][1]}")
            else:
                self.fallback_label.setText("")
            size = self._qr_size
            if primary != self._qr_url or size != self._qr_px_size:
                self._qr_url = primary
                self._qr_px_size = size
                self.qr_label.setPixmap(make_qr_pixmap(primary, size))
        else:
            self.url_label.setText("")
            self.fallback_label.setText("")
            self.qr_label.clear()

        names = [t.name for t in getattr(session, "teams", [])]
        if names:
            self.teams_label.setText("Teams: " + ", ".join(names))
        else:
            self.teams_label.setText("No teams yet.")


class SessionSetupWidget(QWidget):
    """Host-side lobby panel (choose session, boards/order, start game)."""

    def __init__(self, game, sessions_root=None, parent=None):
        super().__init__(parent)
        self.game = game
        self.sessions_root = (
            Path(sessions_root) if sessions_root is not None else default_sessions_root()
        )
        self._updating = False

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(10)

        title = QLabel("NoParty")
        title.setObjectName("welcomeTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(title)

        session_row = QHBoxLayout()
        session_row.addWidget(QLabel("Session:"))
        self.session_combo = QComboBox()
        self.session_combo.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed
        )
        self.session_combo.activated.connect(self._on_combo_activated)
        session_row.addWidget(self.session_combo, 1)
        self.browse_btn = _icon(QPushButton("Open folder…"), "folder")
        self.browse_btn.clicked.connect(self._on_browse)
        session_row.addWidget(self.browse_btn)
        self.refresh_btn = _icon(QPushButton("Refresh"), "reset")
        self.refresh_btn.clicked.connect(self._on_refresh)
        session_row.addWidget(self.refresh_btn)
        root.addLayout(session_row)

        action_row = QHBoxLayout()
        action_row.addStretch(1)
        self.edit_session_btn = _icon(QPushButton("Edit session…"), "edit")
        self.edit_session_btn.setToolTip("Edit this session")
        self.edit_session_btn.clicked.connect(self._on_edit_session)
        action_row.addWidget(self.edit_session_btn)
        self.new_session_btn = _icon(QPushButton("New session…"), "add")
        self.new_session_btn.setToolTip("Create a new session folder in the editor")
        self.new_session_btn.clicked.connect(self._on_new_session)
        action_row.addWidget(self.new_session_btn)
        root.addLayout(action_row)

        self.summary_label = QLabel("")
        self.summary_label.setObjectName("metaLabel")
        self.summary_label.setWordWrap(True)
        root.addWidget(self.summary_label)

        self.team_label = QLabel("")
        self.team_label.setObjectName("welcomeSubtitle")
        self.team_label.setWordWrap(True)
        root.addWidget(self.team_label)

        boards_group = QGroupBox("Boards to play (in this order)")
        boards_lay = QVBoxLayout(boards_group)
        boards_lay.setSpacing(6)
        hint = QLabel("Uncheck to skip. Final Question follows the last board.")
        hint.setObjectName("welcomeSubtitle")
        hint.setWordWrap(True)
        boards_lay.addWidget(hint)

        list_row = QHBoxLayout()
        self.board_list = QListWidget()
        self.board_list.itemChanged.connect(self._on_board_item_changed)
        self.board_list.currentRowChanged.connect(self._on_board_row_changed)
        list_row.addWidget(self.board_list, 1)

        order_col = QVBoxLayout()
        self.up_btn = _icon(QPushButton(), "up")
        self.up_btn.setToolTip("Move the selected board up")
        self.up_btn.clicked.connect(lambda: self._move_board(-1))
        order_col.addWidget(self.up_btn)
        self.down_btn = _icon(QPushButton(), "down")
        self.down_btn.setToolTip("Move the selected board down")
        self.down_btn.clicked.connect(lambda: self._move_board(1))
        order_col.addWidget(self.down_btn)
        order_col.addStretch(1)
        list_row.addLayout(order_col)
        boards_lay.addLayout(list_row, 1)
        root.addWidget(boards_group, 1)

        self.start_btn = _icon(QPushButton("Start game"), "play", 18, "#1a1427")
        self.start_btn.setObjectName("primaryButton")
        self.start_btn.setMinimumHeight(44)
        self.start_btn.clicked.connect(self._on_start)
        root.addWidget(self.start_btn)

        game.session_changed.connect(self._on_game_session_changed)
        game.teams_changed.connect(self._on_teams_changed)

        self._populate_sessions()
        self._sync_from_game()

    # ------------------------------------------------------------------
    # session selection
    # ------------------------------------------------------------------

    def _populate_sessions(self):
        current_path = None
        if self.session_combo.currentIndex() >= 0:
            current_path = self.session_combo.currentData()
        self.session_combo.blockSignals(True)
        self.session_combo.clear()
        for path in list_sessions(self.sessions_root):
            self.session_combo.addItem(path.name, str(path))
        if current_path:
            self._ensure_combo_path(current_path)
        self.session_combo.blockSignals(False)

    def _ensure_combo_path(self, path):
        path = str(path)
        for i in range(self.session_combo.count()):
            if self.session_combo.itemData(i) == path:
                self.session_combo.setCurrentIndex(i)
                return i
        self.session_combo.blockSignals(True)
        self.session_combo.addItem(Path(path).name, path)
        idx = self.session_combo.count() - 1
        self.session_combo.setCurrentIndex(idx)
        self.session_combo.blockSignals(False)
        return idx

    def _on_combo_activated(self, index):
        if index < 0:
            return
        path = self.session_combo.itemData(index)
        if path:
            self._open_session(path)

    def _on_refresh(self):
        self._populate_sessions()
        self._sync_from_game()

    def _on_browse(self):
        folder = QFileDialog.getExistingDirectory(
            self, "Open session folder", str(self.sessions_root)
        )
        if not folder:
            return
        self._ensure_combo_path(folder)
        self._open_session(folder)

    def _open_session(self, path: str):
        try:
            session = load_session(path)
        except SessionError as e:
            details = "\n".join(f"• {err}" for err in e.errors[:12]) or str(e)
            QMessageBox.warning(
                self, "Invalid session", f"Could not load {path}:\n\n{details}"
            )
            self._sync_from_game()
            return
        if not self.game.load_session(session):
            return
        self._sync_from_game()

    def _on_session_folder_loaded(self, folder: str):
        """Reload ``folder`` from disk into the lobby and select it."""
        try:
            session = load_session(folder)
        except SessionError as e:
            details = "\n".join(f"• {err}" for err in e.errors[:12]) or str(e)
            QMessageBox.warning(self, "Invalid session", str(e) + "\n\n" + details)
            return False
        if not self.game.load_session(session):
            return False
        self._populate_sessions()
        self._ensure_combo_path(str(Path(folder).resolve()))
        self._sync_from_game()
        return True

    def _on_edit_session(self):
        session = getattr(self.game, "session", None)
        folder = getattr(session, "path", None)
        if session is None or folder is None:
            return
        if not (Path(folder) / "session.json").is_file():
            QMessageBox.information(
                self,
                "No session file",
                "This session has no session.json on disk yet — use "
                "\u201cNew session\u2026\u201d to create one.",
            )
            return
        try:
            data = read_session_data(folder)
        except SessionError:
            data = session_to_dict(session)
        dlg = SessionEditorDialog(data, folder, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.saved_path:
            self._on_session_folder_loaded(str(Path(folder)))

    def _on_new_session(self):
        name, ok = QInputDialog.getText(self, "New session", "Session name:")
        if not ok or not name.strip():
            return
        self.sessions_root.mkdir(parents=True, exist_ok=True)
        parent = QFileDialog.getExistingDirectory(
            self, "Choose where to create the session folder", str(self.sessions_root)
        )
        if not parent:
            return
        folder = Path(parent) / _slug(name, "session")
        if folder.exists() and any(folder.iterdir()):
            QMessageBox.warning(
                self,
                "Folder already exists",
                f"{folder}\n\nPick another location or a different session name.",
            )
            return
        dlg = SessionEditorDialog(new_session_data(name), folder, self)
        if dlg.exec() == QDialog.DialogCode.Accepted and dlg.saved_path:
            self._on_session_folder_loaded(str(folder))

    def _on_game_session_changed(self, session):
        if self._updating:
            return
        self._sync_from_game()

    def _on_teams_changed(self):
        self._refresh_team_label()

    def _sync_from_game(self):
        self._updating = True
        try:
            session = self.game.session
            session_path = getattr(session, "path", None)
            has_boards = bool(getattr(session, "boards", []))
            if has_boards and session_path is not None:
                self._ensure_combo_path(str(session_path))
            self._rebuild_board_list()
            if has_boards:
                n_q = sum(
                    len(cat.questions)
                    for board in session.boards
                    for cat in board.categories
                )
                self.summary_label.setText(
                    f"{session.name}: {len(session.teams)} teams · "
                    f"{len(session.boards)} boards · {n_q} questions"
                )
            else:
                self.summary_label.setText("No session loaded.")
            self._refresh_team_label()
            self.edit_session_btn.setEnabled(
                bool(
                    has_boards
                    and session_path is not None
                    and (Path(session_path) / "session.json").is_file()
                )
            )
            self._update_start_enabled()
        finally:
            self._updating = False

    def _refresh_team_label(self):
        names = [t.name for t in getattr(self.game.session, "teams", [])]
        self.team_label.setText(
            "Teams: " + ", ".join(names)
            if names
            else "No teams yet."
        )

    # ------------------------------------------------------------------
    # boards
    # ------------------------------------------------------------------

    def _rebuild_board_list(self):
        self.board_list.blockSignals(True)
        self.board_list.clear()
        for board in getattr(self.game.session, "boards", []):
            values = " / ".join(str(v) for v in board.value_rows)
            item = QListWidgetItem(f"{board.name}   (×{board.multiplier:g})")
            item.setToolTip(f"Question values: {values}")
            item.setFlags(
                Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
            )
            item.setCheckState(Qt.CheckState.Checked)
            item.setData(Qt.ItemDataRole.UserRole, board.id)
            self.board_list.addItem(item)
        self.board_list.blockSignals(False)
        if self.board_list.count():
            self.board_list.setCurrentRow(0)
        self._on_board_row_changed(self.board_list.currentRow())

    def _on_board_item_changed(self, _item):
        if not self._updating:
            self._update_start_enabled()

    def _on_board_row_changed(self, row):
        self.up_btn.setEnabled(row > 0)
        self.down_btn.setEnabled(0 <= row < self.board_list.count() - 1)

    def _move_board(self, delta: int):
        row = self.board_list.currentRow()
        new_row = row + delta
        if row < 0 or not (0 <= new_row < self.board_list.count()):
            return
        item = self.board_list.takeItem(row)
        self.board_list.insertItem(new_row, item)
        self.board_list.setCurrentRow(new_row)

    def selected_boards(self):
        by_id = {b.id: b for b in getattr(self.game.session, "boards", [])}
        ordered = []
        for i in range(self.board_list.count()):
            item = self.board_list.item(i)
            if item.checkState() == Qt.CheckState.Checked:
                board = by_id.get(item.data(Qt.ItemDataRole.UserRole))
                if board is not None:
                    ordered.append(board)
        return ordered

    def _update_start_enabled(self):
        self.start_btn.setEnabled(
            bool(getattr(self.game.session, "boards", []))
            and bool(self.selected_boards())
        )

    def _on_start(self):
        boards = self.selected_boards()
        if not boards:
            QMessageBox.information(
                self, "Start game", "Tick at least one board to play."
            )
            return
        self.game.start_game(boards)
