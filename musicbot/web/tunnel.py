"""A temporary public HTTPS address for testing without a server.

Telegram opens Mini Apps only over HTTPS. In production set WEBAPP_URL to your own domain instead.
Two providers: Cloudflare quick tunnels (needs cloudflared) and localhost.run (plain SSH on port 22).
"""

import asyncio
import logging
import os
import re
import shutil
from pathlib import Path
from typing import Awaitable, Callable

import aiohttp

log = logging.getLogger(__name__)

_KNOWN_CLOUDFLARED = [
    Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "cloudflared" / "cloudflared.exe",
    Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "cloudflared" / "cloudflared.exe",
]


def find_cloudflared() -> str | None:
    if found := shutil.which("cloudflared"):
        return found
    return next((str(p) for p in _KNOWN_CLOUDFLARED if p.exists()), None)


class Tunnel:
    """Runs a tunnel process and waits until its public address actually works."""

    name = "tunnel"
    url_pattern: re.Pattern[bytes]

    def __init__(self, port: int) -> None:
        self.port = port
        self.url: str | None = None
        self._proc: asyncio.subprocess.Process | None = None
        self._drain: asyncio.Task | None = None

    def command(self) -> list[str]:
        raise NotImplementedError

    def is_ready(self, line: bytes) -> bool:
        """Called for log lines after the URL showed up."""
        return True

    async def start(self, timeout: float = 40) -> str:
        self._proc = await asyncio.create_subprocess_exec(
            *self.command(),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )

        async def read_url() -> str:
            url = None
            while line := await self._proc.stdout.readline():
                if not url and (match := self.url_pattern.search(line)):
                    url = match.group().decode()
                    if self.is_ready(line):
                        return url
                elif url and self.is_ready(line):
                    return url
            raise RuntimeError(f"{self.name} завершился, не подключившись")

        try:
            self.url = await asyncio.wait_for(read_url(), timeout)
        except TimeoutError:
            await self.stop()
            raise RuntimeError(f"{self.name} не подключился за {timeout:.0f} с") from None
        # Keep reading its output, otherwise the pipe fills up and the process stalls.
        self._drain = asyncio.create_task(self._proc.stdout.read())
        return self.url

    async def stop(self) -> None:
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            await self._proc.wait()
        if self._drain:
            self._drain.cancel()


class CloudflaredTunnel(Tunnel):
    name = "cloudflared"
    url_pattern = re.compile(rb"https://[-a-z0-9]+\.trycloudflare\.com")

    def command(self) -> list[str]:
        # HTTP/2 over TCP: QUIC (UDP) is often blocked by providers and VPNs.
        return [find_cloudflared() or "cloudflared", "tunnel", "--no-autoupdate", "--protocol", "http2",
                "--url", f"http://127.0.0.1:{self.port}"]

    def is_ready(self, line: bytes) -> bool:
        # The address is printed first, but it only works once a connection is registered.
        return b"Registered tunnel connection" in line


class LocalhostRunTunnel(Tunnel):
    name = "localhost.run"
    url_pattern = re.compile(rb"https://[-a-z0-9]+\.lhr\.life")

    def command(self) -> list[str]:
        return [
            shutil.which("ssh") or "ssh", "-T",
            "-o", "StrictHostKeyChecking=accept-new",
            "-o", "ServerAliveInterval=30",
            "-o", "ExitOnForwardFailure=yes",
            "-R", f"80:127.0.0.1:{self.port}",
            "nokey@localhost.run",
        ]


TUNNELS = {"cloudflared": CloudflaredTunnel, "localhost.run": LocalhostRunTunnel}


class TunnelKeeper:
    """Keeps a tunnel up: checks the public address every minute and reopens the tunnel if it died.

    Free tunnels drop now and then (localhost.run answers "No tunnel" while ssh is still running).
    """

    CHECK_EVERY = 30
    RETRY_EVERY = 10  # while the tunnel is down

    def __init__(self, kind: str, port: int, on_new_address: Callable[[str], Awaitable[None]]) -> None:
        self.kind, self.port, self.on_new_address = kind, port, on_new_address
        self.tunnel: Tunnel | None = None
        self._task: asyncio.Task | None = None
        self._http: aiohttp.ClientSession | None = None

    @property
    def url(self) -> str | None:
        return self.tunnel.url if self.tunnel else None

    async def start(self) -> str | None:
        self.tunnel = await open_tunnel(self.kind, self.port)
        self._task = asyncio.create_task(self._watch())
        return self.url

    async def _alive(self) -> bool:
        if not self.url:
            return False
        if not self._http:
            self._http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15))
        for _ in range(2):  # one retry, so a single slow answer doesn't restart the tunnel
            try:
                async with self._http.get(f"{self.url}/static/app.css") as resp:
                    if resp.status == 200:
                        return True
            except Exception:
                pass
            await asyncio.sleep(5)
        return False

    async def _watch(self) -> None:
        while True:
            await asyncio.sleep(self.CHECK_EVERY if self.tunnel else self.RETRY_EVERY)
            if self.tunnel and await self._alive():
                continue
            log.warning("Tunnel %s stopped answering, reopening", self.url)
            if self.tunnel:
                await self.tunnel.stop()
            self.tunnel = await open_tunnel(self.kind, self.port)
            if self.url:
                try:
                    await self.on_new_address(self.url)
                except Exception:
                    log.exception("Could not publish the new tunnel address")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
        if self.tunnel:
            await self.tunnel.stop()
        if self._http:
            await self._http.close()


async def open_tunnel(kind: str, port: int) -> Tunnel | None:
    """kind: "auto" (cloudflared, then localhost.run), a provider name, or "none"."""
    if kind == "none":
        return None
    if kind == "auto":
        names = (["cloudflared"] if find_cloudflared() else []) + ["localhost.run"]
    else:
        names = [kind]
    for name in names:
        tunnel = TUNNELS[name](port)
        try:
            await tunnel.start()
            return tunnel
        except Exception as e:
            log.warning("Tunnel %s failed: %s", name, e)
    return None
