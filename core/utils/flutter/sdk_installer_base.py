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

import os
import json
import shutil
import hashlib
import re
import subprocess
import sys

# Strict compose mode: every compose_warning() below (a wiring step that could
# not fully apply — missing target file, absent @marker, malformed manifest
# entry, unreadable state) escalates from a printed warning to a hard
# RuntimeError, so CI can refuse a compose whose wiring is silently missing.
# Same env-flag convention as sdk_composer.py's ROKCT_ALLOW_UNPINNED_SDKS.
# Default (unset) keeps the historical warn-and-continue behavior so
# currently-green composes stay green.
COMPOSE_STRICT_ENV = "ROKCT_COMPOSE_STRICT"


def _compose_strict():
    return os.environ.get(COMPOSE_STRICT_ENV, "").lower() in ("1", "true", "yes")


def compose_warning(message):
    """Loudly surface a compose/wiring step that did not fully apply.

    Prints to BOTH stdout (the installer's existing logging stream, so the
    warning lands in the same transcript as every other "[*]"/"[!]" line) and
    stderr (so wrappers that only surface stderr still show it). With
    ROKCT_COMPOSE_STRICT=1/true/yes the warning is escalated to a hard error
    instead, failing the compose with a non-zero exit.
    """
    line = f"  [!] WARNING: {message}"
    print(line)
    if sys.stderr is not sys.stdout:
        print(line, file=sys.stderr)
    if _compose_strict():
        raise RuntimeError(
            f"{COMPOSE_STRICT_ENV} is set: escalating compose warning to error: {message}"
        )


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# install_state.json lives inside .rokct/cache/ (an end_protocol.py
# keep-whitelisted directory) so recorded install/cache hashes survive
# session cleanup and travel with the cached content they describe. The
# legacy root location (.rokct/install_state.json) is migrated on first read.
STATE_FILE = os.path.join(PROJECT_ROOT, ".rokct", "cache", "install_state.json")
LEGACY_STATE_FILE = os.path.join(PROJECT_ROOT, ".rokct", "install_state.json")


def migrate_legacy_state():
    if os.path.exists(LEGACY_STATE_FILE) and not os.path.exists(STATE_FILE):
        try:
            os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
            shutil.move(LEGACY_STATE_FILE, STATE_FILE)
            print(
                "[*] Migrated .rokct/install_state.json -> .rokct/cache/install_state.json"
            )
        except Exception as e:
            print(f"[!] Could not migrate legacy install_state.json: {e}")


ROUTER_FILE = os.path.join(
    PROJECT_ROOT, "lib", "presentation", "routes", "app_router.dart"
)
MAIN_FILE = os.path.join(PROJECT_ROOT, "lib", "main.dart")
DB_FILE = os.path.join(
    PROJECT_ROOT,
    ".rokct",
    "cache",
    "base",
    "lib",
    "src",
    "database",
    "app_database.dart",
)
TRKEYS_FILE = os.path.join(
    PROJECT_ROOT, ".rokct", "cache", "base", "lib", "src", "services", "tr_keys.dart"
)
ASSETKEYS_FILE = os.path.join(
    PROJECT_ROOT, ".rokct", "cache", "base", "lib", "src", "services", "app_assets.dart"
)
CONSTANTS_FILE = os.path.join(
    PROJECT_ROOT,
    ".rokct",
    "cache",
    "base",
    "lib",
    "src",
    "constants",
    "app_constants.dart",
)
INJECTED_DB_DIR = os.path.join(
    PROJECT_ROOT, ".rokct", "cache", "base", "lib", "src", "database", "injected"
)
ONBOARDING_ROUTES_FILE = os.path.join(
    PROJECT_ROOT, "lib", "presentation", "routes", "onboarding_route_pages.dart"
)
REGISTRATION_STEPS_FILE = os.path.join(
    PROJECT_ROOT, "lib", "presentation", "routes", "registration_step_pages.dart"
)
SESSION_POLICY_FILE = os.path.join(
    PROJECT_ROOT, "lib", "presentation", "routes", "auth_session_policy.dart"
)

# File extensions treated as text during template installs: the installer
# reads these, substitutes the literal `${package}` token with the host's
# composer.json package_name, and writes the result (everything else is
# byte-copied). `.rc`/`.cpp`/`.h` are included so native desktop runner
# scaffolding (windows/runner/Runner.rc, main.cpp) can carry the app name as
# `${package}` in shared templates instead of per-app pre-named copies. The
# substitution is an exact-token literal replace — CMake-style `${VAR}`
# expansions in template sources (e.g. `${BINARY_NAME}`, `${plugin}`) are
# untouched, and an org-wide scan of every SDK's templates found no
# .rc/.cpp/.h file containing any other `${...}` sequence.
TEXT_SUBSTITUTION_EXTENSIONS = (
    ".dart",
    ".yaml",
    ".json",
    ".txt",
    ".md",
    ".gradle",
    ".properties",
    ".rc",
    ".cpp",
    ".h",
)


def file_hash(path):
    if not os.path.exists(path):
        return None
    hasher = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(8192):
            hasher.update(chunk)
    return hasher.hexdigest()


def resolve_app_type():
    """Reads this host app's own flavor marker (e.g. 'customer', 'driver',
    'manager') from .rokct/config/app_type - a plain one-line text
    file checked into each host app's own repo (distinct from
    production.env, which is shared across all flavors and lists every
    flavor's package name at once, so it can't self-identify which one a
    given repo is). Lives under .rokct/config/ specifically because
    end_protocol.py's cleanup deletes anything loose at .rokct/'s own root
    that isn't a recognized canonical template - config/ is one of its
    explicitly protected directory names.
    Returns None if the file doesn't exist - manifests with no matching
    app_type block behave exactly as before (nothing filtered)."""
    path = os.path.join(PROJECT_ROOT, ".rokct", "config", "app_type")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            value = f.read().strip().lower()
            return value or None
    return None


EXTRA_ROLES_ENV = "ROKCT_EXTRA_ROLES"


def resolve_app_roles():
    """This host's roles for the SDK being installed: its own marker
    (resolve_app_type()) first, then the extra roles the shell's composer.json
    asked for on this SDK ("roles": [...]), handed over by sdk_composer.py in
    ROKCT_EXTRA_ROLES (comma separated). Without extras this is just
    [marker], or [] when there is no marker, exactly as before."""
    roles = []
    primary = resolve_app_type()
    if primary:
        roles.append(primary)
    for part in os.environ.get(EXTRA_ROLES_ENV, "").split(","):
        role = part.strip().lower()
        if role and role not in roles:
            roles.append(role)
    return roles


BRAND_ENV = "ROKCT_BRAND"


def resolve_brand():
    """The business this app is being built for, or None for the app as it
    stands. One app serves many businesses (Ray 2027-01-01: "These apps are
    made for single and multi vendors"): a client build of it carries the
    business's own name, icon and colours. Said by ROKCT_BRAND, which the
    release lane sets from the branch build_<client>."""
    return re.sub(r"[^a-z0-9]", "", os.environ.get(BRAND_ENV, "").lower()) or None


def brand_block(manifest):
    """The manifest's `brands` block for this build's brand, or {}. It has the
    keys of an app_type flavor block and wins over all of them. What it
    installs replaces what the shell keeps itself (the app's own icon)."""
    brand = resolve_brand()
    block = (manifest.get("brands") or {}).get(brand) if brand else None
    if not isinstance(block, dict):
        return {}
    installs = [
        dict(e, replaces=True) for e in block.get("installs", []) if isinstance(e, dict)
    ]
    return dict(block, installs=installs)


def _merge_flavor_values(base, extra):
    """Merge one flavor key's value over another: lists are concatenated
    without exact duplicates, dicts merged key by key (nested dicts too, so
    `constants.overrides` of two roles combine), anything else replaced by
    `extra`."""
    if isinstance(base, list) and isinstance(extra, list):
        return base + [v for v in extra if v not in base]
    if isinstance(base, dict) and isinstance(extra, dict):
        merged = dict(base)
        for key, value in extra.items():
            merged[key] = (
                _merge_flavor_values(merged[key], value) if key in merged else value
            )
        return merged
    return extra


def merged_flavor_block(manifest):
    """The manifest's `app_type` flavor blocks for every role of this host,
    merged into one block. Extra roles go first and the marker's own role
    last, so the marker wins where a key cannot be combined (same rule as a
    flavor block winning over the top level). See _merge_flavor_values for
    how each kind of value combines."""
    roles = resolve_app_roles()
    declared = manifest.get("app_type") or {}
    merged = {}
    for role in roles[1:] + roles[:1]:
        block = declared.get(role)
        if not isinstance(block, dict):
            continue
        merged = _merge_flavor_values(merged, block)
    return _merge_flavor_values(merged, brand_block(manifest))


def install_entry_applies(entry, app_type):
    """Whether one manifest `installs` entry applies to this host app.

    An entry may carry an optional "app_types" list naming the app types
    (the .rokct/config/app_type persona: customer, driver, manager, ...)
    it installs into, e.g. demo fixtures that only marketplace apps use:

        {"from": "templates/assets/demo/products",
         "to": "assets/demo/products",
         "app_types": ["customer", "driver", "manager"]}

    An entry without the key applies everywhere, exactly as before. A
    scoped entry is skipped in every other app, and in a host that has no
    app_type marker at all. Unlike an "app_type" flavor block, scoping one
    entry does not declare those personas for the SDK, so it does not
    change which lib/src/<role>/ folders sdk_composer.py strips.

    Composers older than this key ignore it and install the entry
    everywhere - the same behaviour as before the key existed."""
    scope = entry.get("app_types") if isinstance(entry, dict) else None
    if scope is None:
        return True
    if isinstance(scope, str):
        scope = [scope]
    wanted = {str(s).strip().lower() for s in scope if str(s).strip()}
    if isinstance(app_type, str):
        have = {app_type}
    else:
        have = set(app_type or [])
    return bool(have & wanted)


def _under_install_dest(path, to_rel):
    """True when host-relative `path` (file or directory, trailing slash
    allowed) is `to_rel` itself or lies inside it."""
    p = path.replace("\\", "/").strip().rstrip("/")
    t = to_rel.replace("\\", "/").strip().rstrip("/")
    return bool(t) and (p == t or p.startswith(t + "/"))


def _render_template_text(file_src, file_dest, sdk_name):
    """The text an install writes for one TEXT_SUBSTITUTION_EXTENSIONS
    template: ${package} substituted and, for .dart files, the generated-
    template banner placed above the first import/export/part line."""
    with open(file_src, "r", encoding="utf-8", errors="ignore") as fs:
        content = fs.read()
        content = content.replace("${package}", get_project_package_name())

    # Prepend developer warning banner for dart files above first import/export/part
    if file_dest.endswith(".dart"):
        banner = f"""// ==========================================
// [GENERATED TEMPLATE FILE]
// This file was installed from: {sdk_name}
// Feel free to modify and customize this code.
// Note: If you edit this file, the SDK installer will detect your changes
// and automatically skip overwriting it during future upgrades.
// ==========================================

"""
        lines = content.splitlines(keepends=True)
        insert_idx = 0
        for idx, line in enumerate(lines):
            trimmed = line.strip()
            if (
                trimmed.startswith("import ")
                or trimmed.startswith("export ")
                or trimmed.startswith("part ")
                or trimmed.startswith("part '")
                or trimmed.startswith('part "')
            ):
                insert_idx = idx
                break
        lines.insert(insert_idx, banner)
        content = "".join(lines)
    return content


# Where the SDKs' manifests put their Android Kotlin files. The release build
# moves this folder to the app's own package, except in an app that already has
# a folder of its own there (Radio): it then builds only that folder, and the
# SDKs' files were left out of the app without a word.
SDK_KOTLIN_PACKAGE = "com.app.demo"
_KOTLIN_ROOT = "android/app/src/main/kotlin/"
_kotlin_package = None


def app_kotlin_package():
    """The package the SDKs' Kotlin files get in this app: what the app asks
    for as "kotlin_package" in .rokct/config/own_files.json, or the SDKs' own."""
    global _kotlin_package
    if _kotlin_package is None:
        _kotlin_package = SDK_KOTLIN_PACKAGE
        path = os.path.join(PROJECT_ROOT, ".rokct", "config", "own_files.json")
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    asked = json.load(f).get("kotlin_package")
            except (OSError, ValueError, AttributeError):
                asked = None  # check_host_copies() stops the compose on a broken list
            if asked is not None:
                if not re.fullmatch(r"[a-z_]\w*(\.[a-z_]\w*)+", str(asked)):
                    raise SystemExit(
                        f"[!] Compose FAILED: kotlin_package {asked!r} in own_files.json is not an Android package"
                    )
                _kotlin_package = asked
    return _kotlin_package


def _to_app_package(rel):
    """`rel` (forward slashes), with the SDKs' Kotlin folder turned into the app's."""
    home = _KOTLIN_ROOT + SDK_KOTLIN_PACKAGE.replace(".", "/")
    if rel == home or rel.startswith(home + "/"):
        return _KOTLIN_ROOT + app_kotlin_package().replace(".", "/") + rel[len(home) :]
    return rel


def _install_bytes(file_src, file_dest, sdk_name):
    """What an install writes for one template, line endings as in the SDK."""
    if file_dest.endswith(TEXT_SUBSTITUTION_EXTENSIONS):
        return _render_template_text(file_src, file_dest, sdk_name).encode("utf-8")
    with open(file_src, "rb") as f:
        content = f.read()
    if file_dest.endswith(".kt") and app_kotlin_package() != SDK_KOTLIN_PACKAGE:
        content = re.sub(
            rb"^package " + re.escape(SDK_KOTLIN_PACKAGE).encode() + rb"(?=[\s.])",
            b"package " + app_kotlin_package().encode(),
            content,
            count=1,
            flags=re.M,
        )
    return content


def _is_unmodified_install_copy(file_src, file_dest, sdk_name, recorded_hash):
    """True when the host file at file_dest is verifiably this SDK's own
    untouched install output of file_src: its hash matches the one the
    installer recorded, or its bytes equal what installing file_src would
    write now. Anything else is treated as host work."""
    current_hash = file_hash(file_dest)
    if current_hash is None:
        return False
    if recorded_hash is not None and recorded_hash == current_hash:
        return True
    if file_dest.endswith(TEXT_SUBSTITUTION_EXTENSIONS):
        text = _render_template_text(file_src, file_dest, sdk_name)
        # Installs write text mode, so a Windows copy carries CRLF endings.
        candidates = {text, text.replace("\n", os.linesep)}
        return any(
            hashlib.sha256(c.encode("utf-8")).hexdigest() == current_hash
            for c in candidates
        )
    wanted = _install_bytes(file_src, file_dest, sdk_name)
    return hashlib.sha256(wanted).hexdigest() == current_hash


# The folders of an app shell that hold copies of the SDKs' native files. The
# installer never overwrites a file that is already in the shell, so an SDK's
# fix to one of these reaches the app only when somebody copies it over.
NATIVE_COPY_DIRS = ("android/", "ios/", "linux/", "macos/", "windows/")


def _template_hash_if_different(file_src, file_dest, rel_dest, sdk_name):
    """For a native file the shell keeps its own copy of: the hash of what the
    SDK would install now, or None when the copy is the same (or the file is
    not a native one). Line endings are ignored, since a Windows checkout
    turns them round. sdk_composer.py's check_host_copies() reads the answer
    from the install state."""
    if not rel_dest.startswith(NATIVE_COPY_DIRS):
        return None
    wanted = _install_bytes(file_src, file_dest, sdk_name)
    with open(file_dest, "rb") as f:
        current = f.read()
    wanted = wanted.replace(b"\r\n", b"\n")
    if wanted == current.replace(b"\r\n", b"\n"):
        return None
    return hashlib.sha256(wanted).hexdigest()


def _expand_install_entry(sdk_path, from_rel, to_rel):
    """(abs_src, abs_dest, rel_dest) for every file one installs entry
    copies - directory entries expanded file by file."""
    src_path = os.path.join(sdk_path, from_rel)
    dest_path = os.path.join(PROJECT_ROOT, to_rel)
    files = []
    if os.path.isdir(src_path):
        for root, _, filenames in os.walk(src_path):
            for filename in filenames:
                abs_src = os.path.join(root, filename)
                rel_to_src = os.path.relpath(abs_src, src_path)
                abs_dest = os.path.join(dest_path, rel_to_src)
                rel_dest = os.path.relpath(abs_dest, PROJECT_ROOT).replace("\\", "/")
                files.append((abs_src, rel_dest))
    elif os.path.exists(src_path):
        files.append((src_path, to_rel.replace("\\", "/")))
    placed = []
    for abs_src, rel_dest in files:
        rel_dest = _to_app_package(rel_dest)
        placed.append((abs_src, os.path.join(PROJECT_ROOT, rel_dest), rel_dest))
    return placed


def _prune_empty_dirs(start_dir):
    """Remove start_dir and its now-empty parents, never PROJECT_ROOT."""
    root = os.path.abspath(PROJECT_ROOT)
    d = os.path.abspath(start_dir)
    while d != root and d.startswith(root + os.sep):
        try:
            if os.listdir(d):
                return
            os.rmdir(d)
        except OSError:
            return
        d = os.path.dirname(d)


def retract_gated_installs(
    sdk_name, sdk_path, gated_entries, active_targets, package_state, state
):
    """Remove what a scoped installs entry (see install_entry_applies) put
    into an app it no longer applies to - e.g. demo fixtures an earlier
    compose copied into a non-marketplace app before the entry was scoped.

    Only this SDK's unmodified copies go (_is_unmodified_install_copy);
    a developer-modified copy, a path an applying entry still installs,
    a path the home SDK owns and a path another SDK recorded are all kept.
    Returns the number of files removed."""
    removed = 0
    home_sdk_name = resolve_home_sdk()
    home_owned = (
        set() if sdk_name == home_sdk_name else home_sdk_owned_files(home_sdk_name)
    )
    files_state = package_state.setdefault("files", {})
    for entry in gated_entries:
        from_rel = entry.get("from")
        to_rel = entry.get("to")
        if not from_rel or not to_rel:
            continue
        for file_src, file_dest, rel_dest in _expand_install_entry(
            sdk_path, from_rel, to_rel
        ):
            if rel_dest in active_targets or rel_dest in home_owned:
                continue
            if not os.path.exists(file_dest):
                files_state.pop(rel_dest, None)
                continue
            other_owner = any(
                rel_dest in (other.get("files") or {})
                for name, other in (state.get("packages") or {}).items()
                if name != sdk_name
            )
            if other_owner:
                continue
            if not _is_unmodified_install_copy(
                file_src, file_dest, sdk_name, files_state.get(rel_dest)
            ):
                print(
                    f"  [!] WARNING: {rel_dest} is scoped out of app_type "
                    f"'{resolve_app_type()}' by {sdk_name}'s manifest but was "
                    f"modified locally; keeping it."
                )
                continue
            os.remove(file_dest)
            files_state.pop(rel_dest, None)
            _prune_empty_dirs(os.path.dirname(file_dest))
            removed += 1
            print(
                f"  [-] RETRACT: {rel_dest} (not installed in app_type '{resolve_app_type()}')"
            )
    return removed


