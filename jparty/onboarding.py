"""Pre-game onboarding pages and shared team-roster display widgets."""

from __future__ import annotations

import time

from PyQt6.QtCore import QRect, QRectF, QSize, Qt, QTimer
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from jparty import theme
from jparty.constants import DEVICE_OFFLINE_GRACE_SEC
from jparty.utils import ElidedLabel


def connected_devices(game) -> list:
    """Connected non-kicked devices plus briefly offline ones in grace."""
    controller = getattr(game, "controller", None)
    if controller is None:
        return []
    lock = getattr(controller, "_lock", None)
    if lock is not None:
        with lock:
            devices = list(controller.devices.values())
    else:
        devices = list(getattr(controller, "devices", {}).values())
    now = time.monotonic()
    visible = []
    for dev in devices:
        if getattr(dev, "kicked", False):
            continue
        if getattr(dev, "ws", None) is not None:
            visible.append(dev)
            continue
        since = getattr(dev, "disconnected_at", None)
        if since is not None and now - since < DEVICE_OFFLINE_GRACE_SEC:
            visible.append(dev)
    return visible


class _FusionRosterCard(QFrame):
    """Unified team box (cream card, coloured tab, hard shadow)."""

    def __init__(self, tab_color: str, parent=None):
        super().__init__(parent)
        self.tab_color = tab_color
        self.ui_scale = 1.0
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def paintEvent(self, event):
        s = max(0.5, float(getattr(self, "ui_scale", 1.0)))
        highlight = bool(self.property("highlight"))
        painter = QPainter(self)
        theme.paint_fusion_team_box(
            painter, self.rect(), self.tab_color,
            offset=max(1, int(round((9 if highlight else 6) * s))),
            border=max(1, int(round(4 * s))),
            tab_w=max(6, int(round(26 * s))),
            fill=theme.YELLOW if highlight else theme.CREAM,
        )
        painter.end()


