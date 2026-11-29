# -*- coding: utf-8 -*-
"""提取 index.html 内联 <script> 供 node --check 语法校验"""
import re
from pathlib import Path

html = Path(r"D:\AI-agent\KZQ\pc-remote\static\index.html").read_text(encoding="utf-8")
blocks = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S)
outdir = Path(r"D:\AI-agent\KZQ\pc-remote\tests")
for i, b in enumerate(blocks):
    p = outdir / f"_inline_{i}.js"
    p.write_text(b, encoding="utf-8")
    print(f"block {i}: {len(b)} chars -> {p.name}")
