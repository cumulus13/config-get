#!/usr/bin/env python3

# File: config_get/core.py
# Author: Hadi Cahyadi <cumulus13@gmail.com>
# Date: 2026-02-25
# Description: Core implementation of config-get: cross-platform configuration file discovery and reading.
# Homepage: https://github.com/cumulus13/config-get
# License: MIT

"""
Core implementation of config-get: cross-platform configuration file discovery and reading.

Supports: .env, .ini, .toml, .json, .yml/.yaml formats
Platforms: Windows, Linux, macOS
"""

from __future__ import annotations

import json
import logging
import os
import sys
from configparser import ConfigParser
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Optional dependencies
# ---------------------------------------------------------------------------
try:
    import toml as _toml_lib
    HAS_TOML = True
    _TOML_NATIVE = False
except ImportError:
    try:
        import tomllib as _toml_lib  # type: ignore[no-redef]  # Python 3.11+
        HAS_TOML = True
        _TOML_NATIVE = True
    except ImportError:
        HAS_TOML = False
        _TOML_NATIVE = False
        _toml_lib = None  # type: ignore[assignment]

try:
    import yaml as _yaml_lib
    HAS_YAML = True
except ImportError:
    HAS_YAML = False
    _yaml_lib = None  # type: ignore[assignment]



# ---------------------------------------------------------------------------
# Supported extensions (ordered by priority)
# ---------------------------------------------------------------------------
SUPPORTED_EXTENSIONS = [".env", ".ini", ".toml", ".json", ".yml", ".yaml"]


def _resolve_names(config_file: str):
    """
    Return (original_filename, [variant_filenames]) for a given config_file arg.

    Rules:
    - ".mpdl"   -> exact dotfile, no known ext -> search ".mpdl" first, then ".mpdl.ini" etc.
    - ".env"    -> exact dotfile
    - "app"     -> no ext -> search "app.ini", "app.toml", "app.json", "app.yml", "app.yaml", ".env"
    - "app.ini" -> explicit ext -> search only "app.ini"
    """
    p = Path(config_file)
    name = p.name      # ".mpdl", "app.ini", "app", ".env"
    suffix = p.suffix  # "", ".ini", ".toml", etc.
    stem = p.stem      # ".mpdl", "app", "app", ".env"

    original = name

    if suffix:
        # Explicit extension: only search for that exact file
        variants: List[str] = []
    else:
        # No extension (dotfile or bare stem): add format variants
        variants = [
            f"{stem}.ini",
            f"{stem}.toml",
            f"{stem}.json",
            f"{stem}.yml",
            f"{stem}.yaml",
        ]
        if original != ".env":
            variants.append(".env")

    return original, variants


def _build_search_paths(config_file: str, config_dir: str) -> List[Path]:
    """
    Build a prioritised, deduplicated list of candidate config file paths.

    Exact filename is always checked first in every directory before
    format variants, so ".mpdl" in USERPROFILE will be found correctly.
    """
    original, variants = _resolve_names(config_file)
    cd = config_dir

    def _candidates(base: Path) -> List[Path]:
        result = [base / original]
        result.extend(base / v for v in variants)
        return result

    roots: List[Path] = []

    if sys.platform == "win32":
        appdata = Path(os.path.expandvars("%APPDATA%"))
        userprofile = Path(os.path.expandvars("%USERPROFILE%"))
        if cd:
            roots += [appdata / cd, userprofile / cd]
        roots += [appdata, userprofile]
    else:
        home = Path(os.path.expanduser("~"))
        if cd:
            roots += [home / cd, home / ".config" / cd]
        roots += [home / ".config", home]

    cwd = Path.cwd()
    if cd:
        roots.append(cwd / cd)
    roots.append(cwd)

    paths: List[Path] = []
    for root in roots:
        paths.extend(_candidates(root))

    # Deduplicate preserving priority order
    seen: set = set()
    unique: List[Path] = []
    for p in paths:
        if p not in seen:
            seen.add(p)
            unique.append(p)

    return unique


