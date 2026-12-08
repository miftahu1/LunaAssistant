"""Luna - a little desktop assistant that lives in the corner of your screen.

Run:   python main.py              (with a console, shows log output)
       pythonw main.py             (Windows, no console window)
Other: python main.py --list-mics      show microphones and their numbers
       python main.py --no-voice       skip the microphone (use the right-click menu to type commands)
       python main.py --autostart on   start Luna when you log in to Windows  (off to undo)
"""
import argparse
import logging
import os
import random
import sys
import threading
import time
from datetime import datetime

import config as C


def setup_logging(debug=False):
    os.makedirs(C.USER_DIR, exist_ok=True)
    handlers = [logging.FileHandler(C.LOG_PATH, encoding="utf-8")]
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler(sys.stderr))
    logging.basicConfig(level=logging.DEBUG if debug else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s", handlers=handlers)

    def hook(exc_type, exc, tb):
        logging.getLogger("luna").error("uncaught exception", exc_info=(exc_type, exc, tb))
    sys.excepthook = hook


def autostart_command():
    """The command Windows runs at sign-in."""
    if getattr(sys, "frozen", False):             # the packaged Luna.exe
        return f'"{sys.executable}"'
    exe = sys.executable
    pyw = os.path.join(os.path.dirname(exe), "pythonw.exe")
    exe = pyw if os.path.exists(pyw) else exe
    return f'"{exe}" "{os.path.abspath(__file__)}"'


def autostart_enabled():
    if not sys.platform.startswith("win"):
        return False
    import winreg
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                             0, winreg.KEY_READ)
        winreg.QueryValueEx(key, "Luna")
        return True
    except OSError:
        return False


def set_autostart(on):
    if not sys.platform.startswith("win"):
        print("--autostart is only implemented for Windows. On macOS/Linux add main.py to your login items.")
        return
    import winreg
    key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run",
                         0, winreg.KEY_SET_VALUE)
    if on:
        winreg.SetValueEx(key, "Luna", 0, winreg.REG_SZ, autostart_command())
        print("Luna will now start when you log in.")
    else:
        try:
            winreg.DeleteValue(key, "Luna")
        except FileNotFoundError:
            pass
        print("Luna will no longer start automatically.")


