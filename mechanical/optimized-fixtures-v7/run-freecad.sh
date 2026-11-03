#!/bin/sh
# Optional headless launcher. A normal FreeCAD Python installation needs no env.
set -eu
export PYTHONDONTWRITEBYTECODE=1
if [ -n "${FREECAD_PYTHON_LIB:-}" ]; then
  export PYTHONPATH="$FREECAD_PYTHON_LIB${PYTHONPATH:+:$PYTHONPATH}"
fi
if [ -n "${FREECAD_SHARED_LIBS:-}" ]; then
  export LD_LIBRARY_PATH="$FREECAD_SHARED_LIBS${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
fi
exec "${FREECAD_PYTHON_BIN:-python3}" -B "$@"