def get_config_file(
    config_file: str = ".env",
    config_dir: str = "",
    *,
    create: bool = False,
) -> Optional[Path]:
    """
    Locate an existing configuration file across standard platform directories.

    Handles all filename styles correctly:
    - Dotfiles with no extension: ``.mpdl``, ``.env``, ``.myapp``
    - Bare stem: ``myapp``  (searches ``myapp.ini``, ``myapp.toml``, etc.)
    - Explicit format: ``myapp.toml``, ``config.json``

    Parameters
    ----------
    config_file : str
        Filename or stem to locate. Defaults to ``".env"``.
    config_dir : str
        Optional application-specific sub-directory.
    create : bool
        Create the file if not found and return its path.

    Returns
    -------
    Path or None
    """
    candidates = _build_search_paths(config_file, config_dir)

    for candidate in candidates:
        if candidate.is_file():
            logger.debug("Config file found: %s", candidate)
            return candidate

    logger.debug("No config file found for '%s' in dir '%s'.", config_file, config_dir)

    if create:
        if sys.platform == "win32":
            base = Path(os.path.expandvars("%USERPROFILE%"))
        else:
            base = Path(os.path.expanduser("~")) / ".config"
        if config_dir:
            base = base / config_dir
        base.mkdir(parents=True, exist_ok=True)
        new_file = base / Path(config_file).name
        new_file.touch(exist_ok=True)
        logger.info("Created new config file: %s", new_file)
        return new_file

    return None


# ---------------------------------------------------------------------------
# Format detection
# ---------------------------------------------------------------------------

def _detect_format(path: Path) -> str:
    """
    Detect config format from extension; for dotfiles with no recognised
    extension, peek at content to auto-detect.
    """
    ext = path.suffix.lower()

    if ext in (".ini", ".cfg"):
        return "ini"
    if ext == ".toml":
        return "toml"
    if ext == ".json":
        return "json"
    if ext in (".yml", ".yaml"):
        return "yaml"
    if ext == ".env":
        return "env"

    # No/unrecognised extension: inspect first meaningful line
    try:
        with path.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("{"):
                    return "json"
                if line.startswith("[") and line.endswith("]"):
                    return "ini"
                if "=" in line:
                    _, _, val = line.partition("=")
                    val = val.strip()
                    # TOML uses quoted strings and booleans
                    if val.startswith('"') or val.startswith("'") or val.lower() in ("true", "false"):
                        return "toml"
                    return "env"
                break
    except OSError:
        pass

    return "env"


# ---------------------------------------------------------------------------
# Parsers
# ---------------------------------------------------------------------------

def _detect_encoding(path: Path) -> str:
    """Detect file encoding by checking for BOM markers."""
    with path.open("rb") as fh:
        raw = fh.read(4)
    if raw[:3] == b"\xef\xbb\xbf":
        return "utf-8-sig"
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return "utf-16"
    if raw[:4] in (b"\xff\xfe\x00\x00", b"\x00\x00\xfe\xff"):
        return "utf-32"
    return "utf-8"


def _parse_env(path: Path) -> Dict[str, Any]:
    """
    Parse a KEY=VALUE file (dotenv / shell export style).

    Handles:
    - Any file extension (or none): .env, .mpdl, .conf, .cfg, no-ext, etc.
    - Windows CRLF and Unix LF line endings
    - UTF-8, UTF-8-BOM, UTF-16 encodings
    - Inline comments:  KEY=value  # comment
    - Quoted values:    KEY="hello world"  or  KEY='hello'
    - export prefix:    export KEY=value
    - Blank lines and # comment lines are skipped
    """
    encoding = _detect_encoding(path)

    result: Dict[str, Any] = {}
    with path.open(encoding=encoding, errors="replace", newline="") as fh:
        for lineno, line in enumerate(fh, 1):
            # Normalise line endings
            raw = line.rstrip("\r\n").strip()
            if not raw or raw.startswith("#"):
                continue
            # Strip optional "export " prefix (shell style)
            if raw.startswith("export "):
                raw = raw[7:].strip()
            if "=" not in raw:
                logger.debug("Line %d skipped (no '='): %s", lineno, raw)
                continue
            key, _, value = raw.partition("=")
            key = key.strip()
            if not key:
                continue
            # Strip inline comment (but only outside quotes)
            value = _strip_inline_comment(value)
            value = value.strip()
            # Strip surrounding quotes
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                value = value[1:-1]
            result[key] = value
    return result