# Per-process memo for resolve_home_sdk(): the answer cannot change while
# one installer runs, and load_state() (which consults it) is called by every
# update_* pass, so re-reading composer.json and every cached manifest each
# time is pure waste.
_HOME_SDK_UNSET = object()
_HOME_SDK = _HOME_SDK_UNSET
# rel_dest paths the home SDK's manifest installs, keyed by home SDK name.
_HOME_OWNED_FILES = {}


def _read_composer_sdks():
    """Enabled sdks[] entries of the host's composer.json (the composer
    profile the shell was composed from), in compose order. [] when the
    file is absent or unreadable."""
    composer_path = os.path.join(PROJECT_ROOT, "composer.json")
    if not os.path.exists(composer_path):
        return []
    try:
        with open(composer_path, "r", encoding="utf-8-sig") as f:
            config = json.load(f)
    except Exception as e:
        compose_warning(
            f"unreadable composer.json {composer_path} ({e}); it cannot be "
            f"used to resolve the home SDK"
        )
        return []
    return [
        s
        for s in config.get("sdks", []) or []
        if isinstance(s, dict) and s.get("name") and s.get("enabled", True)
    ]


def _read_manifest(sdk_name):
    """This SDK's manifest.json (resolved like the installer resolves the
    SDK itself: pub package config, sdk/, then .rokct/cache/), or None."""
    sdk_path = resolve_sdk_path(sdk_name)
    if not sdk_path:
        return None
    manifest_path = os.path.join(sdk_path, "manifest.json")
    if not os.path.exists(manifest_path):
        return None
    try:
        with open(manifest_path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception as e:
        compose_warning(
            f"unreadable manifest {manifest_path} for SDK {sdk_name} "
            f"({e}); it cannot be considered as the home SDK"
        )
        return None


def resolve_home_sdk():
    """Name of the SDK that owns this app's home (entry widget, home pages,
    shared assets it ships): the one sdks[] entry flagged "home_sdk": true
    in the host's composer.json.

    The flag used to be inert. This resolver only scanned PROJECT_ROOT/sdk/
    - a monorepo-development layout the composer never populates (it
    extracts every SDK under .rokct/cache/) - so on every composed shell it
    fell through to "core_sdk", and which SDK's home actually landed was
    decided by compose order alone: install_sdk_files_and_routes() lets the
    FIRST installer that writes a path keep it. driver.json lists two SDKs
    whose manifests both say home_sdk (delivery_sdk, merchants_sdk) and both
    install templates/assets -> assets; only delivery_sdk carries the
    composer flag, and it won that collision purely because it happened to
    be listed first - reordering the list would silently have swapped the
    winner, and base_sdk (listed first everywhere, never the home) beats the
    flagged home on every path both install.

    Resolution order:
      1. composer.json sdks[] entry with "home_sdk": true (the profile is
         authoritative - it is where the flag is set per app);
      2. otherwise the composer.json entries whose own manifest.json says
         "home_sdk": true (first in compose order; a loud warning if several
         claim it, since that is exactly the ambiguity the flag exists to
         settle);
      3. otherwise the legacy sdk/<name>/manifest.json scan, unchanged;
      4. otherwise "core_sdk", unchanged - a shell with no home_sdk anywhere
         behaves exactly as before.
    """
    global _HOME_SDK
    if _HOME_SDK is not _HOME_SDK_UNSET:
        return _HOME_SDK
    _HOME_SDK = _resolve_home_sdk_uncached()
    return _HOME_SDK


def _resolve_home_sdk_uncached():
    composer_sdks = _read_composer_sdks()
    for entry in composer_sdks:
        if entry.get("home_sdk") is True:
            return entry["name"]

    claimants = []
    for entry in composer_sdks:
        manifest = _read_manifest(entry["name"])
        if manifest and manifest.get("home_sdk") is True:
            claimants.append(entry["name"])
    if claimants:
        if len(claimants) > 1:
            compose_warning(
                f"{len(claimants)} composed SDKs declare home_sdk in their "
                f"manifests ({', '.join(claimants)}) and composer.json flags "
                f"none of them; using {claimants[0]} (first in compose order). "
                f'Set "home_sdk": true on the intended sdks[] entry.'
            )
        return claimants[0]

    sdk_root = os.path.join(PROJECT_ROOT, "sdk")
    if os.path.isdir(sdk_root):
        for sdk_name in os.listdir(sdk_root):
            manifest_path = os.path.join(sdk_root, sdk_name, "manifest.json")
            if os.path.exists(manifest_path):
                try:
                    with open(manifest_path, "r", encoding="utf-8-sig") as f:
                        manifest = json.load(f)
                        if manifest.get("home_sdk") is True:
                            return sdk_name
                except Exception as e:
                    compose_warning(
                        f"unreadable manifest {manifest_path} for SDK {sdk_name} "
                        f"({e}); it cannot be considered as the home SDK"
                    )
    return "core_sdk"


def _manifest_install_targets(manifest, sdk_path):
    """Every host-relative file path the given manifest's installs (top
    level plus this host's app_type flavor block) would write, with
    directory entries expanded exactly as install_sdk_files_and_routes()
    expands them."""
    current_app_type = resolve_app_roles()
    flavor_block = merged_flavor_block(manifest)
    targets = set()
    for entry in manifest.get("installs", []) + flavor_block.get("installs", []):
        if not install_entry_applies(entry, current_app_type):
            continue
        from_rel = entry.get("from") if isinstance(entry, dict) else None
        to_rel = entry.get("to") if isinstance(entry, dict) else None
        if not from_rel or not to_rel:
            continue
        for _, _, rel_dest in _expand_install_entry(sdk_path, from_rel, to_rel):
            targets.add(rel_dest)
    return targets


def home_sdk_owned_files(home_sdk_name):
    """Host-relative paths the home SDK installs - the files it owns. Other
    SDKs never write these, whatever the compose order; an empty set when
    the home SDK cannot be resolved (nothing is protected, as before)."""
    if home_sdk_name not in _HOME_OWNED_FILES:
        owned = set()
        sdk_path = resolve_sdk_path(home_sdk_name) if home_sdk_name else None
        if sdk_path:
            manifest = _read_manifest(home_sdk_name)
            if manifest:
                owned = _manifest_install_targets(manifest, sdk_path)
        _HOME_OWNED_FILES[home_sdk_name] = owned
    return _HOME_OWNED_FILES[home_sdk_name]


def _installed_file_owner(state, rel_dest, current_hash, exclude):
    """Name of the OTHER installed SDK whose recorded hash for rel_dest
    matches the file's current content - i.e. the file is verifiably that
    SDK's untouched install output, not host work - or None."""
    for other_name, other_state in (state.get("packages") or {}).items():
        if other_name == exclude:
            continue
        recorded = (other_state.get("files") or {}).get(rel_dest)
        if recorded is not None and recorded == current_hash:
            return other_name
    return None


# Set when this run scaffolded the app itself via `flutter create`. Those files
# are OURS, not the host's, even though the installer has no recorded hash for
# them - see the guard in install_sdk_files_and_routes.
FRESH_SCAFFOLD = False


def initialize_flutter_project():
    # If pubspec.yaml exists, we assume the project is already initialized
    pubspec_path = os.path.join(PROJECT_ROOT, "pubspec.yaml")
    if os.path.exists(pubspec_path):
        return

    package_name = get_project_package_name()
    print(f"[*] Project not initialized. Running 'flutter create' as {package_name}...")
    # Validate the package name before it is interpolated into a shell string.
    # Dart package names are lowercase snake_case identifiers, so a strict
    # identifier regex both matches every legitimate name and neutralizes shell
    # metacharacters (the command is run with shell=True below so `flutter` on
    # Windows resolves the flutter.bat shim).
    if not re.match(r"^[a-z][a-z0-9_]*$", package_name):
        print(
            f"[-] Critical Error: invalid package name '{package_name}'. "
            f"Expected a lowercase snake_case Dart package name; refusing to run 'flutter create'."
        )
        return
    try:
        # Run flutter create in the current directory. Pass the command as a
        # STRING with shell=True, not a list: a list argv with shell=True
        # silently drops every argument on POSIX (subprocess runs
        # `sh -c "flutter"`, so `create --project-name ... .` is lost),
        # scaffolding nothing while reporting success. A string command runs
        # correctly on POSIX and Windows alike.
        # --project-name ensures the internal package name is correct
        subprocess.run(
            f"flutter create --project-name {package_name} .", check=True, shell=True
        )
        global FRESH_SCAFFOLD
        FRESH_SCAFFOLD = True
    except subprocess.CalledProcessError as e:
        print(f"[-] Critical Error: 'flutter create' failed: {e}")
    except FileNotFoundError:
        print(
            "[-] Critical Error: 'flutter' command not found. Please ensure Flutter is installed and in your PATH."
        )


# Artwork a shell brands by hand: launcher icons, web icons and favicon, iOS
# app icon set, splash and logo images, the native-splash config. Bootstrap
# writes the home SDK's baseline over the app, and for these paths a file that
# already exists and differs from the baseline is the app's own branding, so
# it is kept (each app gets its own branding). Matched on the destination
# path relative to the project root, with forward slashes.
ARTWORK_PREFIXES = (
    "android/app/src/main/res/mipmap",
    "android/app/src/main/res/drawable",
    "ios/Runner/Assets.xcassets/AppIcon.appiconset/",
    "ios/Runner/Assets.xcassets/LaunchImage.imageset/",
    "macos/Runner/Assets.xcassets/AppIcon.appiconset/",
    "web/icons/",
    "web/favicon",
    "assets/images/",
    "flutter_native_splash.yaml",
)


def _is_artwork(rel_dest):
    rel = rel_dest.replace("\\", "/").lstrip("./")
    return rel.startswith(ARTWORK_PREFIXES)


def _keep_hand_updated_artwork(state, src_path, dest_path):
    """True when dest_path is artwork this compose did not write itself: it
    exists and its content is not the hash bootstrap recorded when it wrote
    it (no record at all counts as not ours). A file already equal to the
    baseline is not a conflict. A fresh `flutter create` scaffold is not hand
    work: its defaults are replaced as before."""
    if FRESH_SCAFFOLD or not os.path.isfile(dest_path):
        return False
    rel = os.path.relpath(dest_path, PROJECT_ROOT).replace("\\", "/")
    if not _is_artwork(rel):
        return False
    current = file_hash(dest_path)
    if current == file_hash(src_path):
        return False
    return current != state.get("bootstrap_artwork", {}).get(rel)


def _record_bootstrap_artwork(state, dest_path):
    """Remember the hash of an artwork file bootstrap just wrote, so a later
    run can tell its own file from one the app changed."""
    rel = os.path.relpath(dest_path, PROJECT_ROOT).replace("\\", "/")
    if _is_artwork(rel):
        state.setdefault("bootstrap_artwork", {})[rel] = file_hash(dest_path)


def bootstrap_home_sdk_if_missing(state):
    # We bootstrap if the project was just created (default files) or is completely empty
    # We check for a specific marker or just always run it if we are in bootstrap mode.
    # To avoid infinite loops, we'll check if we've already bootstrapped this version.

    home_sdk_name = resolve_home_sdk()
    home_sdk_path = os.path.join(PROJECT_ROOT, "sdk", home_sdk_name)
    manifest_path = os.path.join(home_sdk_path, "manifest.json")

    if not os.path.exists(manifest_path):
        return

    # We use a flag or check if the default flutter create main.dart is still there
    # For simplicity, we'll run bootstrap if we are missing our specialized files.
    # A better way is to check if we've recorded a successful bootstrap in state.
    if state.get("bootstrapped_home_sdk") == home_sdk_name:
        return

    print(f"[*] Bootstrapping baseline files from {home_sdk_name} templates...")
    with open(manifest_path, "r", encoding="utf-8-sig") as f:
        manifest = json.load(f)
    for entry in manifest.get("installs", []):
        from_rel = entry.get("from")
        to_rel = entry.get("to")
        if not from_rel or not to_rel:
            compose_warning(
                f"compose skipped: malformed installs entry in {home_sdk_name}'s "
                f"manifest (from={from_rel!r}, to={to_rel!r}); bootstrap file NOT installed"
            )
            continue
        src_path = os.path.join(home_sdk_path, from_rel)
        dest_path = os.path.join(PROJECT_ROOT, to_rel)
        if not os.path.exists(src_path):
            compose_warning(
                f"compose skipped: bootstrap template source {from_rel} missing "
                f"for SDK {home_sdk_name}; {to_rel} NOT installed"
            )
            continue
        if os.path.exists(src_path):
            if os.path.isdir(src_path):
                if _is_artwork(os.path.relpath(dest_path, PROJECT_ROOT)):
                    # Merge file by file: wiping the directory would delete
                    # the app's own branding along with the baseline's.
                    for root, _dirs, files in os.walk(src_path):
                        for name in files:
                            f_src = os.path.join(root, name)
                            f_dest = os.path.join(
                                dest_path, os.path.relpath(f_src, src_path)
                            )
                            if _keep_hand_updated_artwork(state, f_src, f_dest):
                                print(
                                    f"  [i] KEEP: {os.path.relpath(f_dest, PROJECT_ROOT)} was updated by hand; baseline artwork not applied."
                                )
                                continue
                            os.makedirs(os.path.dirname(f_dest), exist_ok=True)
                            shutil.copy2(f_src, f_dest)
                            _record_bootstrap_artwork(state, f_dest)
                    continue
                if os.path.exists(dest_path):
                    shutil.rmtree(dest_path)
                shutil.copytree(src_path, dest_path)
            else:
                if _keep_hand_updated_artwork(state, src_path, dest_path):
                    print(
                        f"  [i] KEEP: {to_rel} was updated by hand; baseline artwork not applied."
                    )
                    continue
                os.makedirs(os.path.dirname(dest_path), exist_ok=True)
                if src_path.endswith(TEXT_SUBSTITUTION_EXTENSIONS):
                    with open(src_path, "r", encoding="utf-8", errors="ignore") as fs:
                        content = fs.read()
                    content = content.replace("${package}", get_project_package_name())
                    with open(dest_path, "w", encoding="utf-8") as fd:
                        fd.write(content)
                else:
                    shutil.copy2(src_path, dest_path)
                _record_bootstrap_artwork(state, dest_path)

    # Mark as bootstrapped
    state["bootstrapped_home_sdk"] = home_sdk_name
    save_state(state)


def load_state():
    # 1. Initialize basic flutter structure if missing
    initialize_flutter_project()

    # 2. Overlay Home SDK templates
    migrate_legacy_state()
    state = {"packages": {}}
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                state = json.load(f)
        except Exception as e:
            compose_warning(
                f"unreadable install state {STATE_FILE} ({e}); compose is "
                f"proceeding from an EMPTY state - previously recorded SDK "
                f"wiring and file hashes are being ignored"
            )

    bootstrap_home_sdk_if_missing(state)

    return state


def save_state(state):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def get_host_routes():
    """Host-composition routes (ADR-005): pages that live in the host's own
    composition files (lib/presentation/routes/*_route_pages.dart)
    rather than inside any SDK's lib/ — typically because they import
    another SDK directly (cross-SDK composition), which ADR-005 forbids
    inside a single SDK's own lib/. No SDK manifest can declare these, and
    update_router_table() owns the whole @generated-routes block, so any
    host route not declared somewhere is silently dropped on every recompose
    (this repeatedly broke apps whose onboarding entry is host-composed —
    the app hangs on splash with no route for AppRoutes.replaceLoginRoute to
    reach).

    Declared as DATA in the consuming app's own composer.json
    ("host_routes"), not hardcoded in this shared script — this file is
    canonical/fetched by every app; only each app's own composer.json
    should differ. An app with no host-composed routes just omits the key.
    """
    composer_json_path = os.path.join(PROJECT_ROOT, "composer.json")
    if not os.path.exists(composer_json_path):
        return []
    try:
        with open(composer_json_path, "r", encoding="utf-8-sig") as f:
            config = json.load(f)
        return config.get("host_routes", [])
    except Exception as e:
        compose_warning(
            f"unreadable composer.json {composer_json_path} ({e}); "
            f"host_routes NOT applied"
        )
        return []


# --- App-owned custom/ folder -------------------------------------------------
# lib/ is generated by compose and untracked. App-specific code lives in a
# tracked custom/ folder at the app root instead. Compose mirrors it to
# lib/custom/ (so package: imports and auto_route codegen see it) and wires it
# in through fixed hooks:
#   custom/routes.dart  -> `final List<AutoRoute> customRoutes` spread into
#                          the router's @generated-routes block
#   custom/theme.dart   -> `void applyCustomTheme()` called in main()'s
#                          @generated-brandhook block, after any SDK brand hook
#   composer.json "page_overrides": {"LoginRoute": "CustomLoginRoute"} swaps
#                          the page of the SDK/host route using LoginRoute.page
# With no custom/ folder and no page_overrides nothing changes.
CUSTOM_DIRNAME = "custom"
CUSTOM_MIRROR_MARKER = ".rokct_custom_mirror"
CUSTOM_ROUTES_IMPORT_ALIAS = "custom_routes"
CUSTOM_THEME_IMPORT_ALIAS = "custom_theme"


def custom_dir():
    return os.path.join(PROJECT_ROOT, CUSTOM_DIRNAME)


def has_custom_file(name):
    return os.path.isfile(os.path.join(custom_dir(), name))


def sync_custom_dir():
    """Mirror <app>/custom/ into lib/custom/, replacing the previous mirror.
    When custom/ is gone, a previous mirror (recognised by its marker file)
    is removed; a lib/custom/ compose did not create is never touched."""
    src = custom_dir()
    dest = os.path.join(PROJECT_ROOT, "lib", CUSTOM_DIRNAME)
    is_mirror = os.path.isfile(os.path.join(dest, CUSTOM_MIRROR_MARKER))
    if not os.path.isdir(src):
        if is_mirror:
            shutil.rmtree(dest)
            print("[*] custom/ removed - dropped its lib/custom/ mirror")
        return
    if os.path.exists(dest) and not is_mirror:
        compose_warning(
            f"lib/{CUSTOM_DIRNAME}/ exists but was not created by compose; "
            f"custom/ NOT mirrored over it"
        )
        return
    if os.path.exists(dest):
        shutil.rmtree(dest)
    shutil.copytree(src, dest)
    with open(os.path.join(dest, CUSTOM_MIRROR_MARKER), "w", encoding="utf-8") as f:
        f.write("Generated by compose from custom/. Edit custom/, not this copy.\n")
    print("[*] Mirrored custom/ into lib/custom/")


def get_page_overrides():
    """composer.json "page_overrides": {"<SDK route class>": "<custom route
    class>"}; either side may carry the ".page" suffix. Returns {} if unset."""
    composer_json_path = os.path.join(PROJECT_ROOT, "composer.json")
    if not os.path.exists(composer_json_path):
        return {}
    try:
        with open(composer_json_path, "r", encoding="utf-8-sig") as f:
            raw = json.load(f).get("page_overrides", {}) or {}
    except Exception as e:
        compose_warning(
            f"unreadable composer.json {composer_json_path} ({e}); "
            f"page_overrides NOT applied"
        )
        return {}
    if not isinstance(raw, dict):
        compose_warning("composer.json page_overrides is not an object; NOT applied")
        return {}

    def bare(v):
        v = str(v).strip()
        return v[: -len(".page")] if v.endswith(".page") else v

    return {bare(k): bare(v) for k, v in raw.items() if str(v).strip()}


def apply_page_override(page, overrides, used):
    """page is a route entry's page expression, e.g. "LoginRoute.page"."""
    if not overrides or not page:
        return page
    key = page[: -len(".page")] if page.endswith(".page") else page
    if key in overrides:
        used.add(key)
        return f"{overrides[key]}.page"
    return page


def get_project_package_name():
    # 1. Try to get package name from the root composer.json
    composer_json_path = os.path.join(PROJECT_ROOT, "composer.json")
    if os.path.exists(composer_json_path):
        try:
            with open(composer_json_path, "r", encoding="utf-8-sig") as f:
                composer_data = json.load(f)
            if "package_name" in composer_data:
                return composer_data["package_name"]
        except Exception as e:
            print(
                f"  [!] unreadable composer.json {composer_json_path} ({e}); "
                f"falling back to pubspec.yaml for the package name"
            )

    # 2. Fallback to pubspec.yaml
    pubspec_path = os.path.join(PROJECT_ROOT, "pubspec.yaml")
    if os.path.exists(pubspec_path):
        try:
            with open(pubspec_path, "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("name:"):
                        return line.split(":", 1)[1].strip()
        except Exception as e:
            print(
                f"  [!] unreadable pubspec.yaml {pubspec_path} ({e}); "
                f"falling back to the default package name"
            )
    return "rokctapp"


def resolve_sdk_path(sdk_name):
    # 1. Try resolving via .dart_tool/package_config.json (for pub-fetched SDKs)
    package_config_path = os.path.join(
        PROJECT_ROOT, ".dart_tool", "package_config.json"
    )
    if os.path.exists(package_config_path):
        try:
            with open(package_config_path, "r", encoding="utf-8-sig") as f:
                config = json.load(f)
            # In package_config.json v2, "packages" is a list of packages
            packages = config.get("packages", [])
            for pkg in packages:
                if pkg.get("name") == sdk_name:
                    root_uri = pkg.get("rootUri")
                    if root_uri:
                        if root_uri.startswith("file:///"):
                            return root_uri.replace("file:///", "").replace("/", os.sep)
                        elif root_uri.startswith(".."):
                            return os.path.abspath(
                                os.path.join(PROJECT_ROOT, ".dart_tool", root_uri)
                            )
                        return root_uri
        except Exception as e:
            print(f"  [!] Error reading package_config.json: {e}")

    # 2. Fallback to local sdk/ directory (for monorepo development)
    local_path = os.path.join(PROJECT_ROOT, "sdk", sdk_name)
    if os.path.exists(local_path):
        return local_path

    # 3. Fallback to .rokct/cache/<clean_name> (populated by sdk_composer.py's
    # git-based compose flow). sdk_composer.py strips a trailing "_sdk"/"_sdks"
    # suffix when naming the cache folder (see clean_sdk_name there), so mirror
    # that here rather than looking up the raw sdk_name.
    clean_name = sdk_name
    if clean_name.endswith("_sdks"):
        clean_name = clean_name[:-5]
    elif clean_name.endswith("_sdk"):
        clean_name = clean_name[:-4]
    cache_path = os.path.join(PROJECT_ROOT, ".rokct", "cache", clean_name)
    if os.path.exists(cache_path):
        return cache_path

    return None


def install_sdk_files_and_routes(sdk_name):
    sdk_path = resolve_sdk_path(sdk_name)
    if not sdk_path:
        compose_warning(
            f"compose skipped: could not resolve path for SDK {sdk_name}; "
            f"NOTHING from this SDK was installed"
        )
        return False

    manifest_path = os.path.join(sdk_path, "manifest.json")

    if not os.path.exists(manifest_path):
        compose_warning(
            f"compose skipped: manifest.json missing at {manifest_path} for SDK "
            f"{sdk_name}; NOTHING from this SDK was installed"
        )
        return False

    with open(manifest_path, "r", encoding="utf-8-sig") as f:
        manifest = json.load(f)

    # Everything at the manifest's top level always installs regardless of
    # flavor ("common get installed regardless"). A manifest can additionally
    # declare an "app_type" block keyed by flavor name (customer/driver/
    # manager/...) whose own installs/routes/app_routes/database/
    # tr_keys/constants get merged in ONLY when they match this host app's
    # own .rokct/app_type marker - same file-selection idea as the
    # tenant/control split on the Frappe composer side, applied here via
    # manifest content instead of separate on-disk folders.
    current_app_type = resolve_app_roles()
    flavor_block = merged_flavor_block(manifest)

    version = manifest.get("version", "1.0.0")
    # An installs entry may be scoped to some app types ("app_types", see
    # install_entry_applies); entries scoped away from this app are not
    # installed, and their earlier copies are retracted after the sync.
    all_installs = manifest.get("installs", []) + flavor_block.get("installs", [])
    installs = [e for e in all_installs if install_entry_applies(e, current_app_type)]
    gated_installs = [
        e
        for e in all_installs
        if isinstance(e, dict) and not install_entry_applies(e, current_app_type)
    ]
    routes = manifest.get("routes", []) + flavor_block.get("routes", [])
    app_routes = manifest.get("app_routes", []) + flavor_block.get("app_routes", [])
    onboarding_slides = manifest.get("onboarding_slides", []) + flavor_block.get(
        "onboarding_slides", []
    )
    registration_steps = manifest.get("registration_steps", []) + flavor_block.get(
        "registration_steps", []
    )
    embedded_widgets = manifest.get("embedded_widgets", []) + flavor_block.get(
        "embedded_widgets", []
    )
    di_hooks = manifest.get("di_hooks", []) + flavor_block.get("di_hooks", [])
    boot_hooks = manifest.get("boot_hooks", []) + flavor_block.get("boot_hooks", [])

    state = load_state()
    package_state = state["packages"].get(
        sdk_name, {"version": "0.0.0", "files": {}, "routes": []}
    )
    package_state["version"] = version
    package_state["routes"] = routes
    package_state["app_routes"] = app_routes
    package_state["onboarding_slides"] = onboarding_slides
    package_state["registration_steps"] = registration_steps
    package_state["embedded_widgets"] = embedded_widgets
    package_state["di_hooks"] = di_hooks
    package_state["boot_hooks"] = boot_hooks

    # Extract and store this SDK's brand hook: the one pre-frame call that
    # injects the app's brand palette into the shared AppStyle tokens (the
    # kernel ships neutral defaults only). At most ONE installed SDK may
    # declare it - normally the home SDK - and update_brand_hook() hard-errors
    # if two do. The flavor block wins over the manifest top level, matching
    # database's migration precedence.
    brand_hook = flavor_block.get("brand_hook") or manifest.get("brand_hook")
    if brand_hook:
        package_state["brand_hook"] = brand_hook
    else:
        package_state.pop("brand_hook", None)

    # Extract and store this SDK's session policy: which account roles this
    # composed app admits at login and where each lands (auth_sdk's
    # AuthSessionPolicy seam). At most ONE installed SDK may declare it -
    # normally the home SDK, typically inside its app_type flavor block so
    # e.g. merchants_sdk scopes the seller gate to manager builds - and
    # update_session_policy() hard-errors if two do, exactly like
    # brand_hook. The flavor block wins over the manifest top level.
    session_policy = flavor_block.get("session_policy") or manifest.get(
        "session_policy"
    )
    if session_policy:
        package_state["session_policy"] = session_policy
    else:
        package_state.pop("session_policy", None)

    print(f"\n[*] Installing SDK: {sdk_name} (v{version})")

    # The home SDK owns every path its manifest installs. Other SDKs skip
    # those paths outright and, when the home SDK itself runs, it takes over
    # an unmodified copy another SDK installed earlier (this run or a
    # previous compose) - so the flagged home lands whatever the compose
    # order. A developer-modified copy is still never overwritten.
    home_sdk_name = resolve_home_sdk()
    is_home_sdk = sdk_name == home_sdk_name
    if is_home_sdk and resolve_brand() and not brand_block(manifest):
        compose_warning(
            f"this is a build for '{resolve_brand()}', but {sdk_name}'s manifest has no "
            f"`brands` block for it; it keeps the app's own name, icon and colours"
        )
    home_owned = set() if is_home_sdk else home_sdk_owned_files(home_sdk_name)

    # Native files the shell keeps its own copy of and that differ from this
    # SDK's template: path -> hash of the template.
    host_copies = {}

    def note_host_copy(file_src, file_dest, rel_dest):
        wanted = _template_hash_if_different(file_src, file_dest, rel_dest, sdk_name)
        if wanted:
            host_copies[rel_dest] = wanted

    # 1. Sync Files
    for entry in installs:
        from_rel = entry.get("from")
        to_rel = entry.get("to")
        if not from_rel or not to_rel:
            compose_warning(
                f"compose skipped: malformed installs entry in SDK {sdk_name}'s "
                f"manifest (from={from_rel!r}, to={to_rel!r}); file NOT installed"
            )
            continue

        src_path = os.path.join(sdk_path, from_rel)

        if not os.path.exists(src_path):
            compose_warning(
                f"compose skipped: template source {from_rel} missing for SDK "
                f"{sdk_name}; {to_rel} NOT installed"
            )
            continue

        for file_src, file_dest, rel_dest in _expand_install_entry(
            sdk_path, from_rel, to_rel
        ):
            if rel_dest in home_owned:
                print(
                    f"  [i] SKIP: {rel_dest} is owned by the home SDK {home_sdk_name}; {sdk_name}'s copy is not installed."
                )
                continue

            upstream_hash = file_hash(file_src)

            # Check if file already exists in host and check for modifications
            if os.path.exists(file_dest) and not entry.get("replaces"):
                current_dest_hash = file_hash(file_dest)
                last_known_hash = package_state.get("files", {}).get(rel_dest)
                if last_known_hash is None and is_home_sdk:
                    previous_owner = _installed_file_owner(
                        state, rel_dest, current_dest_hash, exclude=sdk_name
                    )
                    if previous_owner is not None:
                        state["packages"][previous_owner]["files"].pop(rel_dest, None)
                        print(
                            f"  [*] {rel_dest}: installed earlier by {previous_owner}; the home SDK {sdk_name} takes it over."
                        )
                        last_known_hash = current_dest_hash
                if last_known_hash is None and not FRESH_SCAFFOLD:
                    # The file is already here but this installer has never
                    # written it, so it is the host app's own - not a stale
                    # copy of ours. Overwriting it destroys work nobody asked
                    # us to touch, and on a first-ever compose that is exactly
                    # what used to happen: paas_driver's pubspec.yaml was
                    # replaced wholesale by base_sdk's template, silently
                    # dropping six dependencies its code still used
                    # (charts_flutter, map_launcher, auto_size_text,
                    # calendar_date_picker2, workmanager, percent_indicator).
                    # The old guard could not catch it because it required a
                    # previously-stored hash, which by definition no first
                    # compose has.
                    #
                    # FRESH_SCAFFOLD is the exception, and it matters: when
                    # this same run created the app with `flutter create`
                    # (initialize_flutter_project, called ~110 lines before the
                    # installs), every file it emitted - main.dart,
                    # pubspec.yaml, android/ - also has no recorded hash. Those
                    # are our own scaffolding, not host work, so protecting
                    # them meant a brand-new app kept Flutter's counter-app
                    # main.dart: no @generated markers, no SDK DI injected, and
                    # a compose that reports success while wiring up nothing.
                    # A host file still has no hash AND no fresh scaffold, so
                    # the paas_driver protection is untouched.
                    note_host_copy(file_src, file_dest, rel_dest)
                    print(
                        f"  [!] WARNING: {rel_dest} already exists and was not installed by this SDK. Skipping to avoid overwriting the app's own file - merge manually if you want the template's version."
                    )
                    continue
                if current_dest_hash != last_known_hash:
                    # User modified the template file, skip and warn
                    note_host_copy(file_src, file_dest, rel_dest)
                    print(
                        f"  [!] WARNING: {rel_dest} has been modified by a developer. Skipping overwrite to prevent data loss. Please merge changes manually."
                    )
                    continue

            os.makedirs(os.path.dirname(file_dest), exist_ok=True)

            # Copy binary files directly, text files with banner prepended
            is_text = file_dest.endswith(TEXT_SUBSTITUTION_EXTENSIONS)

            if is_text:
                content = _render_template_text(file_src, file_dest, sdk_name)

                with open(file_dest, "w", encoding="utf-8") as fd:
                    fd.write(content)
            else:
                shutil.copy2(file_src, file_dest)
                if rel_dest.endswith(".kt"):
                    with open(file_dest, "wb") as fd:
                        fd.write(_install_bytes(file_src, file_dest, sdk_name))

            # Store the resulting file's hash in state
            package_state["files"][rel_dest] = file_hash(file_dest)
            print(f"  [+] COPY: {rel_dest}")

    if host_copies:
        package_state["host_copies"] = host_copies
    else:
        package_state.pop("host_copies", None)

    if gated_installs:
        active_targets = set()
        for entry in installs:
            if isinstance(entry, dict) and entry.get("from") and entry.get("to"):
                for _, _, rel_dest in _expand_install_entry(
                    sdk_path, entry["from"], entry["to"]
                ):
                    active_targets.add(rel_dest)
        retract_gated_installs(
            sdk_name, sdk_path, gated_installs, active_targets, package_state, state
        )

    # Extract and store database definitions if present (tables from both
    # common and the matching flavor block; flavor's migration step wins if
    # both declare one, since a manifest normally only needs one)
    db_config = manifest.get("database")
    flavor_db = flavor_block.get("database")
    if db_config or flavor_db:
        merged_db = dict(db_config or {})
        if flavor_db:
            merged_db["tables"] = (db_config or {}).get("tables", []) + flavor_db.get(
                "tables", []
            )
            if flavor_db.get("migration"):
                merged_db["migration"] = flavor_db["migration"]
        package_state["database"] = merged_db

    # Extract and store tr_keys (translation keys owned by this SDK alone -
    # keys used by 2+ SDKs belong hand-written in base_sdk's TrKeys instead)
    tr_keys_config = dict(manifest.get("tr_keys") or {})
    tr_keys_config.update(flavor_block.get("tr_keys") or {})
    if tr_keys_config:
        package_state["tr_keys"] = tr_keys_config

    # Extract and store asset_keys (AppAssets constants owned by this SDK
    # alone - constants used by 2+ SDKs belong hand-written in base_sdk's
    # AppAssets instead). Injected into app_assets.dart like tr_keys.
    asset_keys_config = dict(manifest.get("asset_keys") or {})
    asset_keys_config.update(flavor_block.get("asset_keys") or {})
    if asset_keys_config:
        package_state["asset_keys"] = asset_keys_config
    else:
        package_state.pop("asset_keys", None)

    # Extract and store app_assets: asset DIRECTORY entries this SDK needs
    # declared in the HOST app's pubspec (the files themselves arrive via
    # ordinary manifest `installs` entries, e.g. templates/assets/team ->
    # assets/team). Same ownership model as tr_keys: the SDK declares, the
    # installer injects into a marker-owned block, a removed SDK's entries
    # disappear on the next regeneration.
    app_assets_config = list(manifest.get("app_assets") or [])
    app_assets_config += list(flavor_block.get("app_assets") or [])
    # An asset entry that only a scoped-away installs entry fills (e.g.
    # assets/demo/products/ in a non-marketplace app) is not this app's:
    # registering it would point the pubspec at a directory nothing placed.
    gated_dests = [e.get("to") for e in gated_installs if e.get("to")]
    if gated_dests:
        active_dests = [
            e.get("to") for e in installs if isinstance(e, dict) and e.get("to")
        ]
        app_assets_config = [
            a
            for a in app_assets_config
            if not (
                any(_under_install_dest(str(a), t) for t in gated_dests)
                and not any(_under_install_dest(str(a), t) for t in active_dests)
            )
        ]
    if app_assets_config:
        package_state["app_assets"] = app_assets_config
    else:
        package_state.pop("app_assets", None)

    # Extract and store platform permission needs: Android <uses-permission>
    # names plus iOS Info.plist usage-string keys that this SDK's plugins
    # require in the HOST app's own platform config (e.g. delivery_sdk's
    # driver flavor needs ACCESS_BACKGROUND_LOCATION for its WorkManager
    # courier tracking; comms_sdk needs POST_NOTIFICATIONS for push). Same
    # ownership model as tr_keys: the SDK declares, the installer injects
    # into marker-owned blocks (see update_platform_permissions), a removed
    # SDK's entries disappear on the next regeneration, and anything the host
    # already declares outside the block is never duplicated (host wins).
    pp_config = dict(manifest.get("platform_permissions") or {})
    flavor_pp = flavor_block.get("platform_permissions") or {}
    android_perms = list(pp_config.get("android") or []) + list(
        flavor_pp.get("android") or []
    )
    ios_usage_keys = dict(pp_config.get("ios") or {})
    ios_usage_keys.update(flavor_pp.get("ios") or {})
    if android_perms or ios_usage_keys:
        package_state["platform_permissions"] = {
            "android": android_perms,
            "ios": ios_usage_keys,
        }
    else:
        package_state.pop("platform_permissions", None)

    # Extract and store host_integration: HOST platform config a plugin needs
    # beyond permissions (audio_service's <service>/<receiver>, its
    # MainActivity base class, iOS UIBackgroundModes). Shape and merge rules
    # live on update_host_integration(). A flavor block's lists/arrays extend
    # the top level; a flavor main_activity replaces it.
    hi_config = manifest.get("host_integration") or {}
    flavor_hi = flavor_block.get("host_integration") or {}
    hi_state = {}
    app_xml = list(hi_config.get("android_application_xml") or []) + list(
        flavor_hi.get("android_application_xml") or []
    )
    if app_xml:
        hi_state["android_application_xml"] = app_xml
    manifest_xml = list(hi_config.get("android_manifest_xml") or []) + list(
        flavor_hi.get("android_manifest_xml") or []
    )
    if manifest_xml:
        hi_state["android_manifest_xml"] = manifest_xml
    main_activity = flavor_hi.get("android_main_activity") or hi_config.get(
        "android_main_activity"
    )
    if isinstance(main_activity, dict) and main_activity.get("extends"):
        hi_state["android_main_activity"] = main_activity
    plist_arrays = {}
    for block in (hi_config, flavor_hi):
        for key, values in (block.get("ios_info_plist") or {}).items():
            merged = plist_arrays.setdefault(key, [])
            for value in values or []:
                if value not in merged:
                    merged.append(value)
    if plist_arrays:
        hi_state["ios_info_plist"] = plist_arrays
    if hi_state:
        package_state["host_integration"] = hi_state
    else:
        package_state.pop("host_integration", None)

    # The Android launcher label (home_sdk only): the name under the app's
    # icon. Ray, 2026-09-23: the label must come from the home SDK, not from
    # a CUSTOMER_APP_NAME dart-define in base's build.gradle - that define is
    # one value for every app, and the app type already decides the home SDK.
    # A literal, not a Dart expression: it lands in strings.xml, where
    # nothing can evaluate SupachargeConstants.appTitle. A flavor may name
    # its own (a driver and a customer app from one SDK).
    app_name = flavor_block.get("app_name") or manifest.get("app_name")
    if app_name:
        package_state["app_name"] = app_name
    else:
        package_state.pop("app_name", None)

    # Extract and store AppConstants field overrides (home_sdk only, normally)
    constants_config = manifest.get("constants")
    flavor_constants = flavor_block.get("constants")
    if constants_config or flavor_constants:
        merged_constants = dict(constants_config or {})
        if flavor_constants:
            merged_constants["import"] = flavor_constants.get(
                "import", merged_constants.get("import")
            )
            merged_constants["overrides"] = dict(
                (constants_config or {}).get("overrides", {})
            )
            merged_constants["overrides"].update(flavor_constants.get("overrides", {}))
        package_state["constants"] = merged_constants

    # Extract and store layout integrations if present
    integrations_config = manifest.get("integrations", []) + flavor_block.get(
        "integrations", []
    )
    if integrations_config:
        package_state["integrations"] = integrations_config

    state["packages"][sdk_name] = package_state
    save_state(state)

    # 2. Update Routing, Main DI & Database Registrations
    update_router_table()
    update_main_dependencies()
    update_database_registration()
    update_tr_keys_registration()
    update_constants_overrides()
    update_asset_keys_registration()
    update_app_assets_registration()
    update_platform_permissions()
    update_host_integration()
    update_android_app_name()
    update_layout_integrations()
    update_app_routes()
    update_onboarding_slides()
    update_registration_steps()
    update_session_policy()
    update_embedded_widgets()
    update_brand_hook()
    update_di_hooks()
    update_boot_hooks()
    update_wiring_imports()
    return True


def update_router_table():
    if not os.path.exists(ROUTER_FILE):
        compose_warning(
            f"compose skipped: router file {ROUTER_FILE} missing; "
            f"generated routes/imports NOT applied"
        )
        return

    state = load_state()

    all_imports = set()
    all_routes = []
    sync_custom_dir()
    overrides = get_page_overrides()
    used_overrides = set()

    for pkg_name, pkg_data in state.get("packages", {}).items():
        pkg_routes = pkg_data.get("routes", [])
        for r in pkg_routes:
            path = r.get("path")
            page = apply_page_override(r.get("page"), overrides, used_overrides)
            rtype = r.get("type", "MaterialRoute")
            imp = r.get("import")

            if imp:
                imp = imp.replace("${package}", get_project_package_name())
                all_imports.add(f"import '{imp}';")

            all_routes.append(f"    {rtype}(path: '{path}', page: {page}),")

    # Host-composition routes (see get_host_routes(), sourced from the
    # consuming app's own composer.json): merged in alongside the
    # SDK-manifest routes so they are regenerated into the @generated block
    # every time, instead of being hand-patched back after each compose.
    for r in get_host_routes():
        path = r.get("path")
        page = apply_page_override(r.get("page"), overrides, used_overrides)
        rtype = r.get("type", "MaterialRoute")
        imp = r.get("import")
        if imp:
            imp = imp.replace("${package}", get_project_package_name())
            all_imports.add(f"import '{imp}';")
        all_routes.append(f"    {rtype}(path: '{path}', page: {page}),")

    for key in sorted(set(overrides) - used_overrides):
        # Informational only: the router is regenerated after each SDK
        # installs, so an SDK installed later may still provide the route.
        print(
            f"  [i] page_overrides: no installed SDK or host route uses {key}.page yet"
        )

    # App-owned extra routes from custom/routes.dart (mirrored to lib/custom/).
    if has_custom_file("routes.dart"):
        all_imports.add(
            f"import 'package:{get_project_package_name()}/{CUSTOM_DIRNAME}/routes.dart' as {CUSTOM_ROUTES_IMPORT_ALIAS};"
        )
        all_routes.append(f"    ...{CUSTOM_ROUTES_IMPORT_ALIAS}.customRoutes,")

    with open(ROUTER_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    for marker in ("// @generated-imports-start", "// @generated-routes-start"):
        if marker not in content:
            compose_warning(
                f"marker {marker} not found in {ROUTER_FILE}; "
                f"generated routes/imports NOT applied"
            )
            return

    # Inject imports
    import_block = "\n".join(sorted(list(all_imports)))
    import_replacement = (
        f"// @generated-imports-start\n{import_block}\n// @generated-imports-end"
    )
    content = re.sub(
        r"// @generated-imports-start.*?// @generated-imports-end",
        import_replacement,
        content,
        flags=re.DOTALL,
    )

    # Inject routes
    routes_block = "\n".join(all_routes)
    routes_replacement = (
        f"// @generated-routes-start\n{routes_block}\n// @generated-routes-end"
    )
    content = re.sub(
        r"// @generated-routes-start.*?// @generated-routes-end",
        routes_replacement,
        content,
        flags=re.DOTALL,
    )

    with open(ROUTER_FILE, "w", encoding="utf-8") as f:
        f.write(content)
    print("[*] Successfully updated app_router.dart with generated routes and imports.")


def update_main_dependencies():
    if not os.path.exists(MAIN_FILE):
        compose_warning(
            f"compose skipped: main.dart file {MAIN_FILE} missing; "
            f"SDK imports/DI registrations NOT applied"
        )
        return

    state = load_state()

    sdk_imports = []
    sdk_registrations = []

    # Generate imports and register statements for all active packages.
    # base_sdk must register first - base_di.dart documents this precondition
    # ("BEFORE any feature SDK's *SdkDependencies.register") because other
    # SDKs' DI can resolve base_sdk singletons. Plain alphabetical sort put
    # auth_sdk ahead of base_sdk and violated that silently (found via
    # paas_driver's hand-written pre-block workaround, which masked it).
    package_names = sorted(state.get("packages", {}).keys())
    if "base_sdk" in package_names:
        package_names.remove("base_sdk")
        package_names.insert(0, "base_sdk")
    for pkg_name in package_names:
        if pkg_name == "core_sdk":
            continue
        # Shared SDK import and dependency call
        sdk_imports.append(f"import 'package:{pkg_name}/{pkg_name}.dart';")
        # Format className as CamelCase (e.g. auth_sdk -> AuthSdkDependencies)
        class_prefix = "".join(part.capitalize() for part in pkg_name.split("_"))
        sdk_registrations.append(
            f"  {class_prefix}Dependencies.register(GetIt.instance);"
        )

    with open(MAIN_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    for marker in ("// @generated-sdk-imports-start", "// @generated-sdk-di-start"):
        if marker not in content:
            compose_warning(
                f"marker {marker} not found in {MAIN_FILE}; "
                f"SDK imports/DI registrations NOT applied"
            )
            return

    # Inject imports
    imports_block = "\n".join(sdk_imports)
    imports_replacement = f"// @generated-sdk-imports-start\n{imports_block}\n// @generated-sdk-imports-end"
    content = re.sub(
        r"// @generated-sdk-imports-start.*?// @generated-sdk-imports-end",
        imports_replacement,
        content,
        flags=re.DOTALL,
    )

    # Inject DI registrations
    di_block = "\n".join(sdk_registrations)
    di_replacement = f"// @generated-sdk-di-start\n{di_block}\n// @generated-sdk-di-end"
    content = re.sub(
        r"// @generated-sdk-di-start.*?// @generated-sdk-di-end",
        di_replacement,
        content,
        flags=re.DOTALL,
    )

    with open(MAIN_FILE, "w", encoding="utf-8") as f:
        f.write(content)
    print(
        "[*] Successfully updated main.dart with generated SDK imports and DI registrations."
    )


def _clean_pkg_name(pkg):
    if pkg.endswith("_sdks"):
        return pkg[:-5]
    if pkg.endswith("_sdk"):
        return pkg[:-4]
    return pkg


def update_database_registration():
    if not os.path.exists(DB_FILE):
        compose_warning(
            f"compose skipped: app_database.dart file {DB_FILE} missing; "
            f"SDK database registrations NOT applied"
        )
        return

    state = load_state()
    all_tables = []
    migration_steps = []
    max_version = 1

    # Drift 2.x modular analysis only understands table classes defined
    # inside the package being generated - a raw cross-package import (what
    # this function used to emit) yields "The referenced element ... is not
    # understood by drift" and a silently EMPTY database. So each table's
    # source file gets copied into base_sdk's own package here (the
    # .rokct/cache copy is fully editable by design) and imported relatively,
    # same technique Supacharge's inject_sdk_tables.py proved out before this
    # was folded back into the canonical installer.
    os.makedirs(INJECTED_DB_DIR, exist_ok=True)
    copied = {}
    rel_imports = set()

    # Loop through packages and aggregate definitions to avoid overriding
    for pkg_name, pkg_data in sorted(state.get("packages", {}).items()):
        db_config = pkg_data.get("database")
        if not db_config:
            continue

        # Staged per SDK and committed only if EVERY table source copies: a
        # half-registered SDK (class names and migrations referencing tables
        # whose source drift can't see) regenerates as a broken/empty
        # database, so an SDK with any missing source contributes nothing at
        # all - no classes, no migration steps, no schemaVersion bump.
        pkg_tables = []
        pkg_imports = set()
        broken = False
        tables = db_config.get("tables", [])
        for tbl in tables:
            t_class = tbl.get("class")
            t_imp = tbl.get("import")
            if t_imp and t_imp not in copied:
                uri = t_imp
                pkg, _, rel = uri[len("package:") :].partition("/")
                clean = _clean_pkg_name(pkg)
                src = os.path.join(
                    PROJECT_ROOT, ".rokct", "cache", clean, "lib", *rel.split("/")
                )
                if not os.path.exists(src):
                    compose_warning(
                        f"{pkg_name}: table source missing ({uri}) - its cache has no lib/ "
                        f"(stripped or pinned?); DROPPING ALL of {pkg_name}'s database registration "
                        f"so the composed AppDatabase still compiles. "
                        f"Delete .rokct/cache/{clean} to force a clean re-extract."
                    )
                    broken = True
                    break
                dest_name = f"{pkg}__{os.path.basename(rel)}"
                dest = os.path.join(INJECTED_DB_DIR, dest_name)
                with open(src, "r", encoding="utf-8-sig") as sf:
                    content = sf.read()
                with open(dest, "w", encoding="utf-8", newline="\n") as df:
                    df.write(
                        f"// Copied at compose time from {uri} by "
                        f"sdk_installer_base.py's update_database_registration() -\n"
                        f"// drift only understands table classes inside its own package.\n"
                        + content
                    )
                copied[uri] = f"injected/{dest_name}"
            if t_class:
                pkg_tables.append(f"    {t_class},")
            if t_imp in copied:
                pkg_imports.add(f"import '{copied[t_imp]}';")
        if broken:
            continue
        all_tables.extend(pkg_tables)
        rel_imports.update(pkg_imports)

        migration = db_config.get("migration", {})
        version = migration.get("version")
        step = migration.get("step")
        if version and step:
            try:
                ver_int = int(version)
                if ver_int > max_version:
                    max_version = ver_int
                migration_steps.append(f"        {step}")
            except Exception:
                compose_warning(
                    f"{pkg_name}: database migration version {version!r} is not an "
                    f"integer; its migration step was NOT applied"
                )
        elif version or step:
            compose_warning(
                f"{pkg_name}: database migration declares only "
                f"{'version' if version else 'step'} (needs both 'version' and "
                f"'step'); its migration step was NOT applied"
            )

    with open(DB_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    db_markers = (
        "// @sdk-database-imports-start",
        "// @sdk-database-tables-start",
        "// @sdk-database-migrations-start",
    )
    missing_markers = [m for m in db_markers if m not in content]
    if not re.search(r"int get schemaVersion => \d+;", content):
        missing_markers.append("int get schemaVersion => <n>;")
    if missing_markers:
        compose_warning(
            f"marker(s) {', '.join(missing_markers)} not found in {DB_FILE}; "
            f"SDK database registrations NOT applied"
        )
        return

    # 1. Inject imports
    imports_block = "\n".join(sorted(rel_imports))
    imports_replacement = (
        f"// @sdk-database-imports-start\n{imports_block}\n// @sdk-database-imports-end"
    )
    content = re.sub(
        r"// @sdk-database-imports-start.*?// @sdk-database-imports-end",
        imports_replacement.replace("\\", "\\\\"),
        content,
        flags=re.DOTALL,
    )

    # 2. Inject tables
    tables_block = "\n".join(all_tables)
    tables_replacement = f"    // @sdk-database-tables-start\n{tables_block}\n    // @sdk-database-tables-end"
    content = re.sub(
        r"    // @sdk-database-tables-start.*?    // @sdk-database-tables-end",
        tables_replacement.replace("\\", "\\\\"),
        content,
        flags=re.DOTALL,
    )

    # 3. Inject schemaVersion dynamically
    content = re.sub(
        r"int get schemaVersion => \d+;",
        f"int get schemaVersion => {max_version};",
        content,
    )

    # 4. Inject migrations
    migrations_block = "\n".join(migration_steps)
    migrations_replacement = f"        // @sdk-database-migrations-start\n{migrations_block}\n        // @sdk-database-migrations-end"
    content = re.sub(
        r"        // @sdk-database-migrations-start.*?        // @sdk-database-migrations-end",
        migrations_replacement.replace("\\", "\\\\"),
        content,
        flags=re.DOTALL,
    )

    with open(DB_FILE, "w", encoding="utf-8") as f:
        f.write(content)
    print(
        f"[*] Successfully updated app_database.dart. Set schemaVersion to {max_version}."
    )


# The app's own name and motto are IDENTITY, owned by AppConstants and
# re-pointed per app through a home SDK's constants.overrides. They were once
# TrKeys too, so every consumer asked the translation map for them and a
# compose-time override was invisible on screen (Ray, 2026-09-23: the
# onboarding welcome card showed the key instead of "To the next level").
# base_sdk no longer declares them as TrKeys; this stops an SDK from
# re-introducing them as injected tr_keys. Maps each refused tr_key to the
# AppConstants field that owns it.
APP_IDENTITY_FIELDS = {
    "appName": "appTitle",
    "appTitle": "appTitle",
    "appMotto": "appMotto",
}


def update_tr_keys_registration():
    if not os.path.exists(TRKEYS_FILE):
        compose_warning(
            f"compose skipped: tr_keys.dart file {TRKEYS_FILE} missing; "
            f"SDK translation keys NOT applied"
        )
        return

    with open(TRKEYS_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    if "// @sdk-tr-keys-start" not in content:
        compose_warning(
            f"marker // @sdk-tr-keys-start not found in {TRKEYS_FILE}; "
            f"SDK translation keys NOT applied"
        )
        return

    # Constants base itself declares OUTSIDE the @sdk-tr-keys block. An SDK
    # key injected under one of these names would make the composed class
    # declare it twice ("already declared in this scope"), so those keys are
    # skipped below - base's declaration wins. The block's current contents
    # are excluded from the scan so keys injected by a previous run don't
    # mask themselves on re-compose.
    body_without_block = re.sub(
        r"// @sdk-tr-keys-start.*?  // @sdk-tr-keys-end", "", content, flags=re.DOTALL
    )
    base_owned = set(re.findall(r"static const String (\w+)\s*=", body_without_block))

    state = load_state()
    key_lines = []
    seen = {}
    for pkg_name, pkg_data in sorted(state.get("packages", {}).items()):
        tr_keys = pkg_data.get("tr_keys")
        if not tr_keys:
            continue
        for field, value in tr_keys.items():
            if field in APP_IDENTITY_FIELDS:
                compose_warning(
                    f"tr_keys: '{field}' declared by '{pkg_name}' is app identity, "
                    f"not a translation key - NOT injected. Re-point "
                    f"AppConstants.{APP_IDENTITY_FIELDS[field]} through the home "
                    f"SDK manifest's constants.overrides instead."
                )
                continue
            if field in base_owned:
                print(
                    f"  [!] tr_keys collision: '{field}' declared by '{pkg_name}' already exists in base tr_keys.dart - keeping base's declaration"
                )
                continue
            if field in seen and seen[field] != pkg_name:
                print(
                    f"  [!] tr_keys collision: '{field}' declared by both '{seen[field]}' and '{pkg_name}' - keeping first"
                )
                continue
            seen[field] = pkg_name
            escaped = value.replace("\\", "\\\\").replace("'", "\\'")
            key_lines.append(f"  static const String {field} = '{escaped}';")

    block = "\n".join(key_lines)
    replacement = f"// @sdk-tr-keys-start\n{block}\n  // @sdk-tr-keys-end"
    content = re.sub(
        r"// @sdk-tr-keys-start.*?  // @sdk-tr-keys-end",
        replacement.replace("\\", "\\\\"),
        content,
        flags=re.DOTALL,
    )

    with open(TRKEYS_FILE, "w", encoding="utf-8") as f:
        f.write(content)
    print(
        f"[*] Successfully updated tr_keys.dart with {len(key_lines)} SDK-owned key(s)."
    )


def update_asset_keys_registration():
    """Inject SDK-declared AppAssets constants into base's app_assets.dart
    (exact mirror of update_tr_keys_registration): each installed SDK's
    manifest may carry `asset_keys` mapping constant name -> asset key
    string; the block between // @sdk-asset-keys-start/end is regenerated
    from all installed SDKs, first declaration wins on collisions."""
    if not os.path.exists(ASSETKEYS_FILE):
        compose_warning(
            f"compose skipped: app_assets.dart file {ASSETKEYS_FILE} missing; "
            f"SDK asset keys NOT applied"
        )
        return

    with open(ASSETKEYS_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    if "// @sdk-asset-keys-start" not in content:
        compose_warning(
            f"marker // @sdk-asset-keys-start not found in {ASSETKEYS_FILE}; "
            f"SDK asset keys NOT applied"
        )
        return

    # Constants base itself declares OUTSIDE the @sdk-asset-keys block - an
    # SDK key under one of these names would be declared twice in the
    # composed class, so it is skipped and base's declaration wins (same
    # scan as update_tr_keys_registration).
    body_without_block = re.sub(
        r"// @sdk-asset-keys-start.*?  // @sdk-asset-keys-end",
        "",
        content,
        flags=re.DOTALL,
    )
    base_owned = set(re.findall(r"static const String (\w+)\s*=", body_without_block))

    state = load_state()
    key_lines = []
    seen = {}
    for pkg_name, pkg_data in sorted(state.get("packages", {}).items()):
        asset_keys = pkg_data.get("asset_keys")
        if not asset_keys:
            continue
        for field, value in asset_keys.items():
            if field in base_owned:
                print(
                    f"  [!] asset_keys collision: '{field}' declared by '{pkg_name}' already exists in base app_assets.dart - keeping base's declaration"
                )
                continue
            if field in seen and seen[field] != pkg_name:
                print(
                    f"  [!] asset_keys collision: '{field}' declared by both '{seen[field]}' and '{pkg_name}' - keeping first"
                )
                continue
            seen[field] = pkg_name
            escaped = value.replace("\\", "\\\\").replace("'", "\\'")
            key_lines.append(f"  static const String {field} = '{escaped}';")

    block = "\n".join(key_lines)
    replacement = f"// @sdk-asset-keys-start\n{block}\n  // @sdk-asset-keys-end"
    content = re.sub(
        r"// @sdk-asset-keys-start.*?  // @sdk-asset-keys-end",
        replacement.replace("\\", "\\\\"),
        content,
        flags=re.DOTALL,
    )

    with open(ASSETKEYS_FILE, "w", encoding="utf-8") as f:
        f.write(content)
    print(
        f"[*] Successfully updated app_assets.dart with {len(key_lines)} SDK-owned asset key(s)."
    )


APP_ASSETS_BEGIN = (
    "    # BEGIN sdk-app-assets (generated by SDK installer - do not edit by hand)"
)
APP_ASSETS_END = "    # END sdk-app-assets"


def update_app_assets_registration():
    """Regenerate the marker-owned block of SDK-declared asset entries in the
    HOST app's pubspec.yaml (mirror of update_tr_keys_registration).

    Every installed SDK may declare `app_assets` in its manifest: a list of
    asset directory entries (e.g. "assets/team/tutors/CAPS/tutor_001/appearance/renders/")
    that must appear under `flutter: assets:` in the app so the files its
    `installs` entries placed there actually get bundled. The block between
    the markers is regenerated from ALL installed SDKs each run, so entries
    are pruned when an SDK stops declaring them. If the markers are missing
    they are created directly under the app's `assets:` line; a pubspec with
    no `assets:` line at all is left untouched (with a warning) rather than
    restructured blindly.
    """
    pubspec_path = os.path.join(PROJECT_ROOT, "pubspec.yaml")
    if not os.path.exists(pubspec_path):
        compose_warning(
            f"compose skipped: app pubspec.yaml {pubspec_path} missing; "
            f"SDK-declared asset entries NOT applied"
        )
        return

    state = load_state()
    entries = []
    seen = set()
    for pkg_name, pkg_data in sorted(state.get("packages", {}).items()):
        for entry in pkg_data.get("app_assets") or []:
            entry = str(entry).strip()
            if not entry or entry in seen:
                continue
            # A directory entry flutter cannot find fails the host build
            # ("unable to find directory entry in pubspec.yaml"), so only
            # register directories an `installs` entry actually placed.
            if entry.endswith("/") and not os.path.isdir(
                os.path.join(PROJECT_ROOT, entry)
            ):
                compose_warning(
                    f"SDK '{pkg_name}' declares app_assets entry '{entry}' "
                    f"but nothing was installed there; entry NOT registered"
                )
                continue
            seen.add(entry)
            entries.append(entry)
    entries.sort()

    with open(pubspec_path, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()

    begin = end = -1
    for i, line in enumerate(lines):
        if line.strip().startswith("# BEGIN sdk-app-assets"):
            begin = i
        elif line.strip().startswith("# END sdk-app-assets"):
            end = i

    generated = [f"    - {e}" for e in entries]

    if begin >= 0 and end > begin:
        new_lines = lines[: begin + 1] + generated + lines[end:]
    else:
        if not entries:
            return  # nothing to declare and no block to prune
        # Create the block under the first `assets:` line in the pubspec.
        assets_idx = -1
        for i, line in enumerate(lines):
            if line.strip() == "assets:":
                assets_idx = i
                break
        if assets_idx < 0:
            compose_warning(
                "app pubspec.yaml has no `assets:` line - add one under "
                "`flutter:` so SDK-declared assets can be injected; "
                "SDK-declared asset entries NOT applied"
            )
            return
        new_lines = (
            lines[: assets_idx + 1]
            + [APP_ASSETS_BEGIN]
            + generated
            + [APP_ASSETS_END]
            + lines[assets_idx + 1 :]
        )

    new_content = "\n".join(new_lines) + "\n"
    with open(pubspec_path, "w", encoding="utf-8") as f:
        f.write(new_content)
    print(
        f"[*] Successfully updated app pubspec.yaml with {len(entries)} SDK-declared asset entr(y/ies)."
    )


ANDROID_MANIFEST_FILE = os.path.join(
    PROJECT_ROOT, "android", "app", "src", "main", "AndroidManifest.xml"
)
IOS_PLIST_FILE = os.path.join(PROJECT_ROOT, "ios", "Runner", "Info.plist")
ANDROID_PERMS_START = "<!-- @sdk-android-permissions-start -->"
ANDROID_PERMS_END = "<!-- @sdk-android-permissions-end -->"
IOS_USAGE_START = "<!-- @sdk-ios-usage-keys-start -->"
IOS_USAGE_END = "<!-- @sdk-ios-usage-keys-end -->"
ANDROID_APP_XML_START = "<!-- @sdk-android-application-start -->"
ANDROID_APP_XML_END = "<!-- @sdk-android-application-end -->"
ANDROID_MANIFEST_XML_START = "<!-- @sdk-android-manifest-start -->"
ANDROID_MANIFEST_XML_END = "<!-- @sdk-android-manifest-end -->"
IOS_ARRAYS_START = "<!-- @sdk-ios-plist-arrays-start -->"
IOS_ARRAYS_END = "<!-- @sdk-ios-plist-arrays-end -->"
ANDROID_SRC_DIR = os.path.join(PROJECT_ROOT, "android", "app", "src", "main")


ANDROID_STRINGS_FILE = os.path.join(
    PROJECT_ROOT, "android", "app", "src", "main", "res", "values", "strings.xml"
)


def update_android_app_name():
    """Write the home SDK's declared `app_name` into the shell's Android
    strings.xml as the `app_name` string the launcher label reads
    (AndroidManifest.xml's android:label="@string/app_name").

    Only the HOME SDK's name is used - it is the app's identity, the same
    ownership as AppConstants.appTitle. A home SDK that declares none leaves
    base's neutral default in place, exactly as before this existed.
    """
    state = load_state()
    home = resolve_home_sdk()
    name = ((state.get("packages") or {}).get(home) or {}).get("app_name")
    if not name:
        return
    if not os.path.exists(ANDROID_STRINGS_FILE):
        compose_warning(
            f"compose skipped: {ANDROID_STRINGS_FILE} missing; "
            f"app_name '{name}' from {home} NOT applied"
        )
        return
    with open(ANDROID_STRINGS_FILE, "r", encoding="utf-8") as f:
        content = f.read()
    # Android string resources also treat an apostrophe as syntax.
    value = _xml_escape(name).replace("'", "\\'")
    new_content, n = re.subn(
        r'(<string name="app_name">)(.*?)(</string>)',
        lambda m: m.group(1) + value + m.group(3),
        content,
        count=1,
        flags=re.DOTALL,
    )
    if not n:
        if "</resources>" not in content:
            compose_warning(
                f"compose skipped: no </resources> in {ANDROID_STRINGS_FILE}; "
                f"app_name '{name}' from {home} NOT applied"
            )
            return
        new_content = content.replace(
            "</resources>",
            f'    <string name="app_name">{value}</string>\n</resources>',
            1,
        )
    if new_content != content:
        with open(ANDROID_STRINGS_FILE, "w", encoding="utf-8") as f:
            f.write(new_content)
        print(f"[*] Android app_name set to '{name}' from home SDK {home}")


def _xml_escape(value):
    return (
        str(value)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _replace_or_insert_marker_block(content, start, end, replacement, insert_at):
    """Swap the start..end marker block for `replacement`; when the file has
    no markers yet, insert `replacement` at character offset `insert_at`
    (host platform files predate the markers, and unlike main.dart their
    insertion anchor is structurally unambiguous — same self-seeding idiom
    as update_app_assets_registration's pubspec block)."""
    if start in content and end in content:
        return re.sub(
            re.escape(start) + r".*?" + re.escape(end),
            lambda _: replacement,
            content,
            flags=re.DOTALL,
        )
    return content[:insert_at] + replacement + content[insert_at:]


def update_platform_permissions():
    """Inject SDK-declared platform permission needs into the HOST app's
    android/app/src/main/AndroidManifest.xml and ios/Runner/Info.plist
    (same ownership model as update_tr_keys_registration): each installed
    SDK's manifest may carry a `platform_permissions` block —

        "platform_permissions": {
          "android": ["android.permission.POST_NOTIFICATIONS", ...],
          "ios": {"NSCalendarsUsageDescription": "<usage string>", ...}
        }

    — top-level and/or inside an app_type flavor block (flavor entries merge
    in only for the matching host, e.g. delivery_sdk's driver-only
    ACCESS_BACKGROUND_LOCATION). The marker-owned blocks are regenerated
    from full state on every run, so a removed SDK's entries vanish; a
    permission or plist key the host already declares OUTSIDE the block is
    skipped (host wins, never duplicated). Hosts whose platform files lack
    the markers get them seeded at a fixed structural anchor: right after
    the opening <manifest> tag, and right before the plist's closing
    </dict>. Declaring a permission an app does not yet request at runtime
    is harmless — Android runtime permissions are inert until requested —
    so SDKs may declare needs ahead of the feature shipping."""
    _update_android_permissions()
    _update_ios_usage_keys()


def _update_android_permissions():
    state = load_state()
    wanted = {}
    for pkg_name, pkg_data in sorted(state.get("packages", {}).items()):
        for perm in (pkg_data.get("platform_permissions") or {}).get("android", []):
            perm = str(perm).strip()
            if perm and perm not in wanted:
                wanted[perm] = pkg_name

    if not os.path.exists(ANDROID_MANIFEST_FILE):
        if wanted:
            compose_warning(
                f"compose skipped: {ANDROID_MANIFEST_FILE} missing; "
                f"{len(wanted)} SDK-declared Android permission(s) NOT applied"
            )
        return

    with open(ANDROID_MANIFEST_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    # Permissions the host declares outside the marker block own their name:
    # injecting them again would duplicate the <uses-permission> element.
    body_without_block = re.sub(
        re.escape(ANDROID_PERMS_START) + r".*?" + re.escape(ANDROID_PERMS_END),
        "",
        content,
        flags=re.DOTALL,
    )
    host_owned = set(
        re.findall(r'<uses-permission[^>]*android:name="([^"]+)"', body_without_block)
    )

    lines = [
        f'    <uses-permission android:name="{_xml_escape(perm)}"/>'
        for perm in sorted(wanted)
        if perm not in host_owned
    ]
    inner = ("\n" + "\n".join(lines) + "\n    ") if lines else "\n    "
    replacement = f"{ANDROID_PERMS_START}{inner}{ANDROID_PERMS_END}"

    if ANDROID_PERMS_START not in content:
        opening = re.search(r"<manifest\b[^>]*>", content, flags=re.DOTALL)
        if not opening:
            compose_warning(
                f"no <manifest> tag found in {ANDROID_MANIFEST_FILE}; "
                f"SDK-declared Android permissions NOT applied"
            )
            return
        new_content = _replace_or_insert_marker_block(
            content,
            ANDROID_PERMS_START,
            ANDROID_PERMS_END,
            "\n    " + replacement,
            opening.end(),
        )
    else:
        new_content = _replace_or_insert_marker_block(
            content, ANDROID_PERMS_START, ANDROID_PERMS_END, replacement, 0
        )

    if new_content != content:
        with open(ANDROID_MANIFEST_FILE, "w", encoding="utf-8") as f:
            f.write(new_content)
    print(
        f"[*] Successfully updated AndroidManifest.xml with {len(lines)} SDK-declared permission(s)."
    )


def _update_ios_usage_keys():
    state = load_state()
    entries = {}
    seen = {}
    for pkg_name, pkg_data in sorted(state.get("packages", {}).items()):
        ios_keys = (pkg_data.get("platform_permissions") or {}).get("ios") or {}
        for key, value in ios_keys.items():
            key = str(key).strip()
            if not key:
                continue
            if key in seen and entries.get(key) != value:
                print(
                    f"  [!] ios usage-key collision: '{key}' declared by both '{seen[key]}' and '{pkg_name}' - keeping first"
                )
                continue
            seen.setdefault(key, pkg_name)
            entries[key] = value

    if not os.path.exists(IOS_PLIST_FILE):
        if entries:
            compose_warning(
                f"compose skipped: {IOS_PLIST_FILE} missing; "
                f"{len(entries)} SDK-declared iOS usage key(s) NOT applied"
            )
        return

    with open(IOS_PLIST_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    # Keys the host declares outside the marker block own their name — a
    # plist with the same <key> twice is undefined behavior in practice.
    body_without_block = re.sub(
        re.escape(IOS_USAGE_START) + r".*?" + re.escape(IOS_USAGE_END),
        "",
        content,
        flags=re.DOTALL,
    )
    host_owned = set(re.findall(r"<key>([^<]+)</key>", body_without_block))

    lines = []
    for key in sorted(entries):
        if key in host_owned:
            continue
        lines.append(f"\t<key>{_xml_escape(key)}</key>")
        lines.append(f"\t<string>{_xml_escape(entries[key])}</string>")
    inner = ("\n" + "\n".join(lines) + "\n\t") if lines else "\n\t"
    replacement = f"{IOS_USAGE_START}{inner}{IOS_USAGE_END}"

    if IOS_USAGE_START not in content:
        closing = re.search(r"[ \t]*</dict>\s*</plist>", content)
        if not closing:
            compose_warning(
                f"no closing </dict></plist> found in {IOS_PLIST_FILE}; "
                f"SDK-declared iOS usage keys NOT applied"
            )
            return
        new_content = _replace_or_insert_marker_block(
            content,
            IOS_USAGE_START,
            IOS_USAGE_END,
            "\t" + replacement + "\n",
            closing.start(),
        )
    else:
        new_content = _replace_or_insert_marker_block(
            content, IOS_USAGE_START, IOS_USAGE_END, replacement, 0
        )

    if new_content != content:
        with open(IOS_PLIST_FILE, "w", encoding="utf-8") as f:
            f.write(new_content)
    print(
        f"[*] Successfully updated Info.plist with {len(lines) // 2} SDK-declared usage key(s)."
    )


def update_host_integration():
    """Inject SDK-declared host platform config that is not a permission
    (same ownership model as update_platform_permissions). Each installed
    SDK's manifest may carry, top-level and/or inside an app_type flavor —

        "host_integration": {
          "android_application_xml": ["<service android:name=... />", ...],
          "android_manifest_xml": ["<queries>...</queries>", ...],
          "android_main_activity": {
            "extends": "com.ryanheise.audioservice.AudioServiceActivity",
            "fragment_extends": "com.ryanheise.audioservice.AudioServiceFragmentActivity"
          },
          "ios_info_plist": {"UIBackgroundModes": ["audio"]}
        }

    - android_application_xml: whole elements placed inside <application>
      in a marker-owned block, regenerated from full state every run (a
      removed SDK's elements vanish). An element whose android:name the host
      already declares outside the block is skipped (host wins, never
      duplicated); the same name from two SDKs lands once.
    - android_manifest_xml: whole elements placed directly under <manifest>
      (e.g. a <queries> block for package visibility on Android 11+), in a
      marker-owned block just before <application>, regenerated from full
      state every run. An element the host already carries verbatim
      (whitespace-insensitive) outside the block is skipped, and the same
      element from two SDKs lands once. A separate <queries> element next
      to the host's own is valid: Android merges every <queries> it finds.
    - android_main_activity: MainActivity.kt / MainActivity.java is re-based
      from FlutterActivity to `extends` (from FlutterFragmentActivity to
      `fragment_extends` when given), adding the import. A file that already
      extends anything else - the target, or any other FlutterActivity
      subclass the host chose - is left untouched. Not reverted when the SDK
      goes: the subclass keeps working as a FlutterActivity.
    - ios_info_plist: array values per key. A key the host has no entry for
      is written in a marker-owned block before the closing </dict>; a key
      the host already declares as an <array> gets the missing values
      appended to its own array (no duplicates, so reruns are no-ops).
    """
    _update_android_application_xml()
    _update_android_manifest_xml()
    _update_main_activity()
    _update_ios_plist_arrays()


def _host_integration_entries(field):
    state = load_state()
    for pkg_name, pkg_data in sorted(state.get("packages", {}).items()):
        value = (pkg_data.get("host_integration") or {}).get(field)
        if value:
            yield pkg_name, value


_ANDROID_NAME_RE = re.compile(r'android:name\s*=\s*"([^"]+)"')


def _update_android_application_xml():
    wanted = {}
    for pkg_name, elements in _host_integration_entries("android_application_xml"):
        for element in elements:
            element = str(element).strip()
            if not element:
                continue
            m = _ANDROID_NAME_RE.search(element)
            name = m.group(1) if m else element
            if name in wanted:
                if wanted[name][1] != element:
                    print(
                        f"  [!] android application element '{name}' declared by both '{wanted[name][0]}' and '{pkg_name}' - keeping first"
                    )
                continue
            wanted[name] = (pkg_name, element)

    if not os.path.exists(ANDROID_MANIFEST_FILE):
        if wanted:
            compose_warning(
                f"compose skipped: {ANDROID_MANIFEST_FILE} missing; "
                f"{len(wanted)} SDK-declared Android application element(s) NOT applied"
            )
        return

    with open(ANDROID_MANIFEST_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    body_without_block = re.sub(
        re.escape(ANDROID_APP_XML_START) + r".*?" + re.escape(ANDROID_APP_XML_END),
        "",
        content,
        flags=re.DOTALL,
    )
    # Names on <application> children the host wrote itself (activity,
    # service, receiver, provider, meta-data ...) own their name.
    host_owned = set(_ANDROID_NAME_RE.findall(body_without_block))

    lines = [
        f"        {element}"
        for name, (_, element) in sorted(wanted.items())
        if name not in host_owned
    ]
    if ANDROID_APP_XML_START not in content and not lines:
        return
    inner = ("\n" + "\n".join(lines) + "\n        ") if lines else "\n        "
    replacement = f"{ANDROID_APP_XML_START}{inner}{ANDROID_APP_XML_END}"

    if ANDROID_APP_XML_START not in content:
        closing = re.search(r"[ \t]*</application>", content)
        if not closing:
            compose_warning(
                f"no </application> found in {ANDROID_MANIFEST_FILE} (self-closing "
                f"or absent); SDK-declared Android application elements NOT applied"
            )
            return
        new_content = _replace_or_insert_marker_block(
            content,
            ANDROID_APP_XML_START,
            ANDROID_APP_XML_END,
            "        " + replacement + "\n",
            closing.start(),
        )
    else:
        new_content = _replace_or_insert_marker_block(
            content, ANDROID_APP_XML_START, ANDROID_APP_XML_END, replacement, 0
        )

    if new_content != content:
        with open(ANDROID_MANIFEST_FILE, "w", encoding="utf-8") as f:
            f.write(new_content)
    print(
        f"[*] Successfully updated AndroidManifest.xml with {len(lines)} SDK-declared application element(s)."
    )


def _normalize_xml(text):
    return re.sub(r"\s+", " ", re.sub(r">\s+<", "><", str(text))).strip()


def _update_android_manifest_xml():
    wanted = {}
    for pkg_name, elements in _host_integration_entries("android_manifest_xml"):
        for element in elements:
            element = str(element).strip()
            if not element:
                continue
            wanted.setdefault(_normalize_xml(element), element)

    if not os.path.exists(ANDROID_MANIFEST_FILE):
        if wanted:
            compose_warning(
                f"compose skipped: {ANDROID_MANIFEST_FILE} missing; "
                f"{len(wanted)} SDK-declared Android manifest element(s) NOT applied"
            )
        return

    with open(ANDROID_MANIFEST_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    body_without_block = re.sub(
        re.escape(ANDROID_MANIFEST_XML_START)
        + r".*?"
        + re.escape(ANDROID_MANIFEST_XML_END),
        "",
        content,
        flags=re.DOTALL,
    )
    # An element the host already wrote itself (same markup, whitespace
    # aside) is host-owned: injecting it again would only duplicate it.
    host_body = _normalize_xml(body_without_block)

    lines = [
        f"    {element}" for key, element in wanted.items() if key not in host_body
    ]
    if ANDROID_MANIFEST_XML_START not in content and not lines:
        return
    inner = ("\n" + "\n".join(lines) + "\n    ") if lines else "\n    "
    replacement = f"{ANDROID_MANIFEST_XML_START}{inner}{ANDROID_MANIFEST_XML_END}"

    if ANDROID_MANIFEST_XML_START not in content:
        opening = re.search(r"[ \t]*<application\b", content)
        if not opening:
            compose_warning(
                f"no <application> found in {ANDROID_MANIFEST_FILE}; "
                f"SDK-declared Android manifest elements NOT applied"
            )
            return
        new_content = _replace_or_insert_marker_block(
            content,
            ANDROID_MANIFEST_XML_START,
            ANDROID_MANIFEST_XML_END,
            "    " + replacement + "\n",
            opening.start(),
        )
    else:
        new_content = _replace_or_insert_marker_block(
            content,
            ANDROID_MANIFEST_XML_START,
            ANDROID_MANIFEST_XML_END,
            replacement,
            0,
        )

    if new_content != content:
        with open(ANDROID_MANIFEST_FILE, "w", encoding="utf-8") as f:
            f.write(new_content)
    print(
        f"[*] Successfully updated AndroidManifest.xml with {len(lines)} SDK-declared manifest element(s)."
    )


def _find_main_activity():
    for sub in ("kotlin", "java"):
        root = os.path.join(ANDROID_SRC_DIR, sub)
        if not os.path.isdir(root):
            continue
        for dirpath, _, files in sorted(os.walk(root)):
            for fname in ("MainActivity.kt", "MainActivity.java"):
                if fname in files:
                    return os.path.join(dirpath, fname)
    return None


def _add_import(content, fqcn, kotlin):
    line = f"import {fqcn}" + ("" if kotlin else ";")
    if re.search(r"^import\s+" + re.escape(fqcn) + r"\s*;?\s*$", content, re.M):
        return content
    imports = list(re.finditer(r"^import\s+[^\n]*$", content, re.M))
    if imports:
        at = imports[-1].end()
        return content[:at] + "\n" + line + content[at:]
    pkg = re.search(r"^package\s+[^\n]*$", content, re.M)
    if pkg:
        at = pkg.end()
        return content[:at] + "\n\n" + line + content[at:]
    return line + "\n\n" + content


def _update_main_activity():
    chosen = None
    for pkg_name, spec in _host_integration_entries("android_main_activity"):
        if chosen is None:
            chosen = (pkg_name, spec)
        elif spec.get("extends") != chosen[1].get("extends"):
            compose_warning(
                f"android_main_activity: '{pkg_name}' wants {spec.get('extends')} but "
                f"'{chosen[0]}' already claimed {chosen[1].get('extends')}; keeping the first"
            )
    if chosen is None:
        return
    pkg_name, spec = chosen

    path = _find_main_activity()
    if not path:
        compose_warning(
            f"compose skipped: no MainActivity.kt/.java under {ANDROID_SRC_DIR}; "
            f"MainActivity base {spec['extends']} from {pkg_name} NOT applied"
        )
        return
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    kotlin = path.endswith(".kt")
    if kotlin:
        decl = re.search(
            r"(\bclass\s+MainActivity\s*(?:\([^)]*\))?\s*:\s*)([\w.]+)(\s*\(\s*\))",
            content,
        )
    else:
        decl = re.search(r"(\bclass\s+MainActivity\s+extends\s+)([\w.]+)()", content)
    if not decl:
        compose_warning(
            f"MainActivity in {path} declares no recognisable base class; "
            f"MainActivity base {spec['extends']} from {pkg_name} NOT applied"
        )
        return

    current = decl.group(2).rsplit(".", 1)[-1]
    if current == "FlutterActivity":
        target = spec["extends"]
    elif current == "FlutterFragmentActivity" and spec.get("fragment_extends"):
        target = spec["fragment_extends"]
    else:
        # Already the target, or a subclass the host chose: leave it be.
        if current not in (
            spec["extends"].rsplit(".", 1)[-1],
            str(spec.get("fragment_extends") or "").rsplit(".", 1)[-1],
        ):
            print(
                f"  [i] MainActivity extends {current}, not FlutterActivity; left untouched ({pkg_name} asked for {spec['extends']})"
            )
        return

    simple = target.rsplit(".", 1)[-1]
    new_content = content[: decl.start(2)] + simple + content[decl.end(2) :]
    new_content = _add_import(new_content, target, kotlin)
    with open(path, "w", encoding="utf-8") as f:
        f.write(new_content)
    print(f"[*] MainActivity now extends {simple} (from {pkg_name})")


def _update_ios_plist_arrays():
    wanted = {}
    for _, arrays in _host_integration_entries("ios_info_plist"):
        for key, values in arrays.items():
            key = str(key).strip()
            if not key:
                continue
            merged = wanted.setdefault(key, [])
            for value in values or []:
                if value not in merged:
                    merged.append(str(value))

    if not os.path.exists(IOS_PLIST_FILE):
        if wanted:
            compose_warning(
                f"compose skipped: {IOS_PLIST_FILE} missing; "
                f"{len(wanted)} SDK-declared iOS plist array(s) NOT applied"
            )
        return

    with open(IOS_PLIST_FILE, "r", encoding="utf-8") as f:
        content = f.read()
    original = content

    block_re = re.compile(
        re.escape(IOS_ARRAYS_START) + r".*?" + re.escape(IOS_ARRAYS_END), re.DOTALL
    )
    outside = block_re.sub("", content)

    block_lines = []
    for key in sorted(wanted):
        values = wanted[key]
        host = re.search(
            r"<key>" + re.escape(key) + r"</key>\s*<array>(.*?)</array>",
            outside,
            re.DOTALL,
        )
        if host:
            # Host owns the key: merge into its own array in place.
            have = set(re.findall(r"<string>([^<]*)</string>", host.group(1)))
            missing = [v for v in values if _xml_escape(v) not in have]
            if missing:
                m = re.search(
                    r"(<key>"
                    + re.escape(key)
                    + r"</key>\s*<array>)(.*?)([ \t]*</array>)",
                    content,
                    re.DOTALL,
                )
                indent = re.search(r"\n([ \t]*)</array>", m.group(0))
                close_indent = indent.group(1) if indent else "\t"
                item_indent = close_indent + "\t"
                body = m.group(2).rstrip(" \t")
                if not body.endswith("\n"):
                    body += "\n"
                body += "".join(
                    f"{item_indent}<string>{_xml_escape(v)}</string>\n" for v in missing
                )
                content = (
                    content[: m.start(2)]
                    + body
                    + close_indent
                    + "</array>"
                    + content[m.end(3) :]
                )
            continue
        if re.search(r"<key>" + re.escape(key) + r"</key>", outside):
            compose_warning(
                f"{IOS_PLIST_FILE} declares {key} but not as an <array>; "
                f"SDK-declared values {values} NOT applied"
            )
            continue
        block_lines.append(f"\t<key>{_xml_escape(key)}</key>")
        block_lines.append("\t<array>")
        block_lines.extend(f"\t\t<string>{_xml_escape(v)}</string>" for v in values)
        block_lines.append("\t</array>")

    if block_lines or IOS_ARRAYS_START in content:
        inner = ("\n" + "\n".join(block_lines) + "\n\t") if block_lines else "\n\t"
        replacement = f"{IOS_ARRAYS_START}{inner}{IOS_ARRAYS_END}"
        if IOS_ARRAYS_START in content:
            content = _replace_or_insert_marker_block(
                content, IOS_ARRAYS_START, IOS_ARRAYS_END, replacement, 0
            )
        else:
            closing = re.search(r"[ \t]*</dict>\s*</plist>", content)
            if not closing:
                compose_warning(
                    f"no closing </dict></plist> found in {IOS_PLIST_FILE}; "
                    f"SDK-declared iOS plist arrays NOT applied"
                )
                return
            content = _replace_or_insert_marker_block(
                content,
                IOS_ARRAYS_START,
                IOS_ARRAYS_END,
                "\t" + replacement + "\n",
                closing.start(),
            )

    if content != original:
        with open(IOS_PLIST_FILE, "w", encoding="utf-8") as f:
            f.write(content)
    print(f"[*] Info.plist arrays reconciled for {len(wanted)} SDK-declared key(s).")


def update_constants_overrides():
    state = load_state()
    imports = set()
    overrides = {}
    for pkg_name, pkg_data in sorted(state.get("packages", {}).items()):
        cfg = pkg_data.get("constants")
        if not cfg:
            continue
        if cfg.get("import"):
            imports.add(f"import '{cfg['import']}';")
        for field, expr in cfg.get("overrides", {}).items():
            overrides[field] = expr

    if not overrides:
        return

    if not os.path.exists(CONSTANTS_FILE):
        compose_warning(
            f"compose skipped: app_constants.dart file {CONSTANTS_FILE} missing; "
            f"AppConstants overrides NOT applied"
        )
        return

    with open(CONSTANTS_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    import_anchor = "import 'package:base_sdk/src/services/enums.dart';"
    # Compare import URIs, not raw text, so a reformatted or re-quoted
    # import (`import  "x";`) is recognised and not added a second time.
    existing_uris = set(re.findall(r"\bimport\s+['\"]([^'\"]+)['\"]", content))
    for imp in sorted(imports):
        uri = re.search(r"'([^']+)'", imp).group(1)
        if uri not in existing_uris:
            if import_anchor not in content:
                compose_warning(
                    f"import anchor {import_anchor} not found in {CONSTANTS_FILE}; "
                    f"constants import {imp} NOT applied"
                )
                continue
            content = content.replace(
                import_anchor,
                f"{import_anchor}\n{imp}",
                1,
            )
            existing_uris.add(uri)

    applied = 0
    for field, expr in overrides.items():
        pattern = (
            r"(static\s+(?:const\s+)?\w+(?:<[^>]*>)?\s+%s\s*=\s*).*?;"
            % re.escape(field)
        )
        new_content, n = re.subn(pattern, r"\1%s;" % expr, content, count=1)
        if n:
            content = new_content
            applied += 1
        else:
            compose_warning(
                f"constants override: field '{field}' not found in AppConstants; "
                f"override NOT applied"
            )

    if applied:
        with open(CONSTANTS_FILE, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"[*] overrode {applied} AppConstants field(s) from home SDK manifest")


INTEGRATION_END_MARKER = "// </rokct:integration>"


def _integration_start_marker(sdk_name, integration_id):
    return f"// <rokct:integration sdk={sdk_name} id={integration_id}>"


def _apply_layout_integration(
    content, sdk_name, integration_id, placeholder, replacement
):
    """Place one integration block in `content`; return (new_content, applied).

    The block is wrapped in per-SDK, per-integration markers. An existing
    marked block is rewritten in place (extra copies are removed), so a
    changed or reformatted replacement never piles up. A legacy unmarked copy
    of the exact replacement text (whitespace-insensitive) is wrapped instead
    of duplicated. Otherwise the block goes after the first placeholder only.
    The result is byte-identical across reruns with the same input.
    """
    start_marker = _integration_start_marker(sdk_name, integration_id)

    def block(indent):
        return (
            f"{indent}{start_marker}\n{replacement}\n{indent}{INTEGRATION_END_MARKER}"
        )

    marked = re.compile(
        r"^([ \t]*)"
        + re.escape(start_marker)
        + r"[ \t]*\r?\n.*?^[ \t]*"
        + re.escape(INTEGRATION_END_MARKER)
        + r"[ \t]*",
        re.MULTILINE | re.DOTALL,
    )
    matches = list(marked.finditer(content))
    if matches:
        first = matches[0]
        # Drop duplicate marked copies (with their line break), last first.
        for m in reversed(matches[1:]):
            tail = re.match(r"\r?\n", content[m.end() :])
            content = (
                content[: m.start()] + content[m.end() + (tail.end() if tail else 0) :]
            )
        content = (
            content[: first.start()] + block(first.group(1)) + content[first.end() :]
        )
        return content, True

    tokens = replacement.split()
    if tokens:
        legacy = re.compile(
            r"^[ \t]*" + r"\s+".join(re.escape(t) for t in tokens), re.MULTILINE
        )
        m = legacy.search(content)
        if m is None:
            legacy = re.compile(r"\s+".join(re.escape(t) for t in tokens))
            m = legacy.search(content)
        if m is not None:
            indent = re.match(r"[ \t]*", m.group(0)).group(0)
            content = content[: m.start()] + block(indent) + content[m.end() :]
            return content, True

    idx = content.find(placeholder)
    if idx < 0:
        return content, False
    line_start = content.rfind("\n", 0, idx) + 1
    prefix = content[line_start:idx]
    indent = prefix if prefix.strip() == "" else re.match(r"[ \t]*", prefix).group(0)
    after = idx + len(placeholder)
    content = content[:after] + "\n" + block(indent) + content[after:]
    return content, True


def update_layout_integrations():
    state = load_state()
    # Track layout file adjustments to rewrite them exactly once
    file_changes = {}

    for pkg_name, pkg_data in state.get("packages", {}).items():
        integrations = pkg_data.get("integrations", [])
        for index, integration in enumerate(integrations):
            target_rel = integration.get("target")
            placeholder = integration.get("placeholder")
            replacement = integration.get("replacement")

            if not target_rel or not placeholder or not replacement:
                compose_warning(
                    f"compose skipped: malformed integrations entry for SDK {pkg_name} "
                    f"(target={target_rel!r}, placeholder={placeholder!r}) - it needs "
                    f"non-empty 'target', 'placeholder' and 'replacement'; wiring NOT applied"
                )
                continue

            target_abs = os.path.join(PROJECT_ROOT, target_rel)
            if not os.path.exists(target_abs):
                compose_warning(
                    f"compose skipped: target file {target_rel} missing for SDK "
                    f"{pkg_name} (placeholder {placeholder}); wiring NOT applied"
                )
                continue

            # Read current file text (either original or accumulated in loop)
            content = file_changes.get(target_abs)
            if content is None:
                with open(target_abs, "r", encoding="utf-8") as f:
                    content = f.read()

            integration_id = integration.get("id", index)
            new_content, applied = _apply_layout_integration(
                content, pkg_name, integration_id, placeholder, replacement
            )
            if not applied:
                compose_warning(
                    f"marker {placeholder} not found in {target_rel} for SDK "
                    f"{pkg_name}; wiring NOT applied"
                )
                continue
            file_changes[target_abs] = new_content

    # Write back only files whose bytes actually changed
    for path, content in file_changes.items():
        with open(path, "r", encoding="utf-8") as f:
            if f.read() == content:
                continue
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(content)
        rel_path = os.path.relpath(path, PROJECT_ROOT).replace("\\", "/")
        print(f"[*] Applied widget layout integration in: {rel_path}")


def update_app_routes():
    """Injects AppRoutes.I method implementations into main.dart's
    _HostAppRoutes scaffold (see the base_sdk template) from each installed
    SDK's manifest.json "app_routes" list — e.g. auth_sdk declares
    replaceLoginRoute so every app that installs it gets real login
    navigation without hand-wiring it. A method is only injected if some
    installed SDK actually needs it; anything else keeps throwing via
    _HostAppRoutes' noSuchMethod. Apps that hand-edit main.dart (main.dart
    detects host edits and stops being overwritten by ensure_file/copy_dir)
    keep whatever they wrote instead — this only touches the marker block.

    An entry may additionally carry an optional "imports" list (FULL import
    lines, ${package} substituted) so the route classes its body references
    (LoginRoute, ScheduleRoute, ...) resolve in a fully generated main.dart —
    those lines land in the @generated-wiring-imports block via
    update_wiring_imports(), not here. Entries without "imports" keep working
    exactly as before.
    """
    if not os.path.exists(MAIN_FILE):
        compose_warning(
            f"compose skipped: main.dart file {MAIN_FILE} missing; "
            f"AppRoutes methods NOT applied"
        )
        return

    state = load_state()
    all_methods = []
    seen_methods = set()
    for pkg_name, pkg_data in state.get("packages", {}).items():
        for r in pkg_data.get("app_routes", []):
            method = r.get("method")
            params = r.get("params", "BuildContext context")
            body = r.get("body")
            if not method or not body:
                continue
            if method in seen_methods:
                print(
                    f"  [!] app_routes: {method} already provided by another SDK, skipping {pkg_name}'s"
                )
                continue
            seen_methods.add(method)
            all_methods.append(
                f"  @override\n  Future<Object?> {method}({params}) => {body}\n"
            )

    with open(MAIN_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    if "// @generated-approutes-start" not in content:
        if all_methods:
            compose_warning(
                f"marker // @generated-approutes-start not found in {MAIN_FILE}; "
                f"{len(all_methods)} AppRoutes method(s) NOT applied"
            )
        return

    methods_block = "\n".join(all_methods)
    replacement = f"  // @generated-approutes-start\n{methods_block}\n  // @generated-approutes-end"
    new_content = re.sub(
        r"  // @generated-approutes-start.*?// @generated-approutes-end",
        replacement,
        content,
        flags=re.DOTALL,
    )

    if new_content != content:
        with open(MAIN_FILE, "w", encoding="utf-8") as f:
            f.write(new_content)
        print(f"[*] Injected {len(all_methods)} AppRoutes method(s) into main.dart")


def update_onboarding_slides():
    """Injects OnboardingSlide entries into the onboarding shell's slide list
    (onboarding_sdk's templates/routes/onboarding_route_pages.dart, installed
    to lib/presentation/routes/onboarding_route_pages.dart) from each
    installed SDK's manifest.json "onboarding_slides" list — the exact same
    pattern update_app_routes() uses for main.dart's _HostAppRoutes block.
    e.g. lms_sdk declares its grade-capture slide so every app that installs
    lms_sdk + onboarding_sdk gets that step without hand-wiring it.

    Each entry is keyed by "id" (unique across SDKs — a duplicate id is
    skipped with a warning, like app_routes' duplicate methods) and sequenced
    by its integer "order" field. Two slides declaring the SAME order is
    surfaced with a warning, then both are kept and tie-broken
    deterministically by id — sequencing must be stable across recomposes,
    and dropping a slide silently would be worse than a suboptimal order.
    An entry's "body" is the OnboardingSlide(...) Dart expression injected
    verbatim (no trailing comma — added here); its optional "imports" list
    (package URIs, ${package} substituted) lands in the shell's
    @generated-onboarding-imports block so bodies can reference host
    composition symbols (e.g. an adapter living in lms_route_pages.dart).

    Apps without onboarding_sdk have no shell file — nothing to do. Apps
    that hand-edit the installed shell keep their edits (the file sync skips
    drifted files); this only rewrites the marker blocks.
    """
    state = load_state()
    slides = []
    all_imports = set()
    seen_ids = {}
    for pkg_name, pkg_data in state.get("packages", {}).items():
        for s in pkg_data.get("onboarding_slides", []):
            slide_id = s.get("id")
            body = s.get("body")
            if not slide_id or not body:
                continue
            if slide_id in seen_ids:
                print(
                    f"  [!] onboarding_slides: '{slide_id}' already provided by {seen_ids[slide_id]}, skipping {pkg_name}'s"
                )
                continue
            seen_ids[slide_id] = pkg_name
            try:
                order = int(s.get("order", 0))
            except (TypeError, ValueError):
                order = 0
            for imp in s.get("imports", []):
                imp = imp.replace("${package}", get_project_package_name())
                all_imports.add(f"import '{imp}';")
            slides.append((order, slide_id, pkg_name, body))

    # Surface order collisions instead of silently picking: keep every slide,
    # warn, and tie-break deterministically by id (already the sort key).
    orders_seen = {}
    for order, slide_id, pkg_name, _ in slides:
        orders_seen.setdefault(order, []).append((slide_id, pkg_name))
    for order, entries in sorted(orders_seen.items()):
        if len(entries) > 1:
            listing = ", ".join(f"'{sid}' ({pkg})" for sid, pkg in sorted(entries))
            print(
                f"  [!] onboarding_slides: order {order} declared by {listing} - keeping all, tie-broken by id; declare distinct orders to control the sequence"
            )

    if not os.path.exists(ONBOARDING_ROUTES_FILE):
        # No onboarding shell installed is normal for apps without
        # onboarding_sdk - but if some SDK DID declare slides, they are
        # being dropped, and that must not be silent.
        if slides:
            compose_warning(
                f"compose skipped: onboarding shell {ONBOARDING_ROUTES_FILE} missing "
                f"while SDK(s) {', '.join(sorted(set(s[2] for s in slides)))} declare "
                f"onboarding_slides; wiring NOT applied"
            )
        return

    slides.sort(key=lambda t: (t[0], t[1]))

    slide_blocks = []
    for order, slide_id, pkg_name, body in slides:
        lines = [f"      // {slide_id} (order {order}, from {pkg_name})"]
        for line in body.splitlines():
            lines.append(f"      {line}" if line.strip() else "")
        slide_blocks.append("\n".join(lines) + ",")
    slides_block = "\n".join(slide_blocks)

    with open(ONBOARDING_ROUTES_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    if "// @generated-onboarding-slides-start" not in content:
        if slides:
            compose_warning(
                f"marker // @generated-onboarding-slides-start not found in "
                f"{ONBOARDING_ROUTES_FILE}; {len(slides)} onboarding slide(s) NOT applied"
            )
        return

    imports_block = "\n".join(sorted(all_imports))
    imports_replacement = f"// @generated-onboarding-imports-start\n{imports_block}\n// @generated-onboarding-imports-end"
    new_content = re.sub(
        r"// @generated-onboarding-imports-start.*?// @generated-onboarding-imports-end",
        imports_replacement.replace("\\", "\\\\"),
        content,
        flags=re.DOTALL,
    )

    slides_replacement = f"      // @generated-onboarding-slides-start\n{slides_block}\n      // @generated-onboarding-slides-end"
    new_content = re.sub(
        r"      // @generated-onboarding-slides-start.*?// @generated-onboarding-slides-end",
        slides_replacement.replace("\\", "\\\\"),
        new_content,
        flags=re.DOTALL,
    )

    if new_content != content:
        with open(ONBOARDING_ROUTES_FILE, "w", encoding="utf-8") as f:
            f.write(new_content)
        print(
            f"[*] Injected {len(slides)} onboarding slide(s) into onboarding_route_pages.dart"
        )


def update_registration_steps():
    """Injects RegistrationStep entries into auth_sdk's registration-steps
    shell (auth_sdk's templates/routes/registration_step_pages.dart, installed
    to lib/presentation/routes/registration_step_pages.dart) from each
    installed SDK's manifest.json "registration_steps" list — the exact same
    composition pattern update_onboarding_slides() uses for the onboarding
    shell, applied to auth_sdk's register flow ("auth can do what we do with
    onboarding"). e.g. lms_sdk declares its school + grade capture steps so a
    student who registers directly (skipping onboarding) is still asked for
    school and grade, without auth_sdk ever learning what a school is.

    Each entry is keyed by "id" (unique across SDKs — a duplicate id is
    skipped with a warning, like app_routes' duplicate methods) and sequenced
    by its integer "order" field. Two steps declaring the SAME order is
    surfaced with a warning, then both are kept and tie-broken
    deterministically by id — sequencing must be stable across recomposes,
    and dropping a step silently would be worse than a suboptimal order.
    An entry's "body" is the RegistrationStep(...) Dart expression injected
    verbatim (no trailing comma — added here); per-step metadata such as
    skippable lives INSIDE that expression (RegistrationStep(skippable:
    ...)), not in the manifest, so the installer stays a dumb pipe. The
    optional "imports" list (package URIs, ${package} substituted) lands in
    the shell's @generated-registration-imports block so bodies can reference
    host composition symbols (e.g. the capture adapters living in
    lms_route_pages.dart).

    Apps without auth_sdk have no shell file — nothing to do. Apps that
    hand-edit the installed shell keep their edits (the file sync skips
    drifted files); this only rewrites the marker blocks.
    """
    state = load_state()
    steps = []
    all_imports = set()
    seen_ids = {}
    for pkg_name, pkg_data in state.get("packages", {}).items():
        for s in pkg_data.get("registration_steps", []):
            step_id = s.get("id")
            body = s.get("body")
            if not step_id or not body:
                continue
            if step_id in seen_ids:
                print(
                    f"  [!] registration_steps: '{step_id}' already provided by {seen_ids[step_id]}, skipping {pkg_name}'s"
                )
                continue
            seen_ids[step_id] = pkg_name
            try:
                order = int(s.get("order", 0))
            except (TypeError, ValueError):
                order = 0
            for imp in s.get("imports", []):
                imp = imp.replace("${package}", get_project_package_name())
                all_imports.add(f"import '{imp}';")
            steps.append((order, step_id, pkg_name, body))

    # Surface order collisions instead of silently picking: keep every step,
    # warn, and tie-break deterministically by id (already the sort key).
    orders_seen = {}
    for order, step_id, pkg_name, _ in steps:
        orders_seen.setdefault(order, []).append((step_id, pkg_name))
    for order, entries in sorted(orders_seen.items()):
        if len(entries) > 1:
            listing = ", ".join(f"'{sid}' ({pkg})" for sid, pkg in sorted(entries))
            print(
                f"  [!] registration_steps: order {order} declared by {listing} - keeping all, tie-broken by id; declare distinct orders to control the sequence"
            )

    if not os.path.exists(REGISTRATION_STEPS_FILE):
        # No auth shell installed is normal for apps without auth_sdk - but
        # if some SDK DID declare registration steps, they are being
        # dropped, and that must not be silent.
        if steps:
            compose_warning(
                f"compose skipped: registration shell {REGISTRATION_STEPS_FILE} missing "
                f"while SDK(s) {', '.join(sorted(set(s[2] for s in steps)))} declare "
                f"registration_steps; wiring NOT applied"
            )
        return

    steps.sort(key=lambda t: (t[0], t[1]))

    step_blocks = []
    for order, step_id, pkg_name, body in steps:
        lines = [f"      // {step_id} (order {order}, from {pkg_name})"]
        for line in body.splitlines():
            lines.append(f"      {line}" if line.strip() else "")
        step_blocks.append("\n".join(lines) + ",")
    steps_block = "\n".join(step_blocks)

    with open(REGISTRATION_STEPS_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    if "// @generated-registration-steps-start" not in content:
        if steps:
            compose_warning(
                f"marker // @generated-registration-steps-start not found in "
                f"{REGISTRATION_STEPS_FILE}; {len(steps)} registration step(s) NOT applied"
            )
        return

    imports_block = "\n".join(sorted(all_imports))
    imports_replacement = f"// @generated-registration-imports-start\n{imports_block}\n// @generated-registration-imports-end"
    new_content = re.sub(
        r"// @generated-registration-imports-start.*?// @generated-registration-imports-end",
        imports_replacement.replace("\\", "\\\\"),
        content,
        flags=re.DOTALL,
    )

    steps_replacement = f"      // @generated-registration-steps-start\n{steps_block}\n      // @generated-registration-steps-end"
    new_content = re.sub(
        r"      // @generated-registration-steps-start.*?// @generated-registration-steps-end",
        steps_replacement.replace("\\", "\\\\"),
        new_content,
        flags=re.DOTALL,
    )

    if new_content != content:
        with open(REGISTRATION_STEPS_FILE, "w", encoding="utf-8") as f:
            f.write(new_content)
        print(
            f"[*] Injected {len(steps)} registration step(s) into registration_step_pages.dart"
        )


def update_session_policy():
    """Injects the app's declared session policy into auth_sdk's installed
    auth_session_policy.dart shell (templates/routes/auth_session_policy.dart
    -> lib/presentation/routes/auth_session_policy.dart) — the seam that
    lets a composition say which account roles may sign in and where each
    lands, instead of the app keeping its own auth pages (manager: sellers
    only -> /main; driver: deliveryman -> /home, everyone else kept
    signed-in on /become-driver).

    Declared as manifest.json "session_policy" (top level or app_type
    flavor block, flavor winning):

        "session_policy": {
          "allowed_roles": [
            {"role": "seller", "landing_route": "/main"}
          ],
          "rejection_message_tr_key": "access.denied",
          "rejection_route": "/login"
        }

    allowed_roles maps each admitted role to the route PATH it lands on
    after sign-in (paths, not route classes — same ADR-005 bridge as
    '/registration-steps'); rejection_* are optional. An entry may use the
    FALLBACK role "*" (auth_sdk >= 1.4.0's DeclaredSessionPolicy.fallbackRole):
    an authenticated account whose role matches no other entry is then
    ADMITTED — token persisted, session KEPT — and lands on the fallback's
    route instead of being rejected. Driver's shape:

        "allowed_roles": [
          {"role": "deliveryman", "landing_route": "/home"},
          {"role": "*", "landing_route": "/become-driver"}
        ]

    Exact roles always win over "*" (auth_sdk resolves the exact landing
    first), and with a "*" entry nothing is ever rejected, so rejection_*
    become inert. A policy WITHOUT "*" keeps the reject behavior unchanged
    (manager's seller-only gate). The installer is a dumb pipe here — "*"
    is just another roleLandings key; the semantics live in auth_sdk — but
    it does reject a duplicated role (including two "*" entries), since the
    Dart map literal would silently keep only the last landing. Values are
    injected into single-quoted Dart string literals, so they must not
    contain quotes or backslashes — the installer stays a dumb pipe and
    rejects them instead of escaping.

    Two optional keys (auth_sdk >= 1.18.0, "Becoming a seller or driver"):
    "signup_app_role" is the role a sign-up in this app asks the backend for
    (register_user's app_role; the manager app sends "seller"), emitted as
    appRole; "allow_offline_accounts": true lets an account signed up
    offline on the phone sign in offline, landing where signup_app_role
    lands (the manager app: a seller can sign up and sell with no signal).
    Older auth_sdk has neither parameter, so declare them only with
    auth_sdk >= 1.18.0.

    Exactly zero or one installed SDK may declare a policy. Two apps'
    worth of login gates is not a tie to break silently (whichever lost
    would admit the wrong accounts), so like brand_hook this raises a hard
    error naming every declaring SDK.

    Apps without auth_sdk have no shell file — nothing to do. With no
    declaration the marker block is emptied, auth_sdk's built-in default
    policy stays in force, and login behaves exactly as before the seam
    existed (supacharge/minilauncher unchanged).
    """
    state = load_state()
    declared = {}
    for pkg_name, pkg_data in state.get("packages", {}).items():
        policy = pkg_data.get("session_policy")
        if policy and policy.get("allowed_roles"):
            declared[pkg_name] = policy

    if not os.path.exists(SESSION_POLICY_FILE):
        # No auth shell installed is normal for apps without auth_sdk - but
        # if some SDK DID declare a session policy, it is being dropped, and
        # that must not be silent.
        if declared:
            compose_warning(
                f"compose skipped: session-policy shell {SESSION_POLICY_FILE} missing "
                f"while SDK(s) {', '.join(sorted(declared))} declare a session_policy; "
                f"wiring NOT applied"
            )
        return

    if len(declared) > 1:
        names = ", ".join(f"'{n}'" for n in sorted(declared))
        raise RuntimeError(
            f"session_policy conflict: {len(declared)} installed SDKs ({names}) each declare "
            f"a session policy, but a composed app can only admit accounts under one. "
            f"Remove the declaration from every SDK but the app's home SDK."
        )

    def _lit(value, field):
        value = str(value)
        if "'" in value or "\\" in value or "\n" in value:
            raise RuntimeError(
                f"session_policy: {field} value {value!r} may not contain quotes, "
                f"backslashes or newlines — it is injected into a Dart string literal verbatim."
            )
        return f"'{value}'"

    body_lines = []
    if declared:
        pkg_name, policy = next(iter(declared.items()))
        landings = []
        seen_roles = set()
        for entry in policy.get("allowed_roles", []):
            role = entry.get("role")
            landing = entry.get("landing_route")
            if not role or not landing:
                print(
                    f"  [!] session_policy: skipping allowed_roles entry without role/landing_route in {pkg_name}"
                )
                continue
            if role in seen_roles:
                raise RuntimeError(
                    f"session_policy: role {role!r} declared more than once in {pkg_name}'s "
                    f"allowed_roles — the generated Dart map literal would silently keep only "
                    f"the last landing. Keep exactly one entry per role (including the '*' fallback)."
                )
            seen_roles.add(role)
            landings.append(
                f"      {_lit(role, 'role')}: {_lit(landing, 'landing_route')},"
            )
        if landings:
            body_lines.append(f"  // declared by {pkg_name}")
            body_lines.append("  AuthSessionPolicy.I = DeclaredSessionPolicy(")
            body_lines.append("    roleLandings: {")
            body_lines.extend(landings)
            body_lines.append("    },")
            msg = policy.get("rejection_message_tr_key")
            if msg:
                body_lines.append(
                    f"    rejectionMessageTrKey: {_lit(msg, 'rejection_message_tr_key')},"
                )
            route = policy.get("rejection_route")
            if route:
                body_lines.append(
                    f"    rejectionRoute: {_lit(route, 'rejection_route')},"
                )
            app_role = policy.get("signup_app_role")
            if app_role:
                body_lines.append(f"    appRole: {_lit(app_role, 'signup_app_role')},")
            allow_offline = policy.get("allow_offline_accounts")
            if allow_offline is not None and not isinstance(allow_offline, bool):
                raise RuntimeError(
                    f"session_policy: allow_offline_accounts in {pkg_name} must be "
                    f"true or false, not {allow_offline!r}."
                )
            if allow_offline:
                body_lines.append("    allowOfflineAccounts: true,")
            body_lines.append("  );")
    policy_block = "\n".join(body_lines)

    with open(SESSION_POLICY_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    if "// @generated-session-policy-start" not in content:
        if declared:
            compose_warning(
                f"marker // @generated-session-policy-start not found in "
                f"{SESSION_POLICY_FILE}; session policy from "
                f"{', '.join(sorted(declared))} NOT applied"
            )
        return

    replacement = f"  // @generated-session-policy-start\n{policy_block}\n  // @generated-session-policy-end"
    new_content = re.sub(
        r"  // @generated-session-policy-start.*?// @generated-session-policy-end",
        replacement.replace("\\", "\\\\"),
        content,
        flags=re.DOTALL,
    )

    if new_content != content:
        with open(SESSION_POLICY_FILE, "w", encoding="utf-8") as f:
            f.write(new_content)
        print(
            "[*] Injected session policy into auth_session_policy.dart"
            if policy_block
            else "[*] Cleared session policy in auth_session_policy.dart"
        )


def update_embedded_widgets():
    """Injects EmbeddedWidgets.I method implementations into main.dart's
    _HostEmbeddedWidgets scaffold (see the base_sdk template) from each
    installed SDK's manifest.json "embedded_widgets" list — the exact same
    pattern update_app_routes() uses for the _HostAppRoutes block. e.g.
    onboarding_sdk declares introPage so auth_sdk's "Skip" action can render
    the intro carousel without importing onboarding_sdk directly (ADR-005).
    A method is only injected if some installed SDK actually provides it;
    anything else keeps throwing a descriptive StateError via
    _HostEmbeddedWidgets' noSuchMethod rather than silently rendering a
    blank widget.

    Entry shape mirrors app_routes: {"method", "params" (optional, defaults
    to no parameters), "body" (Dart statements, e.g. "return const
    OnboardingIntroRouteView();"), "imports" (optional FULL import lines,
    ${package} substituted, landing in the @generated-wiring-imports block
    via update_wiring_imports())}. The same method declared by two SDKs keeps
    the first SDK's implementation, like app_routes — but loudly: both SDK
    names and the method are printed so the collision is fixed at the
    manifests, not discovered at runtime.

    Older host main.dart files predating the _HostEmbeddedWidgets scaffold
    have no markers — nothing to do there beyond a printed notice; this only
    rewrites the marker block.
    """
    if not os.path.exists(MAIN_FILE):
        compose_warning(
            f"compose skipped: main.dart file {MAIN_FILE} missing; "
            f"EmbeddedWidgets methods NOT applied"
        )
        return

    state = load_state()
    all_methods = []
    seen_methods = {}
    for pkg_name, pkg_data in state.get("packages", {}).items():
        for w in pkg_data.get("embedded_widgets", []):
            method = w.get("method")
            params = w.get("params", "")
            body = w.get("body")
            if not method or not body:
                continue
            if method in seen_methods:
                print(
                    f"  [!] WARNING: embedded_widgets conflict: '{method}' is declared by both '{seen_methods[method]}' and '{pkg_name}' - keeping '{seen_methods[method]}'s implementation and skipping '{pkg_name}'s. Remove one manifest declaration to resolve this."
                )
                continue
            seen_methods[method] = pkg_name
            body_lines = "\n".join(
                f"    {line}" if line.strip() else "" for line in body.splitlines()
            )
            all_methods.append(
                f"  @override\n  Widget {method}({params}) {{\n{body_lines}\n  }}\n"
            )

    with open(MAIN_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    if "// @generated-embeddedwidgets-start" not in content:
        if all_methods:
            compose_warning(
                f"marker // @generated-embeddedwidgets-start not found in {MAIN_FILE} "
                f"(older host template); {len(all_methods)} EmbeddedWidgets method(s) NOT applied"
            )
        else:
            print(
                "  [i] main.dart has no @generated-embeddedwidgets markers (older host template) - skipping embedded-widget injection"
            )
        return

    methods_block = "\n".join(all_methods)
    replacement = f"  // @generated-embeddedwidgets-start\n{methods_block}\n  // @generated-embeddedwidgets-end"
    new_content = re.sub(
        r"  // @generated-embeddedwidgets-start.*?// @generated-embeddedwidgets-end",
        lambda _: replacement,
        content,
        flags=re.DOTALL,
    )

    if new_content != content:
        with open(MAIN_FILE, "w", encoding="utf-8") as f:
            f.write(new_content)
        print(
            f"[*] Injected {len(all_methods)} EmbeddedWidgets method(s) into main.dart"
        )


def update_brand_hook():
    """Injects the ONE brand-hook call into main() (the base_sdk template's
    @generated-brandhook block, placed before the SystemChrome setup so the
    palette lands in the shared AppStyle tokens before the first frame — the
    kernel ships neutral defaults only). Declared per-SDK as manifest.json
    "brand_hook": {"body": "applyAppBrandColors();", "imports": [...]} —
    normally by the home SDK, whose installed theme template defines the
    hook function.

    Exactly zero or one installed SDK may declare it. Two SDKs both claiming
    the brand is not a tie to break silently — whichever lost would ship an
    app wearing the wrong brand — so this raises a hard error naming every
    declaring SDK instead of picking one.

    Older host main.dart files predating the marker get a printed notice and
    no changes; this only rewrites the marker block.
    """
    if not os.path.exists(MAIN_FILE):
        compose_warning(
            f"compose skipped: main.dart file {MAIN_FILE} missing; "
            f"brand hook NOT applied"
        )
        return

    state = load_state()
    declared = {}
    for pkg_name, pkg_data in state.get("packages", {}).items():
        hook = pkg_data.get("brand_hook")
        if hook and hook.get("body"):
            declared[pkg_name] = hook

    if len(declared) > 1:
        names = ", ".join(f"'{n}'" for n in sorted(declared))
        raise RuntimeError(
            f"brand_hook conflict: {len(declared)} installed SDKs ({names}) each declare "
            'a "brand_hook" in their manifest, but at most ONE may own the app\'s brand '
            "- the hook runs exactly once before the first frame. Remove the "
            '"brand_hook" key from every manifest except the one true brand owner '
            "(normally the home SDK) and recompose."
        )

    body_lines = []
    for pkg_name, hook in declared.items():
        for line in hook["body"].splitlines():
            body_lines.append(f"  {line}" if line.strip() else "")
    # The app's own theme override (custom/theme.dart) runs after the SDK
    # brand hook so it wins over the SDK palette.
    custom_theme = has_custom_file("theme.dart")
    if custom_theme:
        body_lines.append(f"  {CUSTOM_THEME_IMPORT_ALIAS}.applyCustomTheme();")

    with open(MAIN_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    if "// @generated-brandhook-start" not in content:
        if custom_theme:
            compose_warning(
                f"marker // @generated-brandhook-start not found in {MAIN_FILE} "
                f"(older host template); custom/theme.dart NOT applied"
            )
        if declared:
            compose_warning(
                f"marker // @generated-brandhook-start not found in {MAIN_FILE} "
                f"(older host template); brand hook from "
                f"{', '.join(sorted(declared))} NOT applied"
            )
        else:
            print(
                "  [i] main.dart has no @generated-brandhook markers (older host template) - skipping brand-hook injection"
            )
        return

    hook_block = "\n".join(body_lines)
    replacement = (
        f"  // @generated-brandhook-start\n{hook_block}\n  // @generated-brandhook-end"
    )
    new_content = re.sub(
        r"  // @generated-brandhook-start.*?// @generated-brandhook-end",
        lambda _: replacement,
        content,
        flags=re.DOTALL,
    )

    if new_content != content:
        with open(MAIN_FILE, "w", encoding="utf-8") as f:
            f.write(new_content)
        print(
            f"[*] Injected brand hook from {', '.join(sorted(declared)) or 'no SDK'} into main.dart"
        )


def _update_main_hooks(state_key, marker, label):
    """Shared engine for update_di_hooks()/update_boot_hooks(): regenerates
    ONE marker-owned block in main.dart from every installed SDK's
    manifest.json list named `state_key` — the exact same composition
    pattern update_registration_steps() applies to auth_sdk's shell, aimed
    at main() instead of a route shell.

    Entry schema (identical for both keys, flavor-gatable under an
    "app_type" block like every other manifest list):

        {"id": "<unique across SDKs>",
         "order": <int, optional, default 0>,
         "body": "<Dart statements, injected verbatim>",
         "imports": ["<FULL import lines, ${package} substituted>", ...]}

    Each entry is keyed by "id" (a duplicate id is skipped with a loud
    warning naming both SDKs, like app_routes' duplicate methods) and
    sequenced by its integer "order" field. Two entries declaring the SAME
    order is surfaced with a warning, then both are kept and tie-broken
    deterministically by id — sequencing must be stable across recomposes,
    and dropping a hook silently would be worse than a suboptimal order.
    "body" is injected verbatim (statement lines, not an expression — no
    comma handling); its optional "imports" list ships FULL import lines
    that land in the @generated-wiring-imports block via
    update_wiring_imports(), same as app_routes/embedded_widgets/brand_hook.

    A removed SDK's hooks vanish on the next regeneration — the block is
    rebuilt from full state every run. Older host main.dart files predating
    the markers get a printed notice and no changes; this only rewrites the
    marker block.
    """
    if not os.path.exists(MAIN_FILE):
        compose_warning(
            f"compose skipped: main.dart file {MAIN_FILE} missing; {label}s NOT applied"
        )
        return

    state = load_state()
    hooks = []
    seen_ids = {}
    for pkg_name, pkg_data in state.get("packages", {}).items():
        for h in pkg_data.get(state_key, []):
            hook_id = h.get("id")
            body = h.get("body")
            if not hook_id or not body:
                continue
            if hook_id in seen_ids:
                print(
                    f"  [!] {state_key}: '{hook_id}' already provided by {seen_ids[hook_id]}, skipping {pkg_name}'s"
                )
                continue
            seen_ids[hook_id] = pkg_name
            try:
                order = int(h.get("order", 0))
            except (TypeError, ValueError):
                order = 0
            hooks.append((order, hook_id, pkg_name, body))

    # Surface order collisions instead of silently picking: keep every hook,
    # warn, and tie-break deterministically by id (already the sort key).
    orders_seen = {}
    for order, hook_id, pkg_name, _ in hooks:
        orders_seen.setdefault(order, []).append((hook_id, pkg_name))
    for order, entries in sorted(orders_seen.items()):
        if len(entries) > 1:
            listing = ", ".join(f"'{hid}' ({pkg})" for hid, pkg in sorted(entries))
            print(
                f"  [!] {state_key}: order {order} declared by {listing} - keeping all, tie-broken by id; declare distinct orders to control the sequence"
            )

    hooks.sort(key=lambda t: (t[0], t[1]))

    hook_blocks = []
    for order, hook_id, pkg_name, body in hooks:
        lines = [f"  // {hook_id} (order {order}, from {pkg_name})"]
        for line in body.splitlines():
            lines.append(f"  {line}" if line.strip() else "")
        hook_blocks.append("\n".join(lines))
    hooks_block = "\n".join(hook_blocks)

    with open(MAIN_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    if f"// {marker}-start" not in content:
        if hooks:
            compose_warning(
                f"marker // {marker}-start not found in {MAIN_FILE} "
                f"(older host template); {len(hooks)} {label}(s) NOT applied"
            )
        else:
            print(
                f"  [i] main.dart has no @{marker.lstrip('@')} markers (older host template) - skipping {label} injection"
            )
        return

    replacement = f"  // {marker}-start\n{hooks_block}\n  // {marker}-end"
    new_content = re.sub(
        rf"  // {re.escape(marker)}-start.*?// {re.escape(marker)}-end",
        lambda _: replacement,
        content,
        flags=re.DOTALL,
    )

    if new_content != content:
        with open(MAIN_FILE, "w", encoding="utf-8") as f:
            f.write(new_content)
        print(f"[*] Injected {len(hooks)} {label}(s) into main.dart")


def update_di_hooks():
    """Injects SDK-declared DI statements into main.dart's
    @generated-di-hooks block (directly AFTER the @generated-sdk-di block,
    so hook bodies can resolve anything the *SdkDependencies.register calls
    just registered — base_sdk singletons included). Declared per-SDK as
    manifest.json "di_hooks", normally inside an app_type flavor block:
    e.g. orders_sdk's manager block registers its role DI
    (ManagerOrdersDependencies.register) and the ADR-005 facade adapters
    living in its OWN installed orders_adapters.dart (host-composition code,
    reachable via ${package} imports). See _update_main_hooks for the entry
    schema and conflict semantics."""
    _update_main_hooks("di_hooks", "@generated-di-hooks", "DI hook")


def update_boot_hooks():
    """Injects SDK-declared boot statements into main.dart's
    @generated-boot-hooks block (at the TOP of main(), right after
    WidgetsFlutterBinding.ensureInitialized() and before the brand hook —
    this generalizes brand_hook, which stays as-is for the one brand call).
    Declared per-SDK as manifest.json "boot_hooks": e.g. comms_sdk (push
    owner) declares the Firebase/FCM boot, a splash-holding app declares
    FlutterNativeSplash.preserve. Bodies may await — the template's main()
    is async. See _update_main_hooks for the entry schema and conflict
    semantics."""
    _update_main_hooks("boot_hooks", "@generated-boot-hooks", "boot hook")


def update_wiring_imports():
    """Regenerates main.dart's @generated-wiring-imports block (directly
    below the @generated-sdk-imports block) from the optional "imports"
    lists of every installed SDK's app_routes, embedded_widgets,
    brand_hook, di_hooks and boot_hooks declarations. Each entry ships FULL import lines (e.g.
    "import 'package:${package}/presentation/routes/app_router.dart';",
    ${package} substituted here) so the symbols its injected body references
    resolve in a fully generated main.dart without hand-written imports.
    Collected from full state, deduped and sorted — a removed SDK's imports
    vanish on the next regeneration, same as every other marker block.

    Older host main.dart files predating the marker get a printed notice and
    no changes; this only rewrites the marker block.
    """
    if not os.path.exists(MAIN_FILE):
        compose_warning(
            f"compose skipped: main.dart file {MAIN_FILE} missing; "
            f"wiring imports NOT applied"
        )
        return

    state = load_state()
    package_name = get_project_package_name()
    all_imports = set()
    for pkg_name, pkg_data in state.get("packages", {}).items():
        wiring_entries = list(pkg_data.get("app_routes", []))
        wiring_entries += pkg_data.get("embedded_widgets", [])
        wiring_entries += pkg_data.get("di_hooks", [])
        wiring_entries += pkg_data.get("boot_hooks", [])
        if pkg_data.get("brand_hook"):
            wiring_entries.append(pkg_data["brand_hook"])
        for entry in wiring_entries:
            for imp in entry.get("imports", []) or []:
                imp = imp.replace("${package}", package_name).strip()
                if imp:
                    all_imports.add(imp)
    if has_custom_file("theme.dart"):
        all_imports.add(
            f"import 'package:{package_name}/{CUSTOM_DIRNAME}/theme.dart' as {CUSTOM_THEME_IMPORT_ALIAS};"
        )

    with open(MAIN_FILE, "r", encoding="utf-8") as f:
        content = f.read()

    if "// @generated-wiring-imports-start" not in content:
        if all_imports:
            compose_warning(
                f"marker // @generated-wiring-imports-start not found in {MAIN_FILE} "
                f"(older host template); {len(all_imports)} wiring import(s) NOT applied"
            )
        else:
            print(
                "  [i] main.dart has no @generated-wiring-imports markers (older host template) - skipping wiring-import injection"
            )
        return

    imports_block = "\n".join(sorted(all_imports))
    replacement = f"// @generated-wiring-imports-start\n{imports_block}\n// @generated-wiring-imports-end"
    new_content = re.sub(
        r"// @generated-wiring-imports-start.*?// @generated-wiring-imports-end",
        lambda _: replacement,
        content,
        flags=re.DOTALL,
    )

    if new_content != content:
        with open(MAIN_FILE, "w", encoding="utf-8") as f:
            f.write(new_content)
        print(f"[*] Injected {len(all_imports)} wiring import(s) into main.dart")


if __name__ == "__main__":
    update_router_table()
    update_main_dependencies()
    update_database_registration()
    update_platform_permissions()
    update_host_integration()
    update_layout_integrations()
    update_app_routes()
    update_onboarding_slides()
    update_registration_steps()
    update_session_policy()
    update_embedded_widgets()
    update_brand_hook()
    update_di_hooks()
    update_boot_hooks()
    update_wiring_imports()
