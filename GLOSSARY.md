# EdgeAgent GitOps glossary

Vocabulary for selecting, deploying, and recovering EdgeAgent releases.

## Language

**Desired state**

The reviewed declaration of which workload configuration and **Release artifacts**
an environment should run.

**Release artifact**

An immutable deployable published by a source repository with release evidence.
_Avoid_ “research artifact.”

**Deployment handoff**

The source owner's machine-readable declaration of runtime and migration
requirements for an exact **Release artifact**.

**Promotion**

Selection of an exact **Release artifact** in an environment's **Desired state**
through review. Completion requires **Profile acceptance**.

**Reconciliation**

Application of the reviewed **Desired state** by the environment's owning
reconciler.

**Profile acceptance**

Evidence that the selected release and configuration meet the target profile's
required checks after **Reconciliation**.
_Avoid_ “healthy” as a synonym.

**Mixed-version compatibility**

Evidence that the backend and UI versions that can coexist during **Promotion**
continue to satisfy the browser contracts in use.

**Rollback**

Selection of a previously verified compatible **Release artifact** and
**Desired state** revision for the current environment and database state.
_Avoid_ “data restore.”

**Data restore**

Recovery of persisted state from retained backup or recovery evidence. A
**Rollback** can be safe without a **Data restore**.

## Sources

- [Ownership and promotion](docs/architecture/ownership-and-promotion.md)
- [Rollout and rollback compatibility](docs/decisions/0003-verify-rollout-and-rollback-compatibility.md)