def _strip_inline_comment(value: str) -> str:
    """Remove inline # comment, respecting quoted strings."""
    in_quote: Optional[str] = None
    for i, ch in enumerate(value):
        if ch in ('"', "'") and in_quote is None:
            in_quote = ch
        elif ch == in_quote:
            in_quote = None
        elif ch == "#" and in_quote is None:
            return value[:i]
    return value


def _parse_ini(path: Path) -> Dict[str, Any]:
    """Parse .ini/.cfg into a nested dict keyed by section."""
    parser = ConfigParser()
    parser.read(path, encoding="utf-8")
    result: Dict[str, Any] = {}
    for section in parser.sections():
        result[section] = dict(parser.items(section))
    if parser.defaults():
        result.setdefault("DEFAULT", dict(parser.defaults()))
    return result


def _parse_toml(path: Path) -> Dict[str, Any]:
    if not HAS_TOML:
        raise ImportError(
            "TOML support requires 'toml' (pip install toml) or Python >= 3.11."
        )
    if _TOML_NATIVE:
        with path.open("rb") as fh:
            return _toml_lib.load(fh)  # type: ignore[union-attr]
    return _toml_lib.load(str(path))  # type: ignore[union-attr]


def _parse_json(path: Path) -> Dict[str, Any]:
    with path.open(encoding="utf-8") as fh:
        return json.load(fh)


def _parse_yaml(path: Path) -> Dict[str, Any]:
    if not HAS_YAML:
        raise ImportError("YAML support requires 'pyyaml' (pip install pyyaml).")
    with path.open(encoding="utf-8") as fh:
        return _yaml_lib.safe_load(fh) or {}  # type: ignore[union-attr]


_FORMAT_PARSERS: Dict[str, Any] = {
    "env":  _parse_env,
    "ini":  _parse_ini,
    "toml": _parse_toml,
    "json": _parse_json,
    "yaml": _parse_yaml,
}


def _parse_config(path: Path) -> Dict[str, Any]:
    """Detect format and dispatch to the correct parser."""
    fmt = _detect_format(path)
    parser_fn = _FORMAT_PARSERS.get(fmt)
    if parser_fn is None:
        raise ValueError(f"No parser for detected format '{fmt}' (file: {path})")
    try:
        return parser_fn(path)
    except Exception as exc:
        raise RuntimeError(f"Failed to parse '{path}' as {fmt}: {exc}") from exc


# ---------------------------------------------------------------------------
# Main class
# ---------------------------------------------------------------------------

