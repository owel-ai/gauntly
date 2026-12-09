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


def required_tier(spec: str) -> str:
    """Tier a pack needs: 'free' (default), 'pro' or 'team'.

    Registry entries carry `tier:` in index.yaml; a pack file may carry a
    top-level `tier:` too, so a premium pack copied out of its registry is
    still marked premium."""
    tier = "free"
    if not (spec.endswith((".yaml", ".yml")) or ":" not in spec):
        registry_dir, _, pack_id = spec.partition(":")
        entry = load_registry(registry_dir)["packs"].get(pack_id)
        if entry:
            tier = entry.get("tier", "free")
    path = resolve_pack(spec)
    try:
        with open(path) as f:
            doc = yaml.safe_load(f)
        if isinstance(doc, dict) and doc.get("tier", "free") != "free":
            tier = max(tier, doc["tier"], key=lambda t: {"free": 0, "pro": 1, "team": 2}.get(t, 0))
    except (OSError, yaml.YAMLError):
        pass
    if tier not in ("free", "pro", "team"):
        raise ValueError(f"{spec}: unknown tier '{tier}' (use free, pro or team)")
    return tier


def list_packs(registry_dirs: list[str]) -> list[dict]:
    rows = []
    for d in registry_dirs:
        if not os.path.exists(os.path.join(d, "index.yaml")):
            continue
        reg = load_registry(d)
        for pid, e in reg["packs"].items():
            rows.append({"spec": f"{d}:{pid}", "id": pid, "version": e.get("version", ""),
                         "tier": e.get("tier", "free"), "description": e.get("description", "")})
    return rows
