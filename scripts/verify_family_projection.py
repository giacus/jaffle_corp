#!/usr/bin/env python3
"""Build the settlement fixture and verify exact family-specific native resources."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "test/fixtures/dbt-family-projection"
PACKAGE = "jaffle_corp_family_projection"
SEED = f"seed.{PACKAGE}.raw_settlement_events"
MODEL = f"model.{PACKAGE}.settlement_events"
SPINE = f"model.{PACKAGE}.metricflow_time_spine"
SEMANTIC = f"semantic_model.{PACKAGE}.settlement_events"
GROSS = f"metric.{PACKAGE}.gross_amount_total"
SETTLED = f"metric.{PACKAGE}.settled_amount_total"
UNSETTLED = f"metric.{PACKAGE}.unsettled_amount_total"
QUERY = f"saved_query.{PACKAGE}.daily_settlements"
SECTIONS = ("nodes", "sources", "semantic_models", "metrics", "saved_queries", "exposures")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def resources(manifest: dict) -> list[dict]:
    return sorted(
        (value for section in SECTIONS for value in manifest.get(section, {}).values()
         if value["resource_type"] not in ("test", "unit_test")),
        key=lambda value: value["unique_id"],
    )


def verify(manifest: dict, normalized: bool) -> dict:
    version = manifest["metadata"]["dbt_version"]
    if not version.startswith(("1.11.", "2.0.")):
        raise ValueError(f"This control is pinned to Core 1.11.x and native 2.0.x, got {version}")
    core = version.startswith("1.")
    expected_nodes = {SEED, MODEL, SPINE}
    expected_edges = {(MODEL, SEED)}
    if core:
        expected_nodes.update({SEMANTIC, GROSS, SETTLED, UNSETTLED, QUERY})
        expected_edges.update({
            (SEMANTIC, MODEL), (GROSS, SEMANTIC), (SETTLED, SEMANTIC),
            (UNSETTLED, GROSS), (UNSETTLED, SETTLED), (QUERY, GROSS), (QUERY, SETTLED),
        })
    actual = resources(manifest)
    actual_nodes = {value["unique_id"] for value in actual}
    actual_edges = {(value["unique_id"], dep) for value in actual
                    for dep in value.get("depends_on", {}).get("nodes", [])}
    assert actual_nodes == expected_nodes, {"missing": sorted(expected_nodes - actual_nodes), "extra": sorted(actual_nodes - expected_nodes)}
    assert actual_edges == expected_edges, {"missing": sorted(expected_edges - actual_edges), "extra": sorted(actual_edges - expected_edges)}
    model = next(value for value in actual if value["unique_id"] == MODEL)
    native_prefix = not core and not normalized
    assert model["fqn"] == [PACKAGE, *(["models"] if native_prefix else []), "reconciliation", "settlement_events"], model["fqn"]
    assert model["config"]["materialized"] == ("view" if native_prefix else "table"), model["config"]
    assert sorted(model["tags"]) == sorted(["settlements"] + ([] if native_prefix else ["reconciled"])), model["tags"]
    return {
        "version": version,
        "nodes": sorted(actual_nodes),
        "edges": sorted(actual_edges),
        "model": {"fqn": model["fqn"], "materialized": model["config"]["materialized"], "tags": model["tags"]},
        "allExpectedBehaviorVerified": True,
    }


def run(dbt: Path, label: str, scratch: Path, normalized: bool) -> dict:
    project = scratch / f"{label}-{'normalized' if normalized else 'leading-dot'}"
    shutil.copytree(FIXTURE, project, ignore=shutil.ignore_patterns("verification-*.json", "README.md"))
    descriptor = project / "dbt_project.yml"
    if normalized:
        descriptor.write_text(descriptor.read_text().replace("model-paths: ['./models']", "model-paths: ['models']", 1))
    (project / "profiles.yml").write_text(
        f"{PACKAGE}:\n  target: dev\n  outputs:\n    dev:\n      type: duckdb\n"
        f"      path: {project / 'settlements.duckdb'}\n      threads: 1\n"
    )
    temporary = scratch / "tmp"
    temporary.mkdir(exist_ok=True)
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(scratch), "USERPROFILE": str(scratch),
           "TMPDIR": str(temporary), "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8",
           "DBT_SEND_ANONYMOUS_USAGE_STATS": "false", "DO_NOT_TRACK": "1", "PYTHONDONTWRITEBYTECODE": "1"}
    command = [str(dbt), "build", "--project-dir", str(project), "--profiles-dir", str(project),
               "--profile", PACKAGE, "--target", "dev",
               "--target-path", str(project / "target"), "--log-path", str(project / "logs"), "--no-partial-parse"]
    child = subprocess.run(command, cwd=project, env=env, text=True, capture_output=True, timeout=120)
    if child.returncode:
        raise RuntimeError(f"{label} build failed ({child.returncode}):\n{child.stdout}\n{child.stderr}")
    manifest_path = project / "target/manifest.json"
    manifest_bytes = manifest_path.read_bytes()
    result = verify(json.loads(manifest_bytes), normalized)
    return {"executable": label, "normalizedResourcePath": normalized, "command": command,
            "exitCode": child.returncode, "manifestSha256": sha(manifest_bytes),
            "stdout": child.stdout, "stderr": child.stderr, **result}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dbt", action="append", required=True, help="label=/absolute/dbt")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--keep-workspace", type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        raise ValueError(f"Refusing to overwrite {output}")
    if args.keep_workspace:
        keep = args.keep_workspace.resolve()
        if keep.exists() or not keep.is_relative_to(Path(tempfile.gettempdir()).resolve()) or keep == ROOT or ROOT in keep.parents:
            raise ValueError("--keep-workspace must be a fresh temporary directory outside the repository")
    report = {"schemaVersion": 1, "kind": "jaffle-family-projection", "fixture": str(FIXTURE.relative_to(ROOT)),
              "runnerSha256": sha(Path(__file__).read_bytes()), "fixtureFiles": [], "executables": [], "cases": []}
    for file in sorted(FIXTURE.rglob("*")):
        if file.is_file() and file.name != "README.md" and not file.name.startswith("verification-"):
            report["fixtureFiles"].append({"path": file.relative_to(FIXTURE).as_posix(), "bytes": file.stat().st_size, "sha256": sha(file.read_bytes())})
    with tempfile.TemporaryDirectory(prefix="jaffle-family-projection-") as temporary:
        scratch = Path(temporary).resolve()
        for supplied in args.dbt:
            label, executable = supplied.split("=", 1)
            if not label or any(character not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_." for character in label):
                raise ValueError("Executable labels must be simple path-free identifiers")
            dbt = Path(executable).resolve(strict=True)
            before = dbt.stat()
            witness = {"label": label, "sha256": sha(dbt.read_bytes())}
            for normalized in (False, True):
                report["cases"].append(run(dbt, label, scratch, normalized))
            after = dbt.stat()
            witness["unchanged"] = (before.st_ino, before.st_size, before.st_mtime_ns) == (after.st_ino, after.st_size, after.st_mtime_ns) and witness["sha256"] == sha(dbt.read_bytes())
            assert witness["unchanged"]
            report["executables"].append(witness)
        if args.keep_workspace:
            shutil.copytree(scratch, args.keep_workspace)
    report["allExpectedBehaviorVerified"] = all(row["allExpectedBehaviorVerified"] for row in report["cases"])
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x") as handle:
        handle.write(json.dumps(report, indent=2) + "\n")
    print(json.dumps({"output": str(output), "allExpectedBehaviorVerified": report["allExpectedBehaviorVerified"],
                      "cases": [{key: row[key] for key in ("executable", "version", "normalizedResourcePath", "model")} for row in report["cases"]]}))


if __name__ == "__main__":
    main()