class TeamRosterWidget(QWidget):
    """Compact score-card-style strip with team names + horizontal player names.

    Used by the lobby and the onboarding start/ready pages, matching the
    bottom score-card strip's size and visual language.
    """

    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.game = game
        self._scale = 1.0
        self._team_sig = None
        self._device_sig = None
        self._dirty = False
        self._cards: dict[str, QFrame] = {}
        self._name_labels: dict[str, QLabel] = {}
        self._user_labels: dict[tuple[str, str], QLabel] = {}
        self._empty_labels: dict[str, QLabel] = {}
        self._users_layouts: dict[str, QGridLayout] = {}
        self._team_user_sig: dict[str, tuple] = {}
        self._lit_until: dict[tuple[str, str], float] = {}
        self._max_users = 0
        self._last_width = 0

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(10)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(0)

        self._light_timer = QTimer(self)
        self._light_timer.setInterval(40)
        self._light_timer.timeout.connect(self._expire_lights)

        for sig in (
            game.session_changed,
            game.teams_changed,
            game.devices_changed,
        ):
            sig.connect(self.refresh)
        self.refresh(force=True)

    # ---- scale/layout -----------------------------------------------------

    def set_scale(self, scale: float) -> None:
        self._scale = float(scale)
        s = self._scale
        self._layout.setSpacing(max(4, int(round(10 * s))))
        pad_x = int(round(10 * s))
        pad_y = int(round(8 * s))
        for card in self._cards.values():
            if theme.is_fusion():
                card.ui_scale = s
                card.update()
            lay = card.layout()
            if lay is not None:
                if theme.is_fusion():
                    lay.setContentsMargins(
                        int(round(50 * s)), int(round(16 * s)),
                        int(round(24 * s)), int(round(16 * s)),
                    )
                else:
                    lay.setContentsMargins(pad_x, pad_y, pad_x, pad_y)
        grid_gap_x = max(4, int(round(14 * s)))
        grid_gap_y = max(1, int(round(2 * s)))
        for users_grid in self._users_layouts.values():
            users_grid.setHorizontalSpacing(grid_gap_x)
            users_grid.setVerticalSpacing(grid_gap_y)
        self._update_height()
        self._apply_label_styles()

    def _update_height(self) -> None:
        s = self._scale
        if not self._cards:
            self.setFixedHeight(0)
            return
        # Keep team boxes visible even before any phone joins (or after the
        # last player disconnects), with an empty roster placeholder. Reserve
        # two rows up front so the third/fourth player joining cannot push the
        # panels above the roster.
        rows = max(2, (self._max_users + 1) // 2)
        base = 122 if theme.is_fusion() else 88
        self.setFixedHeight(int(round((base + (rows - 1) * 30) * s)))

    def _apply_label_styles(self) -> None:
        s = self._scale
        team_count = max(1, len(self._cards))
        width = self.width() if self.width() > 80 else int(1800 * s)
        card_w = max(110.0, width / team_count)
        col_w = max(48.0, card_w / 2.0 - 16 * s)
        max_user_len = max(
            (len(label.text()) for label in self._user_labels.values()), default=1
        )
        fit_user = int(col_w / max(1.0, 0.62 * max(1, max_user_len)))
        empty_px = max(int(round(19 * s)), min(int(round(21 * s)), fit_user))
        max_team_len = max(
            (len(label.text()) for label in self._name_labels.values()), default=1
        )
        fit_team = int(card_w / max(1.0, 0.62 * max(1, max_team_len)))
        if theme.is_fusion():
            user_px = max(int(round(14 * s)), min(int(round(26 * s)), fit_user))
            name_px = max(int(round(16 * s)), min(int(round(31 * s)), fit_team))
        else:
            user_px = max(int(round(15 * s)), min(int(round(23 * s)), fit_user))
            name_px = max(int(round(13 * s)), min(int(round(17 * s)), fit_team))
        if theme.is_fusion():
            self.setStyleSheet(
                f"QLabel#teamName {{ font-size: {name_px}px; }}"
                f"QLabel#rosterUser {{ font-size: {user_px}px; font-weight: 700; }}"
                f"QLabel#rosterEmpty {{ font-size: {empty_px}px; font-weight: 700; }}"
            )
        else:
            self.setStyleSheet(
                f"QLabel#teamName {{ font-size: {name_px}px; }}"
                f"QLabel#rosterUser {{ font-size: {user_px}px; font-weight: 800; }}"
                f"QLabel#rosterEmpty {{ font-size: {empty_px}px; font-weight: 600; }}"
            )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if abs(self.width() - self._last_width) > 2 and self._cards:
            self._last_width = self.width()
            self._apply_label_styles()

    # ---- construction -----------------------------------------------------

    def _populate_team_users(self, team_id: str, users: list) -> None:
        layout = self._users_layouts.get(team_id)
        if layout is None:
            return
        existing = {
            key[1]: label
            for key, label in self._user_labels.items()
            if key[0] == team_id
        }
        desired_ids = {d.id for d in users}
        for dev_id, label in list(existing.items()):
            if dev_id not in desired_ids:
                label.hide()
                label.deleteLater()
                del self._user_labels[(team_id, dev_id)]
                existing.pop(dev_id, None)
        while layout.count():
            layout.takeAt(0)
        placeholder = self._empty_labels.pop(team_id, None)
        if placeholder is not None:
            placeholder.hide()
            placeholder.deleteLater()
        if users:
            cols = 2
            for i, dev in enumerate(users):
                label = existing.get(dev.id)
                if label is None:
                    label = QLabel(dev.name)
                    label.setObjectName("rosterUser")
                    label.setTextFormat(Qt.TextFormat.PlainText)
                    label.setAlignment(
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                        if theme.is_fusion()
                        else Qt.AlignmentFlag.AlignCenter
                    )
                    label.setProperty("lit", False)
                    if theme.is_fusion():
                        label.setSizePolicy(
                            QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred
                        )
                    self._user_labels[(team_id, dev.id)] = label
                elif label.text() != dev.name:
                    label.setText(dev.name)
                offline = getattr(dev, "ws", None) is None
                if bool(label.property("offline")) != offline:
                    label.setProperty("offline", offline)
                    label.setToolTip("offline - reconnecting" if offline else "")
                    theme.repolish(label)
                row, col = i // cols, i % cols
                if len(users) == 1 or (i == len(users) - 1 and col == 0):
                    layout.addWidget(label, row, 0, 1, 2)
                else:
                    layout.addWidget(label, row, col)
                label.show()
            layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        else:
            empty = QLabel("No players yet")
            empty.setObjectName("rosterEmpty")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(empty, 0, 0, 1, 2)
            layout.setAlignment(empty, Qt.AlignmentFlag.AlignCenter)
            self._empty_labels[team_id] = empty
        self._team_user_sig[team_id] = tuple(
            (d.id, d.name, d.ws is not None) for d in users
        )

    def _rebuild(self, teams, by_team) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self._cards.clear()
        self._name_labels.clear()
        self._user_labels.clear()
        self._empty_labels.clear()
        self._users_layouts.clear()
        self._team_user_sig.clear()
        self._lit_until.clear()
        self._light_timer.stop()

        s = self._scale
        pad_x = int(round(10 * s))
        pad_y = int(round(8 * s))
        team_colors = theme.TEAM_COLORS if theme.is_fusion() else []
        for idx, team in enumerate(teams):
            if theme.is_fusion():
                card = _FusionRosterCard(team_colors[idx % len(team_colors)])
                card.ui_scale = s
            else:
                card = QFrame()
                card.setObjectName("teamCard")
                card.setProperty("highlight", False)
            card.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
            )
            lay = QVBoxLayout(card)
            if theme.is_fusion():
                lay.setContentsMargins(
                    int(round(50 * s)), int(round(16 * s)),
                    int(round(24 * s)), int(round(16 * s)),
                )
                lay.setSpacing(int(round(8 * s)))
            else:
                lay.setContentsMargins(pad_x, pad_y, pad_x, pad_y)
                lay.setSpacing(max(1, int(round(2 * s))))

            if theme.is_fusion():
                name = ElidedLabel(team.name)
                name.setAlignment(
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                )
                name.setToolTip(team.name)
            else:
                name = QLabel(team.name)
                name.setAlignment(Qt.AlignmentFlag.AlignCenter)
                name.setWordWrap(False)
            name.setObjectName("teamName")
            name.setTextFormat(Qt.TextFormat.PlainText)
            lay.addWidget(name, 0)
            self._name_labels[team.id] = name

            users = sorted(
                by_team.get(team.id, []), key=lambda d: d.name.lower()
            )
            users_grid = QGridLayout()
            users_grid.setContentsMargins(0, 0, 0, 0)
            users_grid.setHorizontalSpacing(max(4, int(round(14 * s))))
            users_grid.setVerticalSpacing(max(1, int(round(2 * s))))
            if theme.is_fusion():
                users_grid.setColumnStretch(2, 1)
            users_grid.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                if theme.is_fusion()
                else Qt.AlignmentFlag.AlignCenter
            )
            self._users_layouts[team.id] = users_grid
            lay.addLayout(users_grid, 1)

            self._layout.addWidget(card, 1)
            self._cards[team.id] = card
            self._populate_team_users(team.id, users)
        self._update_height()
        self._apply_label_styles()
        self._sync_highlights()

    def refresh(self, force: bool = False) -> None:
        # Hidden onboarding/lobby rosters only need to catch up when shown;
        # avoid rebuilding off-screen copies on every phone join.
        if not force and not self.isVisible():
            self._dirty = True
            return
        self._dirty = False
        g = self.game
        teams = list(getattr(g.session, "teams", []))
        devices = connected_devices(g)
        by_team: dict[str, list] = {}
        for dev in devices:
            by_team.setdefault(dev.team_id, []).append(dev)
        team_sig = tuple((team.id, team.name) for team in teams)
        device_sig = tuple(
            sorted(
                (dev.id, dev.name, dev.team_id, dev.ws is not None)
                for dev in devices
            )
        )
        if team_sig != self._team_sig:
            self._team_sig = team_sig
            self._device_sig = device_sig
            self._rebuild(teams, by_team)
        elif device_sig != self._device_sig:
            self._device_sig = device_sig
            for team in teams:
                users = sorted(
                    by_team.get(team.id, []), key=lambda d: d.name.lower()
                )
                desired = tuple((d.id, d.name, d.ws is not None) for d in users)
                if self._team_user_sig.get(team.id) != desired:
                    self._populate_team_users(team.id, users)
        team_ids = {team.id for team in teams}
        self._max_users = max(
            (len(by_team.get(team_id, [])) for team_id in team_ids), default=0
        )
        self._update_height()
        self._apply_label_styles()
        self._sync_highlights()

    def showEvent(self, event):
        super().showEvent(event)
        if self._dirty:
            self.refresh(force=True)

    # ---- buzzer test lights ----------------------------------------------

    def flash(self, team_id: str, device_id: str) -> None:
        key = (team_id, device_id)
        if key not in self._user_labels:
            return
        self._lit_until[key] = time.monotonic() + 0.8
        self._sync_highlights()
        if not self._light_timer.isActive():
            self._light_timer.start()

    def _expire_lights(self) -> None:
        now = time.monotonic()
        self._lit_until = {
            key: until for key, until in self._lit_until.items() if until > now
        }
        self._sync_highlights()
        if not self._lit_until:
            self._light_timer.stop()

    def _sync_highlights(self) -> None:
        now = time.monotonic()
        lit_keys = {key for key, until in self._lit_until.items() if until > now}
        for key, label in self._user_labels.items():
            is_lit = key in lit_keys
            if bool(label.property("lit")) != is_lit:
                label.setProperty("lit", is_lit)
                theme.repolish(label)
        for team_id, card in self._cards.items():
            is_lit = any(team == team_id for team, _dev in lit_keys)
            if bool(card.property("highlight")) != is_lit:
                card.setProperty("highlight", is_lit)
                theme.repolish(card)

    def clear_lights(self) -> None:
        self._lit_until.clear()
        self._light_timer.stop()
        self._sync_highlights()


