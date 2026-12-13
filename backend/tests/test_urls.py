import pytest

from app.engine.web.urls import fingerprint, is_download, same_origin, template


@pytest.mark.parametrize("url,expected", [
    ("https://a.com/", "/"),
    ("https://a.com/products/17", "/products/{n}"),
    ("https://a.com/products/17/reviews", "/products/{n}/reviews"),
    ("https://a.com/movies/blue-lamp-1234", "/movies/{slug}-{n}"),
    ("https://a.com/u/550e8400-e29b-41d4-a716-446655440000", "/u/{id}"),
    ("https://a.com/products?page=3", "/products?page={n}"),
    ("https://a.com/search?q=lamp&page=2", "/search?page={n}&q={v}"),
    ("https://a.com/search?page=2&q=lamp", "/search?page={n}&q={v}"),   # query order does not matter
    ("https://a.com/about#team", "/about"),
    ("https://a.com/about-us", "/about-us"),                              # words are not ids
])
def test_template(url, expected):
    assert template(url) == expected


def test_same_origin():
    assert same_origin("https://a.com/x", "https://a.com/y?z=1")
    assert not same_origin("https://a.com/x", "http://a.com/x")
    assert not same_origin("https://a.com/x", "https://cdn.a.com/x")


def test_download_and_fingerprint():
    assert is_download("https://a.com/files/terms.PDF")
    assert not is_download("https://a.com/files/terms")
    assert fingerprint("/p/{n}", "s") == fingerprint("/p/{n}", "s")
    assert fingerprint("/p/{n}", "s") != fingerprint("/p/{n}", "t")
