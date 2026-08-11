"""CLI for the Veo video harness. Run via ./genvid (or python video_cli.py)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import gemini_video as gv

EXAMPLES = """\
examples:
  ./genvid "a golden retriever surfing a wave at sunset, cinematic"
  ./genvid "slow pan across the scene" -i photo.jpg              # image-to-video
  ./genvid "morph between the two" -i start.png --last-frame end.png
  ./genvid "the character walks through a market" -r hero.png -r style.jpg
  ./genvid "keep going, the camera pulls back" --extend last     # extend last video
  ./genvid "a neon city flythrough" -a 16:9 -R 1080p -t 8 --no-audio
  ./genvid --history
"""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="genvid",
        description="Generate videos with Veo. Takes 11s-6min; the CLI polls until done.",
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("prompt", nargs="?", default="", help="what to generate / how to animate")
    p.add_argument("-i", "--image", metavar="PATH", help="first frame (image-to-video)")
    p.add_argument("--last-frame", metavar="PATH", help="final frame; interpolates from --image")
    p.add_argument("-r", "--ref", action="append", default=[], metavar="PATH",
                   help="reference image for subject/style (up to 3, repeatable)")
    p.add_argument("--extend", metavar="SRC",
                   help="extend a previous Veo video: a path, a files/ uri, or 'last'")
    p.add_argument("-o", "--out", metavar="PATH", help="output file (default: outputs/<ts>-<slug>.mp4)")
    p.add_argument("-d", "--out-dir", metavar="DIR", help="output directory (default: outputs/)")
    p.add_argument("-m", "--model", default=gv.DEFAULT_MODEL, choices=list(gv.MODELS))
    p.add_argument("-a", "--aspect", metavar="R", choices=gv.ASPECT_RATIOS,
                   help="aspect ratio: " + ", ".join(gv.ASPECT_RATIOS))
    p.add_argument("-R", "--resolution", metavar="RES", choices=gv.RESOLUTIONS,
                   help="resolution: " + ", ".join(gv.RESOLUTIONS) + " (1080p/4k need -t 8)")
    p.add_argument("-t", "--duration", type=int, metavar="SEC", choices=gv.DURATIONS,
                   help="duration in seconds: " + ", ".join(map(str, gv.DURATIONS)))
    p.add_argument("--negative", metavar="TEXT", help="what to avoid")
    p.add_argument("--person", metavar="MODE", choices=gv.PERSON_GENERATION,
                   help="person generation: " + ", ".join(gv.PERSON_GENERATION))
    p.add_argument("--seed", type=int, help="seed for reproducibility")
    p.add_argument("-n", "--count", type=int, default=1, help="videos to request")
    p.add_argument("--no-audio", action="store_true", help="disable native audio")
    p.add_argument("--poll", type=float, default=gv.POLL_INTERVAL, metavar="SEC",
                   help=f"poll interval (default {gv.POLL_INTERVAL:g}s)")
    p.add_argument("--timeout", type=float, default=gv.POLL_TIMEOUT, metavar="SEC",
                   help=f"give up after this long (default {gv.POLL_TIMEOUT:g}s)")
    p.add_argument("-q", "--quiet", action="store_true", help="no progress output")
    p.add_argument("--json", action="store_true", help="print machine-readable JSON")
    p.add_argument("--models", action="store_true", help="list models and exit")
    p.add_argument("--history", nargs="?", const=10, type=int, metavar="N",
                   help="show the last N generations and exit")
    return p


def _print_models() -> None:
    for name, info in gv.iter_models():
        default = "  (default)" if name == gv.DEFAULT_MODEL else ""
        print(f"{name}{default}\n    {info['notes']}")


def _print_history(n: int) -> None:
    entries = gv.history(n)
    if not entries:
        print("No videos generated yet.")
        return
    for e in entries:
        print(f"{e.get('at', '?')}  {e.get('elapsed', '?')}s")
        print(f"  {e.get('prompt', '')[:100]}")
        for path in e.get("paths", []):
            print(f"  -> {path}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.models:
        _print_models()
        return 0
    if args.history is not None:
        _print_history(args.history)
        return 0
    if not (args.prompt or args.image or args.extend):
        build_parser().print_help()
        return 2

    extend_from = args.extend
    if extend_from == "last":
        extend_from = gv.last_video()
        if not extend_from:
            print("genvid: --extend last given but no previous video in history", file=sys.stderr)
            return 1

    def on_poll(elapsed: float) -> None:
        print(f"\r  generating... {int(elapsed)}s", end="", file=sys.stderr, flush=True)

    try:
        result = gv.generate(
            args.prompt,
            image=args.image,
            last_frame=args.last_frame,
            references=args.ref,
            extend_from=extend_from,
            model=args.model,
            aspect_ratio=args.aspect,
            resolution=args.resolution,
            duration=args.duration,
            negative_prompt=args.negative,
            person_generation=args.person,
            seed=args.seed,
            count=args.count,
            audio=False if args.no_audio else None,
            out=args.out,
            out_dir=args.out_dir,
            poll_interval=args.poll,
            timeout=args.timeout,
            on_poll=None if (args.quiet or args.json) else on_poll,
        )
    except gv.GeminiVideoError as exc:
        print(f"\ngenvid: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\ngenvid: interrupted (the job may still be running server-side)", file=sys.stderr)
        return 130

    if not (args.quiet or args.json):
        print("\r" + " " * 30 + "\r", end="", file=sys.stderr)

    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
        return 0

    for path in result.paths:
        try:
            shown: Path | str = path.relative_to(Path.cwd())
        except ValueError:
            shown = path
        size = path.stat().st_size / (1024 * 1024) if path.exists() else 0
        print(f"{shown}  ({size:.1f} MB, {result.elapsed:.0f}s)")
    if result.uris:
        print(f"  uri: {result.uris[0]}  (extend with: genvid \"...\" --extend last)")
        print("  note: server-side files are deleted after 2 days")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