class BuzzerTestGrid(QWidget):
    """Stage-style buzzer test: wide team columns with chunky player pills."""

    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.game = game
        self._scale = 1.0
        self._team_sig = None
        self._device_sig = None
        self._dirty = False
        self._cards: dict[str, QFrame] = {}
        self._user_labels: dict[tuple[str, str], QLabel] = {}
        self._empty_labels: dict[str, QLabel] = {}
        self._grids: dict[str, QGridLayout] = {}
        self._team_user_sig: dict[str, tuple] = {}
        self._lit_until: dict[tuple[str, str], float] = {}
        self._columns = 2
        self._last_width = 0

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(24)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)

        self._light_timer = QTimer(self)
        self._light_timer.setInterval(40)
        self._light_timer.timeout.connect(self._expire_lights)

        for sig in (
            game.session_changed,
            game.teams_changed,
            game.devices_changed,
        ):
            sig.connect(self.refresh)
        self.refresh(force=True)

    def set_scale(self, scale: float) -> None:
        self._scale = float(scale)
        s = self._scale
        self._layout.setSpacing(max(6, int(round(24 * s))))
        for grid in self._grids.values():
            grid.setSpacing(max(4, int(round(12 * s))))
        pad = max(6, int(round(24 * s)))
        for card in self._cards.values():
            if theme.is_fusion():
                card.ui_scale = s
                card.update()
            lay = card.layout()
            if lay is not None:
                if theme.is_fusion():
                    lay.setContentsMargins(
                        int(round(50 * s)), int(round(16 * s)),
                        int(round(24 * s)), int(round(16 * s)),
                    )
                    lay.setSpacing(int(round(8 * s)))
                else:
                    lay.setContentsMargins(pad, pad, pad, pad)
        pill_h = max(
            34,
            int(round((40 if theme.is_fusion() else 68) * s)),
        )
        for label in self._user_labels.values():
            label.setMinimumHeight(pill_h)
        self._apply_label_styles()

    def _apply_label_styles(self) -> None:
        s = self._scale
        team_count = max(1, len(self._cards))
        cols = max(1, self._columns)
        width = self.width() if self.width() > 80 else int(1800 * s)
        card_w = max(130.0, width / team_count)
        col_w = max(52.0, card_w / cols - 34 * s)
        max_user_len = max(
            (len(label.text()) for label in self._user_labels.values()), default=1
        )
        pill_fit = int(col_w / max(1.0, 0.62 * max(1, max_user_len)))
        if theme.is_fusion():
            title_px = max(int(round(18 * s)), min(int(round(31 * s)), int(card_w / 11.0 / s * s)))
            empty_px = max(int(round(16 * s)), min(int(round(26 * s)), pill_fit))
            pad_y = int(round(2 * s))
            pad_x = int(round(8 * s))
            radius = 0
            base_pill_px = int(round(26 * s))
            self.setStyleSheet(
                f"QLabel#buzzerTeamTitle {{ font-size: {title_px}px; }}"
                f"QLabel#buzzerPlayerPill {{ font-size: {base_pill_px}px; "
                f"padding: {pad_y}px {pad_x}px; border-radius: {radius}px; }}"
                f"QLabel#buzzerEmpty {{ font-size: {empty_px}px; }}"
            )
            min_px = int(round(14 * s))
            grid_gap = max(4, int(round(12 * s)))
            for (team_id, _dev_id), label in self._user_labels.items():
                span = 1
                grid = self._grids.get(team_id)
                if grid is not None:
                    idx = grid.indexOf(label)
                    if idx >= 0:
                        _r, _c, _rs, cs = grid.getItemPosition(idx)
                        span = max(1, cs)
                available = col_w * span + (span - 1) * grid_gap
                fit = int(available / max(1.0, 0.62 * max(1, len(label.text()))))
                px = max(min_px, min(base_pill_px, fit))
                label.setStyleSheet(f"font-size: {px}px;")
        else:
            pill_px = max(int(round(14 * s)), min(int(round(22 * s)), pill_fit))
            title_px = int(round(36 * s))
            empty_px = max(int(round(19 * s)), min(int(round(22 * s)), pill_fit))
            pad_y = int(round(14 * s))
            pad_x = int(round(12 * s))
            radius = int(round(12 * s))
            self.setStyleSheet(
                f"QLabel#buzzerTeamTitle {{ font-size: {title_px}px; }}"
                f"QLabel#buzzerPlayerPill {{ font-size: {pill_px}px; "
                f"padding: {pad_y}px {pad_x}px; border-radius: {radius}px; }}"
                f"QLabel#buzzerEmpty {{ font-size: {empty_px}px; }}"
            )
        pill_h = max(32, int(round(62 * s)))
        for label in self._user_labels.values():
            label.setMinimumHeight(pill_h)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if abs(self.width() - self._last_width) > 2 and self._cards:
            self._last_width = self.width()
            self._apply_label_styles()

    def _populate_team_users(self, team_id: str, users: list) -> None:
        grid = self._grids.get(team_id)
        if grid is None:
            return
        existing = {
            key[1]: label
            for key, label in self._user_labels.items()
            if key[0] == team_id
        }
        desired_ids = {d.id for d in users}
        for dev_id, label in list(existing.items()):
            if dev_id not in desired_ids:
                label.hide()
                label.deleteLater()
                del self._user_labels[(team_id, dev_id)]
                existing.pop(dev_id, None)
        while grid.count():
            grid.takeAt(0)
        placeholder = self._empty_labels.pop(team_id, None)
        if placeholder is not None:
            placeholder.hide()
            placeholder.deleteLater()
        s = self._scale
        cols = max(1, self._columns)
        pill_h = max(32, int(round(62 * s)))
        if users:
            for i, dev in enumerate(users):
                label = existing.get(dev.id)
                if label is None:
                    label = QLabel(dev.name)
                    label.setObjectName("buzzerPlayerPill")
                    label.setTextFormat(Qt.TextFormat.PlainText)
                    label.setAlignment(
                        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                        if theme.is_fusion()
                        else Qt.AlignmentFlag.AlignCenter
                    )
                    label.setMinimumHeight(pill_h)
                    label.setSizePolicy(
                        QSizePolicy.Policy.Maximum
                        if theme.is_fusion()
                        else QSizePolicy.Policy.Expanding,
                        QSizePolicy.Policy.Preferred,
                    )
                    label.setProperty("lit", False)
                    self._user_labels[(team_id, dev.id)] = label
                elif label.text() != dev.name:
                    label.setText(dev.name)
                offline = getattr(dev, "ws", None) is None
                if bool(label.property("offline")) != offline:
                    label.setProperty("offline", offline)
                    label.setToolTip("offline - reconnecting" if offline else "")
                    theme.repolish(label)
                if cols == 1:
                    grid.addWidget(label, i, 0)
                else:
                    row, col = i // 2, i % 2
                    if len(users) == 1 or (i == len(users) - 1 and col == 0):
                        grid.addWidget(label, row, 0, 1, 2)
                    else:
                        grid.addWidget(label, row, col)
                label.show()
            for c in range(cols):
                grid.setColumnStretch(c, 1)
        else:
            empty = QLabel("No players yet")
            empty.setObjectName("buzzerEmpty")
            empty.setAlignment(
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                if theme.is_fusion()
                else Qt.AlignmentFlag.AlignCenter
            )
            grid.addWidget(empty, 0, 0, 1, cols)
            self._empty_labels[team_id] = empty
        self._team_user_sig[team_id] = tuple(
            (d.id, d.name, d.ws is not None) for d in users
        )
        if theme.is_fusion():
            self._apply_label_styles()

    def _rebuild(self, teams, by_team) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()
        self._cards.clear()
        self._user_labels.clear()
        self._empty_labels.clear()
        self._grids.clear()
        self._team_user_sig.clear()
        self._lit_until.clear()
        self._light_timer.stop()

        s = self._scale
        pad = max(6, int(round(24 * s)))
        self._columns = 1 if len(teams) > 3 else 2
        team_colors = theme.TEAM_COLORS if theme.is_fusion() else []
        for idx, team in enumerate(teams):
            if theme.is_fusion():
                card = _FusionRosterCard(team_colors[idx % len(team_colors)])
                card.ui_scale = s
            else:
                card = QFrame()
                card.setObjectName("teamCard")
                card.setProperty("highlight", False)
            card.setSizePolicy(
                QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
            )
            lay = QVBoxLayout(card)
            if theme.is_fusion():
                lay.setContentsMargins(
                    int(round(50 * s)), int(round(16 * s)),
                    int(round(24 * s)), int(round(16 * s)),
                )
                lay.setSpacing(int(round(8 * s)))
            else:
                lay.setContentsMargins(pad, pad, pad, pad)
                lay.setSpacing(max(4, int(round(12 * s))))

            if theme.is_fusion():
                title = ElidedLabel(team.name)
                title.setAlignment(
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                )
                title.setToolTip(team.name)
            else:
                title = QLabel(team.name)
                title.setAlignment(Qt.AlignmentFlag.AlignCenter)
                title.setWordWrap(True)
            title.setObjectName("buzzerTeamTitle")
            title.setTextFormat(Qt.TextFormat.PlainText)
            lay.addWidget(title)

            users = sorted(
                by_team.get(team.id, []), key=lambda d: d.name.lower()
            )
            grid = QGridLayout()
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(max(4, int(round(12 * s))))
            if theme.is_fusion():
                grid.setColumnStretch(2, 1)
                grid.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
            self._grids[team.id] = grid
            lay.addLayout(grid)

            self._layout.addWidget(card, 1)
            self._cards[team.id] = card
            self._populate_team_users(team.id, users)
        self._apply_label_styles()
        self._sync_highlights()

    def refresh(self, force: bool = False) -> None:
        if not force and not self.isVisible():
            self._dirty = True
            return
        self._dirty = False
        g = self.game
        teams = list(getattr(g.session, "teams", []))
        devices = connected_devices(g)
        by_team: dict[str, list] = {}
        for dev in devices:
            by_team.setdefault(dev.team_id, []).append(dev)
        team_sig = tuple((team.id, team.name) for team in teams)
        device_sig = tuple(
            sorted(
                (dev.id, dev.name, dev.team_id, dev.ws is not None)
                for dev in devices
            )
        )
        if team_sig != self._team_sig:
            self._team_sig = team_sig
            self._device_sig = device_sig
            self._rebuild(teams, by_team)
        elif device_sig != self._device_sig:
            self._device_sig = device_sig
            for team in teams:
                users = sorted(
                    by_team.get(team.id, []), key=lambda d: d.name.lower()
                )
                desired = tuple((d.id, d.name, d.ws is not None) for d in users)
                if self._team_user_sig.get(team.id) != desired:
                    self._populate_team_users(team.id, users)
        self._sync_highlights()

    def showEvent(self, event):
        super().showEvent(event)
        if self._dirty:
            self.refresh(force=True)

    def flash(self, team_id: str, device_id: str) -> None:
        key = (team_id, device_id)
        if key not in self._user_labels:
            return
        self._lit_until[key] = time.monotonic() + 0.8
        self._sync_highlights()
        if not self._light_timer.isActive():
            self._light_timer.start()

    def _expire_lights(self) -> None:
        now = time.monotonic()
        self._lit_until = {
            key: until for key, until in self._lit_until.items() if until > now
        }
        self._sync_highlights()
        if not self._lit_until:
            self._light_timer.stop()

    def _sync_highlights(self) -> None:
        now = time.monotonic()
        lit_keys = {key for key, until in self._lit_until.items() if until > now}
        for key, label in self._user_labels.items():
            is_lit = key in lit_keys
            if bool(label.property("lit")) != is_lit:
                label.setProperty("lit", is_lit)
                theme.repolish(label)
        for team_id, card in self._cards.items():
            is_lit = any(team == team_id for team, _dev in lit_keys)
            if bool(card.property("highlight")) != is_lit:
                card.setProperty("highlight", is_lit)
                theme.repolish(card)

    def clear_lights(self) -> None:
        self._lit_until.clear()
        self._light_timer.stop()
        self._sync_highlights()


