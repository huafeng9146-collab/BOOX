"""Live protocol test with independent BOOX storage."""

import asyncio
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from boox.api import TOOLS


def test_mcp_stdio(tmp_path):
    async def run():
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(Path(__file__).resolve().parents[1] / "run.py")],
            env={**os.environ, "BOOX_HOME": str(tmp_path / "中文测试"), "PYTHONUTF8": "1"},
        )
        async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
            info = await client.initialize()
            assert info.serverInfo.name == "BOOX"
            tools = (await client.list_tools()).tools
            assert {t.name for t in tools} == set(TOOLS)

            async def call(n, **kwargs):
                result = await client.call_tool(n, kwargs)
                assert not result.isError, result.content
                return result.structuredContent

            assert "ffmpeg" in await call("rules")
            p = await call("create_draft", name="你好", fps=60, width=640, height=360)
            pid = p["project_id"]
            t = await call("create_track", project_id=pid, kind="text", name="字幕")
            c = await call(
                "add_text_segment",
                project_id=pid,
                track_id=t["track_id"],
                start=0,
                duration=1,
                text="第一条",
            )
            assert c["revision"] == 3
            fail = await client.call_tool(
                "add_text_segment",
                {
                    "project_id": pid,
                    "track_id": t["track_id"],
                    "start": 0,
                    "duration": 1,
                    "text": "重叠",
                },
            )
            assert fail.isError
            assert (await call("validate_draft", project_id=pid))["clips"] == 1
            assert (await call("find_effects_by_type", category="transition", keyword="叠化", limit=1))[
                "items"
            ]
            out = await call("export_draft", project_id=pid)
            assert (Path(out["path"]) / "draft_content.json").is_file()
            assert (await call("get_project", project_id=pid))["fps"] == 60

    asyncio.run(asyncio.wait_for(run(), 60))
