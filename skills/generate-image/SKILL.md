---
name: generate-image
description: Generate or edit images with Google's Gemini image models (Nano Banana). Use when the user asks to generate, create, make, draw, or render an image, picture, photo, logo, icon, illustration, infographic, or artwork; when they ask to edit, restyle, retouch, or combine existing images; or when they type /generate-image. Handles text-to-image, image editing from reference photos, multi-image composition, and iterative refinement.
metadata:
  version: 1.0.0
---

# Generate Image

Generates and edits images through the Gemini API using `scripts/genimg`.

## Invocation

```
scripts/genimg "<prompt>" [options]
```

Always use the absolute path to `scripts/genimg` inside this skill directory. The
first run installs `google-genai` into a venv in the skill folder, which takes a
few seconds; later runs are immediate.

The user's syntax is `/generate-image [model] <prompt>`. If the first word of
their arguments names a model, map it and drop it from the prompt:

| user says | pass to `-m` |
| --- | --- |
| `flash`, `3.1-flash`, or nothing | `gemini-3.1-flash-image` (default — just omit `-m`) |
| `pro`, `3-pro`, `best`, `hq` | `gemini-3-pro-image` |
| `lite`, `fast`, `cheap` | `gemini-3.1-flash-lite-image` |
| `2.5`, `legacy` | `gemini-2.5-flash-image` |

Anything else is part of the prompt. `/generate-image a cat on a mat` is a prompt
with no model; `/generate-image pro a cat on a mat` selects the pro model.

## Options

| flag | meaning |
| --- | --- |
| `-i PATH` | input/reference image, repeatable — for editing or composition |
| `-o PATH` | exact output file |
| `-d DIR` | output directory (default `./outputs`) |
| `-m MODEL` | model id from the table above |
| `-a RATIO` | `1:1 3:2 2:3 3:4 4:3 4:5 5:4 9:16 16:9 21:9` |
| `-s SIZE` | `512px 1K 2K 4K` (pro/flash only; lite is 1K) |
| `-f png\|jpeg` | force output format (default: the model's own — 3.1 flash returns jpeg) |
| `-n N` | N variations |
| `--thinking minimal\|high` | reasoning effort |
| `--search` | let the model ground the image in Google Search results |
| `--last` | continue from the previous image for a follow-up edit |
| `--continue ID` | continue from a specific interaction id |
| `--json` | machine-readable result |

## Workflow

1. Write a **detailed, descriptive prompt**. These models reward prose over
   keyword lists — describe the subject, setting, lighting, mood, camera/lens,
   and style in full sentences. Expand a terse request like "a cat on a mat"
   into something richer unless the user asked for something literal.
2. Choose an aspect ratio that fits the use (`16:9` for banners/wallpaper,
   `9:16` for phone/social, `1:1` for avatars/icons, default otherwise).
3. Run the script. It prints the saved path, size, timing, and interaction id.
4. **Show the result**: read the saved file with the Read tool so the image is
   displayed, then briefly describe what was made and where it was saved.

## Editing and iteration

Editing is by description — there are no masks. Say exactly what changes and
what stays: "change only the sofa to brown leather, keep everything else
unchanged."

- Edit a file the user has: `scripts/genimg "make it a watercolor" -i photo.jpg`
- Refine what was just generated: `scripts/genimg "make the lighting warmer" --last`
- Compose several inputs: `scripts/genimg "put the product from image 2 on the desk in image 1" -i desk.jpg -i product.png`

Prefer `--last` for follow-ups in the same conversation — it keeps the model's
full context of the previous image instead of re-deriving it from a file.

## Notes

- Needs `GEMINI_API_KEY` in the environment, or `~/.gemini/api_key`, or a `.env`
  file in the working directory. If the key is missing, the script says so —
  relay that to the user with the link to https://aistudio.google.com/apikey
  rather than trying to work around it.
- Images land in `./outputs` relative to the current directory unless `-o`/`-d`
  says otherwise. Set `GEMINI_MEDIA_OUT` to change the default.
- Text in images works well; ask for it explicitly and quote the exact wording.
- All output carries an invisible SynthID watermark.
- Reference image budget per model: lite 14 objects/1 character; flash 10
  objects/4 characters/3 style refs; pro 6 objects/5 characters/3 style refs.
- If generation is refused or filtered, the script reports the model's reason.
  Pass that along plainly; don't retry the same prompt repeatedly.
- For video, use the `generate-video` skill instead.
