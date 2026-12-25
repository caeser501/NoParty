"""Style-neutral page/board transition helpers.

The transition layer snapshots the outgoing widget and animates that snapshot
out over the new content. It knows nothing about colours, fonts, layouts, or
the rest of the theme, so a future visual redesign only changes the pages and
automatically gets the same transitions.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PyQt6.QtCore import (
    QEasingCurve,
    QParallelAnimationGroup,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSequentialAnimationGroup,
    Qt,
    pyqtProperty,
)
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import (
    QGraphicsEffect,
    QGraphicsOpacityEffect,
    QLabel,
    QStackedWidget,
    QWidget,
)


@dataclass
class TransitionSpec:
    """Tunable motion parameters, independent of the visual theme."""

    duration_ms: int = 300
    slide_fraction: float = 0.055
    fade: bool = True
    easing: QEasingCurve.Type = QEasingCurve.Type.OutCubic


def default_transition() -> TransitionSpec:
    """Snappier slide/fade for the fusion theme; classic keeps 300 ms."""
    from jparty import theme

    if theme.is_fusion():
        return TransitionSpec(
            duration_ms=230,
            slide_fraction=0.06,
            fade=True,
            easing=QEasingCurve.Type.OutCubic,
        )
    return TransitionSpec()


class AnimatedStackedWidget(QStackedWidget):
    """QStackedWidget with reusable snapshot slide/fade transitions."""

    def __init__(self, parent=None, transition: TransitionSpec | None = None):
        super().__init__(parent)
        self.transition = transition or default_transition()
        self._overlay: QLabel | None = None
        self._group: QParallelAnimationGroup | None = None

    def _finish_overlay(self, overlay: QLabel | None = None) -> None:
        if overlay is not None and self._overlay is not overlay:
            return
        group = self._group
        self._group = None
        if group is not None:
            group.stop()
            group.deleteLater()
        widget = self._overlay
        self._overlay = None
        if widget is not None:
            widget.hide()
            widget.deleteLater()

    def _animate_snapshot(self, snapshot, direction: int) -> None:
        spec = self.transition
        widget = self.currentWidget()
        if (
            snapshot is None
            or snapshot.isNull()
            or spec.duration_ms <= 0
            or not self.isVisible()
            or widget is None
            or self.width() <= 2
            or self.height() <= 2
        ):
            return
        self._finish_overlay()
        overlay = QLabel(self)
        overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        overlay.setPixmap(snapshot)
        overlay.setScaledContents(True)
        overlay.setGeometry(self.rect())
        overlay.show()
        overlay.raise_()
        self._overlay = overlay

        group = QParallelAnimationGroup(self)
        if spec.fade:
            effect = QGraphicsOpacityEffect(overlay)
            overlay.setGraphicsEffect(effect)
            effect.setOpacity(0.92)
            fade = QPropertyAnimation(effect, b"opacity", group)
            fade.setDuration(spec.duration_ms)
            fade.setStartValue(0.92)
            fade.setEndValue(0.0)
            fade.setEasingCurve(spec.easing)
            group.addAnimation(fade)

        offset = int(max(1.0, self.width() * spec.slide_fraction))
        if direction == 0:
            offset = 0
        elif direction < 0:
            offset = -offset
        if offset:
            slide = QPropertyAnimation(overlay, b"geometry", group)
            slide.setDuration(spec.duration_ms)
            start_rect = self.rect()
            slide.setStartValue(start_rect)
            slide.setEndValue(start_rect.translated(-offset, 0))
            slide.setEasingCurve(spec.easing)
            group.addAnimation(slide)

        group.finished.connect(lambda ov=overlay: self._finish_overlay(ov))
        self._group = group
        group.start()

    def transition_to(
        self, widget: QWidget, direction: int = 1, animate: bool = True
    ) -> None:
        """Switch page immediately and animate a snapshot of the old page."""
        if widget is self.currentWidget():
            return
        old = self.currentWidget()
        if not animate or old is None or not self.isVisible():
            self._finish_overlay()
            self.setCurrentWidget(widget)
            return
        snapshot = old.grab()
        self.setCurrentWidget(widget)
        self._animate_snapshot(snapshot, direction)

    def transition_content(
        self, update: Callable[[], None], direction: int = 1, animate: bool = True
    ) -> None:
        """Animate a content swap within the current page (e.g. next board)."""
        old = self.currentWidget()
        if not animate or old is None or not self.isVisible():
            self._finish_overlay()
            update()
            return
        snapshot = old.grab()
        update()
        self._animate_snapshot(snapshot, direction)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._overlay is not None:
            self._overlay.setGeometry(self.rect())


class PopEffect(QGraphicsEffect):
    """Scale + opacity graphics effect used for staggered tile reveals."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scale = 1.0
        self._opacity = 1.0

    def get_scale(self) -> float:
        return self._scale

    def set_scale(self, value: float) -> None:
        self._scale = float(value)
        self.update()

    scale = pyqtProperty(float, get_scale, set_scale)

    def get_opacity(self) -> float:
        return self._opacity

    def set_opacity(self, value: float) -> None:
        self._opacity = max(0.0, min(1.0, float(value)))
        self.update()

    opacity = pyqtProperty(float, get_opacity, set_opacity)

    def draw(self, painter) -> None:
        result = self.sourcePixmap(
            Qt.CoordinateSystem.LogicalCoordinates,
            QGraphicsEffect.PixmapPadMode.NoPad,
        )
        if not result:
            return
        pixmap, offset = result
        if pixmap is None or pixmap.isNull():
            return
        x = float(offset.x()) if offset is not None else 0.0
        y = float(offset.y()) if offset is not None else 0.0
        rect = QRectF(x, y, float(pixmap.width()), float(pixmap.height()))
        center = rect.center()
        painter.save()
        painter.setOpacity(self._opacity)
        painter.translate(center)
        painter.scale(self._scale, self._scale)
        painter.translate(-center)
        painter.drawPixmap(int(round(x)), int(round(y)), pixmap)
        painter.restore()


