"""Start BOOX over stdio, or use the same tools locally from a terminal."""

import inspect
import json
import sys
from pathlib import Path

from boox import __version__
from boox.api import TOOLS

READ_ONLY = {
    "rules",
    "list_projects",
    "get_project",
    "revision_history",
    "parse_media_info",
    "analyze_silence",
    "validate_draft",
    "find_effects_by_type",
    "detect_beats",
    "detect_scenes",
    "transcribe_audio",
}


def serve():
    from mcp.server.fastmcp import FastMCP
    from mcp.types import ToolAnnotations

    app = FastMCP(
        "BOOX",
        instructions="BOOX 是本地剪映多轨工具。调用 rules 了解字段。读取素材使用绝对路径。按需创建 BOOX 版本，validate_draft 后导出，保留并转述 warnings。草稿输出和 MP4 是不同结果。",
        log_level="ERROR",
    )
    for name, fn in TOOLS.items():
        ro = name in READ_ONLY
        app.add_tool(
            fn,
            structured_output=True,
            annotations=ToolAnnotations(
                readOnlyHint=ro, destructiveHint=False, idempotentHint=ro, openWorldHint=False
            ),
        )
    app.run(transport="stdio")


def main():
    if len(sys.argv) == 1 or sys.argv[1] == "serve":
        serve()
        return
    sys.stdout.reconfigure(encoding="utf-8")
    cmd = sys.argv[1]
    try:
        if cmd in ("--help", "list"):
            result = {
                "server": "BOOX",
                "version": __version__,
                "usage": "python run.py [serve | list | TOOL JSON_OR_@FILE]",
                "tools": {
                    n: {"description": f.__doc__, "signature": str(inspect.signature(f))}
                    for n, f in TOOLS.items()
                },
            }
        else:
            if cmd not in TOOLS:
                raise ValueError("Unknown tool. Run python run.py list")
            arg = sys.argv[2] if len(sys.argv) > 2 else "{}"
            if arg.startswith("@"):
                arg = Path(arg[1:]).read_text(encoding="utf-8-sig")
            elif arg == "-":
                arg = sys.stdin.buffer.read().decode("utf-8-sig")
            result = TOOLS[cmd](**json.loads(arg))
        print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    except Exception as exc:  # noqa: BLE001 - always emit a structured CLI error
        print(
            json.dumps({"error": str(exc), "type": type(exc).__name__}, ensure_ascii=False),
            file=sys.stderr,
        )
        sys.exit(1)


if __name__ == "__main__":
    main()
