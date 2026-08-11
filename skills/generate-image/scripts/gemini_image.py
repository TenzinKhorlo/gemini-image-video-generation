"""Image generation with the Gemini image models (Nano Banana).

Library entry point is `generate()`. CLI wrapper: ./genimg

Docs: https://ai.google.dev/gemini-api/docs/image-generation
"""

from __future__ import annotations

import base64
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from common import (
    GeminiError,
    History,
    attr,
    get_client,
    output_dir,
    read_image_file,
    slugify,
    timestamp,
)


def _history() -> History:
    """Kept next to the outputs so `--last` follows the project you're in."""
    return History(output_dir() / ".image-history.json")

DEFAULT_MODEL = "gemini-3.1-flash-image"

# name -> (supported image sizes, reference-image budget, notes) as documented
MODELS: dict[str, dict[str, Any]] = {
    "gemini-3.1-flash-lite-image": {
        "sizes": ["1K"],
        "refs": "14 objects, 1 character",
        "notes": "fastest / cheapest",
    },
    "gemini-3.1-flash-image": {
        "sizes": ["512px", "1K", "2K", "4K"],
        "refs": "10 objects, 4 characters, 3 style refs",
        "notes": "generalist workhorse (default)",
    },
    "gemini-3-pro-image": {
        "sizes": ["1K", "2K", "4K"],
        "refs": "6 objects, 5 characters, 3 style refs",
        "notes": "highest quality, complex prompts",
    },
    "gemini-2.5-flash-image": {
        "sizes": ["1K", "2K"],
        "refs": "legacy",
        "notes": "legacy, prefer 3.1",
    },
}

ASPECT_RATIOS = ["1:1", "3:2", "2:3", "3:4", "4:3", "4:5", "5:4", "9:16", "16:9", "21:9"]
IMAGE_SIZES = ["512px", "1K", "2K", "4K"]
MIME_TYPES = {"png": "image/png", "jpeg": "image/jpeg", "jpg": "image/jpeg"}

# Kept as an alias so existing callers keep working.
GeminiImageError = GeminiError


# --------------------------------------------------------------------------- #
# request building
# --------------------------------------------------------------------------- #

def _image_block(path: str | Path) -> dict[str, str]:
    data, mime = read_image_file(path)
    return {
        "type": "image",
        "data": base64.b64encode(data).decode("utf-8"),
        "mime_type": mime,
    }


def build_input(prompt: str, images: Sequence[str | Path] = ()) -> Any:
    """A bare string when text-only, otherwise the typed content-block list."""
    if not images:
        return prompt
    return [{"type": "text", "text": prompt}, *(_image_block(i) for i in images)]


def build_response_format(
    *,
    fmt: str | None = None,
    aspect_ratio: str | None = None,
    image_size: str | None = None,
) -> dict[str, str]:
    # mime_type is only sent when asked for: models differ in what they accept
    # (3.1 flash is jpeg-only), so the default is whatever the model prefers.
    rf: dict[str, str] = {"type": "image"}
    if fmt:
        if fmt.lower() not in MIME_TYPES:
            raise GeminiError(f"Format must be one of: {', '.join(sorted(set(MIME_TYPES)))}")
        rf["mime_type"] = MIME_TYPES[fmt.lower()]
    if aspect_ratio:
        if aspect_ratio not in ASPECT_RATIOS:
            raise GeminiError(
                f"Unsupported aspect ratio {aspect_ratio!r}. Pick one of: {', '.join(ASPECT_RATIOS)}"
            )
        rf["aspect_ratio"] = aspect_ratio
    if image_size:
        if image_size not in IMAGE_SIZES:
            raise GeminiError(
                f"Unsupported image size {image_size!r}. Pick one of: {', '.join(IMAGE_SIZES)}"
            )
        rf["image_size"] = image_size
    return rf


# --------------------------------------------------------------------------- #
# response parsing
# --------------------------------------------------------------------------- #

def extract_images(interaction: Any) -> list[tuple[bytes, str]]:
    """All images in the response, in order, as (bytes, mime_type)."""
    out: list[tuple[bytes, str]] = []

    def add(block: Any) -> None:
        data = attr(block, "data")
        if data:
            out.append((base64.b64decode(data), attr(block, "mime_type") or "image/png"))

    for step in attr(interaction, "steps") or []:
        if attr(step, "type") != "model_output":
            continue
        for block in attr(step, "content") or []:
            if attr(block, "type") == "image":
                add(block)

    if not out:  # fall back to the convenience accessor
        add(attr(interaction, "output_image"))
    return out


def extract_text(interaction: Any) -> str:
    text = attr(interaction, "output_text")
    if text:
        return str(text).strip()
    parts: list[str] = []
    for step in attr(interaction, "steps") or []:
        if attr(step, "type") != "model_output":
            continue
        for block in attr(step, "content") or []:
            if attr(block, "type") == "text" and attr(block, "text"):
                parts.append(str(attr(block, "text")))
    return "\n".join(parts).strip()


