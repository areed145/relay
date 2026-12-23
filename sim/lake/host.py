"""The lake server's ports. At the lake every piece publishes one, and they call each other at ``host.docker.internal``;
here one small proxy listens on them all."""

from __future__ import annotations

import asyncio
import contextlib

PORTS = {
    4222: ("nats", 4222),
    8095: ("lattice", 8095),
    8096: ("relay", 8096),
    8098: ("sigint", 8000),
    8100: ("dispatch", 8100),
    8110: ("conn", 8110),
}


async def copy(src: asyncio.StreamReader, dst: asyncio.StreamWriter) -> None:
    with contextlib.suppress(OSError):
        while data := await src.read(65536):
            dst.write(data)
            await dst.drain()
    with contextlib.suppress(OSError):
        dst.write_eof()


async def serve(port: int, host: str, to: int) -> None:
    async def handle(r: asyncio.StreamReader, w: asyncio.StreamWriter) -> None:
        with contextlib.suppress(OSError):
            up_r, up_w = await asyncio.open_connection(host, to)
            await asyncio.gather(copy(r, up_w), copy(up_r, w))
            up_w.close()
        w.close()

    await (await asyncio.start_server(handle, "0.0.0.0", port)).serve_forever()


async def main() -> None:
    await asyncio.gather(*(serve(port, *to) for port, to in PORTS.items()))


if __name__ == "__main__":
    asyncio.run(main())
