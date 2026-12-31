"""Counting how often the video links are opened."""

import httpx
import pytest

from app.routers import links


@pytest.fixture
def counted(monkeypatch):
    names = []

    async def count(link):
        names.append(link)
    monkeypatch.setattr(links, "count_tap", count)
    return names


def test_a_tap_is_counted_by_link_name_only(client, counted):
    assert client.post("/link-tap?link=youtube-run").status_code == 204
    assert counted == ["youtube-run"]


@pytest.mark.parametrize("link", ["", "UPPER", "a b", "x" * 31, "<script>", "a%0A"])
def test_odd_names_are_refused(client, counted, link):
    assert client.post(f"/link-tap?link={link}").status_code == 422
    assert client.post("/link-tap").status_code == 422
    assert counted == []


def test_a_flood_is_not_counted(client, counted):
    for _ in range(605):
        assert client.post("/link-tap?link=x").status_code == 204
    assert len(counted) == 600


def test_a_database_problem_stays_quiet(client, monkeypatch):
    async def fail(_):
        raise httpx.ConnectError("down")
    monkeypatch.setattr(links, "count_tap", fail)
    assert client.post("/link-tap?link=x").status_code == 204
