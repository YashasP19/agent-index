"""Tests that container_image_digest is validated by the schema and carried through the build."""
import importlib.util
import json
import sys
from pathlib import Path

import jsonschema
import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((ROOT / "schema" / "agent-version.schema.json").read_text())
DIGEST = "sha256:" + "a" * 64


def load_builder():
    spec = importlib.util.spec_from_file_location("build_index", ROOT / "scripts" / "build-index.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["build_index"] = mod
    spec.loader.exec_module(mod)
    return mod


def version(**extra):
    return {"version": "0.1.0", "model_dependencies": ["m"], **extra}


def make_tree(base: Path, **extra):
    agent = base / "developers" / "dev" / "agents" / "a"
    agent.mkdir(parents=True)
    (base / "developers" / "dev" / "profile.yaml").write_text(yaml.safe_dump({"name": "Dev", "developer": "dev"}))
    (agent / "agent.yaml").write_text(yaml.safe_dump(
        {"name": "a", "developer": "dev", "description": "d", "container_image": "docker.io/dev/a"}))
    (agent / "versions.yaml").write_text(yaml.safe_dump({"latest_version": "0.1.0", "listed_versions": ["0.1.0"]}))
    (agent / "0.1.0.yaml").write_text(yaml.safe_dump(version(**extra)))


def build(base: Path):
    load_builder().IndexBuilder(base).build()
    index = json.loads((base / "dist" / "index.json").read_text())
    meta = json.loads((base / "dist" / "@dev" / "a" / "metadata.json").read_text())
    return index["agents"][0], meta


def test_schema_accepts_present_absent_and_null():
    jsonschema.validate(version(container_image_digest=DIGEST), SCHEMA)
    jsonschema.validate(version(), SCHEMA)
    jsonschema.validate(version(container_image_digest=None), SCHEMA)


@pytest.mark.parametrize("bad", [
    "latest",                       # a tag, not a digest
    "sha256:abc",                   # too short
    "sha256:" + "A" * 64,           # uppercase hex
    "sha256:" + "g" * 64,           # not hex
    "sha512:" + "a" * 64,           # wrong algorithm
    DIGEST + "0",                   # too long
    "docker.io/dev/a@" + DIGEST,    # full reference, not just the digest
])
def test_schema_rejects_malformed_digest(bad):
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(version(container_image_digest=bad), SCHEMA)


def test_build_preserves_digest_and_pinned_reference(tmp_path):
    make_tree(tmp_path, container_image_digest=DIGEST)
    entry, meta = build(tmp_path)
    assert entry["container_image_digest"] == DIGEST
    assert meta["container_image_digest"] == DIGEST
    assert meta["container_image_pinned"] == f"docker.io/dev/a@{DIGEST}"
    assert meta["container_image_full"] == "docker.io/dev/a:0.1.0"  # tag form is unchanged
    assert meta["_available_versions"][0]["container_image_digest"] == DIGEST


def test_build_absent_digest_is_null_and_not_pinned(tmp_path):
    make_tree(tmp_path)
    entry, meta = build(tmp_path)
    assert entry["container_image_digest"] is None
    assert "container_image_pinned" not in meta
    assert meta["_available_versions"][0]["container_image_digest"] is None
