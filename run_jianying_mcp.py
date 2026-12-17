"""
MewFlows 剪映 MCP Server 启动入口
支持两种运行模式：
  1. stdio 模式（默认，供 Antigravity / Cursor / Claude Desktop / Cherry Studio 挂载）：
     python run_jianying_mcp.py
  2. Streamable HTTP 模式（供远程或浏览器 Agent 连接）：
     python run_jianying_mcp.py --http
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.mcp.jianying_mcp import mcp  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="MewFlows JianYing MCP Server")
    parser.add_argument("--http", action="store_true", help="Run as Streamable HTTP MCP server instead of stdio")
    parser.add_argument("--sse", action="store_true", help="Run as SSE MCP server")
    args = parser.parse_args()

    if args.http:
        mcp.run(transport="streamable-http")
    elif args.sse:
        mcp.run(transport="sse")
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
