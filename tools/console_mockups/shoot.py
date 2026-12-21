"""Run each mock console headless and save SVG screenshots: the splash, then the chosen tabs."""

import asyncio
import importlib
import os
import sys

SHOTS = {
    "sigint": ("SigintConsole", ["alerts", "home"]),
    "lattice": ("LatticeConsole", ["neighbors", "queue"]),
    "relay": ("RelayConsole", ["messages", "home"]),
    "dispatch": ("DispatchConsole", ["home", "cases"]),
    "helm": ("HelmConsole", ["home", "audit"]),
    "seer": ("SeerConsole", ["answers", "lessons"]),
    "conn": ("ConnConsole", ["overview", "control"]),
}
SIZE = (150, 42)
os.makedirs("out", exist_ok=True)
os.makedirs("out", exist_ok=True)


async def shoot(piece):
    cls_name, tabs = SHOTS[piece]
    mod = importlib.import_module(f"mock.{piece}_mock")
    app = getattr(mod, cls_name)()
    async with app.run_test(size=SIZE) as pilot:
        await pilot.pause()
        app.save_screenshot(f"out/{piece}-0-splash.svg")
        await pilot.press("space")
        for i, t in enumerate(tabs, 1):
            app.action_tab(t)
            await pilot.pause()
            if hasattr(app, "prepare"):
                app.prepare(t)
                await pilot.pause()
            app.save_screenshot(f"out/{piece}-{i}-{t}.svg")
    print(piece, "ok")


for p in sys.argv[1:] or SHOTS:
    asyncio.run(shoot(p))
