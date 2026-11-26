"""V10 (backend/src/main/resources/db/migration/V10__news_thumbnail_and_clicks.sql): news_articles의 두 열.

thumbnail_url: NULL 허용, CHECK는 안전망(https, 2048자 이하)이고 실제 상한 500자·허용 호스트는 코드가 관리한다.
click_count: NOT NULL DEFAULT 0, 0 이상. Testcontainers PostgreSQL 16 (conftest가 V1~를 적용).
"""

import pg8000.native
import pytest

CHECK_VIOLATION = "23514"
NOT_NULL_VIOLATION = "23502"


def add(query, url="https://example.invalid/a", **extra):
    columns = ", ".join(["article_id", "source", "title", "url", "published_at", *extra])
    values = ", ".join(["repeat('a', 64)", "'bbc'", "'t'", ":url", "now()", *(f":{k}" for k in extra)])
    query(f"INSERT INTO news_articles ({columns}) VALUES ({values})", url=url, **extra)


def sqlstate(error):
    return error.args[0].get("C") if error.args and isinstance(error.args[0], dict) else None


def test_old_rows_and_old_inserts_get_null_thumbnail_and_zero_clicks(query):
    add(query)  # 옛 적재 코드의 INSERT처럼 새 열을 모른다
    assert query("SELECT thumbnail_url, click_count FROM news_articles") == [[None, 0]]


@pytest.mark.parametrize("url", ["https://ichef.bbci.co.uk/ace/standard/240/x.jpg", "https://e0.365dm.com/" + "a" * 2027])
def test_https_up_to_2048_characters_is_allowed_by_the_safety_net(query, url):
    assert len(url) <= 2048
    add(query, thumbnail_url=url)
    assert query("SELECT thumbnail_url FROM news_articles") == [[url]]


@pytest.mark.parametrize("url", ["http://ichef.bbci.co.uk/x.jpg", "javascript:alert(1)", "data:image/png;base64,AAAA",
                                 "https://e0.365dm.com/" + "a" * 2028])
def test_the_safety_net_refuses_other_schemes_and_longer_addresses(query, url):
    with pytest.raises(pg8000.native.DatabaseError) as raised:
        add(query, thumbnail_url=url)
    assert sqlstate(raised.value) == CHECK_VIOLATION


def test_click_count_is_never_negative_or_null(query):
    add(query)
    with pytest.raises(pg8000.native.DatabaseError) as raised:
        query("UPDATE news_articles SET click_count = -1")
    assert sqlstate(raised.value) == CHECK_VIOLATION
    with pytest.raises(pg8000.native.DatabaseError) as raised:
        query("UPDATE news_articles SET click_count = NULL")
    assert sqlstate(raised.value) == NOT_NULL_VIOLATION