# --------------------------------------------------------------------------- #
# output paths
# --------------------------------------------------------------------------- #

def _ext_for(mime: str) -> str:
    return ".jpg" if "jpeg" in mime else ".png"


def resolve_paths(
    prompt: str,
    images: list[tuple[bytes, str]],
    out: str | Path | None,
    out_dir: str | Path | None,
) -> list[Path]:
    """One path per returned image; `out` wins for the first, then -2, -3, ..."""
    if out:
        base = Path(out).expanduser()
        base.parent.mkdir(parents=True, exist_ok=True)
        return [base] + [
            base.with_name(f"{base.stem}-{i + 1}{base.suffix}") for i in range(1, len(images))
        ]

    directory = output_dir(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    stem = f"{timestamp()}-{slugify(prompt)}"
    return [
        directory / f"{stem}{'' if i == 0 else f'-{i + 1}'}{_ext_for(mime)}"
        for i, (_, mime) in enumerate(images)
    ]


# --------------------------------------------------------------------------- #
# main call
# --------------------------------------------------------------------------- #

@dataclass
class Result:
    prompt: str
    model: str
    paths: list[Path] = field(default_factory=list)
    text: str = ""
    interaction_id: str | None = None
    previous_interaction_id: str | None = None
    elapsed: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "prompt": self.prompt,
            "model": self.model,
            "paths": [str(p) for p in self.paths],
            "text": self.text,
            "interaction_id": self.interaction_id,
            "previous_interaction_id": self.previous_interaction_id,
            "elapsed": round(self.elapsed, 2),
        }


def generate(
    prompt: str,
    *,
    images: Sequence[str | Path] = (),
    model: str = DEFAULT_MODEL,
    aspect_ratio: str | None = None,
    image_size: str | None = None,
    fmt: str | None = None,
    thinking: str | None = None,
    search: bool = False,
    image_search: bool = False,
    previous_interaction_id: str | None = None,
    out: str | Path | None = None,
    out_dir: str | Path | None = None,
    save: bool = True,
    client: Any = None,
) -> Result:
    """Generate (or edit) an image and write it to disk.

    `images` are reference/input images for editing or composition.
    `previous_interaction_id` continues a prior turn for conversational editing.
    """
    if not prompt or not prompt.strip():
        raise GeminiError("Prompt is empty.")

    allowed = MODELS.get(model, {}).get("sizes")
    if image_size and allowed and image_size not in allowed:
        raise GeminiError(
            f"{model} supports image_size {', '.join(allowed)} — got {image_size!r}."
        )

    request: dict[str, Any] = {
        "model": model,
        "input": build_input(prompt, images),
        "response_format": build_response_format(
            fmt=fmt, aspect_ratio=aspect_ratio, image_size=image_size
        ),
    }
    if previous_interaction_id:
        request["previous_interaction_id"] = previous_interaction_id
    if thinking:
        request["generation_config"] = {"thinking_level": thinking}
    if search or image_search:
        tool: dict[str, Any] = {"type": "google_search"}
        if image_search:
            tool["search_types"] = ["web_search", "image_search"]
        request["tools"] = [tool]

    client = client or get_client()
    started = time.time()
    try:
        interaction = client.interactions.create(**request)
    except Exception as exc:  # surface the API message, not a stack trace
        raise GeminiError(f"API call failed: {exc}") from exc
    elapsed = time.time() - started

    payloads = extract_images(interaction)
    text = extract_text(interaction)
    if not payloads:
        raise GeminiError(
            "No image in the response"
            + (f" — model said: {text}" if text else " (likely blocked by a safety filter).")
        )

    paths: list[Path] = []
    if save:
        paths = resolve_paths(prompt, payloads, out, out_dir)
        for path, (data, _) in zip(paths, payloads):
            path.write_bytes(data)

    result = Result(
        prompt=prompt,
        model=model,
        paths=paths,
        text=text,
        interaction_id=attr(interaction, "id"),
        previous_interaction_id=previous_interaction_id,
        elapsed=elapsed,
    )
    if save:
        _history().record(result.to_dict())
    return result


def generate_many(prompt: str, count: int, **kwargs: Any) -> list[Result]:
    """`count` independent calls — the image API has no n-images parameter."""
    return [generate(prompt, **kwargs) for _ in range(max(1, count))]


def last_interaction_id() -> str | None:
    return _history().last("interaction_id")


def history(limit: int = 10) -> list[dict[str, Any]]:
    return _history().tail(limit)


def iter_models() -> Iterable[tuple[str, dict[str, Any]]]:
    return MODELS.items()
