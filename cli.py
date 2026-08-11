"""CLI for the Gemini image harness. Run via ./genimg (or python cli.py)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import gemini_image as gi

EXAMPLES = """\
examples:
  ./genimg "a nano banana dish in a fancy restaurant, Gemini theme"
  ./genimg "make it a watercolor painting" -i cat.png -a 16:9 -s 2K
  ./genimg "put the product from image 2 on the desk in image 1" -i desk.jpg -i product.png
  ./genimg "now make the background night-time" --last          # edit the previous result
  ./genimg "a logo for a coffee shop" -n 4 -o out/logo.png      # 4 variations
  ./genimg --history
"""


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="genimg",
        description="Generate and edit images with the Gemini image models.",
        epilog=EXAMPLES,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("prompt", nargs="?", help="what to generate, or how to edit the inputs")
    p.add_argument("-i", "--image", action="append", default=[], metavar="PATH",
                   help="input/reference image; repeat for multiple")
    p.add_argument("-o", "--out", metavar="PATH", help="output file (default: outputs/<ts>-<slug>.png)")
    p.add_argument("-d", "--out-dir", metavar="DIR", help="output directory (default: outputs/)")
    p.add_argument("-m", "--model", default=gi.DEFAULT_MODEL, choices=list(gi.MODELS))
    p.add_argument("-a", "--aspect", metavar="R", choices=gi.ASPECT_RATIOS,
                   help="aspect ratio: " + ", ".join(gi.ASPECT_RATIOS))
    p.add_argument("-s", "--size", metavar="S", choices=gi.IMAGE_SIZES,
                   help="image size: " + ", ".join(gi.IMAGE_SIZES))
    p.add_argument("-f", "--format", choices=["png", "jpeg"], dest="fmt",
                   help="force output format (default: whatever the model returns)")
    p.add_argument("-n", "--count", type=int, default=1, help="number of variations")
    p.add_argument("--thinking", choices=["minimal", "high"], help="thinking level")
    p.add_argument("--search", action="store_true", help="let the model use Google Search")
    p.add_argument("--image-search", action="store_true", help="Google Search incl. image search")
    p.add_argument("--continue", dest="continue_id", metavar="ID",
                   help="continue a previous interaction (conversational edit)")
    p.add_argument("--last", action="store_true", help="continue the most recent interaction")
    p.add_argument("--json", action="store_true", help="print machine-readable JSON")
    p.add_argument("--models", action="store_true", help="list models and exit")
    p.add_argument("--history", nargs="?", const=10, type=int, metavar="N",
                   help="show the last N generations and exit")
    return p


def _print_models() -> None:
    for name, info in gi.iter_models():
        default = "  (default)" if name == gi.DEFAULT_MODEL else ""
        print(f"{name}{default}\n    sizes: {', '.join(info['sizes'])}"
              f"\n    refs:  {info['refs']}\n    {info['notes']}")


def _print_history(n: int) -> None:
    entries = gi.history(n)
    if not entries:
        print("No generations yet.")
        return
    for e in entries:
        print(f"{e.get('at', '?')}  {e.get('interaction_id', '-')}")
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
    if not args.prompt:
        build_parser().print_help()
        return 2

    previous = args.continue_id
    if args.last and not previous:
        previous = gi.last_interaction_id()
        if not previous:
            print("genimg: --last given but no previous interaction in history", file=sys.stderr)
            return 1

    kwargs = dict(
        images=args.image,
        model=args.model,
        aspect_ratio=args.aspect,
        image_size=args.size,
        fmt=args.fmt,
        thinking=args.thinking,
        search=args.search,
        image_search=args.image_search,
        previous_interaction_id=previous,
        out=args.out,
        out_dir=args.out_dir,
    )

    try:
        results = [gi.generate(args.prompt, **kwargs)] if args.count <= 1 else \
            gi.generate_many(args.prompt, args.count, **kwargs)
    except gi.GeminiImageError as exc:
        print(f"genimg: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130

    if args.json:
        payload = [r.to_dict() for r in results]
        print(json.dumps(payload[0] if len(payload) == 1 else payload, indent=2))
        return 0

    for r in results:
        for path in r.paths:
            try:
                shown: Path | str = path.relative_to(Path.cwd())
            except ValueError:
                shown = path
            print(f"{shown}  ({path.stat().st_size // 1024} KB, {r.elapsed:.1f}s)")
        if r.text:
            print(f"  model: {r.text}")
    last = results[-1]
    if last.interaction_id:
        print(f"  id: {last.interaction_id}  (edit with: genimg \"...\" --last)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