class OnboardingProgress(QWidget):
    """Small four-dot progress indicator for the onboarding pages."""

    def __init__(self, current: int, total: int = 4, parent=None):
        super().__init__(parent)
        self.current = current
        self.total = total
        self.blank = False
        self._scale = 1.0
        self.setFixedSize(120, 18)

    def set_blank(self, blank: bool):
        blank = bool(blank)
        if self.blank != blank:
            self.blank = blank
            self.update()

    def set_scale(self, scale: float):
        self._scale = scale
        self.setFixedSize(int(round(120 * scale)), int(round(20 * scale)))
        self.update()

    def paintEvent(self, event):
        if self.blank:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        s = self._scale
        diameter = 10.0 * s
        gap = 8.0 * s
        total_w = self.total * diameter + (self.total - 1) * gap
        x = (self.width() - total_w) / 2.0
        cy = self.height() / 2.0
        if theme.is_fusion():
            # Arcade step blocks: cream tiles with ink outlines, current yellow.
            painter.setPen(QPen(QColor(theme.INK), max(2.0, 2.5 * s)))
            for i in range(self.total):
                x0 = x + i * (diameter + gap)
                box = QRectF(x0, cy - diameter / 2.0, diameter, diameter)
                painter.setBrush(QColor(theme.YELLOW if i == self.current else theme.CREAM))
                painter.drawRect(box)
            painter.end()
            return
        painter.setPen(Qt.PenStyle.NoPen)
        for i in range(self.total):
            r = diameter / 2.0
            top = cy - r
            x0 = x + i * (diameter + gap)
            if i == self.current:
                painter.setBrush(QColor(theme.ACCENT))
                rr = r * 1.18
                painter.drawEllipse(QRectF(x0 + r - rr, cy - rr, rr * 2, rr * 2))
            else:
                col = QColor(theme.BORDER)
                painter.setBrush(col)
                painter.drawEllipse(QRectF(x0, top, diameter, diameter))
        painter.end()


