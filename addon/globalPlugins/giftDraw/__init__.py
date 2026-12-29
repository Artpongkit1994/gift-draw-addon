# -*- coding: utf-8 -*-
"""Gift Draw - NVDA add-on: a simple spinning-wheel gift raffle with names typed in by the user."""

import math
import random
import time
import wave
from pathlib import Path

import globalPluginHandler
import globalVars
import gui
import nvwave
import speech
import ui
import wx
from logHandler import log

from . import core

FRAME_MS = 30
OMEGA = 300.0                 # wheel speed while spinning, degrees per second
SPIN_SAY_GAP = 0.4            # seconds between spoken names while spinning fast
SLOW_SAY_GAP = 0.28           # minimum seconds between spoken names while slowing
DEFAULT_SLOW_SECONDS = 8.0
PALETTE = ((231, 76, 60), (243, 156, 18), (241, 196, 15), (46, 204, 113),
           (26, 188, 156), (52, 152, 219), (155, 89, 182), (236, 112, 160))


def _wav_seconds(path):
    try:
        with wave.open(str(path), "rb") as w:
            return w.getnframes() / float(w.getframerate())
    except Exception:
        return 0.0


def _cfg():
    return Path(globalVars.appArgs.configPath)


def _log_line(line):
    try:
        with open(_cfg() / "giftDraw-log.txt", "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        log.error("Gift Draw log failed", exc_info=True)


class WheelCanvas(wx.Panel):
    """Draws the wheel. Pure display: the dialog sets names / theta / caption."""

    def __init__(self, parent):
        super().__init__(parent, size=(460, 500), style=wx.BORDER_NONE)
        self.SetMinSize((460, 500))
        self.SetBackgroundStyle(wx.BG_STYLE_PAINT)
        self.names = []
        self.theta = 0.0
        self.caption = ""
        self.Bind(wx.EVT_PAINT, self._on_paint)

    def AcceptsFocus(self):
        return False

    def AcceptsFocusFromKeyboard(self):
        return False

    def _on_paint(self, evt):
        dc = wx.AutoBufferedPaintDC(self)
        try:
            self._draw(dc)
        except Exception:
            log.error("Gift Draw paint failed", exc_info=True)

    def _draw(self, dc):
        dc.SetBackground(wx.Brush(wx.Colour(250, 250, 250)))
        dc.Clear()
        gc = wx.GraphicsContext.Create(dc)
        if gc is None:
            return
        w, h = self.GetClientSize()
        cx, cy = w / 2.0, (h - 60) / 2.0 + 24
        R = min(w, h - 80) / 2.0 - 18
        n = len(self.names)
        black = wx.Colour(20, 20, 20)
        if n == 0:
            gc.SetBrush(wx.Brush(wx.Colour(225, 225, 225)))
            gc.SetPen(wx.Pen(wx.Colour(170, 170, 170), 2))
            gc.DrawEllipse(cx - R, cy - R, 2 * R, 2 * R)
            gc.SetFont(wx.Font(16, wx.FONTFAMILY_DEFAULT, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_NORMAL), black)
            msg = "พิมพ์ชื่อเพื่อเริ่ม"
            ext = gc.GetTextExtent(msg)
            gc.DrawText(msg, cx - ext[0] / 2.0, cy - ext[1] / 2.0)
        else:
            s = 360.0 / n
            gc.PushState()
            gc.Translate(cx, cy)
            gc.Rotate(math.radians(self.theta))
            gc.SetPen(wx.Pen(wx.Colour(255, 255, 255), 2))
            for i in range(n):
                r, g, b = PALETTE[i % len(PALETTE)]
                if n > 1 and n % len(PALETTE) == 1 and i == n - 1:
                    r, g, b = (189, 195, 199)
                gc.SetBrush(wx.Brush(wx.Colour(r, g, b)))
                if n == 1:
                    gc.DrawEllipse(-R, -R, 2 * R, 2 * R)
                else:
                    path = gc.CreatePath()
                    path.MoveToPoint(0, 0)
                    path.AddArc(0, 0, R, math.radians(i * s - 90), math.radians((i + 1) * s - 90), True)
                    path.CloseSubpath()
                    gc.DrawPath(path)
            if n <= 60:
                size = 15 if n <= 8 else 12 if n <= 16 else 10 if n <= 30 else 8
                gc.SetFont(wx.Font(size, wx.FONTFAMILY_DEFAULT, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_BOLD), black)
                for i, label in enumerate(self.names):
                    text = label if len(label) <= 14 else label[:13] + "…"
                    gc.PushState()
                    gc.Rotate(math.radians((i + 0.5) * s - 90))
                    ext = gc.GetTextExtent(text)
                    gc.DrawText(text, R - ext[0] - 10, -ext[1] / 2.0)
                    gc.PopState()
            gc.PopState()
            gc.SetBrush(wx.Brush(wx.Colour(255, 255, 255)))
            gc.SetPen(wx.Pen(wx.Colour(90, 90, 90), 2))
            gc.DrawEllipse(cx - R * 0.07, cy - R * 0.07, R * 0.14, R * 0.14)
            gc.SetPen(wx.Pen(wx.Colour(90, 90, 90), 3))
            gc.SetBrush(wx.NullBrush)
            gc.DrawEllipse(cx - R, cy - R, 2 * R, 2 * R)
        # pointer at the top
        ptr = gc.CreatePath()
        ptr.MoveToPoint(cx - 16, cy - R - 20)
        ptr.AddLineToPoint(cx + 16, cy - R - 20)
        ptr.AddLineToPoint(cx, cy - R + 10)
        ptr.CloseSubpath()
        gc.SetBrush(wx.Brush(wx.Colour(30, 30, 30)))
        gc.SetPen(wx.Pen(wx.Colour(255, 255, 255), 2))
        gc.DrawPath(ptr)
        # caption under the wheel
        if self.caption:
            size = 20
            while True:
                gc.SetFont(wx.Font(size, wx.FONTFAMILY_DEFAULT, wx.FONTSTYLE_NORMAL, wx.FONTWEIGHT_BOLD),
                           wx.Colour(0, 90, 30))
                ext = gc.GetTextExtent(self.caption)
                if ext[0] <= w - 20 or size <= 9:
                    break
                size -= 2
            gc.DrawText(self.caption, (w - ext[0]) / 2.0, h - 52)


class GiftDialog(wx.Dialog):

    @property
    def draw(self):
        return self.book.current

    def __init__(self, parent, book):
        super().__init__(parent, title="Gift Draw จับสลากของขวัญ")
        self.book = book
        self._state = "idle"       # idle | spinning | slowing
        self._closed = False
        self._rng = random.Random()
        self._picked = None
        self._theta = 0.0
        self._omega = 0.0
        self._t_last = 0.0
        self._t_start = 0.0
        self._last_idx = -1
        self._last_say = 0.0
        self._plan = None
        self._timer = wx.Timer(self)
        self.Bind(wx.EVT_TIMER, self._on_frame, self._timer)

        main = wx.BoxSizer(wx.HORIZONTAL)
        sizer = wx.BoxSizer(wx.VERTICAL)
        h = gui.guiHelper.BoxSizerHelper(self, sizer=sizer)

        self.chSet = h.addLabeledControl("ชุดจับสลาก เลือกด้วยลูกศรขึ้นลง แต่ละชุดมีรายชื่อและผู้โชคดีของตัวเอง",
                                         wx.Choice, choices=book.titles())
        self.chSet.Bind(wx.EVT_CHOICE, self._on_set_choice)
        row = wx.BoxSizer(wx.HORIZONTAL)
        for label, handler in (("สร้างชุดใหม่", self._on_set_new), ("เปลี่ยนชื่อชุด", self._on_set_rename),
                               ("ลบชุดนี้", self._on_set_delete)):
            b = wx.Button(self, label=label)
            b.Bind(wx.EVT_BUTTON, handler)
            row.Add(b, 0, wx.RIGHT, 6)
        h.addItem(row)

        self.txt = h.addLabeledControl("พิมพ์ชื่อ แล้วกด Enter เพื่อเพิ่ม", wx.TextCtrl,
                                       style=wx.TE_PROCESS_ENTER, size=(420, -1))
        self.txt.Bind(wx.EVT_TEXT_ENTER, self._on_add)

        self.lblNames = wx.StaticText(self, label="")
        h.addItem(self.lblNames)
        self.lstNames = wx.ListBox(self, choices=[], size=(420, 150))
        h.addItem(self.lstNames)
        self.lstNames.Bind(wx.EVT_KEY_DOWN, self._on_names_key)
        self.btnDel = wx.Button(self, label="ลบชื่อที่เลือก")
        self.btnDel.Bind(wx.EVT_BUTTON, self._on_delete)
        h.addItem(self.btnDel)

        self.btnSpin = wx.Button(self, label="เริ่มหมุนวงล้อ")
        self.btnSpin.Bind(wx.EVT_BUTTON, self._on_spin)
        h.addItem(self.btnSpin)

        self.lblWin = wx.StaticText(self, label="")
        h.addItem(self.lblWin)
        self.lstWin = wx.ListBox(self, choices=[], size=(420, 110))
        h.addItem(self.lstWin)
        self.btnBack = wx.Button(self, label="คืนชื่อที่เลือกเข้ากล่อง (เช่น ไม่อยู่)")
        self.btnBack.Bind(wx.EVT_BUTTON, self._on_return)
        h.addItem(self.btnBack)
        self.btnReset = wx.Button(self, label="ล้างผู้โชคดีทั้งหมด คืนทุกคนเข้ากล่อง")
        self.btnReset.Bind(wx.EVT_BUTTON, self._on_reset)
        h.addItem(self.btnReset)

        self.btnClose = wx.Button(self, id=wx.ID_CANCEL, label="ปิด")
        h.addItem(self.btnClose)
        self.SetEscapeId(wx.ID_CANCEL)

        self.wheel = WheelCanvas(self)
        main.Add(sizer, 0, wx.ALL, 8)
        main.Add(self.wheel, 0, wx.ALL, 8)
        self.SetSizerAndFit(main)
        self._refresh()
        self.chSet.SetSelection(book.cur)
        self.txt.SetFocus()
        self.Bind(wx.EVT_ACTIVATE, lambda e: (log.info("Gift Draw: dialog activate=%s" % e.GetActive()), e.Skip()))
        self.txt.Bind(wx.EVT_SET_FOCUS, lambda e: (log.info("Gift Draw: name box got focus"), e.Skip()))
        self.txt.Bind(wx.EVT_CHAR, self._on_txt_char)
        self._chars = 0
        log.info("Gift Draw: dialog built, %d sets" % len(book.sets))

    def _on_txt_char(self, evt):
        if self._chars < 3:
            self._chars += 1
            log.info("Gift Draw: key typed in name box (%d)" % evt.GetKeyCode())
        evt.Skip()

    # ---- sets ----------------------------------------------------------
    def _announce_set(self):
        d = self.draw
        ui.message("ชุด %s มีชื่อในกล่อง %d คน ผู้โชคดีแล้ว %d คน" % (d.name, len(d.names), len(d.winners)))

    def _reload_sets(self):
        self.chSet.Set(self.book.titles())
        self.chSet.SetSelection(self.book.cur)
        self.wheel.caption = ""
        self._refresh()

    def _on_set_choice(self, evt):
        if self._state != "idle":
            self.chSet.SetSelection(self.book.cur)
            ui.message("กำลังหมุนวงล้ออยู่ เปลี่ยนชุดไม่ได้")
            return
        self.book.select(self.chSet.GetSelection())
        self.wheel.caption = ""
        self._refresh()
        self._announce_set()

    def _on_set_new(self, evt):
        if self._busy():
            return
        name = wx.GetTextFromUser("ตั้งชื่อชุดใหม่ เช่น จับรางวัล หรือ จับของขวัญ", "Gift Draw", "", self)
        if not name:
            return
        st = self.book.add_set(name)
        if st == "ok":
            self._reload_sets()
            ui.message("สร้างชุด %s แล้ว ตอนนี้ใช้ชุดนี้ ยังไม่มีชื่อ" % self.draw.name)
            self.txt.SetFocus()
        elif st == "duplicate":
            ui.message("มีชุดชื่อนี้อยู่แล้ว")
        else:
            ui.message("ยังไม่ได้พิมพ์ชื่อชุด")

    def _on_set_rename(self, evt):
        if self._busy():
            return
        name = wx.GetTextFromUser("ชื่อชุดใหม่", "Gift Draw", self.draw.name, self)
        if not name:
            return
        st = self.book.rename_set(self.book.cur, name)
        if st == "ok":
            self._reload_sets()
            ui.message("เปลี่ยนชื่อชุดเป็น %s แล้ว" % self.draw.name)
        elif st == "duplicate":
            ui.message("มีชุดชื่อนี้อยู่แล้ว")

    def _on_set_delete(self, evt):
        if self._busy():
            return
        if len(self.book.sets) <= 1:
            ui.message("ต้องเหลืออย่างน้อยหนึ่งชุด ลบชุดสุดท้ายไม่ได้")
            return
        d = self.draw
        r = wx.MessageBox("ลบชุด %s พร้อมรายชื่อ %d คนและผู้โชคดี %d คน ลบแล้วเอากลับไม่ได้ ต้องการหรือไม่"
                          % (d.name, len(d.names), len(d.winners)), "Gift Draw", wx.YES_NO | wx.NO_DEFAULT, self)
        if r != wx.YES:
            return
        gone = d.name
        self.book.delete_set(self.book.cur)
        self._reload_sets()
        ui.message("ลบชุด %s แล้ว ตอนนี้ใช้ชุด %s" % (gone, self.draw.name))

    # ---- display -------------------------------------------------------
    def _refresh(self, sel_name=None, sel_win=None):
        d = self.draw
        self.lstNames.Set([d.label(e) for e in d.names])
        self.lblNames.SetLabel("รายชื่อในกล่อง %d คน ใช้ลูกศรขึ้นลงดูชื่อ กด Delete เพื่อลบ" % len(d.names))
        self.lstWin.Set(["คนที่ %d %s" % (w["number"], w["name"]) for w in d.winners])
        self.lblWin.SetLabel("ผู้โชคดีแล้ว %d คน" % len(d.winners))
        self.wheel.names = [d.label(e) for e in d.names]
        self.wheel.Refresh()
        if sel_name is not None and d.names:
            self.lstNames.SetSelection(min(sel_name, len(d.names) - 1))
        if sel_win is not None and d.winners:
            self.lstWin.SetSelection(min(sel_win, len(d.winners) - 1))
        self.Layout()

    def _busy(self):
        if self._state != "idle":
            ui.message("กำลังหมุนวงล้ออยู่ กดปุ่มหยุดหมุนก่อน")
            return True
        return False

    # ---- names ---------------------------------------------------------
    def _on_add(self, evt):
        if self._busy():
            return
        st, e = self.draw.add_name(self.txt.GetValue())
        if st == "ok":
            self.txt.SetValue("")
            self._refresh()
            ui.message("เพิ่ม %s แล้ว มี %d คน" % (core.split_name(e)[1], len(self.draw.names)))
        elif st == "duplicate":
            ui.message("มีชื่อนี้อยู่แล้ว")
        else:
            ui.message("ยังไม่ได้พิมพ์ชื่อ")

    def _on_names_key(self, evt):
        if evt.GetKeyCode() == wx.WXK_DELETE:
            self._on_delete(None)
        else:
            evt.Skip()

    def _on_delete(self, evt):
        if self._busy():
            return
        i = self.lstNames.GetSelection()
        if i == wx.NOT_FOUND:
            ui.message("ยังไม่ได้เลือกชื่อในรายการ")
            return
        e = self.draw.remove_name(i)
        self._refresh(sel_name=i)
        ui.message("ลบ %s แล้ว เหลือ %d คน" % (core.split_name(e)[1], len(self.draw.names)))
        self.lstNames.SetFocus()

    def _on_return(self, evt):
        if self._busy():
            return
        i = self.lstWin.GetSelection()
        if i == wx.NOT_FOUND:
            ui.message("ยังไม่ได้เลือกผู้โชคดีในรายการ")
            return
        w = self.draw.return_winner(i)
        _log_line("[%s] คืนเข้ากล่อง | %s" % (self.draw.name, w["name"]))
        self._refresh(sel_win=i)
        ui.message("คืน %s เข้ากล่องแล้ว" % w["say"])

    def _on_reset(self, evt):
        if self._busy():
            return
        if not self.draw.winners:
            ui.message("ยังไม่มีผู้โชคดี")
            return
        r = wx.MessageBox("คืนผู้โชคดีทุกคนเข้ากล่อง ต้องการหรือไม่", "Gift Draw",
                          wx.YES_NO | wx.NO_DEFAULT, self)
        if r == wx.YES:
            self.draw.reset_winners()
            _log_line("[%s] --- ล้างผู้โชคดีทั้งหมด ---" % self.draw.name)
            self._refresh()
            ui.message("คืนทุกคนเข้ากล่องแล้ว มี %d คน" % len(self.draw.names))

    # ---- wheel ---------------------------------------------------------
    def _say(self, name):
        speech.cancelSpeech()
        ui.message(name)

    def _on_spin(self, evt):
        if self._state == "idle":
            if not self.draw.names:
                ui.message("ไม่มีชื่อในกล่อง พิมพ์ชื่อแล้วกด Enter ก่อน")
                return
            self._state = "spinning"
            self._last_idx = -1
            self._omega = 0.0
            self._t_start = self._t_last = time.monotonic()
            self._last_say = self._t_start
            self.wheel.caption = ""
            self.btnSpin.SetLabel("หยุดหมุน")
            ui.message("เริ่มหมุน กดปุ่มเดิมเพื่อหยุด")
            self._timer.Start(FRAME_MS)
        elif self._state == "spinning":
            self._state = "slowing"
            self.btnSpin.Enable(False)
            names = self.draw.names
            # the winner is drawn now; the wheel then slows down and lands on this person
            self._picked = self.draw.pick()
            idx = names.index(self._picked)
            p = _cfg() / "giftDraw-sounds" / "winner.wav"
            secs = _wav_seconds(p) if p.exists() else 0.0
            if secs < 2.0:
                secs = DEFAULT_SLOW_SECONDS
            if p.exists():
                try:
                    nvwave.playWaveFile(str(p), asynchronous=True)
                except Exception:
                    log.error("Gift Draw sound failed", exc_info=True)
            jitter = self._rng.uniform(-0.35, 0.35)
            omega = max(self._omega, 60.0)
            D, k = core.landing_plan(self._theta, idx, len(names), omega, secs, jitter)
            self._plan = (self._theta, D, k, secs, time.monotonic())

    def _on_frame(self, evt):
        if self._closed or self._state == "idle":
            return
        now = time.monotonic()
        dt = now - self._t_last
        self._t_last = now
        n = len(self.draw.names)
        gap = SPIN_SAY_GAP
        done = False
        if self._state == "spinning":
            self._omega = min(OMEGA, OMEGA * (now - self._t_start) / 0.6)
            self._theta += self._omega * dt
        else:
            th0, D, k, secs, t0 = self._plan
            u = (now - t0) / secs
            self._theta = core.wheel_angle(th0, D, k, u)
            self._omega = D * k / secs * max(0.0, 1.0 - u) ** (k - 1)
            gap = SLOW_SAY_GAP
            done = u >= 1.0
        self.wheel.theta = self._theta
        self.wheel.Refresh()
        if done:
            self._finish()
            return
        idx = core.sector_index(self._theta, n)
        if idx != self._last_idx and now - self._last_say >= gap:
            self._last_idx = idx
            self._last_say = now
            self._say(core.split_name(self.draw.names[idx])[1])

    def _finish(self):
        self._timer.Stop()
        w = self.draw.confirm(self._picked)
        _log_line("%s | [%s] คนที่ %d | %s" % (w["time"], self.draw.name, w["number"], w["name"]))
        self._state = "idle"
        self._theta = 0.0
        self.wheel.theta = 0.0
        self.wheel.caption = "ผู้โชคดีคนที่ %d  %s" % (w["number"], w["name"])
        self.btnSpin.SetLabel("เริ่มหมุนวงล้อ")
        self.btnSpin.Enable(True)
        self._refresh(sel_win=len(self.draw.winners) - 1)
        speech.cancelSpeech()
        ui.message(self.draw.announce_text(w))
        self.btnSpin.SetFocus()

    def shutdown(self):
        self._closed = True
        try:
            self._timer.Stop()
        except Exception:
            pass


class GlobalPlugin(globalPluginHandler.GlobalPlugin):

    scriptCategory = "Gift Draw"

    __gestures = {
        "kb:NVDA+shift+g": "open",
    }

    def __init__(self):
        super().__init__()
        self.book = core.Book(_cfg() / "giftDraw.json")
        self._open = False

    def script_open(self, gesture):
        if self._open:
            ui.message("หน้าต่างจับสลากเปิดอยู่แล้ว")
            return
        wx.CallAfter(self._show)
    script_open.__doc__ = "เปิดหน้าต่าง Gift Draw จับสลากของขวัญ"

    def _show(self):
        self._open = True
        log.info("Gift Draw: opening window")
        gui.mainFrame.prePopup()
        dlg = None
        try:
            dlg = GiftDialog(gui.mainFrame, self.book)
            dlg.CenterOnScreen()
            log.info("Gift Draw: showing window")
            dlg.ShowModal()
        except Exception:
            log.error("Gift Draw: window failed", exc_info=True)
            ui.message("เปิดหน้าต่างจับสลากไม่สำเร็จ")
        finally:
            if dlg is not None:
                dlg.shutdown()
                dlg.Destroy()
            gui.mainFrame.postPopup()
            self._open = False
            log.info("Gift Draw: window closed")
