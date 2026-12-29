import os
import tempfile

os.environ["KEEPENGINE_HOME"] = os.path.join(tempfile.gettempdir(), "keepengine-test-home")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QGuiApplication  # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from keep_engine import theme  # noqa: E402
from keep_engine.model import COLORS  # noqa: E402


def test_legacy_settings_migrate():
    look = theme.normalize_look(None, {"opacity": 0.85, "font_size": 12})
    assert look["opacity"] == 85 and look["font_size"] == 12


def test_bad_values_are_cleaned():
    look = theme.normalize_look({"bg_opacity": 500, "theme": "evil", "blur": "x", "radius": -4,
                                 "font_family": 'Arial"; } * { color: red', "text_color": "notacolor",
                                 "unknown": 1, "shadow": "yes"})
    assert look["bg_opacity"] == 100 and look["theme"] == "keep" and look["blur"] == "off"
    assert look["radius"] == 0 and look["text_color"] == "" and "unknown" not in look
    assert '"' not in look["font_family"] and "{" not in look["font_family"] and ";" not in look["font_family"]
    assert look["shadow"] is theme.DEFAULT_LOOK["shadow"]   # invalid value falls back to the default


def test_every_preset_resolves_for_every_colour():
    for key, _label, vals in theme.PRESETS:
        look = theme.normalize_look({**vals, "preset": key})
        for c in COLORS:
            pal = theme.resolve(look, c)
            assert pal.text.alpha() > 0
            css = theme.widget_stylesheet(look, pal)
            assert "#title" in css


def test_transparency_only_affects_background():
    look = theme.normalize_look({"theme": "menu_dark", "bg_opacity": 40})
    pal = theme.resolve(look, "DEFAULT")
    assert pal.body.alpha() == round(255 * 0.4) and pal.text.alpha() == 255


def test_whole_note_opacity_fades_text():
    pal = theme.resolve(theme.normalize_look({"opacity": 50}), "YELLOW")
    assert 120 <= pal.text.alpha() <= 135


def test_blur_removes_shadow_margin():
    pal = theme.resolve(theme.normalize_look({"blur": "blur"}), "YELLOW")
    assert pal.margin(8) == 0
    pal = theme.resolve(theme.normalize_look({"theme": "menu_dark", "blur": "off", "shadow": True}), "YELLOW")
    assert pal.margin(8) == 8


def test_stripe_width():
    from keep_engine import theme
    assert theme.normalize_look(None)["stripe_width"] == theme.DEFAULT_LOOK["stripe_width"]
    assert theme.normalize_look({"stripe_width": 99})["stripe_width"] == theme.STRIPE_MAX
    assert theme.normalize_look({"stripe_width": 0})["stripe_width"] == theme.STRIPE_MIN
    assert theme.normalize_look({"stripe_width": "wide"})["stripe_width"] == theme.DEFAULT_LOOK["stripe_width"]
    look = theme.normalize_look({"accent_style": "stripe", "stripe_width": 14, "theme": "menu_dark"})
    pal = theme.resolve(look, "BLUE")
    assert pal.stripe_width == 14 and theme.text_left(pal) == 22   # title clears the stripe


def test_card_takes_clicks_everywhere_even_fully_transparent():
    """Windows passes clicks through pixels with alpha 0; every card pixel must be at least 1."""
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter
    for bg, op in ((0, 100), (0, 20), (43, 100)):
        look = theme.normalize_look({"bg_opacity": bg, "opacity": op, "theme": "menu_dark", "border": False})
        pal = theme.resolve(look, "BLUE")
        img = QImage(200, 150, QImage.Format_ARGB32_Premultiplied)
        img.fill(0)
        p = QPainter(img)
        theme.paint_card(p, QRectF(0, 0, 200, 150), pal)
        p.end()
        alphas = [img.pixelColor(x, y).alpha() for x in range(10, 190, 7) for y in range(5, 145, 7)]
        assert min(alphas) >= 1, (bg, op, min(alphas))