class OnboardingPage(QWidget):
    """Base styling for the player-facing pre-game pages."""

    def __init__(self, game, parent=None):
        super().__init__(parent)
        self.game = game
        self._scale = 1.0
        self.setObjectName("onboardingPage")

    def paintEvent(self, event):
        theme.paint_page_background(self)

    def set_scale(self, scale: float):
        self._scale = scale


class OnboardingStartPage(OnboardingPage):
    def __init__(self, game, parent=None):
        super().__init__(game, parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(48, 32, 48, 42)
        root.setSpacing(10)
        root.addStretch(1)
        self.title_label = QLabel("NoParty")
        self.title_label.setObjectName("onboardingTitle")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.title_label)
        self.session_label = QLabel("")
        self.session_label.setObjectName("welcomeSubtitle")
        self.session_label.setTextFormat(Qt.TextFormat.PlainText)
        self.session_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.session_label.setWordWrap(True)
        root.addWidget(self.session_label)
        root.addSpacing(18)
        self.roster = TeamRosterWidget(game)
        root.addWidget(self.roster, 0)
        root.addStretch(1)
        self.progress = OnboardingProgress(0)
        root.addWidget(self.progress, 0, Qt.AlignmentFlag.AlignHCenter)
        game.session_changed.connect(lambda *_: self.refresh())
        self.refresh()

    def refresh(self):
        session = self.game.session
        self.session_label.setText(getattr(session, "name", ""))

    def set_scale(self, scale: float):
        super().set_scale(scale)
        self.layout().setContentsMargins(
            int(round(48 * scale)),
            int(round(32 * scale)),
            int(round(48 * scale)),
            int(round(42 * scale)),
        )
        self.title_label.setStyleSheet(
            f"font-size: {int(round(92 * scale))}px; color: {theme.ACCENT}; font-weight: {400 if theme.is_fusion() else 900};"
        )
        self.session_label.setStyleSheet(
            f"font-size: {int(round(22 * scale))}px; color: {theme.MUTED};"
        )
        self.roster.set_scale(scale)
        self.progress.set_scale(scale)