class ConfigGet(dict):
    """
    Cross-platform configuration file locator and reader.

    Inherits directly from ``dict`` — every dict method works out of the box:
    ``cfg.items()``, ``cfg.keys()``, ``cfg.values()``, ``cfg.get(key)``,
    ``cfg[key]``, ``key in cfg``, ``len(cfg)``, ``dict(cfg)``, etc.

    Handles any filename style:
    - Dotfiles:  ``.mpdl``, ``.env``, ``.myapp``
    - Bare stem: ``myapp``  → searches ``myapp.ini``, ``myapp.toml`` …
    - Explicit:  ``myapp.toml``, ``config.json``

    Format is auto-detected from extension; for extension-less files the
    content is inspected automatically.

    Parameters
    ----------
    config_file : str
        Filename or stem. Examples: ``".mpdl"``, ``"myapp"``, ``"config.toml"``.
    config_dir : str
        Optional application sub-directory.
    auto_load : bool
        Load immediately on instantiation (default: ``True``).
    create : bool
        Create an empty file if none found (default: ``False``).

    Examples
    --------
    >>> cfg = ConfigGet(".mpdl")
    >>> cfg.items()
    dict_items([('MPD_HOST', '192.168.1.1'), ...])
    >>> cfg["MPD_HOST"]
    '192.168.1.1'
    >>> cfg.get("MPD_PORT", "6600")
    '6603'
    >>> dict(cfg)
    {'MPD_HOST': '192.168.1.1', ...}
    """

    def __init__(
        self,
        config_file: str = ".env",
        config_dir: str = "",
        *,
        auto_load: bool = True,
        create: bool = False,
    ) -> None:
        super().__init__()
        self._config_file = config_file
        self._config_dir = config_dir
        self._create = create
        self.path: Optional[Path] = None
        self.data: Dict[str, Any] = {}

        if auto_load:
            self.load()

    # ------------------------------------------------------------------
    # Discovery & loading
    # ------------------------------------------------------------------

    def find(self) -> Optional[Path]:
        """Find the configuration file path without loading it."""
        return get_config_file(
            self._config_file,
            self._config_dir,
            create=self._create,
        )

    def load(self, path: Optional[Union[str, Path]] = None) -> "ConfigGet":
        """Load configuration from *path* or auto-discover if not given."""
        if path is not None:
            resolved = Path(path)
            if not resolved.is_file():
                raise FileNotFoundError(f"Config file not found: {resolved}")
            self.path = resolved
        else:
            self.path = self.find()

        if self.path is None:
            logger.warning(
                "No configuration file found for '%s' (dir='%s').",
                self._config_file,
                self._config_dir,
            )
            # self.clear()
            # return self
            self.data = {}
            super().clear()
            return self

        # self.clear()
        # self.update(_parse_config(self.path))
        # logger.info("Loaded config from: %s", self.path)
        # return self

        data = _parse_config(self.path)

        self.data = data
        super().clear()
        super().update(data)

        logger.info("Loaded config from: %s", self.path)
        return self

    def reload(self) -> "ConfigGet":
        """Re-read the current configuration file from disk."""
        return self.load(self.path)

    # ------------------------------------------------------------------
    # Extended get: supports (section, key) and fallback= kwarg
    # ------------------------------------------------------------------

    # def get(self, *args, **kwargs) -> Any:  # type: ignore[override]
    #     """
    #     Retrieve a value. Extends ``dict.get`` with section-aware lookup.

    #     Usage
    #     -----
    #     ``cfg.get("KEY")``                    standard dict get, returns None if missing
    #     ``cfg.get("KEY", "default")``         standard dict get with default
    #     ``cfg.get("KEY", fallback="default")`` keyword fallback
    #     ``cfg.get("section", "key")``         nested lookup (INI/TOML/JSON sections)
    #     """
    #     fallback = kwargs.get("fallback", None)

    #     if len(args) == 0:
    #         raise TypeError("get() requires at least one argument.")

    #     if len(args) == 1:
    #         key = args[0]
    #         # Standard dict.get behaviour — positional default supported
    #         default = kwargs.get("fallback", None)
    #         return super().get(key, default)

    #     if len(args) == 2:
    #         # Could be dict.get(key, default) OR our (section, key)
    #         first, second = args
    #         # If first key exists at top level as a dict → section lookup
    #         top = super().get(first)
    #         if isinstance(top, dict):
    #             return top.get(second, fallback)
    #         # Otherwise treat as standard dict.get(key, default)
    #         return super().get(first, second)

    #     elif len(args) == 3:
    #         # this means  must the third is as default

    #     raise TypeError(f"get() accepts 1 or 2 positional arguments, got {len(args)}.")

    # def get(self, *args, **kwargs) -> Any:  # type: ignore[override]
    #     """
    #     Retrieve a value. Extends ``dict.get`` with section-aware lookup.

    #     Usage
    #     -----
    #     ``cfg.get("KEY")``                         standard dict get, returns None if missing
    #     ``cfg.get("KEY", "default")``              standard dict get with positional default
    #     ``cfg.get("KEY", fallback="default")``     keyword fallback
    #     ``cfg.get("section", "key")``              nested lookup (INI/TOML/JSON sections)
    #     ``cfg.get("section", "key", "default")``   nested lookup with explicit default
    #     """
    #     fallback = kwargs.get("fallback", None)

    #     if len(args) == 0:
    #         raise TypeError("get() requires at least one positional argument.")

    #     if len(args) == 1:
    #         key = args[0]
    #         # If fallback wasn't provided via kwargs, default to None
    #         return super().get(key, fallback)

    #     if len(args) == 2:
    #         first, second = args
    #         # If the first key exists at the top level and points to a nested dict -> section lookup
    #         top = super().get(first)
    #         if isinstance(top, dict):
    #             # If a keyword fallback was explicitly passed, it takes precedence
    #             return top.get(second, fallback if fallback is not None else None)
            
    #         # Otherwise, treat as standard dict behavior: dict.get(key, default)
    #         return super().get(first, second)

    #     if len(args) == 3:
    #         section, key, default = args
    #         top = super().get(section)
    #         if isinstance(top, dict):
    #             return top.get(key, default)
    #         return default

    #     raise TypeError(f"get() accepts 1 to 3 positional arguments, got {len(args)}.")

    def get(self, *args, **kwargs) -> Any:  # type: ignore[override]
        """
        Retrieve a value. Extends ``dict.get`` with section-aware lookup.
        Treats empty string values as missing to allow default fallbacks.
        """
        fallback = kwargs.get("fallback", None)

        if len(args) == 0:
            raise TypeError("get() requires at least one positional argument.")

        if len(args) == 1:
            key = args[0]
            val = super().get(key, fallback)
            # If key exists but is an empty string, use fallback
            return fallback if val == '' else val

        if len(args) == 2:
            first, second = args
            top = super().get(first)
            if isinstance(top, dict):
                val = top.get(second, fallback)
                # If key exists in section but is an empty string, use fallback
                return fallback if val == '' else val
            
            # Standard dict behavior fallback
            val = super().get(first, second)
            return second if val == '' else val

        if len(args) == 3:
            section, key, default = args
            top = super().get(section)
            if isinstance(top, dict):
                val = top.get(key, default)
                # If empty string, fall back to your default (e.g., 10)
                return default if val == '' else val
            return default

        raise TypeError(f"get() accepts 1 to 3 positional arguments, got {len(args)}.")
            
    def get_section(self, section: str) -> Dict[str, Any]:
        """Return an entire section as a dict, or ``{}`` if not found."""
        value = super().get(section, {})
        return value if isinstance(value, dict) else {}

    def all(self) -> Dict[str, Any]:
        """Return a plain dict copy of all data."""
        return dict(self.items())

    # ------------------------------------------------------------------
    # Magic methods
    # ------------------------------------------------------------------

    def __getitem__(self, key: str) -> Any:
        logger.debug(f"self.data: {self.data}")
        try:
            return self.data[key]
        except KeyError:
            raise KeyError(f"Key '{key}' not found in config '{self.path}'.") from None

    def __contains__(self, key: str) -> bool:
        return key in self.data

    def __len__(self) -> int:
        return len(self.data)

    def __iter__(self):
        return iter(self.data)

    def __repr__(self) -> str:
        return (
            f"ConfigGet(path={self.path!r}, "
            f"config_file={self._config_file!r}, "
            f"config_dir={self._config_dir!r}, "
            f"keys={list(self.data.keys())!r})"
        )

    def __str__(self) -> str:
        return f"ConfigGet({self.path}, {dict.__repr__(self)})"

    def __enter__(self) -> "ConfigGet":
        return self

    def __exit__(self, *_) -> None:
        pass

    # ------------------------------------------------------------------
    # Convenience constructors
    # ------------------------------------------------------------------

    @classmethod
    def from_file(cls, path: Union[str, Path]) -> "ConfigGet":
        """Load directly from an explicit file path."""
        instance = cls(auto_load=False)
        instance.load(path)
        return instance

    @classmethod
    def from_env(cls, config_dir: str = "") -> "ConfigGet":
        return cls(config_file=".env", config_dir=config_dir)

    @classmethod
    def from_ini(cls, name: str, config_dir: str = "") -> "ConfigGet":
        return cls(config_file=name, config_dir=config_dir)

    @classmethod
    def from_toml(cls, name: str, config_dir: str = "") -> "ConfigGet":
        return cls(config_file=name, config_dir=config_dir)

    @classmethod
    def from_json(cls, name: str, config_dir: str = "") -> "ConfigGet":
        return cls(config_file=name, config_dir=config_dir)

    @classmethod
    def from_yaml(cls, name: str, config_dir: str = "") -> "ConfigGet":
        return cls(config_file=name, config_dir=config_dir)

    @staticmethod
    def search_paths(config_file: str = ".env", config_dir: str = "") -> List[Path]:
        """
        Return the ordered list of paths that would be searched.
        Useful for debugging discovery.
        """
        return _build_search_paths(config_file, config_dir)
