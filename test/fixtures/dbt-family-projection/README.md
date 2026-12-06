# Settlement projection across dbt families

This standalone fixture extends the settlement business example from the
[dbt 2 semantic fixture](../dbt2-semantic-graph/README.md). Three fictional
gateway events reconcile gross and settled amounts for two customers over two
reporting dates. A local CSV makes both the seed and reconciliation models
executable without external services.

The project deliberately permits Core and native dbt. Its unchanged
`model-paths: ['./models']` declaration and legacy standalone semantic model
produce different native manifests. The verifier builds a second isolated copy
with `model-paths: ['models']` as a positive path control. Neither invocation
changes this saved fixture.

| Behavior | Core 1.11.16 | Native 2.0.11 / 2.0.15 |
| --- | --- | --- |
| Leading `./` reconciliation model | `table`, tags `settlements` and `reconciled` | `view`, tag `settlements` |
| Normalized-path reconciliation model | `table`, both tags | `table`, both tags |
| Legacy semantic model, generated/simple/derived metrics and saved query | Retained | Omitted |
| Complete supported graph | 8 nodes, 8 direct edges | 3 nodes, 1 direct edge |

Core strips the configured resource prefix from the FQN. Native 2 retains
`models` when the authored path starts with `./`, so the `reconciliation`
configuration does not match. Native 2 also omits a package's semantic layer
when it contains legacy `semantic_models:` YAML. These are native observations,
not portability recommendations. The separate dbt 2 fixture retains the
model-attached specification and its positive semantic dependency controls.

Run the bounded verifier with explicit, already-installed executables:

```bash
python scripts/verify_family_projection.py \
  --dbt core-1.11.16=/path/to/core-1.11.16/bin/dbt \
  --dbt native-2.0.11=/path/to/native-2.0.11/bin/dbt \
  --dbt native-2.0.15=/path/to/native-2.0.15/bin/dbt \
  --output /tmp/jaffle-family-projection.json
```

It copies this fixture into temporary directories, runs `dbt build` with a local
DuckDB profile, and checks every supported node and dependency identity, model
FQN, materialization and tag value. The complete result includes commands,
stdout/stderr, manifest hashes and executable preservation witnesses. Existing
output files are never overwritten. `--keep-workspace` optionally preserves a
fresh copy below the system temporary directory for independent consumers.

The [6 December verification](verification-2026-12-06.json) retains the compact
results and exact authored-file hashes for six successful builds. The fixture
is independent from any graph consumer. It stays outside `projects/` and does
not alter the maintained Core estate, package installation, deployment or data.
