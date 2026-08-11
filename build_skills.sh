#!/bin/sh
# Build the two skill packages from the source modules in this directory.
# Run after editing common.py / gemini_image.py / gemini_video.py / *cli.py.
set -e
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
cd "$ROOT"

build() {
    skill=$1; entry=$2; runner=$3; shift 3
    dest="$ROOT/skills/$skill/scripts"
    mkdir -p "$dest"
    cp common.py "$@" "$dest/"
    sed "s|__ENTRY__|$entry|" skill_runner.sh > "$dest/$runner"
    chmod +x "$dest/$runner"
    echo "built skills/$skill"
}

build generate-image cli.py       genimg gemini_image.py cli.py
build generate-video video_cli.py genvid gemini_video.py video_cli.py
