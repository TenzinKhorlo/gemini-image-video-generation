#!/bin/sh
# Runner template for the skill packages. build_skills.sh substitutes __ENTRY__.
#
# Resolves a Python that has google-genai, creating a venv inside the skill on
# first run so the skill works standalone wherever it is installed.
set -e
DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
VENV="$DIR/.venv"

if [ -n "$GEMINI_MEDIA_PYTHON" ] && [ -x "$GEMINI_MEDIA_PYTHON" ]; then
    PY="$GEMINI_MEDIA_PYTHON"
elif [ -x "$VENV/bin/python" ]; then
    PY="$VENV/bin/python"
elif python3 -c 'import google.genai' 2>/dev/null; then
    PY=python3
else
    echo "First run: installing google-genai into $VENV ..." >&2
    if command -v uv >/dev/null 2>&1; then
        uv venv --quiet --python 3.12 "$VENV" >&2 2>/dev/null || uv venv --quiet "$VENV" >&2
        uv pip install --quiet --python "$VENV/bin/python" google-genai >&2
    elif command -v python3 >/dev/null 2>&1; then
        python3 -m venv "$VENV" >&2
        "$VENV/bin/python" -m pip install --quiet --upgrade pip >&2
        "$VENV/bin/python" -m pip install --quiet google-genai >&2
    else
        echo "error: python3 not found. Install Python 3.10+ or set GEMINI_MEDIA_PYTHON." >&2
        exit 1
    fi
    PY="$VENV/bin/python"
fi

exec "$PY" "$DIR/__ENTRY__" "$@"
