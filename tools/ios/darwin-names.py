#!/usr/bin/env python3
"""The kernel's own names in hakios-xnu-kernel as this project has them: hakios_board() is darwin_board(),
libhakios-mad.dylib is libdarwin-mad.dylib, /hakios on the small image is /darwin.

    darwin-names.py TREE          every tracked file of the checkout TREE, its contents and its name
    darwin-names.py --text FILE   one file (a patch against the tree as it came), to standard output

prepare.sh runs it on the checkout before darwin-mac.patch, which is written in the new names. It is a script and not a
patch because the names are in some 650 files.

What stays as it is: who wrote it and under which licence (LICENSES, NOTICE.md, the changelog, "the HakiOS authors"), and
the names of other projects and their addresses, which are where their work is found.
"""
import os
import re
import subprocess
import sys

# other projects' names, and the words of a credit
KEEP = re.compile(
    r"https?://[^\s\"'<>)]*"
    r"|git@[^\s\"'<>)]*"
    r"|oosexgang/[A-Za-z0-9._-]+"
    r"|hakios-(?:xnu-kernel|mt6768|sm7325|sm8845|gpu)\b"
    r"|HakiOS authors"
    r"|(?:Copyright|SPDX-FileCopyrightText)[^\n]*",
)
# the longest spelling first; a bare HAKIOS is a script's variable for the tree, and DARWIN is already another's
NAMES = [
    (re.compile(r"(?<![A-Za-z0-9_])HAKIOS(?![A-Za-z0-9_])"), "DARWIN_TREE"),
    (re.compile(r"HAC?KIOS"), "DARWIN"),
    (re.compile(r"Ha(?:c?kiOS|kiOs|c?kios)"), "Darwin"),
    (re.compile(r"hac?kios"), "darwin"),
]
SKIP = ("LICENSES/", "boot/", "Documentation/", ".github/")
SKIP_NAMES = {"LICENSE", "NOTICE", "NOTICE.md", "COPYING", "CHANGELOG.md", "MAINTAINERS", "AUTHORS", "CREDITS"}


def rename(text):
    out, at = [], 0
    for keep in KEEP.finditer(text):
        out.append(_names(text[at:keep.start()]))
        out.append(keep.group(0))
        at = keep.end()
    out.append(_names(text[at:]))
    return "".join(out)


def _names(text):
    for pattern, name in NAMES:
        text = pattern.sub(name, text)
    return text


def skipped(path):
    return path.startswith(SKIP) or os.path.basename(path) in SKIP_NAMES


def tree(root):
    listed = subprocess.run(["git", "-C", root, "ls-files", "-z"], check=True, capture_output=True).stdout
    changed = moved = 0
    for path in listed.decode().split("\0"):
        full = os.path.join(root, path)
        if not path or skipped(path) or os.path.islink(full) or not os.path.isfile(full):
            continue
        with open(full, "rb") as f:
            data = f.read()
        if re.search(rb"hac?kios", data, re.I) and b"\0" not in data[:8192]:
            # (latin-1: every byte is a character and comes back as it was, whatever the file's encoding)
            new = rename(data.decode("latin-1")).encode("latin-1")
            if new != data:
                with open(full, "wb") as f:
                    f.write(new)
                changed += 1
        name = rename(path)
        if name != path:
            target = os.path.join(root, name)
            if os.path.exists(target):
                sys.exit(f"darwin-names: {path}: there is a {name} already")
            os.makedirs(os.path.dirname(target), exist_ok=True)
            subprocess.run(["git", "-C", root, "mv", path, name], check=True)
            moved += 1
    print(f"darwin-names: {changed} files in the new names, {moved} renamed")


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--text":
        with open(sys.argv[2], "rb") as f:
            sys.stdout.buffer.write(rename(f.read().decode("latin-1")).encode("latin-1"))
    elif len(sys.argv) == 2:
        tree(sys.argv[1])
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
