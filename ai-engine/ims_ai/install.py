#!/usr/bin/env python
"""Licence-gated, checksum-verified model installer.

    ims-models list
    ims-models install sdxl-base ip-adapter-plus-face-sdxl
    ims-models install svd-xt-1-1 --ack-restricted     # restricted licences need explicit ack
    ims-models install --all-approved

Rules:
  * prohibited / review_required / unapproved entries are refused (exit code 2)
  * only safetensors + config/tokenizer files are fetched (no pickle .bin/.ckpt); `.pth` sources are only accepted
    with install_config.format=pth_weights_only and are later loaded with weights_only=True
  * checksums: if checksum_sha256 is pinned in the registry it must match; otherwise the computed digest is recorded
    in the install marker and printed so it can be pinned in models.yaml
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

from ims_ai.registry import INSTALL_MARKER, ModelEntry, Registry

FORBIDDEN_SUFFIXES = (".bin", ".ckpt", ".pt", ".pkl", ".pickle")


class InstallRefused(Exception):
    pass


WEIGHT_SUFFIXES = (".safetensors", ".pth", ".onnx")


def weight_files(path: Path) -> list[Path]:
    return [p for p in path.rglob("*") if p.is_file() and p.suffix in WEIGHT_SUFFIXES and ".cache" not in p.parts]


def tree_digest(path: Path) -> str:
    """sha256 over (relative path, file sha256) of all weight files, sorted - stable across machines."""
    h = hashlib.sha256()
    for f in sorted(weight_files(path)):
        fh = hashlib.sha256()
        with open(f, "rb") as fp:
            for chunk in iter(lambda: fp.read(1 << 20), b""):
                fh.update(chunk)
        h.update(f.relative_to(path).as_posix().encode())
        h.update(fh.hexdigest().encode())
    return h.hexdigest()


def check_allowed(entry: ModelEntry, ack_restricted: bool) -> None:
    ok, why = entry.deployable(ack_restricted=ack_restricted)
    if not ok:
        raise InstallRefused(why)
    if not entry.source:
        raise InstallRefused(f"{entry.name}: no source configured")
    patterns = entry.install_config.get("allow_patterns") or []
    bad = [p for p in patterns if p.endswith(FORBIDDEN_SUFFIXES)]
    if bad:
        raise InstallRefused(f"{entry.name}: refusing pickle-format files {bad}")


def install(entry: ModelEntry, ack_restricted: bool = False, token: str | None = None) -> dict:
    check_allowed(entry, ack_restricted)
    dest = entry.path
    dest.mkdir(parents=True, exist_ok=True)
    src = entry.source
    if src.startswith("rembg:"):
        try:
            from rembg import new_session
        except ImportError as e:
            raise InstallRefused("rembg not installed (pip install rembg onnxruntime)") from e
        session = new_session(src.split(":", 1)[1])  # rembg downloads into its own model directory
        # Copy the ONNX weights into the registry folder so the checksum covers the real file.
        import shutil

        onnx = Path(type(session).download_models())
        shutil.copy2(onnx, dest / onnx.name)
    elif src.startswith("https://"):
        if entry.install_config.get("format") != "pth_weights_only":
            raise InstallRefused(f"{entry.name}: direct downloads must declare format=pth_weights_only")
        target = dest / Path(src).name
        urllib.request.urlretrieve(src, target)  # noqa: S310 - https only, checksum verified below
    else:
        from huggingface_hub import snapshot_download

        snapshot_download(repo_id=src, revision=entry.revision or "main", local_dir=str(dest),
                          allow_patterns=entry.install_config.get("allow_patterns") or ["*.json", "*.safetensors", "*.txt"],
                          ignore_patterns=[f"*{s}" for s in FORBIDDEN_SUFFIXES], token=token)
    marker = dest / INSTALL_MARKER
    if not weight_files(dest):
        marker.unlink(missing_ok=True)
        raise InstallRefused(f"{entry.name}: no weight files (.safetensors/.onnx/.pth) were downloaded - check "
                             "allow_patterns / variant against the repository; NOT marked installed")
    digest = tree_digest(dest)
    if entry.checksum_sha256 and entry.checksum_sha256 != digest:
        raise InstallRefused(f"{entry.name}: checksum mismatch (expected {entry.checksum_sha256}, got {digest}) - "
                             "files kept for inspection, NOT marked installed")
    record = {"name": entry.name, "source": src, "revision": entry.revision, "license": entry.license,
              "commercial_use": entry.commercial_use, "checksum_sha256": digest, "pinned": bool(entry.checksum_sha256),
              "installed_at": datetime.now(UTC).isoformat()}
    (dest / INSTALL_MARKER).write_text(json.dumps(record, indent=2))
    return record


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="ims-models", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("names", nargs="*")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--all-approved", action="store_true")
    ap.add_argument("--ack-restricted", action="store_true", help="acknowledge restricted licence terms")
    ap.add_argument("--registry", default=None)
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["list"]:
        argv = ["--list"] + argv[1:]
    elif argv[:1] == ["install"]:
        argv = argv[1:]
    args = ap.parse_args(argv)
    reg = Registry(args.registry)
    if args.list:
        print(json.dumps(reg.summary(), indent=2))
        return 0
    names = args.names or ([e.name for e in reg.entries if e.deployable(ack_restricted=False)[0]]
                           if args.all_approved else [])
    if not names:
        ap.print_help()
        return 1
    rc = 0
    for n in names:
        try:
            rec = install(reg.by_name(n), args.ack_restricted, token=os.environ.get("HF_TOKEN"))
            print(f"[ok] {n}  sha256={rec['checksum_sha256']}{'' if rec['pinned'] else '  (pin this in models.yaml)'}")
        except KeyError:
            print(f"[error] unknown model '{n}'")
            rc = 2
        except InstallRefused as e:
            print(f"[refused] {e}")
            rc = 2
    return rc


if __name__ == "__main__":
    sys.exit(main())