class _PopOverlay(QWidget):
    """Paints a card snapshot on the board so overshoot can spill into gaps.

    A QGraphicsEffect on the card itself clips a scale > 1 to the card's own
    rectangle, flattening its rounded edges during the overshoot. This overlay
    lives one level up (on the board), already contains the card's pixels, and
    only scales its geometry + opacity, so the rounded shape stays intact.
    """

    def __init__(self, parent: QWidget, pixmap):
        super().__init__(parent)
        self._pixmap = pixmap
        self._opacity = 0.0
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)

    def get_opacity(self) -> float:
        return self._opacity

    def set_opacity(self, value: float) -> None:
        self._opacity = max(0.0, min(1.0, float(value)))
        self.update()

    opacity = pyqtProperty(float, get_opacity, set_opacity)

    def get_pop_rect(self) -> QRect:
        return self.geometry()

    def set_pop_rect(self, rect: QRect) -> None:
        rect = QRect(rect)
        parent = self.parentWidget()
        if parent is not None:
            bounds = parent.rect()
            # Keep the overshoot inside the board bounds instead of letting
            # the board itself clip the outermost cards.
            if rect.left() < bounds.left():
                rect.moveLeft(bounds.left())
            if rect.right() > bounds.right():
                rect.moveRight(bounds.right())
            if rect.top() < bounds.top():
                rect.moveTop(bounds.top())
            if rect.bottom() > bounds.bottom():
                rect.moveBottom(bounds.bottom())
        self.setGeometry(rect)

    popRect = pyqtProperty(QRect, get_pop_rect, set_pop_rect)

    def paintEvent(self, event) -> None:
        if self._opacity <= 0.0 or self._pixmap is None or self._pixmap.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setOpacity(self._opacity)
        painter.drawPixmap(self.rect(), self._pixmap)


def stop_pop_in(group) -> None:
    """Stop a ``pop_in`` group and restore the animated widget immediately."""
    if group is None:
        return
    try:
        group.stop()
    except RuntimeError:
        return
    cleanup = getattr(group, "_pop_cleanup", None)
    if cleanup is not None:
        try:
            group._pop_cleanup = None
        except RuntimeError:
            pass
        cleanup()
    try:
        group.deleteLater()
    except RuntimeError:
        pass


def pop_in(
    widget: QWidget,
    delay_ms: int = 0,
    duration_ms: int = 280,
    start_scale: float = 0.62,
):
    """Pop a widget in with a style-neutral scale + fade animation.

    The scaled snapshot is painted in a sibling overlay on the widget's parent
    so the overshoot is never clipped to the widget's original rectangle.
    The returned animation group is parented to the widget so callers can
    keep it alive simply by keeping the widget; use :func:`stop_pop_in` to
    cancel it early.
    """
    group = QSequentialAnimationGroup(widget)
    parent = widget.parentWidget()
    if (
        parent is None
        or not widget.isVisible()
        or widget.width() <= 0
        or widget.height() <= 0
    ):
        return group

    base_rect = widget.geometry()
    snapshot = widget.grab()
    overlay = _PopOverlay(parent, snapshot)

    start_w = max(1, int(round(base_rect.width() * start_scale)))
    start_h = max(1, int(round(base_rect.height() * start_scale)))
    start_rect = QRect(0, 0, start_w, start_h)
    start_rect.moveCenter(base_rect.center())
    overlay.set_pop_rect(start_rect)
    overlay.set_opacity(0.0)
    overlay.show()
    overlay.raise_()

    hide_effect = QGraphicsOpacityEffect(widget)
    hide_effect.setOpacity(0.0)
    widget.setGraphicsEffect(hide_effect)

    cleaned = False

    def cleanup() -> None:
        nonlocal cleaned
        if cleaned:
            return
        cleaned = True
        try:
            overlay.hide()
            overlay.deleteLater()
        except RuntimeError:
            pass
        try:
            if widget.graphicsEffect() is hide_effect:
                widget.setGraphicsEffect(None)
        except RuntimeError:
            pass

    group._pop_cleanup = cleanup

    if delay_ms > 0:
        group.addPause(int(delay_ms))
    parallel = QParallelAnimationGroup(group)
    scale_anim = QPropertyAnimation(overlay, b"popRect", parallel)
    scale_anim.setDuration(int(duration_ms))
    scale_anim.setStartValue(start_rect)
    scale_anim.setEndValue(base_rect)
    scale_anim.setEasingCurve(QEasingCurve.Type.OutBack)
    fade_anim = QPropertyAnimation(overlay, b"opacity", parallel)
    fade_anim.setDuration(max(80, min(int(duration_ms), 220)))
    fade_anim.setStartValue(0.0)
    fade_anim.setEndValue(1.0)
    fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    parallel.addAnimation(scale_anim)
    parallel.addAnimation(fade_anim)
    group.addAnimation(parallel)

    group.finished.connect(cleanup)
    group.start()
    return group
