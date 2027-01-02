"""The switcher: the key every console has to go to another piece."""

from __future__ import annotations

from typing import Any

import pytest
from textual.app import ComposeResult
from textual.widgets import Footer, Input

from relay.links import LINKS, absolute, links
from relay.switcher import Switcher, Switching, Top, WebPage

HERE = "conn=:8110 relay=:8096, helm=https://helm.example.net"


class Tiny(Switching[None]):
    TITLE = "relay"

    def __init__(self) -> None:
        super().__init__()
        self.opened: list[tuple[str, bool]] = []

    def compose(self) -> ComposeResult:
        yield Top()
        yield Input()
        yield Footer()

    def open_url(self, url: str, *, new_tab: bool = True) -> None:
        self.opened.append((url, new_tab))


def test_links_are_read_in_order_and_a_wrong_one_costs_only_itself() -> None:
    wrong: list[Any] = []
    got = links("conn=:8110,relay=http://nuc:8096/ seer sigint=javascript:alert(1) helm=:80a =:1 lattice=:8095/x", wrong.append)
    assert got == {"conn": ":8110", "relay": "http://nuc:8096/", "lattice": ":8095/x"}
    assert len(wrong) == 4 and "javascript" in wrong[1]
    assert links("") == {}


def test_a_bare_port_is_on_the_host_already_open() -> None:
    assert absolute(":8096", "http://nuc:8110/x") == "http://nuc:8096"
    assert absolute(":8096", "http://[::1]:8110") == "http://[::1]:8096"
    assert absolute("https://helm.example.net", "http://nuc:8110") == "https://helm.example.net"


async def test_there_is_no_key_without_links(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(LINKS, raising=False)
    app = Tiny()
    async with app.run_test() as pilot:
        await pilot.press("f9")
        assert len(app.screen_stack) == 1
        assert "switch" not in {b.binding.action for b in app.screen.active_bindings.values() if b.enabled}


@pytest.mark.parametrize(
    ("keys", "opened"),
    [
        (["1"], ["http://nuc:8110"]),
        (["3"], ["https://helm.example.net"]),
        (["enter"], ["http://nuc:8110"]),
        (["down", "enter"], ["https://helm.example.net"]),  # past the piece it is in
        (["2"], []),  # this one
        (["7"], []),
        (["escape"], []),
        (["f9"], []),
    ],
)
async def test_a_key_picks_a_piece(monkeypatch: pytest.MonkeyPatch, keys: list[str], opened: list[str]) -> None:
    monkeypatch.setenv(LINKS, HERE)
    app = Tiny()
    app.switch_base = "http://nuc:8096"
    async with app.run_test(size=(48, 30)) as pilot:
        await pilot.press("f9")  # also while a field has the focus
        assert isinstance(app.screen, Switcher)
        await pilot.press(*keys)
        await pilot.pause()
        assert app.opened == [(url, True) for url in opened]
        assert isinstance(app.screen, Switcher) == (keys in (["2"], ["7"]))


async def test_a_tap_goes_there_in_the_same_browser_tab(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(LINKS, HERE)
    monkeypatch.setattr(Tiny, "is_web", True)
    app = Tiny()
    async with app.run_test(size=(48, 30)) as pilot:
        app.screen.set_focus(None)
        await pilot.press("0")
        await pilot.click("OptionList", offset=(5, 0))
        await pilot.pause()
        assert app.opened == [(":8110", False)]  # the page knows the host (static/terminal.html)


@pytest.mark.parametrize("web", [True, False])
async def test_the_web_page_is_one_key_or_one_tap_away(monkeypatch: pytest.MonkeyPatch, web: bool) -> None:
    monkeypatch.setattr(Tiny, "is_web", web)
    app = Tiny()
    app.switch_base = "http://nuc:8096"
    async with app.run_test(size=(48, 30)) as pilot:
        app.screen.set_focus(None)
        await pilot.press("B")
        await pilot.click(WebPage)
        await pilot.pause()
        assert app.opened == [("/web", False) if web else ("http://nuc:8096/web", True)] * 2


async def test_there_is_no_way_to_a_web_page_that_nobody_serves() -> None:
    app = Tiny()  # in a shell, with no server behind it
    async with app.run_test() as pilot:
        app.screen.set_focus(None)
        await pilot.press("B")
        assert app.opened == [] and not app.query(WebPage)
