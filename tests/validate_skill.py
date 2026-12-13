#!/usr/bin/env python3
"""Check a skill folder against the Agent Skills rules: frontmatter fields, name format,
description length, no XML tags, body length, and that every relative link in SKILL.md
points to an existing file.

Usage: python3 tests/validate_skill.py skills/merise-modeling
"""
import os
import re
import sys

RESERVED = ("anthropic", "claude")


def parse_frontmatter(text):
    if not text.startswith("---\n"):
        raise ValueError("SKILL.md must start with a '---' frontmatter line")
    end = text.find("\n---\n", 4)
    if end == -1:
        raise ValueError("frontmatter is not closed by a '---' line")
    fields = {}
    for line in text[4:end].splitlines():
        if not line.strip():
            continue
        m = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
        if not m:
            raise ValueError("unsupported frontmatter line: %r" % line)
        fields[m.group(1)] = m.group(2).strip()
    return fields, text[end + 5:]


def main(folder):
    errors = []
    path = os.path.join(folder, "SKILL.md")
    try:
        text = open(path, encoding="utf-8").read()
    except FileNotFoundError:
        print("FAIL: %s not found" % path)
        return 1
    try:
        fm, body = parse_frontmatter(text)
    except ValueError as exc:
        print("FAIL: %s" % exc)
        return 1
    name, desc = fm.get("name", ""), fm.get("description", "")
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) or len(name) > 64:
        errors.append("name %r must be 1-64 chars of a-z, 0-9 and single hyphens" % name)
    if any(word in name for word in RESERVED):
        errors.append("name contains a reserved word")
    if name != os.path.basename(os.path.normpath(folder)):
        errors.append("name %r differs from folder name" % name)
    if not desc or len(desc) > 1024:
        errors.append("description length %d (must be 1-1024)" % len(desc))
    for key, value in fm.items():
        if re.search(r"<[A-Za-z/][^>]*>", value):
            errors.append("XML tag in frontmatter field %s" % key)
    if re.match(r"(?i)^(i|you)\b", desc):
        errors.append("description should be written in the third person")
    unknown = set(fm) - {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
    if unknown:
        errors.append("unknown frontmatter fields: %s" % ", ".join(sorted(unknown)))
    lines = body.count("\n")
    if lines >= 500:
        errors.append("body has %d lines (keep it under 500)" % lines)
    links = re.findall(r"\]\(([^)#\s]+)\)", body)
    for link in links:
        if re.match(r"^[a-z]+://", link):
            continue
        if not os.path.exists(os.path.join(folder, link)):
            errors.append("broken link: %s" % link)
    for ref in re.findall(r"`((?:scripts|references|assets)/[^`\s]+)`", body):
        if not os.path.exists(os.path.join(folder, ref)):
            errors.append("missing file mentioned in backticks: %s" % ref)
    if errors:
        for e in errors:
            print("FAIL: " + e)
        return 1
    print("OK: name=%s, description=%d chars, body=%d lines, %d links checked" % (name, len(desc), lines, len(links)))
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
