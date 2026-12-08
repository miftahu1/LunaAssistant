"""Luna's on-screen body: a small frameless, transparent, always-on-top window.

  - drag with the left mouse button to move her anywhere
  - mouse wheel over her, or drag the grip at her top-left corner, to resize
  - hover to reveal the close (x) button; right-click for the menu
  - single click pokes her, double click = "talk to me now"
"""
import math
import random
import time

from PySide6.QtCore import Qt, QTimer, QPoint, QPointF, QRect, QRectF, QSize, Signal
from PySide6.QtGui import (QColor, QCursor, QFont, QFontMetrics, QGuiApplication, QPainter, QPainterPath,
                           QPen, QPolygonF, QTextDocument)
from PySide6.QtWidgets import QWidget

from animations import ANIMS, RESTING, SPEAK_FOR, motion_values
from bubble_rules import bubble_life_ms, new_hide_time, wants_close_button

MIN_H, MAX_H = 90, 520
PAD_TOP = 0.10      # transparent room above her head for bounces / hover buttons
PAD_X = 0.07        # transparent room at the sides for shaking
PINK = QColor(244, 80, 137)


def _virtual_rect():
    """Union of every screen's usable area."""
    rect = None
    for s in QGuiApplication.screens():
        g = s.availableGeometry()
        rect = g if rect is None else rect.united(g)
    return rect or QRect(0, 0, 1280, 720)


