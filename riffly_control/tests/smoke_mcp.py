"""Live, read-only MCP protocol smoke test (uses the official SDK)."""
import asyncio
from datetime import timedelta
import json
from pathlib import Path
import sys
import os
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT=Path(__file__).resolve().parents[2]

async def main():
    params=StdioServerParameters(command=sys.executable,args=[str(ROOT/'riffly.py'),'mcp'],
                                 env={'RIFFLY_API':os.getenv('RIFFLY_API','http://127.0.0.1:8087')})
    async with stdio_client(params) as (read,write):
        async with ClientSession(read,write,read_timeout_seconds=timedelta(seconds=90)) as session:
            info=await session.initialize()
            tools=await session.list_tools()
            names={t.name for t in tools.tools}
            assert len(names)==9, names
            async def call(name, args=None, *, error=False):
                out=await session.call_tool(name,args or {})
                assert bool(out.isError)==error, out
                if not error:
                    assert out.structuredContent is not None, out
                    return out.structuredContent
            health=await call('riffly_health')
            assert health.get('status')=='ok', health
            caps=await call('riffly_capabilities'); assert 'local_models' in caps
            jobs=await call('riffly_list_jobs',{'limit':2}); assert len(jobs['jobs'])<=2
            if jobs['jobs']:
                status=await call('riffly_status',{'job':jobs['jobs'][0]['url']})
                assert status['id']==jobs['jobs'][0]['id']
            await call('riffly_find_link',{'link':'https://example.invalid/track'},error=True)
            await call('riffly_submit_file',{'path':'https://example.invalid/track.mp3'},error=True)
            if os.getenv('RIFFLY_MCP_SMOKE_LINK'):
                match=await call('riffly_find_link',{'link':os.environ['RIFFLY_MCP_SMOKE_LINK']})
                assert match['found'], match
                ref=os.getenv('RIFFLY_MCP_SMOKE_REFERENCE')
                if ref:
                    args={'job':match['jobs'][0]['id'],'reference_path':ref}
                    if os.getenv('RIFFLY_MCP_ESTIMATE_ALIGNMENT'):
                        args['estimate_alignment']=True
                    elif os.getenv('RIFFLY_MCP_SMOKE_ANCHORS'):
                        args['anchors']=json.loads(os.environ['RIFFLY_MCP_SMOKE_ANCHORS'])
                    if os.getenv('RIFFLY_MCP_REFERENCE_TUNING'):
                        args.update(reference_tuning=True,fingering_mode='authentic')
                    report=await call('riffly_benchmark',args)
                    assert 'metrics' in report
                    print('Benchmark returned aggregate metrics:',json.dumps(report['metrics']))
            audio=os.getenv('RIFFLY_MCP_SMOKE_AUDIO')
            if audio:
                queued=await call('riffly_submit_file',{'path':audio})
                assert queued['status'] in {'queued','decoding','separating','detecting','arranging','ready'}, queued
                print('Real queued test job:',queued['id'],flush=True)
                done=await call('riffly_wait',{'job':queued['id'],'seconds':60})
                assert done['status'] not in {'failed','error'}, done
                print('Real wait result:',done['status'],'timed_out:',done['timed_out'],flush=True)
            print('MCP protocol',info.protocolVersion,'|',len(names),'tools | health, capabilities, list, status, invalid link/upload OK')

if __name__=='__main__': asyncio.run(main())
