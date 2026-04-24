from __future__ import annotations

from parser import extract_links


def test_extract_links_filters_non_http_values() -> None:
    html = """
    <html>
      <body>
        <a href=\"https://example.com/a\">a</a>
        <a href=\"/relative\">b</a>
        <a href=\"mailto:team@example.com\">mail</a>
        <a href=\"#anchor\">anchor</a>
        <a href=\"javascript:void(0)\">js</a>
      </body>
    </html>
    """

    links = extract_links(html, "https://seed.example.org/root", limit=10)
    assert "https://example.com/a" in links
    assert "https://seed.example.org/relative" in links
    assert all(not item.startswith("mailto:") for item in links)


def test_extract_links_respects_limit() -> None:
    html = """
    <a href=\"https://one.example\">1</a>
    <a href=\"https://two.example\">2</a>
    <a href=\"https://three.example\">3</a>
    """
    links = extract_links(html, "https://seed.example.org", limit=2)
    assert len(links) == 2
