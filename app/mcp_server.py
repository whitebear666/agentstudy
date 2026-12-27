"""MCP 服务模块入口；复用根目录服务以兼容已有客户端配置。"""

from mcp_server import mcp


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
