"""UI smoke tests with Streamlit's AppTest: every screen renders, navigation, Quick Tools, and 3 languages work."""
import os
import sys

from streamlit.testing.v1 import AppTest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
APP = os.path.join(ROOT, "app.py")
SCREENS = ["home", "history", "rates", "safety", "more", "quote", "tracker", "seasonal", "settings"]


def fresh():
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    assert not at.exception, at.exception
    return at


def html_text(at):
    return " ".join(str(getattr(h, "proto", "")) for h in at.get("html"))


def click(at, key):
    at.button(key=key).click().run()
    assert not at.exception, at.exception


def test_every_nav_tab_and_menu_item_opens_its_screen():
    at = fresh()
    for page in ["history", "rates", "safety", "more", "home"]:
        click(at, "navbtn_" + page)
        assert at.session_state["page"] == page
    for page in [p for p in SCREENS if p != "more"] + ["materials"]:
        click(at, "menu_" + page)
        expected = "rates" if page == "materials" else page
        assert at.session_state["page"] == expected


def test_quick_tools_colours_and_navigation():
    at = fresh()
    txt = html_text(at)
    assert "tone-purple" in txt and "tone-cyan" in txt and "tone-pink" in txt and "tone-amber" in txt
    click(at, "open_quote")
    assert at.session_state["page"] == "quote"
    click(at, "navbtn_home")
    click(at, "open_materials")
    assert at.session_state["page"] == "rates" and at.session_state["rates_tab"] == "materials"


def test_language_switching_to_urdu_and_roman():
    at = fresh()
    click(at, "menu_settings")
    at.radio(key="lang_widget").set_value("ur").run()
    assert at.session_state["lang"] == "ur"
    assert at.button(key="navbtn_more").label == "مزید"
    click(at, "navbtn_rates")
    assert "سیلن والی دیوار کا علاج" in html_text(at)
    click(at, "menu_settings")
    at.radio(key="lang_widget").set_value("roman").run()
    assert at.button(key="navbtn_safety").label == "Hifazat"


def test_rates_and_ultra_products_listed():
    at = fresh()
    click(at, "navbtn_rates")
    txt = html_text(at)
    assert "R01" in txt and "R18" in txt
    at.radio(key="rates_tab").set_value("materials").run()
    assert not at.exception
