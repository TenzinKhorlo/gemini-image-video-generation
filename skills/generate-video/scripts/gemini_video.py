"""Video generation with Veo through the Gemini API.

Library entry point is `generate()`. CLI wrapper: ./genvid

Veo runs as a long-running operation: the request returns immediately and the
harness polls until the video is ready (11s to ~6 min), then downloads it.

Docs: https://ai.google.dev/gemini-api/docs/veo
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Sequence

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
    """Kept next to the outputs so `--extend last` follows the project you're in."""
    return History(output_dir() / ".video-history.json")


DEFAULT_MODEL = "veo-3.1-generate-preview"

MODELS: dict[str, dict[str, Any]] = {
    "veo-3.1-generate-preview": {"notes": "highest quality, native audio (default)"},
    "veo-3.1-fast-generate-preview": {"notes": "faster / cheaper"},
    "veo-3.1-lite-generate-preview": {"notes": "cheapest"},
}

ASPECT_RATIOS = ["16:9", "9:16"]
RESOLUTIONS = ["720p", "1080p", "4k"]
DURATIONS = [4, 6, 8]
PERSON_GENERATION = ["allow_all", "allow_adult", "dont_allow"]

MAX_REFERENCE_IMAGES = 3
POLL_INTERVAL = 10.0
POLL_TIMEOUT = 900.0  # docs say up to ~6 min at peak; leave headroom

GeminiVideoError = GeminiError


# --------------------------------------------------------------------------- #
# request building
# --------------------------------------------------------------------------- #

def _types() -> Any:
    from google.genai import types  # lazy so --help works without deps

    return types


def _image(path: str | Path) -> Any:
    data, mime = read_image_file(path)
    return _types().Image(image_bytes=data, mime_type=mime)


def _video_source(source: str | Path) -> Any:
    """A previously generated Veo video, either by Files API uri or local path."""
    types = _types()
    text = str(source)
    if text.startswith(("http://", "https://", "files/")):
        return types.Video(uri=text, mime_type="video/mp4")
    p = Path(text).expanduser()
    if not p.is_file():
        raise GeminiError(f"Video to extend not found: {p}")
    return types.Video(video_bytes=p.read_bytes(), mime_type="video/mp4")


def build_config(
    *,
    aspect_ratio: str | None = None,
    resolution: str | None = None,
    duration: int | None = None,
    negative_prompt: str | None = None,
    person_generation: str | None = None,
    seed: int | None = None,
    count: int = 1,
    audio: bool | None = None,
    last_frame: str | Path | None = None,
    references: Sequence[str | Path] = (),
) -> Any:
    types = _types()

    if aspect_ratio and aspect_ratio not in ASPECT_RATIOS:
        raise GeminiError(f"Aspect ratio must be one of: {', '.join(ASPECT_RATIOS)}")
    if resolution and resolution not in RESOLUTIONS:
        raise GeminiError(f"Resolution must be one of: {', '.join(RESOLUTIONS)}")
    if duration and duration not in DURATIONS:
        raise GeminiError(f"Duration must be one of: {', '.join(map(str, DURATIONS))} seconds")
    if resolution in ("1080p", "4k") and duration not in (None, 8):
        raise GeminiError(f"{resolution} requires an 8 second duration — got {duration}s.")
    if person_generation and person_generation not in PERSON_GENERATION:
        raise GeminiError(f"person_generation must be one of: {', '.join(PERSON_GENERATION)}")
    if len(references) > MAX_REFERENCE_IMAGES:
        raise GeminiError(
            f"At most {MAX_REFERENCE_IMAGES} reference images — got {len(references)}."
        )

    cfg: dict[str, Any] = {"number_of_videos": max(1, count)}
    if aspect_ratio:
        cfg["aspect_ratio"] = aspect_ratio
    if resolution:
        cfg["resolution"] = resolution
    if duration:
        cfg["duration_seconds"] = duration
    if negative_prompt:
        cfg["negative_prompt"] = negative_prompt
    if person_generation:
        cfg["person_generation"] = person_generation
    if seed is not None:
        cfg["seed"] = seed
    if audio is not None:
        cfg["generate_audio"] = audio
    if last_frame:
        cfg["last_frame"] = _image(last_frame)
    if references:
        cfg["reference_images"] = [
            types.VideoGenerationReferenceImage(image=_image(r), reference_type="asset")
            for r in references
        ]
    return types.GenerateVideosConfig(**cfg)


# --------------------------------------------------------------------------- #
# polling
# --------------------------------------------------------------------------- #

def wait_for(
    client: Any,
    operation: Any,
    *,
    poll_interval: float = POLL_INTERVAL,
    timeout: float = POLL_TIMEOUT,
    on_poll: Callable[[float], None] | None = None,
) -> Any:
    """Block until the long-running operation finishes, then return it."""
    started = time.time()
    while not attr(operation, "done"):
        elapsed = time.time() - started
        if elapsed > timeout:
            name = attr(operation, "name") or "?"
            raise GeminiError(
                f"Timed out after {int(elapsed)}s waiting for the video. "
                f"The job may still finish — operation: {name}"
            )
        if on_poll:
            on_poll(elapsed)
        time.sleep(poll_interval)
        try:
            operation = client.operations.get(operation)
        except Exception as exc:
            raise GeminiError(f"Polling failed: {exc}") from exc

    error = attr(operation, "error")
    if error:
        message = attr(error, "message") or error
        raise GeminiError(f"Video generation failed: {message}")
    return operation


