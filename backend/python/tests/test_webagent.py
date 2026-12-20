from agents import fastpaths
from webagent.agent import WebSession


def test_blocked_page_detected():
    s = {"title": "Attention Required! | Cloudflare", "text": "Sorry, you have been blocked", "url": "https://in.bookmyshow.com/"}
    assert "in.bookmyshow.com" in WebSession._blocked(s)
    assert WebSession._blocked({"title": "Home", "text": "Welcome", "url": "https://x.com/"}) == ""


def test_render_lists_elements_and_popup_flag():
    w = WebSession("book a movie")
    out = w._render({"title": "T", "url": "https://x.com/", "scrollY": 0, "height": 100, "modal": True, "text": "hi",
                     "elements": [{"i": 0, "t": "div", "l": "Close"}, {"i": 1, "t": "input:text", "l": "city", "v": ""}]})
    assert "[0] div: Close" in out and "A POPUP IS OPEN" in out and "GOAL: book a movie" in out


def test_web_intent_routes_booking_not_pc_chat():
    assert fastpaths.WEB_INTENT.search("go to bookmyshow and find avengers doomsday showtimes")
    assert not fastpaths.WEB_INTENT.search("hello there how are you")
