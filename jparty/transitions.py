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
    QRectF,
    QSequentialAnimationGroup,
    Qt,
    pyqtProperty,
)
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


class AnimatedStackedWidget(QStackedWidget):
    """QStackedWidget with reusable snapshot slide/fade transitions."""

    def __init__(self, parent=None, transition: TransitionSpec | None = None):
        super().__init__(parent)
        self.transition = transition or TransitionSpec()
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


def pop_in(
    widget: QWidget,
    delay_ms: int = 0,
    duration_ms: int = 280,
    start_scale: float = 0.62,
):
    """Pop a widget in with a style-neutral scale + fade animation.

    The returned animation group is parented to the widget so callers can
    keep it alive simply by keeping the widget; cancel/delete it when the
    widget is torn down or restarted.
    """
    effect = PopEffect(widget)
    effect.set_scale(start_scale)
    effect.set_opacity(0.0)
    widget.setGraphicsEffect(effect)

    group = QSequentialAnimationGroup(widget)
    if delay_ms > 0:
        group.addPause(int(delay_ms))
    parallel = QParallelAnimationGroup(group)
    scale_anim = QPropertyAnimation(effect, b"scale", parallel)
    scale_anim.setDuration(int(duration_ms))
    scale_anim.setStartValue(float(start_scale))
    scale_anim.setEndValue(1.0)
    scale_anim.setEasingCurve(QEasingCurve.Type.OutBack)
    fade_anim = QPropertyAnimation(effect, b"opacity", parallel)
    fade_anim.setDuration(max(80, min(int(duration_ms), 220)))
    fade_anim.setStartValue(0.0)
    fade_anim.setEndValue(1.0)
    fade_anim.setEasingCurve(QEasingCurve.Type.OutCubic)
    parallel.addAnimation(scale_anim)
    parallel.addAnimation(fade_anim)
    group.addAnimation(parallel)

    def done():
        try:
            if widget.graphicsEffect() is effect:
                widget.setGraphicsEffect(None)
        except RuntimeError:
            pass

    group.finished.connect(done)
    group.start()
    return group
