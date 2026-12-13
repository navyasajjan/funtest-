"""Getting into an app (PLAN-AI steps 2 and 4): rules, learned steps, the AI and a person, on a scripted screen."""
import hashlib

from app.engine.ai import Advice
from app.engine.observe import Element, Observation
from app.engine.onboard import Helpers, get_in


class FakeScreen:
    """screens: name → (title, [(element name, role, enabled, goes_to)]). goes_to None means pressing does nothing."""

    platform = "web"

    def __init__(self, screens, start):
        self.screens, self.at, self.presses = screens, start, []

    def observe(self, screenshot=False):
        title, items = self.screens[self.at]
        els = [Element(f"e{i}", role, name, enabled) for i, (name, role, enabled, _) in enumerate(items, start=1)]
        fp = hashlib.sha1(self.at.encode()).hexdigest()[:12]
        return Observation("web", fp, fp + str(len(self.presses)), title, els, [], b"jpg" if screenshot else None)

    def act(self, el_id):
        name, _, _, to = self.screens[self.at][1][int(el_id[1:]) - 1]
        self.presses.append(name)
        if to:
            self.at = to

    def sig_static(self):  # a press that leads nowhere keeps the same signature
        pass


class StaticSig(FakeScreen):
    def observe(self, screenshot=False):
        o = super().observe(screenshot)
        o.signature = o.fingerprint  # only moving to another screen changes what is seen
        return o


class FakeAi:
    on = True

    def __init__(self, picks):
        self.picks, self.calls = picks, []

    def understand(self, screen, goal, shot):
        self.calls.append(screen)
        kind, name = self.picks.pop(0)
        el = next((ln.split(" ")[0] for ln in screen.splitlines() if name and f"] {name}" in ln), None)
        return Advice(kind=kind, element=el, reason="test")


OFFER = ("Big offer", [("Grab now", "button", True, "home"), ("Close", "button", True, "lang")])
LANG = ("Pick a language", [("Telugu", "choice", True, "lang_ok"), ("Save Preference", "button", False, None)])
LANG_OK = ("Pick a language", [("Telugu", "choice", True, None), ("Save Preference", "button", True, "home")])
HOME = ("Home", [("Search", "button", True, None)])


def test_rules_close_a_pop_up_then_pick_a_choice_to_wake_a_greyed_out_button():
    app = StaticSig({"offer": OFFER, "lang": LANG, "lang_ok": LANG_OK, "home": HOME}, "offer")
    h = Helpers()
    assert get_in(app, "start", h)
    assert app.presses == ["Close", "Telugu", "Save Preference"] and app.at == "home"
    assert [s.source for s in h.used] == ["rule"] * 3


GATE = ("Are you 18 or older?", [("Yes, I am", "button", True, "home"), ("Subscribe for 99", "button", True, "home")])


def test_an_unseen_screen_the_ai_gets_past_once_then_it_is_learned():
    ai = FakeAi([("age_gate", "Yes, I am"), ("app", None)])
    app = StaticSig({"gate": GATE, "home": HOME}, "gate")
    h = Helpers(ai=ai)
    assert get_in(app, "start", h)
    assert app.presses == ["Yes, I am"] and len(ai.calls) == 2   # the gate, then "is this the app?"
    assert [(s.action, s.source) for s in h.used] == [("tap", "ai"), ("arrived", "ai")]

    # next run: the learned steps get in with no AI call at all
    ai2 = FakeAi([])
    app2 = StaticSig({"gate": GATE, "home": HOME}, "gate")
    assert get_in(app2, "start", Helpers(ai=ai2, learned={s.fingerprint: s for s in h.used}))
    assert app2.presses == ["Yes, I am"] and ai2.calls == []


def test_the_ai_can_never_make_it_pay_or_subscribe():
    ai = FakeAi([("popup", "Subscribe for 99")])
    app = StaticSig({"gate": GATE, "home": HOME}, "gate")
    assert get_in(app, "start", Helpers(ai=ai))  # nothing pressed: no goal, so the run just carries on
    assert app.presses == []


def test_a_press_that_changes_nothing_is_not_learned_or_repeated():
    dead = ("Pop-up", [("Close", "button", True, None)])
    app = StaticSig({"dead": dead}, "dead")
    h = Helpers()
    get_in(app, "start", h)
    assert app.presses == ["Close"] and h.used == []


def test_stuck_before_a_goal_a_person_is_asked_and_their_answer_is_learned():
    odd = ("Welcome", [("✉", "button", True, "form"), ("📱", "button", True, None)])
    form = ("Sign in", [("Email", "input", True, None)])
    asked = []

    def person(obs, prompt):
        asked.append((prompt, [e.name for e in obs.elements], obs.screenshot))
        return next(e.id for e in obs.elements if e.name == "✉")

    app = StaticSig({"odd": odd, "form": form}, "odd")
    h = Helpers(ask=person)
    assert get_in(app, "login", h, goal=lambda o: o.title == "Sign in", goal_text="show the sign-in form")
    assert len(asked) == 1 and asked[0][2] == b"jpg" and "stuck" in asked[0][0]
    assert [(s.element_name, s.source) for s in h.used] == [("✉", "person")]

    again = StaticSig({"odd": odd, "form": form}, "odd")
    assert get_in(again, "login", Helpers(ask=lambda o, p: (_ for _ in ()).throw(AssertionError("asked twice")),
                                           learned={s.fingerprint: s for s in h.used}),
                  goal=lambda o: o.title == "Sign in")


def test_no_answer_from_a_person_means_the_goal_is_not_reached():
    odd = ("Welcome", [("✉", "button", True, None)])
    assert not get_in(StaticSig({"odd": odd}, "odd"), "login", Helpers(ask=lambda o, p: None), goal=lambda o: False)


class FullPage(StaticSig):
    """The same screens, but as whole pages: nothing is inside a pop-up."""

    def observe(self, screenshot=False):
        o = super().observe(screenshot)
        for e in o.elements:
            e.in_overlay = False
        if self.at == "lang_ok":
            o.elements[0].checked = True
        return o


def test_a_full_page_chooser_is_passed_but_ordinary_page_buttons_are_not_pressed():
    app = FullPage({"lang": LANG, "lang_ok": LANG_OK, "home": HOME}, "lang")
    two = ("Pick", [("Telugu", "choice", True, "lang_ok"), ("Tamil", "choice", True, "lang_ok"), ("Save Preference", "button", False, None)])
    two_ok = ("Pick", [("Telugu", "choice", True, None), ("Tamil", "choice", True, None), ("Save Preference", "button", True, "home")])
    app = FullPage({"lang": two, "lang_ok": two_ok, "home": HOME}, "lang")
    assert get_in(app, "start", Helpers())
    assert app.presses == ["Telugu", "Save Preference"] and app.at == "home"

    page = ("Products", [("Next", "button", True, "page2"), ("OK", "button", True, "page2")])
    shop = FullPage({"p": page, "page2": HOME}, "p")
    assert get_in(shop, "start", Helpers())
    assert shop.presses == []  # "Next" on a normal page is content, not something in the way
