"""Exercise wire protocol over stdio plus a fake loopback API."""
import asyncio
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
import threading
import time
from uuid import uuid4

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT=Path(__file__).resolve().parents[2]
ID=str(uuid4())


def test_concurrent_mcp_wait_does_not_block_status():
    seen=threading.Event()
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_GET(self):
            if self.path=='/api/health': result={'status':'ok'}
            elif self.path==f'/api/jobs/{ID}':
                seen.set(); result={'id':ID,'name':'mock','status':'queued'}
            else:
                self.send_error(404); return
            payload=json.dumps(result).encode(); self.send_response(200)
            self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(payload)))
            self.end_headers(); self.wfile.write(payload)
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True); thread.start()
    async def verify():
        params=StdioServerParameters(command=sys.executable,args=[str(ROOT/'riffly.py'),'--api',f'http://127.0.0.1:{server.server_port}','mcp'])
        async with stdio_client(params) as (read,write):
            async with ClientSession(read,write) as session:
                await session.initialize()
                tools=await session.list_tools()
                assert len(tools.tools)==9 and all(t.outputSchema for t in tools.tools)
                task=asyncio.create_task(session.call_tool('riffly_wait',{'job':ID,'seconds':5}))
                assert await asyncio.to_thread(seen.wait,3)
                start=time.monotonic()
                health=await session.call_tool('riffly_health')
                assert health.structuredContent=={'status':'ok'} and not health.isError
                assert time.monotonic()-start<3 and not task.done()
                done=await task
                assert done.structuredContent['timed_out'] is True
    try: asyncio.run(verify())
    finally: server.shutdown(); server.server_close(); thread.join(timeout=3)
