"""Lamplight: the style that lights each note from above, and what it does to lists and stories."""
import os
import subprocess
import sys
import textwrap
from datetime import date
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QFontDatabase, QGuiApplication  # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from keep_engine import bible, theme  # noqa: E402
from keep_engine.model import COLORS  # noqa: E402

LAMP = next(v for k, _l, v in theme.PRESETS if k == "lamplight")


def test_every_colour_has_its_light():
    assert theme.LAMP.keys() == COLORS.keys()
    look = theme.normalize_look(LAMP)
    for c in COLORS:
        pal = theme.resolve(look, c)
        assert pal.lamp is not None and pal.header_h > theme.HEADER_H and pal.margin(8) == 16
    assert theme.resolve(theme.normalize_look({**LAMP, "blur": "blur"}), "RED").margin(8) == 0
    other = theme.resolve(theme.normalize_look({"theme": "menu_dark"}), "RED")
    assert other.lamp is None and other.header_h == theme.HEADER_H


def test_text_is_readable_on_the_light():
    def lum(c):
        f = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in (c.redF(), c.greenF(), c.blueF())]
        return 0.2126 * f[0] + 0.7152 * f[1] + 0.0722 * f[2]
    look = theme.normalize_look({**LAMP, "bg_opacity": 100})
    for c in COLORS:
        pal = theme.resolve(look, c)
        brightest = theme._mix(pal.body, pal.lamp, 0.46)
        assert (lum(pal.text) + 0.05) / (lum(brightest) + 0.05) >= 4.5, c


def test_the_font_comes_along():
    theme.load_fonts()
    assert theme.SANS in QFontDatabase.families()
    assert {"Regular", "Bold"} <= set(QFontDatabase.styles(theme.SANS))


def test_leaving_puts_the_old_font_back():
    look = theme.normalize_look({"font_family": "Georgia", "font_size": 13, "header_mode": "always"})
    theme.enter_lamplight(look)
    look = theme.normalize_look({**look, **LAMP})
    assert look["font_family"] == theme.SANS and look["header_mode"] == "hover"
    theme.leave_lamplight(look)
    assert (look["font_family"], look["font_size"], look["header_mode"]) == ("Georgia", 13, "always")
    broken = theme.normalize_look({**LAMP, "before_lamp": "nonsense"})
    theme.leave_lamplight(broken)
    assert broken["font_family"] == "Verdana" and broken["before_lamp"] == ""


def test_it_is_the_default_and_existing_notes_switch_once():
    assert theme.normalize_look(None)["theme"] == "lamplight"
    fresh = {}
    assert not theme.adopt_lamplight(fresh) and "old_look" not in fresh
    mine = theme.normalize_look({"theme": "menu_dark", "font_family": "Georgia", "font_size": 9, "opacity": 60,
                                 "text_color": "#000000", "radius": 3, "header_mode": "always"})
    st = {"look": dict(mine)}
    assert theme.adopt_lamplight(st)
    assert st["old_look"] == mine
    assert all(st["look"][k] == v for k, v in LAMP.items())
    assert st["look"]["opacity"] == 100 and st["look"]["text_color"] == ""
    st["look"] = dict(mine)                    # he went back: it stays that way
    assert not theme.adopt_lamplight(st) and st["look"] == mine


def test_calm_stories_have_no_emoji():
    day = date(2026, 12, 30)
    for slot in bible.SLOTS:
        for s in bible.STORIES[slot]:
            calm = bible.note_text(s, slot, day, calm=True)
            assert bible.is_calm(calm) and calm.endswith(s.ref) and max(map(ord, calm)) < 0x2600
            assert not bible.is_calm(bible.note_text(s, slot, day))
    assert not bible.is_calm("Avondverhaal voor de kinderen")


