---
name: generate-video
description: Generate videos with Google's Veo models through the Gemini API. Use when the user asks to generate, create, make, or render a video, clip, animation, b-roll, or moving footage; when they ask to animate a still image, interpolate between two frames, or extend an existing generated video; or when they type /generate-video. Handles text-to-video with native audio, image-to-video, first/last frame interpolation, reference-guided generation, and extension.
metadata:
  version: 1.0.0
---

# Generate Video

Generates video through the Gemini API's Veo models using `scripts/genvid`.

Veo is a **long-running job**: each clip takes roughly 30 seconds to 6 minutes.
The script blocks and polls until the video is downloaded, so run it with a
generous timeout (at least 600000 ms) and tell the user it is running before you
start. Never poll or re-run it yourself while one is in flight.

## Invocation

```
scripts/genvid "<prompt>" [options]
```

Always use the absolute path to `scripts/genvid` inside this skill directory.
The first run installs `google-genai` into a venv in the skill folder.

The user's syntax is `/generate-video [model] <prompt>`. If the first word names
a model, map it and drop it from the prompt:

| user says | pass to `-m` |
| --- | --- |
| `veo`, `3.1`, or nothing | `veo-3.1-generate-preview` (default — just omit `-m`) |
| `fast` | `veo-3.1-fast-generate-preview` |
| `lite`, `cheap` | `veo-3.1-lite-generate-preview` |

## Options

| flag | meaning |
| --- | --- |
| `-i PATH` | first frame — animates an existing image |
| `--last-frame PATH` | final frame; with `-i` this interpolates between the two |
| `-r PATH` | reference image for subject/style, repeatable, max 3 |
| `--extend SRC` | extend a previous Veo video: a path, a `files/` uri, or `last` |
| `-o PATH` / `-d DIR` | output file / directory (default `./outputs`) |
| `-m MODEL` | model id from the table above |
| `-a 16:9\|9:16` | aspect ratio |
| `-R 720p\|1080p\|4k` | resolution — 1080p and 4k require `-t 8` |
| `-t 4\|6\|8` | duration in seconds |
| `--negative TEXT` | what to avoid |
| `--person MODE` | `allow_all`, `allow_adult`, `dont_allow` |
| `--seed N` | reproducibility |
| `--no-audio` | disable the native audio track |
| `--json` | machine-readable result |

`-r` cannot be combined with `-i` or `--extend`.

## Workflow

1. Write a **cinematic prompt**. Cover subject, action, setting, camera movement
   (dolly in, slow pan, aerial), shot type, lighting, and mood. Veo 3.1 generates
   audio too — describe ambience, sound effects, and any dialogue in quotes.
   Expand a terse request rather than passing it through verbatim.
2. Pick the format: `9:16` for phone/social, `16:9` otherwise. Default `720p` and
   4-8 seconds unless the user wants more.
3. Tell the user it's generating and that it takes a few minutes, then run it
   with a long timeout.
4. **Show the result**: send the saved file to the user with SendUserFile so they
   can play it, then say what was made and where it landed.

## Modes

| goal | command |
| --- | --- |
| text to video | `scripts/genvid "a golden retriever surfing at sunset, cinematic slow motion"` |
| animate a photo | `scripts/genvid "slow dolly in, leaves drifting" -i photo.jpg` |
| morph between frames | `scripts/genvid "smooth transition" -i start.png --last-frame end.png` |
| keep a subject consistent | `scripts/genvid "she walks through a night market" -r hero.png -r style.jpg` |
| continue a clip | `scripts/genvid "the camera pulls back to reveal the city" --extend last` |

## Notes

- Needs `GEMINI_API_KEY` in the environment, or `~/.gemini/api_key`, or a `.env`
  file in the working directory. If the key is missing, relay the script's
  message and the link to https://aistudio.google.com/apikey.
- Video generation is **much more expensive than images**. Generate one clip per
  request; don't batch variations unless the user explicitly asks.
- Prompts are limited to 1024 tokens and one video is returned per request.
- Server-side copies expire after 2 days, so `--extend last` only works within
  that window; the local mp4 is kept indefinitely.
- Extension adds up to 7 seconds per call, up to 20 times, and needs 720p source.
- If the job is filtered or fails, the script reports the reason — pass it along
  rather than retrying blindly.
- For still images, use the `generate-image` skill instead.
