"""Command line entrypoint for local Riffly and its MCP stdio server."""
import argparse
import json
import sqlite3
import subprocess
import sys

from .client import Client, ControlError, TRACKS, PROFILES, TERMINAL


def parser():
    p = argparse.ArgumentParser(prog="riffly", description="Local Riffly control; no remote music retrieval.")
    p.add_argument("--api", help="HTTP loopback endpoint (default RIFFLY_API or http://127.0.0.1:8087)")
    sub = p.add_subparsers(dest="command", required=True)
    for name in ("health", "capabilities", "mcp"):
        sub.add_parser(name)
    ls = sub.add_parser("list"); ls.add_argument("--query", default=""); ls.add_argument("--status"); ls.add_argument("--limit", type=int, default=25)
    f = sub.add_parser("find"); f.add_argument("link")
    s = sub.add_parser("status"); s.add_argument("job")
    w = sub.add_parser("wait"); w.add_argument("job"); w.add_argument("--seconds", type=int, default=60)
    a = sub.add_parser("associate"); a.add_argument("job"); a.add_argument("link")
    a = sub.add_parser("submit"); a.add_argument("path"); a.add_argument("--track", choices=TRACKS, default="guitar")
    a.add_argument("--profile", choices=PROFILES, default="stable"); a.add_argument("--isolation-model", default="bs-roformer-6s")
    a.add_argument("--bpm", type=int); a.add_argument("--source-link"); a.add_argument("--wait", type=int, metavar="SECONDS")
    b = sub.add_parser("benchmark"); b.add_argument("job"); b.add_argument("reference")
    timing=b.add_mutually_exclusive_group(); timing.add_argument("--anchor", action="append"); timing.add_argument("--estimate-alignment", action="store_true"); b.add_argument("--track", type=int, action="append"); b.add_argument("--tolerance-ms", type=float, default=50.)
    b.add_argument("--reference-tuning", action="store_true", help="Evaluate a non-saving draft using only the supplied reference tuning, not its notes.")
    b.add_argument("--fingering-mode", choices=("auto", "beginner", "authentic", "solo", "rhythm"), default="auto")
    b.add_argument("--fingering-source", choices=("original", "draft"), default="original")
    return p


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "mcp":
            from .mcp_server import run
            run(args.api)
            return 0
        with Client(args.api) as c:
            match args.command:
                case "health": result = c.health()
                case "capabilities": result = c.capabilities()
                case "list": result = c.list(args.query, args.status, args.limit)
                case "find": result = c.find(args.link)
                case "status": result = c.status(args.job)
                case "wait": result = c.wait(args.job, args.seconds)
                case "associate": result = c.associate(args.job, args.link)
                case "benchmark": result = c.benchmark(args.job, args.reference, args.anchor, args.track, args.tolerance_ms, args.estimate_alignment, args.reference_tuning, args.fingering_mode, args.fingering_source)
                case "submit":
                    if args.wait is not None and not 1 <= args.wait <= 600:
                        raise ControlError("--wait must be 1-600 seconds.")
                    result = c.submit(args.path, args.track, args.profile, args.isolation_model, args.bpm, args.source_link)
                    if args.wait:
                        # Emit the job ID immediately so a later network error never hides a queued job.
                        print(f"Queued {result['id']}", file=sys.stderr, flush=True)
                        queued = result
                        try:
                            result = c.wait(queued["id"], args.wait)
                            if "link_warning" in queued: result["link_warning"] = queued["link_warning"]
                        except ControlError as exc:
                            result = {**queued, "wait_error": str(exc)}
        # JSON remains portable across Windows code pages and shell pipelines.
        print(json.dumps(result, ensure_ascii=True, indent=2, allow_nan=False))
        if result.get("status") in TERMINAL - {"ready"} or result.get("wait_error"):
            return 1
        if result.get("timed_out"):
            return 3
        return 0
    except (ControlError, ValueError, OSError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(f"riffly: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted; queued jobs continue on the server.", file=sys.stderr)
        return 130
