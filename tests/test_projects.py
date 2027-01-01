"""The project picker: the key every console has to show one project at a time."""

from __future__ import annotations

from typing import Any

import pytest
from textual.app import ComposeResult
from textual.widgets import Footer, OptionList, Static

from relay.projects import ALL, Picking, ProjectList

HOME = {"name": "home", "sites": ["lake", "hewie"], "exercise": False, "own": True, "open": 0, "urgent": 0}
FIELD = {"name": "field", "sites": ["northfield"], "exercise": True, "own": False, "open": 3, "urgent": 1}


class Tiny(Picking[None]):
    TITLE = "relay"
    OPEN_SAYS = ("alert is open", "alerts are open")

    def __init__(self) -> None:
        super().__init__()
        self.asked: list[dict[str, str]] = []

    def compose(self) -> ComposeResult:
        yield Static(classes="choices")
        yield Footer()

    def project_changed(self) -> None:
        self.asked.append(self.of_project)

    @property
    def line(self) -> str:
        w = self.screen_stack[0].query_one(".choices", Static)
        return str(w.render()) if w.display else ""


async def test_one_project_has_no_line_and_no_key() -> None:
    app = Tiny()
    async with app.run_test() as pilot:
        app.projects_read([HOME])
        await pilot.press("N")
        assert (app.line, app.of_project, len(app.screen_stack)) == ("", {}, 1)


@pytest.mark.parametrize(
    ("keys", "shown", "asked"),
    [
        (["down", "enter"], "field", [{"project": "field"}]),
        (["down", "down", "enter"], ALL, [{}]),
        (["enter"], "home", []),
        (["escape"], "home", []),
        (["N"], "home", []),
    ],
)
async def test_it_opens_on_the_nodes_own_and_a_key_picks_another(keys: list[str], shown: str, asked: list[Any]) -> None:
    app = Tiny()
    async with app.run_test() as pilot:
        app.projects_read([HOME, FIELD])
        assert app.of_project == {"project": "home"} and "N  Project  home ▾" in app.line
        await pilot.press("N")
        assert isinstance(app.screen, ProjectList)
        rows = [str(app.screen.query_one(OptionList).get_option_at_index(i).prompt) for i in range(3)]
        assert rows[:2] == ["● home  lake, hewie", "  field  northfield · exercise · 3 open"]
        assert rows[2] == "  all  every project together"
        await pilot.press(*keys)
        await pilot.pause()
        assert (app.project, app.asked, len(app.screen_stack)) == (shown, asked, 1)


async def test_what_is_open_in_a_real_project_shows_from_any_other() -> None:
    app = Tiny()
    async with app.run_test(size=(48, 20)) as pilot:
        app.projects_read([HOME, FIELD])
        assert "field" not in app.line  # an exercise never calls from the homes
        app.action_show_project("field")
        app.projects_read([HOME | {"open": 1}, FIELD])
        assert "● home: 1 alert is open" in app.line
        app.projects_read([HOME | {"open": 2, "urgent": 1}, FIELD])
        assert "● home: 2 alerts are open" in app.line
        await pilot.pause()
        x = app.line.splitlines()[-1].index("home: ")
        await pilot.click(".choices", offset=(1 + x, len(app.line.splitlines()) - 1))  # a tap goes there
        assert app.project == "home" and "alerts" not in app.line


async def test_a_project_that_is_gone_gives_way_to_the_nodes_own() -> None:
    app = Tiny()
    async with app.run_test():
        app.projects_read([HOME, FIELD])
        app.action_show_project("field")
        app.projects_read([HOME, FIELD | {"name": "airfield"}])
        assert app.project == "home"


async def test_a_project_goes_by_its_label_and_is_asked_for_by_its_name() -> None:
    app = Tiny()
    async with app.run_test() as pilot:
        app.projects_read([HOME, FIELD | {"label": "Onshore", "exercise": False}])
        assert "● Onshore: 3 alerts are open" in app.line and "field" not in app.line
        await pilot.press("N")
        row = str(app.screen.query_one(OptionList).get_option_at_index(1).prompt)
        assert row == "  Onshore  northfield · 3 open"
        await pilot.press("down", "enter")
        await pilot.pause()
        assert "N  Project  Onshore ▾" in app.line and app.asked == [{"project": "field"}]
