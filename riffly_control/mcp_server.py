"""MCP stdio server; all responses are metadata or aggregate metrics."""
import asyncio
from typing import Any
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from .client import Client, allowed_roots


def create_server(base=None):
    mcp = FastMCP("Riffly", instructions=("Local Riffly control. Only use audio and tablature files provided by the user or available in their authorized local library. "
                                          "Find and associate links only identify existing local jobs; they do not retrieve external media. "
                                          "A submit starts a queued local GPU transcription. Do not retry blindly on timeout. "
                                          "Use status/wait for progress and benchmark for aggregate evaluation."))
    readonly = ToolAnnotations(readOnlyHint=True, destructiveHint=False, openWorldHint=False)
    write = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)
    idempotent = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False)

    def invoke(method, *args):
        with Client(base, roots=allowed_roots()) as client:
            return getattr(client, method)(*args)

    async def call(method, *args):
        # HTTP polling, model metadata and score parsing must not block other
        # MCP requests (especially status while another client waits).
        return await asyncio.to_thread(invoke, method, *args)

    @mcp.tool(annotations=readonly, structured_output=True)
    async def riffly_health() -> dict[str, Any]:
        """Check whether the local Riffly API is reachable."""
        return await call("health")

    @mcp.tool(annotations=readonly, structured_output=True)
    async def riffly_capabilities() -> dict[str, Any]:
        """List available local models, GPU support and transcriber profiles."""
        return await call("capabilities")

    @mcp.tool(annotations=readonly, structured_output=True)
    async def riffly_list_jobs(query: str = "", status: str | None = None, limit: int = 25) -> dict[str, Any]:
        """Search existing jobs by name/status; returns summaries and local editor links, not notes."""
        return await call("list", query, status, limit)

    @mcp.tool(annotations=readonly, structured_output=True)
    async def riffly_find_link(link: str) -> dict[str, Any]:
        """Resolve a Riffly job link or match a YouTube identifier to existing local jobs. No download or external connection."""
        return await call("find", link)

    @mcp.tool(annotations=readonly, structured_output=True)
    async def riffly_status(job: str) -> dict[str, Any]:
        """Get current status, progress, ETA and note count for a job UUID or local job link."""
        return await call("status", job)

    @mcp.tool(annotations=readonly, structured_output=True)
    async def riffly_wait(job: str, seconds: int = 30) -> dict[str, Any]:
        """Wait up to 60 seconds for an existing job; timed_out means it may still be running."""
        if not 1 <= seconds <= 60:
            raise ValueError("MCP wait is bounded to 1-60 seconds; poll again if needed.")
        return await call("wait", job, seconds)

    @mcp.tool(annotations=write, structured_output=True)
    async def riffly_submit_file(path: str, track: str = "guitar", profile: str = "stable",
                           isolation_model: str = "bs-roformer-6s", bpm: int | None = None,
                           source_link: str | None = None) -> dict[str, Any]:
        """Queue a user-provided local WAV/MP3 file within RIFFLY_MEDIA_ROOTS, using local processing only. Optional source link is an association, not a download."""
        return await call("submit", path, track, profile, isolation_model, bpm, source_link)

    @mcp.tool(annotations=idempotent, structured_output=True)
    async def riffly_associate_link(job: str, link: str) -> dict[str, Any]:
        """Associate a source video identifier with a user-confirmed existing local job. No network request to the source site."""
        return await call("associate", job, link)

    @mcp.tool(annotations=readonly, structured_output=True)
    async def riffly_benchmark(job: str, reference_path: str, anchors: list[str] | None = None,
                         tracks: list[int] | None = None, tolerance_ms: float = 50., estimate_alignment: bool = False, reference_tuning: bool = False, fingering_mode: str = "auto", fingering_source: str = "original") -> dict[str, Any]:
        """Compare a ready job with a local user-supplied Guitar Pro or MusicXML file. Returns aggregate note/tab F1. Optional fixed anchors are reference_seconds:offset_seconds; track indexes are zero-based. estimate_alignment fits global timing on even pitch classes; freeze returned anchors before comparing variants. reference_tuning evaluates a non-saving draft using only the reference tuning and selected mode, not the reference notes. fingering_source selects original detections or the current draft."""
        return await call("benchmark", job, reference_path, anchors, tracks, tolerance_ms, estimate_alignment, reference_tuning, fingering_mode, fingering_source)

    return mcp


def run(base=None):
    # Initialize NumPy on the main thread. Importing it for the first time in
    # the MCP worker can stall the Windows stdio process.
    from benchmarks import auto_alignment  # noqa: F401
    create_server(base).run(transport="stdio")
