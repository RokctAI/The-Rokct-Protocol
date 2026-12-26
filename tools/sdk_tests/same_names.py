#!/usr/bin/env python3
# Copyright (c) 2026 ROKCT INTELLIGENCE (PTY) LTD
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU Affero General Public License as published
# by the Free Software Foundation, version 3.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the
# GNU Affero General Public License for more details.
#
# You should have received a copy of the GNU Affero General Public License
# along with this program. If not, see <https://www.gnu.org/licenses/>.
"""Do two SDKs of one app use the same name for two things?

Dart only minds when a file sees both and says the name. An app's own files are such a place that no SDK's tests ever build:
its main.dart sees every SDK of the app at once. On 21 December 2026 comms_sdk and corporate_sdk both had a `PolicyPage`, and
Polaris and Minilauncher stopped building (agent queue item 312). This reads the code as it stands, so it takes seconds and needs
no Flutter. For each app it looks at the main.dart that the composer will write, and at every file its SDKs bring.

  same_names.py WORK     WORK holds the repos beside each other, as `server.py fetch` leaves them

What it doesn't see: names of packages from outside, and an app's own hand-written files.
"""

import functools
import glob
import json
import os
import re
import sys

PROFILES = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    os.pardir,
    os.pardir,
    "core",
    "utils",
    "flutter",
    "composer",
)
# What the composer copies out of a manifest into main.dart: see update_wiring_imports in sdk_installer_base.py.
WIRED = ("app_routes", "embedded_widgets", "di_hooks", "boot_hooks", "brand_hook")

# Strings go before comments, so that "https://..." is no comment. What stands in ${...} inside a string is code.
NOISE = re.compile(
    r"""r?('''|\"\"\").*?\1|r'[^'\n]*'|r"[^"\n]*"|'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|//[^\n]*|/\*.*?\*/""",
    re.S,
)
DIRECTIVE = re.compile(r"^\s*(import|export)\s+'([^']+)'([^;]*);", re.M)
DECLARED = re.compile(
    r"^(?:@\w+(?:\([^\n]*\))?\s+)*(?:(?:abstract|sealed|base|interface|final|mixin|external)\s+)*"
    r"(?:(?:class|mixin|enum|extension\s+type(?:\s+const)?|extension|typedef)\s+(\w+)"
    r"|(?:late\s+)?(?:const|final|var)\s+(?:[\w.]+(?:<[^=;]*>)?\??\s+)?(\w+)\s*="
    r"|(?:late\s+)?(?:[\w.]+(?:<[^=;(]*>)?\??\s+)(?:get\s+)?(\w+)\s*(?:<[^(]*>)?\s*(?:\(|=>|=|;))",
    re.M,
)
WORDS = {
    "class",
    "if",
    "for",
    "while",
    "switch",
    "return",
    "import",
    "export",
    "part",
    "library",
    "on",
    "with",
    "extends",
    "of",
    "Function",
}


INSIDE = re.compile(r"\$\{([^}]*)\}|\$(\w+)")


def quiet(text):
    """The code without its comments and strings; what stands in a string's ${...} is code and stays."""

    def left(found):
        said = found.group(0)
        return (
            " "
            if said[0] == "/"
            else " '' " + " ".join(a or b for a, b in INSIDE.findall(said))
        )

    return NOISE.sub(left, text)


