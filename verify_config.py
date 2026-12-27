"""Read-only MCP smoke test using the actual Codex launch configuration."""

import asyncio
import os
import tomllib
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from boox.api import TOOLS


async def main():
    cfg = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex") / "config.toml"
    entry = tomllib.loads(cfg.read_text(encoding="utf-8"))["mcp_servers"]["BOOX"]
    assert entry.get("enabled", True)
    assert (
        Path(entry["command"]).resolve()
        == (Path(__file__).parent / ".venv/Scripts/python.exe").resolve()
    )
    assert Path(entry["args"][-1]).resolve() == Path(__file__).with_name("run.py").resolve()
    server = StdioServerParameters(
        command=entry["command"],
        args=entry["args"],
        cwd=str(Path.home()),
        env={**os.environ, **entry.get("env", {})},
    )
    async with stdio_client(server) as (r, w), ClientSession(r, w) as client:
        info = await client.initialize()
        names = {item.name for item in (await client.list_tools()).tools}
        assert names == set(TOOLS)
        rules = await client.call_tool("rules", {})
        assert rules.structuredContent["ffmpeg"] and rules.structuredContent["ffprobe"]
        listing = await client.call_tool("list_projects", {"limit": 1})
        assert not listing.isError
        resources = await client.call_tool("find_effects_by_type", {"limit": 1})
        assert not resources.isError
        print(
            info.serverInfo.name,
            len(names),
            "tools,",
            resources.structuredContent["total"],
            "resource entries",
        )
        for item in listing.structuredContent["projects"]:
            print("Latest BOOX revision", item["revision"], "clips", item["clips"])
        print("MCP handshake and read-only calls passed.")


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(), 60))
