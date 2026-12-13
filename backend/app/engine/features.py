"""A feature name per screen (Home, Search, Player...), from what the screen is, without AI. The AI may rename them;
either way names only group screens and name tests, they never decide a result."""
import re

KEYWORDS = [
    ("Login", r"log ?in|sign ?in|sign ?up|register|otp|verify"),
    ("Search", r"search"),
    ("Plans", r"plans?|premium|subscri|pricing|upgrade|offers?"),
    ("Checkout", r"checkout|payment"),
    ("Cart", r"cart|basket"),
    ("Profile", r"profile|account|my[-_ ]|^me$"),
    ("Settings", r"settings?|preferences?"),
    ("Help", r"help|support|faq|contact"),
    ("Downloads", r"downloads?"),
    ("Watchlist", r"watch ?list|favou?rites?|wish ?list|saved"),
    ("Player", r"watch|player|play"),
]


def label(template: str, title: str, *, start: bool = False, has_video: bool = False, has_password: bool = False,
          has_search: bool = False) -> str:
    if has_password:
        return "Login"
    if start:
        return "Home"
    words = f"{template} {title}".lower()
    for name, pattern in KEYWORDS:
        if re.search(rf"(^|[^a-z]){pattern}([^a-z]|$)", words):
            return name
    if has_search:
        return "Search"
    if has_video:
        return "Player"
    if re.search(r"\{(n|id|slug)\}", template):
        return "Details"
    return "Other"
