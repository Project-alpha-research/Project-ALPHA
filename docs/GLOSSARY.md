# ALPHA domain words

The words ALPHA's documents, orders and code use for its domain. Codes and other terms: [glossary](reference/glossary.md).

## Stored runs

**Stored run**:
One finished run kept in the data home under its run id: its manifest and every file written with it.
_Avoid_: run folder (that is its place), artifact, result

**File fingerprint**:
The size and SHA-256 hash that a **stored run**'s manifest records for one of its files. The manifest itself has none.
_Avoid_: checksum, hash, artifact metadata

**Fingerprint check**:
Comparing every file of a **stored run** with its **file fingerprint**, and the files present with the files recorded,
before anything from the run is shown.
_Avoid_: verification, integrity check, validate

**Stored files changed**:
The state of a **stored run** that fails its **fingerprint check**. No reading is shown from it.
_Avoid_: tampered, corrupt, invalid artifact

**Older run**:
A **stored run** written before **file fingerprints** existed, so it has none to check.
_Avoid_: legacy run, v1 run, v2 run, unverified run