class Overlay(QWidget):
    clicked = Signal()
    double_clicked = Signal()
    quit_requested = Signal()
    menu_requested = Signal(QPoint)
    geometry_changed = Signal()
    touched = Signal()          # any press on her: this stops a ringing timer or alarm

    def __init__(self, bank, cfg):
        super().__init__(None)
        self.bank = bank
        self.cfg = cfg
        self.sprite_h = int(max(MIN_H, min(MAX_H, cfg.get("height", 170))))
        self.mic_muted = False      # user muted the mic: she naps and shows a badge
        self.mic_badge = False      # mic unavailable (no mic / --no-voice): badge only, she stays awake
        self.peeking = False
        self._saved_pos = None

        flags = (Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool |
                 Qt.WindowType.NoDropShadowWindowHint)
        if cfg.get("always_on_top", True):
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.setMouseTracking(True)
        self.setWindowTitle("Luna")

        # animation state
        self.anim_name = "idle"
        self.frame_name = ANIMS["idle"].frames[0][0]
        self._seq_idx = 0
        self._seq_left = ANIMS["idle"].frames[0][1]
        self.anim_t = 0.0
        self._token = 0
        self.last_activity = time.monotonic()
        self._next_coffee = time.monotonic() + random.uniform(80, 160)

        # interaction state
        self._mode = None
        self._moved = False
        self._hover = False
        self._press_g = QPoint()
        self._press_geo = QRect()
        self._press_h = self.sprite_h

        self._hover_hide = QTimer(self)
        self._hover_hide.setSingleShot(True)
        self._hover_hide.timeout.connect(self._end_hover)
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self._click_timer.timeout.connect(self.clicked.emit)

        self._apply_size(self.sprite_h)

        self._last_tick = time.monotonic()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(33)
        self._idle_timer = QTimer(self)
        self._idle_timer.timeout.connect(self._idle_check)
        self._idle_timer.start(1000)

    # ------------------------------------------------------------------ geometry
    def _dims(self, h):
        sw = int(round(h * self.bank.aspect))
        return sw, int(h), sw + 2 * int(round(PAD_X * h)), int(h + round(PAD_TOP * h))

    def _apply_size(self, h):
        self.sprite_h = int(max(MIN_H, min(MAX_H, h)))
        _, _, tw, th = self._dims(self.sprite_h)
        self.setFixedSize(tw, th)

    def set_sprite_height(self, h, anchor=(0.5, 1.0), base=None):
        """Resize while keeping a chosen point of the window (default: bottom centre) fixed."""
        geo = base or self.geometry()
        ax = geo.x() + geo.width() * anchor[0]
        ay = geo.y() + geo.height() * anchor[1]
        self._apply_size(h)
        self.move(int(round(ax - self.width() * anchor[0])), int(round(ay - self.height() * anchor[1])))
        self.update()
        self.geometry_changed.emit()

    def scale_by(self, factor):
        self.set_sprite_height(self.sprite_h * factor)

    def sprite_top_global(self):
        return self.y() + self.height() - self.sprite_h

    def _clamp_pos(self, p):
        v = _virtual_rect()
        x = max(v.left() - self.width() + 60, min(p.x(), v.right() - 60))
        y = max(v.top() - int(PAD_TOP * self.sprite_h), min(p.y(), v.bottom() - 60))
        return QPoint(x, y)

    def place_default(self):
        x, y = self.cfg.get("x"), self.cfg.get("y")
        v = _virtual_rect()
        if x is not None and y is not None and v.contains(QPoint(int(x) + 40, int(y) + 40)):
            self.move(int(x), int(y))
            return
        self.snap("bottom right")

    def snap(self, corner="bottom right", margin=14):
        scr = QGuiApplication.screenAt(self.frameGeometry().center()) or QGuiApplication.primaryScreen()
        a = scr.availableGeometry()
        pad_x = int(round(PAD_X * self.sprite_h))
        x = a.left() + margin - pad_x if "left" in corner else a.right() - self.width() + pad_x - margin + 1
        y = a.top() + margin if ("top" in corner or "upper" in corner) else a.bottom() - self.height() - margin + 1
        self.move(x, y)
        self.geometry_changed.emit()

    def moveEvent(self, e):
        super().moveEvent(e)
        self.geometry_changed.emit()

    # ------------------------------------------------------------------ animation
    def play(self, name, hold=None, then="idle"):
        """Switch animation. If `hold` is given, fall back to `then` after that many seconds."""
        if name not in ANIMS:
            name = "idle"
        anim = ANIMS[name]
        self._token += 1
        tok = self._token
        self.anim_name = name
        self._seq_idx = 0
        self.anim_t = 0.0
        self.frame_name, dur = anim.frames[0]
        self._seq_left = dur if len(anim.frames) > 1 else 1e9
        if name not in RESTING:
            self.last_activity = time.monotonic()
        if hold:
            QTimer.singleShot(int(hold * 1000), lambda: self._after_hold(tok, then))
        self.update()

    def _after_hold(self, tok, then):
        if tok == self._token:
            self.play(then)

    def go_idle(self):
        self.play("peek" if self.peeking else ("sleep" if self.mic_muted else "idle"))

    def speak_anim(self, mood):
        self.play(SPEAK_FOR.get(mood, "speaking"))

    def is_sleeping(self):
        return self.anim_name in ("sleep", "drowsy")

    def set_muted(self, muted):
        self.mic_muted = muted
        self.go_idle() if self.anim_name in RESTING else None
        self.update()

    def _tick(self):
        now = time.monotonic()
        dt = min(now - self._last_tick, 0.2)
        self._last_tick = now
        anim = ANIMS[self.anim_name]
        self.anim_t += dt
        self._seq_left -= dt
        if self._seq_left <= 0 and len(anim.frames) > 1:
            nxt = self._seq_idx + 1
            if nxt >= len(anim.frames):
                nxt = 0 if anim.loop else len(anim.frames) - 1
            self._seq_idx = nxt
            self.frame_name, dur = anim.frames[nxt]
            self._seq_left = dur * random.uniform(0.9, 1.15) if (anim.loop or nxt < len(anim.frames) - 1) else 1e9
        if self.isVisible():
            self.update()

    def _idle_check(self):
        """Drift off to sleep when nothing happens; occasionally take a coffee break."""
        if self.peeking:
            return
        now = time.monotonic()
        idle_for = now - self.last_activity
        limit = float(self.cfg.get("sleep_after_sec", 150))
        if self.anim_name in ("idle", "drowsy", "coffee"):
            if idle_for > limit:
                self.play("sleep")
            elif idle_for > limit * 0.7 and self.anim_name == "idle":
                self.play("drowsy")
            elif self.anim_name == "idle" and now > self._next_coffee:
                self._next_coffee = now + random.uniform(90, 180)
                self.play("coffee", hold=6.0)

    # ------------------------------------------------------------------ peek / hide
    def peek(self):
        """Tuck herself against the left screen edge."""
        if self.peeking:
            return
        self._saved_pos = self.pos()
        self.peeking = True
        scr = QGuiApplication.screenAt(self.frameGeometry().center()) or QGuiApplication.primaryScreen()
        a = scr.availableGeometry()
        pad_x = int(round(PAD_X * self.sprite_h))
        self.move(a.left() - pad_x, max(a.top(), min(self.y(), a.bottom() - self.height())))
        self.play("peek")

    def unpeek(self):
        if not self.peeking:
            return
        self.peeking = False
        if self._saved_pos is not None:
            self.move(self._saved_pos)
        self.play("alert", hold=0.4)

    def set_always_on_top(self, on):
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, bool(on))
        self.show()

    # ------------------------------------------------------------------ painting
    def _close_rect(self):
        return QRect(self.width() - 24, 2, 22, 22)

    def _grip_rect(self):
        return QRect(2, 2, 22, 22)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        # Almost-invisible film so the whole window is clickable/hoverable
        p.fillRect(self.rect(), QColor(0, 0, 0, 2))

        h = self.sprite_h
        sw = int(round(h * self.bank.aspect))
        anim = ANIMS[self.anim_name]
        dx, dy, sx, sy = motion_values(anim.motion, self.anim_t)
        dpr = self.devicePixelRatioF()
        pm = self.bank.scaled(self.frame_name, h, dpr)

        p.save()
        p.translate(self.width() / 2.0 + dx * h, float(self.height()))
        if anim.glow:
            pulse = 0.5 + 0.5 * math.sin(self.anim_t * 4.5)
            ring = QColor(PINK)
            ring.setAlpha(int(70 + 110 * pulse))
            p.setPen(QPen(ring, 3))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(0, -h * 0.03), sw * 0.30 + pulse * 7, h * 0.045 + pulse * 2)
        p.translate(0, dy * h)
        p.scale(sx, sy)
        p.drawPixmap(QPointF(-sw / 2.0, -h), pm)
        p.restore()

        if self.mic_muted or self.mic_badge:
            self._paint_badge(p, "mic off")
        if self._hover and not self.peeking:
            self._paint_controls(p)
        p.end()

    def _paint_badge(self, p, text):
        f = QFont()
        f.setPointSize(8)
        p.setFont(f)
        w = p.fontMetrics().horizontalAdvance(text) + 14
        r = QRectF(4, self.height() - 20, w, 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(30, 30, 40, 190))
        p.drawRoundedRect(r, 8, 8)
        p.setPen(QColor(255, 255, 255, 230))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, text)

    def _paint_controls(self, p):
        # close button (top right)
        r = self._close_rect()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(30, 30, 40, 205))
        p.drawEllipse(r)
        p.setPen(QPen(QColor(255, 255, 255, 235), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        c, d = r.center(), 5
        p.drawLine(c.x() - d, c.y() - d, c.x() + d, c.y() + d)
        p.drawLine(c.x() - d, c.y() + d, c.x() + d, c.y() - d)
        # resize grip (top left) - drag up-left to grow, down-right to shrink
        g = self._grip_rect()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(30, 30, 40, 205))
        p.drawEllipse(g)
        p.setPen(QPen(QColor(255, 255, 255, 235), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        c = g.center()
        p.drawLine(c.x() - 4, c.y() + 4, c.x() + 4, c.y() - 4)
        p.drawLine(c.x() - 4, c.y() - 4, c.x() - 4, c.y() - 1)
        p.drawLine(c.x() - 4, c.y() - 4, c.x() - 1, c.y() - 4)
        p.drawLine(c.x() + 4, c.y() + 4, c.x() + 4, c.y() + 1)
        p.drawLine(c.x() + 4, c.y() + 4, c.x() + 1, c.y() + 4)

    # ------------------------------------------------------------------ mouse
    def enterEvent(self, e):
        self._hover_hide.stop()
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        if self._mode is None:
            self._hover_hide.start(700)

    def _end_hover(self):
        self._hover = False
        self.update()

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        self.touched.emit()
        pos = e.position().toPoint()
        self._press_g = e.globalPosition().toPoint()
        self._press_geo = self.geometry()
        self._press_h = self.sprite_h
        self._moved = False
        if self._hover and not self.peeking and self._close_rect().contains(pos):
            self._mode = "close"
        elif self._hover and not self.peeking and self._grip_rect().contains(pos):
            self._mode = "resize"
        else:
            self._mode = "drag"

    def mouseMoveEvent(self, e):
        g = e.globalPosition().toPoint()
        if (e.buttons() & Qt.MouseButton.LeftButton) and self._mode in ("drag", "resize"):
            d = g - self._press_g
            if self._mode == "drag":
                if not self._moved and d.manhattanLength() < 5:
                    return
                if self.peeking:
                    self.unpeek()
                self._moved = True
                self.move(self._clamp_pos(self._press_geo.topLeft() + d))
            else:
                self._moved = True
                grow = (-d.x() - d.y()) / 2.0
                self.set_sprite_height(self._press_h + grow, anchor=(1.0, 1.0), base=self._press_geo)
            return
        pos = e.position().toPoint()
        if self._hover and not self.peeking and self._grip_rect().contains(pos):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif self._hover and not self.peeking and self._close_rect().contains(pos):
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.unsetCursor()

    def mouseReleaseEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        mode, self._mode = self._mode, None
        if mode == "close":
            if self._close_rect().contains(e.position().toPoint()):
                self.quit_requested.emit()
            return
        if mode == "drag" and not self._moved:
            if self.peeking:
                self.unpeek()
            else:
                self._click_timer.start(260)   # a double-click cancels this
        if self._moved:
            self.geometry_changed.emit()
        if not self.rect().contains(e.position().toPoint()):
            self._hover_hide.start(700)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self._click_timer.stop()
            self.double_clicked.emit()

    def wheelEvent(self, e):
        dy = e.angleDelta().y()
        if dy:
            self.scale_by(1.07 ** (dy / 120.0))
        e.accept()

    def contextMenuEvent(self, e):
        self.menu_requested.emit(e.globalPos())


class Bubble(QWidget):
    """Little speech bubble that floats above (or below) Luna. Click-through."""
    MAXW = 290
    PADX, PADY, BORDER, TAIL = 14, 10, 2, 10

    def __init__(self, overlay):
        super().__init__(None)
        self.overlay = overlay
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool |
                            Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowTransparentForInput |
                            Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self._doc = QTextDocument()
        font = QFont()
        font.setFamilies(["Segoe UI", "SF Pro Text", "Helvetica Neue", "Noto Sans", "Arial"])
        font.setPointSize(10)
        self._doc.setDefaultFont(font)
        self._doc.setDefaultStyleSheet("body { color: #2b2540; } .heard { color: #8a84a0; font-size: 9pt; }")
        self._tail_up = False      # True when the bubble sits below Luna
        self._tail_x = 40
        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self.hide)
        overlay.geometry_changed.connect(self.follow)
        self.closable = False          # True for long messages: shows the × in the corner
        self.close_btn = BubbleClose(self)

    @staticmethod
    def _esc(s):
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def show_text(self, reply, heard=None, ms=None, closable=None):
        html = "<body>"
        if heard:
            html += f"<div class='heard'>&ldquo;{self._esc(heard)}&rdquo;</div>"
        if reply:
            body = self._esc(reply).replace("\n", "<br>")
            html += f"<div>{body}</div>"
        html += "</body>"
        self._doc.setTextWidth(self.MAXW)
        self._doc.setHtml(html)
        self._doc.setTextWidth(self.MAXW)
        ideal = min(self.MAXW, max(40.0, self._doc.idealWidth()))
        self._doc.setTextWidth(ideal)
        sz = self._doc.size()
        w = int(ideal) + 2 * (self.PADX + self.BORDER)
        h = int(sz.height()) + 2 * (self.PADY + self.BORDER) + self.TAIL
        self.setFixedSize(w, h)
        self.closable = wants_close_button(reply, heard) if closable is None else bool(closable)
        self.follow()
        self.show()
        self.raise_()
        self.update()
        self.close_btn.place()
        self._hide_timer.stop()
        self._hide_timer.start(bubble_life_ms(reply, heard, ms))

    def extend(self, ms):
        """Keep the bubble up for at least `ms` more. It is never shortened."""
        if not self.isVisible():
            return
        more = new_hide_time(self._hide_timer.remainingTime(), int(ms))
        if more is not None:
            self._hide_timer.start(more)

    def hide_now(self):
        self._hide_timer.stop()
        self.hide()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.close_btn.hide()

    def follow(self):
        g = self.overlay.geometry()
        scr = QGuiApplication.screenAt(g.center()) or QGuiApplication.primaryScreen()
        a = scr.availableGeometry()
        head_y = self.overlay.sprite_top_global() + int(0.04 * self.overlay.sprite_h)
        x = g.center().x() - self.width() // 2
        x = max(a.left() + 4, min(x, a.right() - self.width() - 4))
        y = head_y - self.height() + 2
        self._tail_up = False
        if y < a.top() + 2:                        # no room above: go below her feet
            y = g.bottom() + 2
            self._tail_up = True
            if y + self.height() > a.bottom():     # no room either: tuck beside her
                y = max(a.top() + 2, a.bottom() - self.height() - 2)
        self._tail_x = max(22, min(self.width() - 22, g.center().x() - x))
        self.move(x, y)
        self.update()
        if hasattr(self, "close_btn"):
            self.close_btn.place()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        b = self.BORDER
        top = self.TAIL if self._tail_up else 0
        body = QRectF(b / 2.0, top + b / 2.0, self.width() - b, self.height() - self.TAIL - b)
        path = QPainterPath()
        path.addRoundedRect(body, 14, 14)
        tx = float(self._tail_x)
        tri = QPolygonF()
        if self._tail_up:
            tri.append(QPointF(tx - 8, body.top())); tri.append(QPointF(tx, 1)); tri.append(QPointF(tx + 8, body.top()))
        else:
            tri.append(QPointF(tx - 8, body.bottom())); tri.append(QPointF(tx, self.height() - 1)); tri.append(QPointF(tx + 8, body.bottom()))
        tail = QPainterPath()
        tail.addPolygon(tri)
        tail.closeSubpath()
        shape = path.united(tail)
        p.setPen(QPen(PINK, b))
        p.setBrush(QColor(255, 255, 255, 240))
        p.drawPath(shape)
        p.translate(self.PADX + b, top + self.PADY + b)
        self._doc.drawContents(p)
        p.end()


class TimerTag(QWidget):
    """The countdown pill above Luna's head, shown when you say yes to the countdown question.
    Click-through like the speech bubble, and it moves with her."""

    def __init__(self, overlay, bubble):
        super().__init__(None)
        self.overlay, self.bubble = overlay, bubble
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool |
                            Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowTransparentForInput |
                            Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self._text = ""
        self._font = QFont()
        self._font.setFamilies(["Segoe UI", "SF Pro Text", "Helvetica Neue", "Noto Sans", "Arial"])
        self._font.setPointSize(11)
        self._font.setBold(True)
        overlay.geometry_changed.connect(self.follow)

    def set_text(self, text):
        if text == self._text and self.isVisible():
            return
        self._text = text
        fm = QFontMetrics(self._font)
        self.setFixedSize(fm.horizontalAdvance(text) + 26, fm.height() + 10)
        self.follow()
        self.show()
        self.raise_()
        self.update()

    def hide_now(self):
        if self.isVisible():
            self.hide()

    def follow(self):
        g = self.overlay.geometry()          # place her tag even while it is still hidden
        scr = QGuiApplication.screenAt(g.center()) or QGuiApplication.primaryScreen()
        a = scr.availableGeometry()
        x = g.center().x() - self.width() // 2
        x = max(a.left() + 4, min(x, a.right() - self.width() - 4))
        if self.bubble.isVisible() and not self.bubble._tail_up:
            y = self.bubble.y() - self.height() - 2          # just above the speech bubble
        else:
            y = self.overlay.sprite_top_global() - self.height() - 2   # above her head
        self.move(x, max(a.top() + 2, y))

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(1, 1, self.width() - 2, self.height() - 2)
        p.setPen(QPen(PINK, 2))
        p.setBrush(QColor(255, 255, 255, 240))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        p.setFont(self._font)
        p.setPen(QColor(43, 37, 64))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, self._text)
        p.end()


class ChoiceTag(QWidget):
    """A green tick (yes) and red cross (no) above Luna's head, shown while she waits for your answer.
    Click one, or just say yes or no. Unlike the countdown, these buttons do take clicks."""
    answered = Signal(bool)          # True for yes, False for no
    BTN = 34
    GAP = 12

    def __init__(self, overlay, bubble):
        super().__init__(None)
        self.overlay, self.bubble = overlay, bubble
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool |
                            Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(2 * self.BTN + self.GAP + 24, self.BTN + 16)
        self._hover = None
        overlay.geometry_changed.connect(self.follow)

    def _buttons(self):
        yes = QRectF(12, 8, self.BTN, self.BTN)
        no = QRectF(12 + self.BTN + self.GAP, 8, self.BTN, self.BTN)
        return yes, no

    def _hit(self, pos):
        yes, no = self._buttons()
        if yes.contains(QPointF(pos)):
            return "yes"
        if no.contains(QPointF(pos)):
            return "no"
        return None

    def show_now(self):
        self.follow()
        self.show()
        self.raise_()
        self.update()

    def hide_now(self):
        if self.isVisible():
            self.hide()

    def follow(self):
        g = self.overlay.geometry()          # place her tag even while it is still hidden
        scr = QGuiApplication.screenAt(g.center()) or QGuiApplication.primaryScreen()
        a = scr.availableGeometry()
        x = g.center().x() - self.width() // 2
        x = max(a.left() + 4, min(x, a.right() - self.width() - 4))
        if self.bubble.isVisible() and not self.bubble._tail_up:
            y = self.bubble.y() - self.height() - 2          # just above the speech bubble
        else:
            y = self.overlay.sprite_top_global() - self.height() - 2   # above her head
        self.move(x, max(a.top() + 2, y))

    def mousePressEvent(self, e):
        if e.button() != Qt.MouseButton.LeftButton:
            return
        hit = self._hit(e.position().toPoint())
        if hit:
            self.answered.emit(hit == "yes")

    def mouseMoveEvent(self, e):
        hit = self._hit(e.position().toPoint())
        if hit != self._hover:
            self._hover = hit
            self.update()

    def leaveEvent(self, _e):
        self._hover = None
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(1, 1, self.width() - 2, self.height() - 2)
        p.setPen(QPen(PINK, 2))
        p.setBrush(QColor(255, 255, 255, 240))
        p.drawRoundedRect(r, r.height() / 2, r.height() / 2)
        yes, no = self._buttons()
        self._draw_button(p, yes, QColor(46, 160, 67), self._hover == "yes", tick=True)
        self._draw_button(p, no, QColor(220, 53, 69), self._hover == "no", tick=False)
        p.end()

    def _draw_button(self, p, rect, color, hot, tick):
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color.lighter(115) if hot else color)
        p.drawEllipse(rect)
        pen = QPen(QColor(255, 255, 255), 3.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        cx, cy, s = rect.center().x(), rect.center().y(), rect.width()
        if tick:
            path = QPainterPath()
            path.moveTo(cx - s * 0.24, cy + s * 0.02)
            path.lineTo(cx - s * 0.05, cy + s * 0.20)
            path.lineTo(cx + s * 0.26, cy - s * 0.18)
            p.drawPath(path)
        else:
            d = s * 0.2
            p.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            p.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))


class BubbleClose(QWidget):
    """The small × in the top-right corner of a long speech bubble. Click it to close the bubble now."""
    SIZE = 20

    def __init__(self, bubble):
        super().__init__(None)
        self.bubble = bubble
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool |
                            Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.NoDropShadowWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_MacAlwaysShowToolWindow)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(self.SIZE, self.SIZE)
        self.hide()

    def place(self):
        b = self.bubble
        if not (b.isVisible() and b.closable):
            self.hide()
            return
        top = Bubble.TAIL if b._tail_up else 0
        self.move(b.x() + b.width() - self.SIZE - 4, b.y() + top + 4)
        if not self.isVisible():
            self.show()
        self.raise_()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.bubble.hide_now()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(PINK.red(), PINK.green(), PINK.blue(), 235))
        p.drawEllipse(QRectF(0, 0, self.SIZE, self.SIZE))
        pen = QPen(QColor(255, 255, 255), 2.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        c, d = self.SIZE / 2.0, self.SIZE * 0.22
        p.drawLine(QPointF(c - d, c - d), QPointF(c + d, c + d))
        p.drawLine(QPointF(c + d, c - d), QPointF(c - d, c + d))
        p.end()
