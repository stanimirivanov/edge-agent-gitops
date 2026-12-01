# Verify a browser promotion or rollback offline

## TL;DR

- Run the gate on the exact current and proposed Git revisions of the
  database-free `browser-argo` fixture.
- The gate verifies signed release evidence and checks every combination of
  the two Gateway and two UI selections, including previously loaded clients.
- Rollback requires a current-state observation and the exact qualified
  v0.1.0 target. Stateful profiles require source-owned migration compatibility
  evidence before they can be supported.

## Promotion

Use the reviewed trust root and the released Gateway and UI evidence from the
[release acceptance procedure](gateway-release-acceptance.md). Pass the
current selection and the proposed selection separately. Each uses the format
in the [v0.1.0 selection](../../tests/fixtures/browser-transition-v0.1.0.json).
Keep the pinned revisions available in local Git. Evidence directories in
the selections resolve from the command's working directory.

Run the signed baseline from the repository root:

```bash
baseline=tests/fixtures/browser-transition-v0.1.0.json
uv run --locked python -m scripts.verify_browser_transition promote \
  --current "$baseline" --target "$baseline" \
  --trusted-root tests/fixtures/sigstore-trusted-root.jsonl
```

For a proposed promotion, use the actual current and proposed selections and
the independently reviewed trust root. The gate reads the Git tree behind
each revision and compares the fixture files with the qualified baseline.
Only the two signed image references may differ. The existing AppProject and
Application checks govern the destination and reconciliation settings.

The gate compares both Browser API version and digest pins, the qualified
Gateway and UI runtimes, and the proxy path for each old/new combination.
A release pair that works only after both
components upgrade fails while older clients can coexist. Each successful
report binds the checked combinations to both Git revisions, profile tree IDs
and release coordinates. Keep the report with the promotion review, then use
the target's separate profile acceptance procedure after reconciliation.

## Rollback

Supply the running selection as `--current` and the qualified selection as
`--target`. Before review, independently confirm the running source revision
and profile tree and verify that the fixture has no database. Record the
observation separately from the proposed rollback. The tree ID for the
confirmed revision is available locally:

```bash
git rev-parse "$current_revision:profiles/browser-proof"
```

The record has four fields. These example values describe the signed baseline
for offline regression only:

```json
{
  "profile": "browser-argo",
  "revision": "7dd665d4a6c0ec8ae57e808ac8caaa916a2a38d0",
  "profileTree": "29559635b4b3d8a710d4b0989d087738d66f55d3",
  "database": "absent"
}
```

```bash
uv run --locked python -m scripts.verify_browser_transition rollback \
  --current "$current_selection" --target "$qualified_selection" \
  --trusted-root "$reviewed_root" --current-state "$current_observation"
```

The gate refuses missing observations, observations for a different revision
or profile tree, and any database state other than confirmed absence. An
offline check can verify the record's binding. The operator is responsible
for confirming its freshness against the selected target before use. The
rollback target must match the [retained v0.1.0 qualification](evidence/browser-argo-v0.1.0.json)
from merged PR #22. Apply, stateful rollback and data restore require their
own evidence and review. [ADR-0003](../decisions/0003-verify-rollout-and-rollback-compatibility.md)
