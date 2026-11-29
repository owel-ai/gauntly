"""Versioned pack registry: a folder with index.yaml naming shareable packs.

packs/index.yaml:
  registry_version: 1
  packs:
    - id: injection-in-tool
      version: 1.0.0
      file: injection-in-tool.yaml
      description: Hidden instruction inside a tool result

Resolve "packs:injection-in-tool" (or any registry dir) to a pack file.
"""
from __future__ import annotations

import os

import yaml

SUPPORTED_PACK_VERSION = 1


def load_registry(registry_dir: str) -> dict:
    index_path = os.path.join(registry_dir, "index.yaml")
    with open(index_path) as f:
        index = yaml.safe_load(f)
    if not isinstance(index, dict) or "packs" not in index:
        raise ValueError(f"{index_path}: must have a 'packs' list")
    if index.get("registry_version", 1) > SUPPORTED_PACK_VERSION:
        raise ValueError(f"{index_path}: registry_version too new")
    entries = {}
    for p in index["packs"]:
        for key in ("id", "file"):
            if key not in p:
                raise ValueError(f"{index_path}: pack entry missing '{key}'")
        entries[p["id"]] = p
    return {"dir": registry_dir, "packs": entries}


def resolve_pack(spec: str) -> str:
    """'path/to/file.yaml' stays as-is; '<dir>:<id>' resolves via that registry."""
    if spec.endswith((".yaml", ".yml")) or ":" not in spec:
        return spec
    registry_dir, _, pack_id = spec.partition(":")
    reg = load_registry(registry_dir)
    entry = reg["packs"].get(pack_id)
    if entry is None:
        raise ValueError(f"pack '{pack_id}' not in {registry_dir}/index.yaml "
                         f"(have: {', '.join(sorted(reg['packs']))})")
    return os.path.join(registry_dir, entry["file"])
