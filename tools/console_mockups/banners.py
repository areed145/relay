from mock.brands import ALL
from mock.common import banner
from rich.console import Console

for k, b in ALL.items():
    c = Console(record=True, width=110, force_terminal=True, color_system="truecolor", file=open("/dev/null", "w"))
    c.print(banner(b))
    c.save_svg(f"out/banner-{k}.svg", title=k)