def main():
    ap = argparse.ArgumentParser(description="Luna desktop assistant")
    ap.add_argument("--list-mics", action="store_true")
    ap.add_argument("--no-voice", action="store_true")
    ap.add_argument("--autostart", choices=["on", "off"])
    ap.add_argument("--debug", action="store_true")
    args = ap.parse_args()
    setup_logging(args.debug)

    if args.list_mics:
        import sounddevice as sd
        print(sd.query_devices())
        print("\nPut the number of your microphone in ~/.luna/config.json as \"mic_index\".")
        return 0
    if args.autostart:
        set_autostart(args.autostart == "on")
        return 0

    from PySide6.QtCore import QLockFile, QObject, Qt, QTimer, Signal, QStandardPaths
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtWidgets import QApplication, QDialog, QInputDialog, QMenu, QSystemTrayIcon

    from animations import RESTING
    from commands import POKES, Brain
    from overlay import Bubble, ChoiceTag, Overlay, TimerTag
    from sprites import SpriteBank
    import voice_setup
    from voice import TTS, Listener, Ringer

    log = logging.getLogger("luna")

    class Luna(QObject):
        result_ready = Signal(object)
        timer_fired = Signal(str)
        alarm_fired = Signal(str)      # a timer or alarm went off: ring until she is touched
        voice_status = Signal(str)     # speech-bubble text while her voice downloads

        def __init__(self, app, cfg, use_voice):
            super().__init__()
            self.app, self.cfg, self.use_voice = app, cfg, use_voice
            self.bank = SpriteBank(C.SPRITE_DIR)
            self.overlay = Overlay(self.bank, cfg)
            self.bubble = Bubble(self.overlay)
            self.tag = TimerTag(self.overlay, self.bubble)    # the countdown above her head
            self.choice = ChoiceTag(self.overlay, self.bubble)  # tick and cross while she waits for yes or no
            self.choice.answered.connect(self.on_choice)
            self.tts = TTS(cfg)
            self.ringer = Ringer(max_minutes=cfg.get("ring_max_minutes", 5))
            self.brain = Brain(cfg, notify=self.timer_fired.emit, ring=self.alarm_fired.emit,
                               stop_ring=self.ringer.stop, is_ringing=lambda: self.ringer.active)
            self.listener = Listener(cfg, busy_check=lambda: self.tts.busy or self.ringer.active)
            self.tray = None
            self._pending_ui = None
            self._follow_up = False        # she asked a yes/no question: listen right after she speaks
            self._cmd_started = 0.0
            self._last_heard = None
            self._quitting = False
            self._save_timer = QTimer(self)
            self._save_timer.setSingleShot(True)
            self._save_timer.timeout.connect(self.save_settings)

            o = self.overlay
            o.clicked.connect(self.on_poke)
            o.touched.connect(self.on_touch)
            o.double_clicked.connect(self.listen_now)
            o.quit_requested.connect(lambda: self.quit(speak=False))
            o.menu_requested.connect(self.show_menu)
            o.geometry_changed.connect(self.schedule_save)
            self.tts.started.connect(self.on_tts_started)
            self.tts.finished.connect(self.on_tts_finished)
            self.listener.wake.connect(self.on_wake)
            self.listener.processing.connect(self.on_processing)
            self.listener.command.connect(self.on_command)
            self.listener.unclear.connect(self.on_unclear)
            self.listener.timeout.connect(self.on_timeout)
            self.listener.error.connect(self.on_listener_error)
            self.listener.fatal.connect(self.on_fatal)
            self.result_ready.connect(self.on_result)
            self.timer_fired.connect(self.on_timer)
            self.alarm_fired.connect(self.on_alarm)
            self.voice_status.connect(self.on_voice_status)
            self._display_timer = QTimer(self)             # keeps the countdown above her head up to date
            self._display_timer.timeout.connect(self.tick_display)
            self._display_timer.start(1000)

        # ---------------------------------------------------------------- lifecycle
        def start(self):
            self.overlay.place_default()
            self.overlay.show()
            self.overlay.mic_muted = self.listener.muted
            self.overlay.play("summon", hold=1.6, then="sleep" if self.listener.muted else "idle")
            self.setup_tray()
            if self.cfg.get("greet_on_start", True):
                QTimer.singleShot(1700, self.greet)
            if self.use_voice:
                self.listener.start()
            else:
                self.overlay.mic_badge = True
            self.maybe_fetch_voice()

        def greet(self):
            h = datetime.now().hour
            part = "morning" if h < 12 else "afternoon" if h < 18 else "evening"
            self.say(f"Good {part}! Luna is ready. Just say my name.", "happy")

        def quit(self, speak=True):
            if self._quitting:
                return
            self._quitting = True
            self.listener.stop()
            self.overlay.play("angel")
            self.bubble.show_text("Bye bye!", ms=1500)
            self.save_settings()
            QTimer.singleShot(1200, self.app.quit)

        def shutdown(self):
            self.ringer.stop()
            self.listener.stop()
            self.tts.shutdown()
            self.save_settings()

        # ---------------------------------------------------------------- her voice (first run)
        def maybe_fetch_voice(self):
            if self.cfg.get("tts_engine", "kokoro") != "kokoro" or voice_setup.voice_ready():
                return
            self.voice_status.emit("Give me a moment, I'm downloading my new voice...")
            threading.Thread(target=self._fetch_voice, name="luna-voice", daemon=True).start()

        def _fetch_voice(self):
            state = {"name": None, "pct": -100}

            def progress(name, pct):
                if name != state["name"] or pct == 100 or pct - state["pct"] >= 10:
                    state.update(name=name, pct=pct)
                    self.voice_status.emit(f"Downloading my new voice... {pct}%")

            try:
                voice_setup.download_voice(progress)
            except Exception as ex:
                log.warning("voice download failed: %s", ex)
                self.voice_status.emit("I couldn't download my voice. Check your internet connection, then restart me.")
                return
            self.tts.retry_kokoro()
            self.voice_status.emit("My new voice is ready! Just say my name.")

        def on_voice_status(self, msg):
            self.bubble.show_text(msg, ms=max(4000, len(msg) * 75))

        # ---------------------------------------------------------------- talking
        def say(self, text, mood="neutral", heard=None, shown=None, ms=None):
            shown = shown or text
            self.bubble.show_text(shown, heard=heard, ms=ms)   # short ones go quickly, long ones stay, see bubble_rules
            self.tts.say(text, mood)

        def on_tts_started(self, mood):
            if not self._quitting:
                self.overlay.speak_anim(mood)

        def on_tts_finished(self):
            if self._quitting:
                return
            self.overlay.go_idle()
            self.bubble.extend(1500)
            if self._follow_up:
                self._follow_up = False
                if self.use_voice and not self.listener.muted:
                    self.listener.listen_now()         # the yes/no answer needs no wake word
            ui, self._pending_ui = self._pending_ui, None
            if ui:
                self.do_ui(ui)

        # ---------------------------------------------------------------- listening events
        def on_wake(self):
            if self.overlay.peeking:
                self.overlay.unpeek()
            self.overlay.play("alert", hold=0.35, then="listening")
            self.bubble.show_text("I'm listening...", ms=int(self.cfg.get("listen_timeout_sec", 7) * 1000) + 1500)

        def listen_now(self):
            if self.overlay.peeking:
                self.overlay.unpeek()
            if not self.use_voice or not self.listener.is_alive():
                self.type_command()
                return
            if self.listener.muted:
                self.set_mic_muted(False)
            self.listener.listen_now()
            self.on_wake()

        # (cross-thread signals go to bound methods, not lambdas, so they always run on the UI thread)
        def on_processing(self):
            self.overlay.play("thinking")

        def on_listener_error(self, msg):
            log.warning(msg)
            self.say(msg, "sad")

        def on_unclear(self):
            self.say("Sorry, I didn't catch that.", "confused")

        def on_timeout(self):
            self.overlay.go_idle()
            self.bubble.hide_now()

        def on_fatal(self, msg):
            log.error(msg)
            self.overlay.mic_badge = True
            self.overlay.update()
            self.say(msg, "sad")

        # ---------------------------------------------------------------- commands
        def on_choice(self, yes):
            self.choice.hide_now()
            self.on_command("yes" if yes else "no")

        def on_command(self, text):
            self.choice.hide_now()                     # any answer, spoken or clicked, closes the question
            if self.overlay.peeking:
                self.overlay.unpeek()
            log.info("command: %s", text)
            self._cmd_started = time.monotonic()
            self._last_heard = text
            self.overlay.play("working")
            self.bubble.show_text("", heard=text, ms=10000)    # the reply replaces this straight away
            threading.Thread(target=self._run_brain, args=(text,), daemon=True).start()

        def _run_brain(self, text):
            self.result_ready.emit(self.brain.handle(text))

        def on_result(self, res):
            wait = max(0.0, 0.8 - (time.monotonic() - self._cmd_started))
            QTimer.singleShot(int(wait * 1000), lambda: self.deliver(res))

        IMMEDIATE_UI = ("bigger", "smaller", "move", "show", "screenshot")

        def deliver(self, res):
            self._follow_up = bool(getattr(res, "follow_up", False))
            ui = res.ui
            if ui and ui[0] == "screenshot":
                self.take_screenshot()
                return
            if ui and ui[0] in self.IMMEDIATE_UI:
                self.do_ui(ui)
            elif ui:
                self._pending_ui = ui        # quit / hide / mute / sleep happen after she finishes speaking
            if res.mood == "error":
                self.overlay.play("error", hold=1.0)
                self.bubble.show_text(res.say, heard=self._last_heard)
                QTimer.singleShot(950, lambda: self.tts.say(res.say, "sad"))
            else:
                # a question stays up as long as its tick and cross (the answer window)
                self.say(res.say, res.mood, heard=self._last_heard, shown=res.show or None,
                         ms=20000 if self._follow_up else None)
            if self._follow_up:
                self.choice.show_now()                 # she is asking: show the tick and cross

        def do_ui(self, ui):
            kind = ui[0]
            if kind == "quit":
                self.quit()
            elif kind == "hide":
                self.overlay.peek()
            elif kind == "show":
                self.overlay.unpeek()
            elif kind == "mute":
                self.set_mic_muted(True)
            elif kind == "sleep":
                self.overlay.play("sleep")
            elif kind == "bigger":
                self.overlay.scale_by(1.25)
            elif kind == "smaller":
                self.overlay.scale_by(0.8)
            elif kind == "move":
                self.overlay.snap(ui[1])

        def on_alarm(self, msg):
            self.ringer.start()
            self.on_timer(msg)

        def on_touch(self):
            self.ringer.stop()

        def tick_display(self):
            if not self.brain.question_open():
                self.choice.hide_now()                 # she stopped waiting for an answer
            text = self.brain.display_text()
            if text:
                self.tag.set_text(text)
            else:
                self.tag.hide_now()

        def on_timer(self, msg):
            if self.overlay.peeking:
                self.overlay.unpeek()
            self.overlay.play("alert", hold=0.5)
            QTimer.singleShot(500, lambda: self.say(msg, "surprised"))

        def type_command(self):
            dlg = QInputDialog()
            dlg.setWindowTitle("Luna")
            dlg.setLabelText("What should I do?")
            dlg.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
            if dlg.exec():
                text = dlg.textValue().strip()
                if text:
                    self.on_command(text)

        def take_screenshot(self):
            self.overlay.hide()
            self.bubble.hide_now()
            QTimer.singleShot(400, self._grab)

        def _grab(self):
            screen = QGuiApplication.screenAt(self.overlay.frameGeometry().center()) or QGuiApplication.primaryScreen()
            pm = screen.grabWindow(0)
            folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation) or os.path.expanduser("~")
            path = os.path.join(folder, time.strftime("Luna_screenshot_%Y%m%d_%H%M%S.png"))
            ok = pm.save(path)
            self.overlay.show()
            if ok:
                self.say("Saved a screenshot to your Pictures folder.", "happy")
            else:
                self.say("I couldn't save the screenshot.", "sad")

        # ---------------------------------------------------------------- poking
        def on_poke(self):
            if self.tts.busy:
                return
            if self.overlay.is_sleeping():
                self.overlay.play("surprised", hold=1.0)
                self.bubble.show_text("Mm... five more minutes... oh! Hi!", ms=2400)
                return
            self.overlay.play(random.choice(["surprised", "happy", "alert"]), hold=1.2)
            self.bubble.show_text(random.choice(POKES), ms=1800)

        # ---------------------------------------------------------------- settings & menus
        def set_mic_muted(self, muted):
            self.listener.set_muted(muted)
            self.overlay.set_muted(muted)
            self.cfg["muted"] = bool(muted)
            if not muted:
                self.overlay.play("alert", hold=0.4)
            self.schedule_save()

        def set_speak(self, on):
            self.tts.enabled = bool(on)
            self.cfg["speak_replies"] = bool(on)
            self.schedule_save()

        def set_autostart_on(self, on):
            try:
                set_autostart(bool(on))
            except Exception as ex:
                log.warning("could not change start-with-Windows: %s", ex)

        def set_on_top(self, on):
            self.cfg["always_on_top"] = bool(on)
            self.overlay.set_always_on_top(on)
            self.schedule_save()

        def toggle_peek(self):
            if self.overlay.peeking:
                self.overlay.unpeek()
            else:
                self.overlay.peek()

        def bring_back(self):
            self.overlay.show()
            self.overlay.raise_()
            if self.overlay.peeking:
                self.overlay.unpeek()

        def schedule_save(self):
            self._save_timer.start(700)

        def save_settings(self):
            pos = (self.overlay._saved_pos if self.overlay.peeking and self.overlay._saved_pos is not None
                   else self.overlay.pos())
            self.cfg.update(x=pos.x(), y=pos.y(), height=self.overlay.sprite_h)
            C.save(self.cfg)

        def build_menu(self):
            m = QMenu()
            m.addAction("Talk to Luna now").triggered.connect(lambda *_: self.listen_now())
            m.addAction("Type a command...").triggered.connect(lambda *_: self.type_command())
            m.addSeparator()
            size = m.addMenu("Size")
            for label, h in (("Tiny", 110), ("Small", 140), ("Medium", 170), ("Large", 230), ("Huge", 320)):
                size.addAction(label).triggered.connect(lambda *_, h=h: self.overlay.set_sprite_height(h))
            corner = m.addMenu("Move to corner")
            for c in ("bottom right", "bottom left", "top right", "top left"):
                corner.addAction(c.title()).triggered.connect(lambda *_, c=c: self.overlay.snap(c))
            m.addSeparator()
            for text, state, slot in (("Mute microphone", self.listener.muted, self.set_mic_muted),
                                      ("Speak replies", self.tts.enabled, self.set_speak),
                                      ("Always on top", self.cfg.get("always_on_top", True), self.set_on_top)):
                act = m.addAction(text)
                act.setCheckable(True)
                act.setChecked(bool(state))
                act.toggled.connect(slot)
            m.addSeparator()
            if sys.platform.startswith("win"):
                auto = m.addAction("Start with Windows")
                auto.setCheckable(True)
                auto.setChecked(autostart_enabled())
                auto.toggled.connect(self.set_autostart_on)
            m.addAction("Come back" if self.overlay.peeking else "Hide at the edge").triggered.connect(lambda *_: self.toggle_peek())
            m.addAction("Quit Luna").triggered.connect(lambda *_: self.quit())
            return m

        def show_menu(self, global_pos):
            self._menu = self.build_menu()      # keep a reference while it is open
            self._menu.exec(global_pos)

        def _sync_tray_mute(self):
            self._tray_mute.blockSignals(True)          # don't fire set_mic_muted just for syncing
            self._tray_mute.setChecked(self.listener.muted)
            self._tray_mute.blockSignals(False)

        def setup_tray(self):
            if not QSystemTrayIcon.isSystemTrayAvailable():
                return
            self.tray = QSystemTrayIcon(QIcon(self.bank.src["idle_1"]), self)
            self.tray.setToolTip("Luna")
            self._tray_menu = QMenu()
            self._tray_menu.addAction("Bring Luna back").triggered.connect(lambda *_: self.bring_back())
            self._tray_menu.addAction("Talk to Luna now").triggered.connect(lambda *_: self.listen_now())
            self._tray_menu.addAction("Type a command...").triggered.connect(lambda *_: self.type_command())
            self._tray_mute = self._tray_menu.addAction("Mute microphone")
            self._tray_mute.setCheckable(True)
            self._tray_mute.toggled.connect(self.set_mic_muted)
            self._tray_menu.aboutToShow.connect(self._sync_tray_mute)
            self._tray_menu.addSeparator()
            self._tray_menu.addAction("Quit Luna").triggered.connect(lambda *_: self.quit())
            self.tray.setContextMenu(self._tray_menu)
            self.tray.activated.connect(
                lambda reason: self.bring_back() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
            self.tray.show()

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("Luna")

    os.makedirs(C.USER_DIR, exist_ok=True)
    lock = QLockFile(os.path.join(C.USER_DIR, "luna.lock"))
    if not lock.tryLock(100):
        print("Luna is already running.")
        return 0

    cfg = C.load()
    try:
        luna = Luna(app, cfg, use_voice=not args.no_voice)
    except FileNotFoundError as ex:
        log.error("could not load sprites: %s", ex)
        print("Could not load the sprite images. Run:  python tools/slice_sprites.py")
        return 1
    luna.start()
    app.aboutToQuit.connect(luna.shutdown)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