class TemplateBoardGraphic(QWidget):
    """Illustrative small 5x5 game board (imagery only, no explanations)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(520, 380)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        w = float(self.width())
        h = float(self.height())
        margin = min(w, h) * 0.06
        cols, rows = 5, 5
        gap = max(6.0, min(w, h) * 0.016)
        header_h = min(66.0, h * 0.12)
        grid_w = w - 2 * margin
        grid_h = h - 2 * margin - header_h - gap
        cell_w = (grid_w - gap * (cols - 1)) / cols
        cell_h = (grid_h - gap * (rows - 1)) / rows

        # Category header pills (fusion: flat arcade colour blocks).
        header_font = theme.display_font(max(10, int(header_h * 0.34)))
        colors = theme.CAT_COLORS if theme.is_fusion() else []
        for col in range(cols):
            x = margin + col * (cell_w + gap)
            header = QRectF(x, margin, cell_w, header_h)
            if theme.is_fusion():
                theme.hard_shadow_draw(
                    painter,
                    header.adjusted(0, 0, gap * 0.6, gap * 0.6),
                    colors[col % len(colors)],
                    offset=max(3, int(gap * 0.6)),
                    border=max(3, int(gap * 0.45)),
                )
                painter.setFont(header_font)
                painter.setPen(QColor(theme.INK))
                painter.drawText(header, int(Qt.AlignmentFlag.AlignCenter), "CATEGORY")
            else:
                path = QPainterPath()
                path.addRoundedRect(header, header_h * 0.3, header_h * 0.3)
                painter.fillPath(path, QColor(theme.PANEL_2))
                pen = QPen(QColor(theme.ACCENT))
                pen.setWidthF(2.0)
                painter.setPen(pen)
                painter.drawPath(path)
                painter.setFont(header_font)
                painter.setPen(QColor(theme.ACCENT))
                painter.drawText(
                    header, int(Qt.AlignmentFlag.AlignCenter), "CATEGORY"
                )

        font = (
            theme.pixel_font(max(10, int(cell_h * 0.34)))
            if theme.is_fusion()
            else theme.display_font(max(12, int(cell_h * 0.42)))
        )
        painter.setFont(font)
        for row in range(rows):
            y = margin + header_h + gap + row * (cell_h + gap)
            for col in range(cols):
                x = margin + col * (cell_w + gap)
                rect = QRectF(x, y, cell_w, cell_h)
                if theme.is_fusion():
                    theme.hard_shadow_draw(
                        painter,
                        rect.adjusted(0, 0, gap * 0.5, gap * 0.5),
                        theme.CREAM,
                        offset=max(3, int(gap * 0.5)),
                        border=max(3, int(gap * 0.4)),
                    )
                    painter.setPen(QColor(theme.INK))
                    painter.drawText(
                        rect.adjusted(0, 0, -gap * 0.5, -gap * 0.5),
                        int(Qt.AlignmentFlag.AlignCenter),
                        str((row + 1) * 100),
                    )
                    continue
                radius = cell_h * 0.24
                path = QPainterPath()
                path.addRoundedRect(rect, radius, radius)
                gradient = QLinearGradient(rect.topLeft(), rect.bottomLeft())
                gradient.setColorAt(0.0, QColor(theme.TILE_TOP))
                gradient.setColorAt(1.0, QColor(theme.TILE_BOTTOM))
                painter.fillPath(path, gradient)
                pen = QPen(QColor(255, 255, 255, 45))
                pen.setWidthF(1.0)
                painter.setPen(pen)
                painter.drawPath(path)
                painter.setPen(QColor(theme.TILE_TEXT))
                painter.drawText(
                    rect,
                    int(Qt.AlignmentFlag.AlignCenter),
                    str((row + 1) * 100),
                )
        painter.end()


class OnboardingBasicsPage(OnboardingPage):
    def __init__(self, game, parent=None):
        super().__init__(game, parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(80, 40, 80, 40)
        root.setSpacing(10)
        self.title_label = QLabel("How to play")
        self.title_label.setObjectName("onboardingTitle")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.title_label)
        self.graphic = TemplateBoardGraphic(self)
        root.addWidget(self.graphic, 1)
        self.progress = OnboardingProgress(1)
        root.addWidget(self.progress, 0, Qt.AlignmentFlag.AlignHCenter)

    def set_scale(self, scale: float):
        super().set_scale(scale)
        self.layout().setContentsMargins(
            int(round(80 * scale)),
            int(round(40 * scale)),
            int(round(80 * scale)),
            int(round(40 * scale)),
        )
        self.title_label.setStyleSheet(
            f"font-size: {int(round(44 * scale))}px; color: {theme.ACCENT}; font-weight: {400 if theme.is_fusion() else 900};"
        )
        self.progress.set_scale(scale)


class OnboardingBuzzerPage(OnboardingPage):
    def __init__(self, game, parent=None):
        super().__init__(game, parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(48, 26, 48, 36)
        root.setSpacing(8)
        self.title_label = QLabel("Buzzer test")
        self.title_label.setObjectName("onboardingTitle")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if theme.is_fusion():
            root.addStretch(1)
        root.addWidget(self.title_label)
        self.subtitle_label = QLabel("Buzz on your phone!")
        self.subtitle_label.setObjectName("welcomeSubtitle")
        self.subtitle_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.subtitle_label)
        if theme.is_fusion():
            root.addSpacing(22)
        else:
            root.addStretch(1)
        self.roster = BuzzerTestGrid(game)
        root.addWidget(self.roster, 0)
        self.last_buzz_label = QLabel("")
        self.last_buzz_label.setObjectName("welcomeSubtitle")
        self.last_buzz_label.setTextFormat(Qt.TextFormat.PlainText)
        self.last_buzz_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.last_buzz_label.setMinimumHeight(28)
        root.addWidget(self.last_buzz_label, 0)
        root.addStretch(1)
        self.progress = OnboardingProgress(2)
        root.addWidget(self.progress, 0, Qt.AlignmentFlag.AlignHCenter)
        game.test_buzz.connect(self._on_test_buzz)

    def refresh(self):
        from jparty.game import Phase

        # Mid-game Test buzzers reuses this page; blank the onboarding dots so
        # it doesn't look like a step back, but keep their layout slot so the
        # title and roster do not shift.
        self.progress.set_blank(self.game.phase is not Phase.ONBOARDING)

    def _on_test_buzz(self, team_id: str, device_id: str):
        self.roster.flash(team_id, device_id)
        label = self.roster._user_labels.get((team_id, device_id))
        team = self.game.session.teams_by_id().get(team_id)
        if label is not None and team is not None:
            self.last_buzz_label.setText(
                f"Last buzz: {label.text()} - {team.name}"
            )

    def set_scale(self, scale: float):
        super().set_scale(scale)
        self.layout().setContentsMargins(
            int(round(48 * scale)),
            int(round(26 * scale)),
            int(round(48 * scale)),
            int(round(36 * scale)),
        )
        self.title_label.setStyleSheet(
            f"font-size: {int(round(52 * scale))}px; color: {theme.ACCENT}; font-weight: {400 if theme.is_fusion() else 900};"
        )
        sub_px = int(round(26 * scale))
        sub_qss = f"font-size: {sub_px}px; color: {theme.MUTED}; font-weight: 600;"
        self.subtitle_label.setStyleSheet(sub_qss)
        self.last_buzz_label.setStyleSheet(sub_qss)
        self.roster.set_scale(scale)
        self.progress.set_scale(scale)


class OnboardingReadyPage(OnboardingPage):
    def __init__(self, game, parent=None):
        super().__init__(game, parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(48, 40, 48, 36)
        root.setSpacing(10)
        root.addStretch(1)
        self.title_label = QLabel("Ready?")
        self.title_label.setObjectName("onboardingTitle")
        self.title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.title_label)
        self.session_label = QLabel("")
        self.session_label.setObjectName("welcomeSubtitle")
        self.session_label.setTextFormat(Qt.TextFormat.PlainText)
        self.session_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.session_label)
        root.addSpacing(18)
        self.roster = TeamRosterWidget(game)
        root.addWidget(self.roster, 0)
        root.addStretch(1)
        self.progress = OnboardingProgress(3)
        root.addWidget(self.progress, 0, Qt.AlignmentFlag.AlignHCenter)
        self._refresh_text()
        game.session_changed.connect(lambda *_: self._refresh_text())

    def _refresh_text(self):
        self.session_label.setText(getattr(self.game.session, "name", ""))

    def set_scale(self, scale: float):
        super().set_scale(scale)
        self.layout().setContentsMargins(
            int(round(48 * scale)),
            int(round(40 * scale)),
            int(round(48 * scale)),
            int(round(36 * scale)),
        )
        self.title_label.setStyleSheet(
            f"font-size: {int(round(96 * scale))}px; color: {theme.ACCENT}; font-weight: {400 if theme.is_fusion() else 900};"
        )
        self.session_label.setStyleSheet(
            f"font-size: {int(round(22 * scale))}px; color: {theme.MUTED};"
        )
        self.roster.set_scale(scale)
        self.progress.set_scale(scale)
