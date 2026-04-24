from __future__ import annotations

from parser import extract_platform_link_records, extract_platform_links
from platforms.facebook import build


def test_facebook_normalize_link_strips_tracking_query_params() -> None:
    handler = build()

    assert handler.normalize_link(
        "https://www.facebook.com/profile.php?story_fbid=3715782985319122&id=100044548384499&__tn__=%2CO%2CP-R"
    ) == "https://www.facebook.com/profile.php?story_fbid=3715782985319122&id=100044548384499"


def test_facebook_extract_links_reconstructs_story_url_from_embedded_html() -> None:
    html = """
    <script>
    {"tracking":{"story_fbid":["3715782985319122"],"profile_id":"100044548384499","post_id":"3715782985319122"}}
    </script>
    """

    links = extract_platform_links(
        html,
        "https://www.facebook.com/search/posts?q=MrBeast+giveaway",
        platform="facebook",
        limit=10,
    )

    assert "https://www.facebook.com/profile.php?story_fbid=3715782985319122&id=100044548384499" in links


def test_facebook_extract_links_reconstructs_story_url_from_network_json() -> None:
    links = extract_platform_links(
        "<html></html>",
        "https://www.facebook.com/search/posts?q=MrBeast+giveaway",
        platform="facebook",
        limit=10,
        network_json=[
            {
                "comet_sections": {
                    "content": {
                        "story": {
                            "story_fbid": "3715782985319122",
                            "page_id": "100044548384499",
                        }
                    }
                }
            }
        ],
    )

    assert "https://www.facebook.com/profile.php?story_fbid=3715782985319122&id=100044548384499" in links


def test_facebook_extract_links_reconstructs_story_url_from_nested_json_string_payload() -> None:
    links = extract_platform_links(
        "<html></html>",
        "https://www.facebook.com/search/posts?q=MrBeast+giveaway",
        platform="facebook",
        limit=10,
        network_json=[
            {
                "payload": '{"story":{"story_fbid":"3715782985319122","page_id":"100044548384499","message":"Mr Beast giveaway official announcement"}}'
            }
        ],
    )

    assert "https://www.facebook.com/profile.php?story_fbid=3715782985319122&id=100044548384499" in links


def test_facebook_extract_links_adds_search_surface_fallbacks_when_no_publication_found() -> None:
    handler = build()

    links = handler.extract_links(
        "<html><body><a href=\"/MrBeast\">MrBeast</a></body></html>",
        "https://www.facebook.com/search/posts?q=MrBeast+giveaway",
        limit=10,
    )

    assert "https://m.facebook.com/search/posts?q=MrBeast+giveaway" in links
    assert "https://mbasic.facebook.com/search/posts?q=MrBeast+giveaway" in links


def test_facebook_search_links_prioritize_query_matched_publications() -> None:
    handler = build()

    html = """
    <html>
      <body>
        <a href="/reel/111">Mr Beast giveaway livestream announced</a>
        <a href="/reel/222">Football highlights</a>
      </body>
    </html>
    """

    links = handler.extract_links(
        html,
        "https://www.facebook.com/search/posts?q=MrBeast+giveaway",
        limit=10,
    )

    assert "https://www.facebook.com/reel/111" in links
    assert "https://www.facebook.com/reel/222" not in links


def test_facebook_search_links_require_two_term_match_when_query_has_person_and_keyword() -> None:
    handler = build()

    html = """
    <html>
      <body>
        <a href="/reel/111">Mr Beast livestream announced</a>
        <a href="/reel/222">Giveaway weekend announced</a>
        <a href="/reel/333">Mr Beast giveaway livestream announced</a>
      </body>
    </html>
    """

    links = handler.extract_links(
        html,
        "https://www.facebook.com/search/posts?q=MrBeast+giveaway",
        limit=10,
    )

    assert "https://www.facebook.com/reel/333" in links
    assert "https://www.facebook.com/reel/111" not in links
    assert "https://www.facebook.com/reel/222" not in links


def test_facebook_extract_link_records_preserve_query_context() -> None:
    handler = build()

    records = handler.extract_link_records(
        """
        <html>
          <body>
            <a href="/reel/333">Mr Beast giveaway livestream announced</a>
          </body>
        </html>
        """,
        "https://www.facebook.com/search/posts?q=MrBeast+giveaway",
        limit=10,
    )

    assert records[0]["url"] == "https://www.facebook.com/reel/333"
    assert "Mr Beast giveaway" in records[0]["context"]


def test_extract_platform_link_records_returns_facebook_contexts() -> None:
    records = extract_platform_link_records(
        """
        <html>
          <body>
            <a href="/reel/333">Mr Beast giveaway livestream announced</a>
          </body>
        </html>
        """,
        "https://www.facebook.com/search/posts?q=MrBeast+giveaway",
        platform="facebook",
        limit=10,
    )

    assert records[0]["url"] == "https://www.facebook.com/reel/333"
    assert "giveaway" in records[0]["context"].lower()
