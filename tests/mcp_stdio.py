"""Run the actual compiled CLI through the official MCP stdio client."""
import asyncio
import struct
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
CASES = {
    "box": dict(width=40, depth=24, height=12),
    "frustum": dict(base_x=3, base_y=4, top_x=1, top_y=2, height=4),
    "cylinder": dict(radius=10, height=8),
    "pipe": dict(outer_radius=12, inner_radius=9, height=30),
    "cone": dict(base_radius=3, top_radius=0, height=4),
    "sphere": dict(radius=3),
    "torus": dict(major_radius=8, minor_radius=2),
    "revolve": dict(profile=[[8,-12],[10,0],[6,12]]),
}


async def exercise(folder):
    params = StdioServerParameters(command=sys.executable,
        args=[str(ROOT / "tools/sculta_mcp.py"), "--output-dir", str(folder)])
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        tools = (await client.list_tools()).tools
        assert {"sculta_"+k for k in CASES} <= {tool.name for tool in tools}
        seen = set()
        for key, args in CASES.items():
            for fmt in ["obj", "stl"]:
                reply = await client.call_tool("sculta_"+key, dict(args, format=fmt))
                assert not reply.isError, reply.content
                meta = reply.structuredContent
                path = Path(meta["path"])
                assert path.parent == folder and path not in seen
                seen.add(path)
                data = path.read_bytes()
                assert len(data) == meta["bytes"]
                if key == "box":
                    assert meta["dimensions_xyz"] == [40,24,12]
                if fmt == "obj":
                    assert data.startswith(b"v ") and data.count(b"\nf ") == meta["faces"]
                else:
                    count, = struct.unpack_from("<I", data, 80)
                    assert count == meta["triangles"] and len(data)==84+50*count
        duplicate = await client.call_tool("sculta_box", CASES["box"])
        assert Path(duplicate.structuredContent["path"]) not in seen
        for key, changes in [("box", {"width":-1}), ("pipe", {"inner_radius":14}),
                             ("sphere", {"format":"../bad"}), ("revolve", {"profile":[[1,1],[2,0]]})]:
            bad = await client.call_tool("sculta_"+key, dict(CASES[key], **changes))
            assert bad.isError
        assert len(list(folder.iterdir())) == 17
        print("8 MCP tools, 16 exports, unique paths and 4 invalid inputs passed")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        asyncio.run(exercise(Path(folder).resolve()))