SCRIPT = textwrap.dedent(r"""
    import os, sys
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    sys.path.insert(0, sys.argv[1])
    from datetime import date
    from PySide6.QtWidgets import QApplication
    from PySide6.QtTest import QTest
    app = QApplication([]); app.setQuitOnLastWindowClosed(False)
    from keep_engine import bible, theme
    from keep_engine.app import Controller
    from keep_engine.model import ChecklistItem, Note
    now = [(date(2026, 12, 30), "evening")]
    bible.current_slot = lambda _n, _t: now[0]
    ctl = Controller(app); assert ctl.start()
    ctl.notify = lambda *a, **k: None
    ctl.set_look({**ctl.look, "theme": "menu_dark", "header_mode": "always", "font_family": "", "font_size": 9})
    ctl.set_bible_enabled(True)
    nid = ctl.bible_settings()["note_id"]; n = ctl.store.notes[nid]; w = ctl.windows[nid]
    assert n.title.startswith("\U0001F319") and w.count_lbl.text() == ""
    old_text, old_look, card = n.text, dict(ctl.look), w.card_rect()

    lst = Note(title="L", is_checklist=True, checklist=[ChecklistItem("a", True), ChecklistItem("b"), ChecklistItem("")])
    ctl.store.notes[lst.id] = lst
    lw = ctl._open_window(lst)
    assert lw.progress.isHidden() and lw.menu_btn.text() == "⋯"

    lamp = next(v for k, _l, v in theme.PRESETS if k == "lamplight")
    ctl.set_look({**ctl.look, **lamp})
    QTest.qWait(50)
    assert bible.is_calm(n.text) and w.text_edit.toPlainText() == n.text and "\U0001F319" not in n.title
    assert w.shown_color() == "ORANGE" and n.color == "BLUE"
    assert w.card_rect() == card, "the note stays where it was"
    assert not lw.progress.isHidden() and lw.progress.part == 0.5 and lw.count_lbl.text() == "1 of 2"
    assert lw.menu_btn.text() == "" and not lw.menu_btn.icon().isNull()
    lw._rows()[1].box.setChecked(True)
    assert lw.progress.part == 1.0 and lw.count_lbl.text() == "2 of 2"

    # laying out the story isn't an edit
    changed = []; w.changed.connect(changed.append)
    w.apply_style(); w.story_format.rehighlight(); QTest.qWait(20)
    assert not changed

    now[0] = (date(2026, 12, 31), "morning"); ctl.check_bible()
    assert w.shown_color() == "YELLOW" and bible.is_calm(n.text)
    w.set_color("PINK"); assert w.shown_color() == "PINK"
    w.set_color("BLUE")

    # his own words in the story note are left alone when the style changes
    w.text_edit.appendPlainText("van mij"); mine = n.text
    ctl.set_look(old_look)
    assert n.text == mine and w.story_format.style is None and w.shown_color() == "BLUE"
    assert lw.progress.isHidden() and lw.menu_btn.text() == "⋯" and w.card_rect() == card
    now[0] = (date(2026, 12, 30), "evening"); ctl.check_bible()
    assert n.text == old_text

    # an update from before 2.2: switched at the start, today's story too, and there's a way back
    del ctl.store.settings["lamplight_default"]
    assert theme.adopt_lamplight(ctl.store.settings)
    ctl._restyle_story()
    assert bible.is_calm(n.text)
    for x in ctl.windows.values(): x.apply_style()
    ctl.show_appearance(); d = ctl.appearance
    assert not d.old_look.isHidden()
    d.old_look.click(); QTest.qWait(200)
    assert ctl.look == theme.normalize_look(old_look) and n.text == old_text
    print("OK", flush=True)
    os._exit(0)
""")


def test_lamplight_in_the_app(tmp_path):
    script = tmp_path / "run_lamp.py"
    script.write_text(SCRIPT, encoding="utf-8")
    env = dict(os.environ, KEEPENGINE_HOME=str(tmp_path / "home"), PYTHONUTF8="1")
    root = str(Path(__file__).resolve().parent.parent)
    r = subprocess.run([sys.executable, str(script), root], env=env, capture_output=True, timeout=120)
    out = r.stdout.decode(errors="replace") + r.stderr.decode(errors="replace")
    assert r.returncode == 0 and "OK" in out, out[-3000:]