@functools.lru_cache(None)
def read(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return f.read()
    except OSError:
        return ""


def shown(names, rest):
    for how, listed in re.findall(
        r"\b(show|hide)\s+([\w\s,$]+?)(?=\bshow\b|\bhide\b|$)", rest
    ):
        listed = set(re.findall(r"[\w$]+", listed))
        names = {n: at for n, at in names.items() if (n in listed) == (how == "show")}
    return names


@functools.lru_cache(None)
def declared(path):
    """The names a file makes that others can see."""
    out = set()
    for found in DECLARED.finditer(quiet(read(path))):
        name = next(g for g in found.groups() if g)
        if not name.startswith("_") and name not in WORDS:
            out.add(name)
    return frozenset(out)


class Code:
    """The Dart code of the SDKs: which file `package:x_sdk/...` is, and which names it gives."""

    def __init__(self, roots):
        self.roots = roots  # SDK name -> its dart folder
        self.kept = {}

    def file(self, address, beside=None):
        if address.startswith("package:"):
            package, _, rest = address[len("package:") :].partition("/")
            return (
                os.path.join(self.roots[package], "lib", rest)
                if package in self.roots
                else None
            )
        return (
            None
            if ":" in address or beside is None
            else os.path.normpath(os.path.join(os.path.dirname(beside), address))
        )

    def names(self, path):
        """{name: the file that makes it} for whoever imports path."""
        if path in self.kept:
            return self.kept[path]
        self.kept[path] = {}  # two files that export each other
        out = dict.fromkeys(declared(path), path)
        text = read(path)
        for part in re.findall(r"^\s*part\s+'([^']+)'\s*;", text, re.M):
            out.update(
                dict.fromkeys(
                    declared(
                        os.path.normpath(os.path.join(os.path.dirname(path), part))
                    ),
                    path,
                )
            )
        for what, address, rest in DIRECTIVE.findall(text):
            target = self.file(address, path) if what == "export" else None
            if target:
                for name, at in shown(self.names(target), rest).items():
                    out.setdefault(name, at)
        self.kept[path] = out
        return out

    def clashes(self, text, path=None):
        """[(name, one address, the other)] for the names that text uses and that two of its imports make."""
        seen, twice = {}, {}
        for what, address, rest in DIRECTIVE.findall(text):
            target = (
                self.file(address, path)
                if what == "import" and not re.search(r"\bas\s+\w+", rest)
                else None
            )
            if target:
                for name, at in shown(self.names(target), rest).items():
                    if seen.setdefault(name, (at, address))[0] != at:
                        twice[name] = (seen[name][1], address)
        if not twice:
            return []
        code = quiet(DIRECTIVE.sub("", text))
        used = set(re.findall(r"(?<![\w.$])([A-Za-z]\w*)(?!\w|\s*:(?!:))", code))
        mine = declared(path) if path else set()
        return [(name, *twice[name]) for name in sorted(used & set(twice) - mine)]


def main_file(roots, manifests):
    """The app's main.dart as the composer writes it: base_sdk's, with every SDK imported and every manifest's lines in it."""
    imports, lines = {f"import 'package:{name}/{name}.dart';" for name in roots}, []

    def take(value):
        if isinstance(value, dict):
            for key, inside in value.items():
                if key == "imports":
                    imports.update(line.strip() for line in inside or [])
                elif not key.startswith("_"):
                    take(inside)
        elif isinstance(value, list):
            for inside in value:
                take(inside)
        elif isinstance(value, str):
            lines.append(value)

    for manifest in manifests:
        for key in WIRED:
            take(manifest.get(key))
    return "\n".join(
        [
            *sorted(imports),
            read(os.path.join(roots.get("base_sdk", ""), "templates", "main.dart")),
            *lines,
        ]
    )


def look(work):
    """(apps looked at, {(where, name, one, other): apps})"""
    found, apps = {}, 0
    for profile in sorted(glob.glob(os.path.join(PROFILES, "*.json"))):
        app = os.path.basename(profile)[: -len(".json")]
        roots = {}
        for sdk in json.loads(read(profile)).get("sdks", []):
            folder = os.path.normpath(os.path.join(work, "app", sdk.get("path") or ""))
            if sdk.get("enabled", True) and os.path.isfile(
                os.path.join(folder, "manifest.json")
            ):
                roots[sdk["name"]] = folder
        if not roots:
            continue
        apps += 1
        code = Code(roots)
        manifests = [
            json.loads(read(os.path.join(folder, "manifest.json")))
            for folder in roots.values()
        ]
        for clash in code.clashes(main_file(roots, manifests)):
            found.setdefault(("main.dart", *clash), []).append(app)
        for name, folder in roots.items():
            for part in ("lib", "templates"):
                for path in glob.glob(
                    os.path.join(folder, part, "**", "*.dart"), recursive=True
                ):
                    for clash in code.clashes(read(path), path):
                        found.setdefault(
                            (os.path.relpath(path, work).replace(os.sep, "/"), *clash),
                            [],
                        ).append(app)
    return apps, found


def main():
    apps, found = look(os.path.abspath(sys.argv[1]))
    for (where, name, one, other), used in sorted(found.items()):
        print(
            f"{where}: '{name}' comes from both {one} and {other} (apps: {', '.join(used)})"
        )
    print(f"{apps} apps, {len(found)} names that clash")
    return 1 if found or not apps else 0


if __name__ == "__main__":
    sys.exit(main())