def _generated_videos(operation: Any) -> list[Any]:
    response = attr(operation, "response") or attr(operation, "result")
    if response is None:
        raise GeminiError("Operation finished but returned no response.")
    videos = attr(response, "generated_videos") or []
    if not videos:
        reasons = attr(response, "rai_media_filtered_reasons")
        raise GeminiError(
            "No video in the response"
            + (f" — filtered: {'; '.join(map(str, reasons))}" if reasons else
               " (likely blocked by a safety filter).")
        )
    return list(videos)


# --------------------------------------------------------------------------- #
# output paths
# --------------------------------------------------------------------------- #

def resolve_paths(
    prompt: str,
    count: int,
    out: str | Path | None,
    out_dir: str | Path | None,
) -> list[Path]:
    if out:
        base = Path(out).expanduser()
        base.parent.mkdir(parents=True, exist_ok=True)
        return [base] + [
            base.with_name(f"{base.stem}-{i + 1}{base.suffix or '.mp4'}") for i in range(1, count)
        ]

    directory = output_dir(out_dir)
    directory.mkdir(parents=True, exist_ok=True)
    stem = f"{timestamp()}-{slugify(prompt)}"
    return [directory / f"{stem}{'' if i == 0 else f'-{i + 1}'}.mp4" for i in range(count)]


# --------------------------------------------------------------------------- #
# main call
# --------------------------------------------------------------------------- #

@dataclass
class Result:
    prompt: str
    model: str
    paths: list[Path] = field(default_factory=list)
    uris: list[str] = field(default_factory=list)
    operation: str | None = None
    elapsed: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "prompt": self.prompt,
            "model": self.model,
            "paths": [str(p) for p in self.paths],
            "uris": self.uris,
            "operation": self.operation,
            "elapsed": round(self.elapsed, 2),
        }


def generate(
    prompt: str = "",
    *,
    image: str | Path | None = None,
    last_frame: str | Path | None = None,
    references: Sequence[str | Path] = (),
    extend_from: str | Path | None = None,
    model: str = DEFAULT_MODEL,
    aspect_ratio: str | None = None,
    resolution: str | None = None,
    duration: int | None = None,
    negative_prompt: str | None = None,
    person_generation: str | None = None,
    seed: int | None = None,
    count: int = 1,
    audio: bool | None = None,
    out: str | Path | None = None,
    out_dir: str | Path | None = None,
    save: bool = True,
    poll_interval: float = POLL_INTERVAL,
    timeout: float = POLL_TIMEOUT,
    on_poll: Callable[[float], None] | None = None,
    client: Any = None,
) -> Result:
    """Generate a video and download it.

    Text-to-video: `prompt` alone. Image-to-video: add `image` as the first
    frame. Interpolation: `image` plus `last_frame`. Style/subject direction:
    up to 3 `references`. Extension: `extend_from` a previous Veo video.
    """
    if not prompt.strip() and not image and not extend_from:
        raise GeminiError("Give a prompt, an input image, or a video to extend.")
    if last_frame and not image:
        raise GeminiError("--last-frame needs a first frame too (pass -i/--image).")
    if references and (image or extend_from):
        raise GeminiError("Reference images can't be combined with an input image or extension.")

    request: dict[str, Any] = {
        "model": model,
        "config": build_config(
            aspect_ratio=aspect_ratio,
            resolution=resolution,
            duration=duration,
            negative_prompt=negative_prompt,
            person_generation=person_generation,
            seed=seed,
            count=count,
            audio=audio,
            last_frame=last_frame,
            references=references,
        ),
    }
    if prompt.strip():
        request["prompt"] = prompt
    if image:
        request["image"] = _image(image)
    if extend_from:
        request["video"] = _video_source(extend_from)

    client = client or get_client()
    started = time.time()
    try:
        operation = client.models.generate_videos(**request)
    except Exception as exc:
        raise GeminiError(f"API call failed: {exc}") from exc

    operation = wait_for(
        client, operation, poll_interval=poll_interval, timeout=timeout, on_poll=on_poll
    )
    videos = _generated_videos(operation)
    elapsed = time.time() - started

    paths: list[Path] = []
    uris: list[str] = []
    if save:
        paths = resolve_paths(prompt or "video", len(videos), out, out_dir)
        for path, generated in zip(paths, videos):
            handle = attr(generated, "video")
            if handle is None:
                raise GeminiError("Response contained a video entry with no file handle.")
            uris.append(str(attr(handle, "uri") or ""))
            try:
                if not attr(handle, "video_bytes"):
                    client.files.download(file=handle)
                handle.save(str(path))
            except Exception as exc:
                raise GeminiError(f"Downloading the video failed: {exc}") from exc
    else:
        uris = [str(attr(attr(v, "video"), "uri") or "") for v in videos]

    result = Result(
        prompt=prompt,
        model=model,
        paths=paths,
        uris=[u for u in uris if u],
        operation=attr(operation, "name"),
        elapsed=elapsed,
    )
    if save:
        _history().record(result.to_dict())
    return result


def last_video() -> str | None:
    """Most recent generated video — its Files API uri, else its local path."""
    for entry in reversed(_history().load()):
        for uri in entry.get("uris") or []:
            if uri:
                return uri
        for path in entry.get("paths") or []:
            if Path(path).is_file():
                return path
    return None


def history(limit: int = 10) -> list[dict[str, Any]]:
    return _history().tail(limit)


def iter_models() -> Iterable[tuple[str, dict[str, Any]]]:
    return MODELS.items()
