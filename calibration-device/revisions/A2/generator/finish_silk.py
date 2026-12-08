#!/usr/bin/env python3
"""Compatibility entry point for the A2 silk planner; dry-run unless --write."""
from pathlib import Path
import runpy
runpy.run_path(str(Path(__file__).with_name('finish_silk_a2.py')), run_name='__main__')
