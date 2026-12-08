"""Build the Thin notebook (Markdown with ```python fences = cells) from the
repo sources, so the notebook on Thin and the files here stay identical:
the loader/scoring module and the baselines become code cells (one per
`# ----` section), followed by the evaluation cells of make_notebook.py.

    python3 make_thin_md.py > eval-thin.md
    thin py new --title "Bird-call localization eval" --md eval-thin.md --python 3.13 --with numpy --with matplotlib
"""
import ast
import re
import sys
from pathlib import Path

from make_notebook import CELLS

HERE = Path(__file__).resolve().parent
MARK = re.compile(r"^# -{20,} (.+)$", re.M)


def module_cells(path: Path, title: str) -> list[str]:
    src = path.read_text()
    doc = ast.get_docstring(ast.parse(src)) or ""
    m = MARK.search(src)
    head, body = src[: m.start()], src[m.start():]
    # Module-level code before the first section (constants), without the docstring and imports.
    tree = ast.parse(head)
    keep = [ast.get_source_segment(head, n) for n in tree.body
            if not isinstance(n, (ast.Import, ast.ImportFrom)) and not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant))]
    out = [f"## {title}\n\n`{path.name}` in the repo (calibration/eval/).\n\n" + doc.replace("\n\n", "\n\n").strip()]
    parts = MARK.split(body)  # ['', name1, code1, name2, code2, ...]
    for i, (name, code_) in enumerate(zip(parts[1::2], parts[2::2])):
        code_ = code_.strip("\n")
        if i == 0 and keep:
            code_ = "\n".join(keep) + "\n\n" + code_
        out.append(f"### {name.strip().capitalize()}\n\n```python\n{code_.rstrip()}\n```")
    return out


def main() -> None:
    blocks = []
    intro = CELLS[0][1]
    blocks.append(intro.split("\n", 1)[1].strip() if intro.startswith("# ") else intro)
    blocks.append("## Setup\n\n```python\n" + "\n".join([
        "import json, math, os, time",
        "from dataclasses import dataclass, field",
        "from itertools import combinations",
        "from pathlib import Path",
        "from types import SimpleNamespace",
        "from typing import Callable, Iterable",
        "",
        "import numpy as np",
        "import matplotlib.pyplot as plt",
    ]) + "\n```")
    blocks += module_cells(HERE / "pacal_dataset.py", "Loader and scoring")
    blocks += module_cells(HERE / "baselines.py", "Baseline models")
    blocks += module_cells(HERE / "label_qa.py", "Label QA")
    blocks.append("```python\n# The evaluation cells below refer to the models as baselines.<name>.\n"
                  "baselines = SimpleNamespace(**BASELINES, BASELINES=BASELINES, estimate_band=estimate_band)\n```")
    blocks.append("## Evaluation")
    for kind, src in CELLS[1:]:
        if kind == "md":
            blocks.append(src)
        else:
            lines = [l for l in src.splitlines() if not l.startswith(("from pacal_dataset import", "import baselines", "from label_qa import"))]
            blocks.append("```python\n" + "\n".join(lines).strip() + "\n```")
    sys.stdout.write("\n\n".join(blocks) + "\n")


if __name__ == "__main__":
    main()
