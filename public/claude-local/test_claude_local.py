import asyncio,json,sys,tempfile
from pathlib import Path
from mcp import ClientSession,StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    source=Path(sys.argv[1]).resolve(strict=True) if len(sys.argv)>1 else Path(__file__).resolve().parent
    launcher=Path(__file__).resolve().with_name("claude_desktop_local.py")
    with tempfile.TemporaryDirectory() as tmp:
        data=Path(tmp).resolve()/"SmartBrainClaudeLocal"
        settings=StdioServerParameters(command=sys.executable,args=[str(launcher),"--source",str(source),"--data",str(data)],env={"GEMINI_API_KEY":"synthetic","SMEM_PROVIDER":"gemini"})
        async def connect(write):
            async with stdio_client(settings) as (reader,writer), ClientSession(reader,writer) as session:
                await session.initialize()
                tools=await session.list_tools()
                names={t.name for t in tools.tools}
                assert len(names)==26 and "brain_query" not in names
                async def call(name,args):
                    r=await session.call_tool(name,args)
                    assert not r.isError,r
                    return r.structuredContent or json.loads(r.content[0].text)
                ns="claude-local-only"
                rows=await call("memory_list",{"ns":ns})
                if write:
                    assert rows["total"]==0,rows
                    mem=await call("memory_remember",{"text":"Synthetic canary ZZMaple","ns":ns})
                    assert (await call("memory_search",{"query":"ZZMaple","ns":ns}))["memories"][0]["id"]==mem["id"]
                    assert (await call("memory_list",{"ns":"independent"}))["total"]==0
                else:
                    assert rows["total"]==1,rows
                    mid=rows["memories"][0]["id"]
                    preview=await call("memory_delete",{"ns":ns,"id":mid,"preview":True})
                    assert (await call("memory_delete",{"ns":ns,"id":mid,"expected_current_id":preview["current_id"]}))["deleted"]
                    assert (await call("memory_list",{"ns":ns}))["total"]==0
                print("stdio: initialize + 26 tools + synthetic CRUD/namespace persistence PASS",flush=True)
        await connect(True)
        assert all(b"ZZMaple" not in p.read_bytes() for p in (data/"memory").glob("*.sqlite3"))
        await connect(False)
asyncio.run(main())
