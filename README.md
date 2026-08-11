# Gemini media harness — images (Nano Banana) + video (Veo)

Two Claude Code skills, `/generate-image` and `/generate-video`, backed by a
plain CLI you can also run by hand.

- Images: [Gemini image generation](https://ai.google.dev/gemini-api/docs/image-generation)
- Video: [Veo](https://ai.google.dev/gemini-api/docs/veo)

## Layout

```
common.py          shared: auth, history, output paths
gemini_image.py    image library      cli.py        → ./genimg
gemini_video.py    video library      video_cli.py  → ./genvid
skills/            built skill packages (generate-image, generate-video)
build_skills.sh    rebuild skills/ after editing the source above
```

`skills/*/scripts/` holds a copy of the modules so each skill is self-contained
and installable on its own. **Edit the files at the repo root, then run
`./build_skills.sh`** — editing inside `skills/` gets overwritten.

## Install as skills

```sh
ln -s "$PWD/skills/generate-image" ~/.claude/skills/generate-image
ln -s "$PWD/skills/generate-video" ~/.claude/skills/generate-video
```

(Symlinked, so rebuilds take effect immediately. Copy the directories instead if
you want them frozen, or drop them in `.claude/skills/` of a single project.)

Then in Claude Code, anywhere:

```
/generate-image a ginger cat sitting on a woven mat, warm afternoon light
/generate-image pro an isometric illustration of a coffee roastery
/generate-video a golden retriever surfing a wave at sunset, cinematic slow motion
/generate-video fast 9:16 timelapse of a city skyline at dusk
```

The optional first word picks a model — `pro`, `flash`, `lite` for images;
`fast`, `lite` for video — and everything else is the prompt. Claude expands
your prompt, picks sensible flags, runs the script, and shows you the result.

The skills bootstrap their own Python environment on first use (via `uv` if
present, else `venv` + `pip`), so they work on a machine that has never seen
this repo.

## API key

Checked in order: `GEMINI_API_KEY` / `GOOGLE_API_KEY` in the environment, a
`.env` in the current directory, this repo's `.env`, then `~/.gemini/api_key`.

```sh
mkdir -p ~/.gemini && echo 'YOUR_KEY' > ~/.gemini/api_key   # works everywhere
```

Get a key at https://aistudio.google.com/apikey.

## Direct CLI use

```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python -r requirements.txt
```

### Images — `./genimg`

```sh
./genimg "a nano banana dish in a fancy restaurant with a Gemini theme"
./genimg "make this a watercolor painting" -i cat.png -a 16:9 -s 2K
./genimg "put the product from image 2 on the desk in image 1" -i desk.jpg -i product.png
./genimg "now make it night-time" --last          # iterate on the previous image
./genimg "a coffee shop logo" -n 4 -o out/logo.png
```

| flag | meaning |
| --- | --- |
| `-i PATH` | input/reference image (repeatable) |
| `-o PATH` / `-d DIR` | output file / directory |
| `-m MODEL` | `gemini-3.1-flash-image` (default), `-lite-`, `gemini-3-pro-image`, `gemini-2.5-flash-image` |
| `-a RATIO` | `1:1 3:2 2:3 3:4 4:3 4:5 5:4 9:16 16:9 21:9` |
| `-s SIZE` | `512px 1K 2K 4K` (validated against the model) |
| `-f png\|jpeg`, `-n N` | format, variation count |
| `--thinking minimal\|high` | reasoning effort |
| `--search` / `--image-search` | ground the image with Google Search |
| `--last` / `--continue ID` | conversational editing |
| `--json`, `--models`, `--history [N]` | tooling |

Editing is by description, not masks: *"change only the blue sofa to a brown
leather chesterfield, keep everything else unchanged."*

### Video — `./genvid`

```sh
./genvid "a golden retriever surfing a wave at sunset, cinematic"
./genvid "slow dolly in, leaves drifting" -i photo.jpg           # animate a still
./genvid "smooth morph" -i start.png --last-frame end.png        # interpolate
./genvid "she walks through a night market" -r hero.png -r style.jpg
./genvid "the camera pulls back" --extend last                   # continue a clip
./genvid "a neon city flythrough" -a 16:9 -R 1080p -t 8 --no-audio
```

| flag | meaning |
| --- | --- |
| `-i PATH` | first frame (image-to-video) |
| `--last-frame PATH` | final frame; interpolates from `-i` |
| `-r PATH` | subject/style reference (max 3, not with `-i`/`--extend`) |
| `--extend SRC` | extend a Veo video: path, `files/` uri, or `last` |
| `-m MODEL` | `veo-3.1-generate-preview` (default), `-fast-`, `-lite-` |
| `-a 16:9\|9:16`, `-R 720p\|1080p\|4k`, `-t 4\|6\|8` | format (1080p/4k need `-t 8`) |
| `--negative`, `--person`, `--seed`, `--no-audio` | generation controls |
| `--poll SEC`, `--timeout SEC`, `-q` | polling behaviour |

Veo runs as a long-running operation; the CLI polls (showing elapsed time) and
downloads the mp4 when it's ready. Expect 30s–6min per clip.

## As a library

```python
import gemini_image, gemini_video

img = gemini_image.generate("a nano banana dish", aspect_ratio="16:9", image_size="2K")
vid = gemini_video.generate("animate it, slow push in", image=img.paths[0], duration=8)
print(img.paths, vid.paths)
```

Both raise `common.GeminiError` (aliased as `GeminiImageError` /
`GeminiVideoError`) for missing keys, bad arguments, API failures, and
safety-filtered responses, with the model's own explanation in the message.

## Behaviour notes

- Output goes to `./outputs` relative to where you run it; override with `-o`,
  `-d`, or `GEMINI_MEDIA_OUT`.
- A JSON history sits next to the outputs (`.image-history.json`,
  `.video-history.json`) so `--last` and `--extend last` can chain runs.
- Veo's server-side copies expire after 2 days; local files are yours to keep.
- All generated media carries an invisible SynthID watermark.

### Model reference

| image model | sizes | reference images |
| --- | --- | --- |
| `gemini-3.1-flash-lite-image` | 1K | 14 objects, 1 character |
| `gemini-3.1-flash-image` | 512px, 1K, 2K, 4K | 10 objects, 4 characters, 3 style refs |
| `gemini-3-pro-image` | 1K, 2K, 4K | 6 objects, 5 characters, 3 style refs |
| `gemini-2.5-flash-image` | 1K, 2K | legacy — prefer 3.1 |

| video model | notes |
| --- | --- |
| `veo-3.1-generate-preview` | highest quality, native audio |
| `veo-3.1-fast-generate-preview` | faster / cheaper |
| `veo-3.1-lite-generate-preview` | cheapest |
