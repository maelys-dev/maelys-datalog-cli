# Changelog

All notable changes to `maelys-datalog-cli` are documented here.

## Unreleased

- Document the Homebrew trust step required to load the CLI formula's SDK
  dependency from the Maelys tap.

## 0.8.0 — 2026-12-19

- Add `analyze` to identify potentially quadratic joins, list dependencies of
  authorized queries, and show which variables each matching input fact
  constrains. The analysis is advisory and runs without solving a policy.

## 0.7.1 — 2026-12-18

- Build against the pinned `maelys-datalog` SDK v0.28.1
  (`d4b4b7a9ad8935e91b04a5f991e317374fd6e323`). Installed SDK builds require
  at least 0.28.1 under the same public API and program ABI.
- Report the unbound variable and its location in unsafe comparisons instead
  of the token that ends the rule.
- Include SDK-provided hints in JSON `solve` errors, including comparisons
  between incompatible operand types.

## 0.7.0 — 2026-12-13

- Build against the pinned `maelys-datalog` SDK v0.27.1
  (`b1019f782e15ed95cc6f161dda71a16701c7c753`).
- Show observed aggregate values, confirmed absences, exploration limits and
  diagnostic depth in English and French explanations. Omit anonymous
  bindings in text and include retained variable names in structured JSON.
- Show diagnostic codes, available locations, hints and capacity counts in
  check reports, and report the requested source filename for inline policies.
- Name the resolved path of a missing manifest policy and print engine
  diagnostic codes for solve failures. Document report and error streams.
- Accept manifests in fingerprint and list the set and enabled programs’
  fingerprints. Describe query order and clarify inspection capacities.
- Accept repeated --facts in solve and explain with the same total limits.

## 0.6.0 — 2026-10-27

- Show source variable names in human explanations (`User`, `Resource`, `U`),
  read from the SDK through `maelys_datalog_program_rule_variable_name`; keep
  `?N` for anonymous variables and names the SDK does not return. Raw
  documents and structured JSON are unchanged.
- Require maelys-datalog 0.27.0: the pin moves from v0.26.0 to v0.27.0
  (`24b16552d7ef566cfc68597f98ed34f37eb57f76`).

## 0.5.1 — 2026-10-27

- Stop guessing source variable names in human explanations. Render rule-local
  `?N` identifiers, including anonymous variables; preserve raw documents and
  structured JSON. Cover long, reversed, mixed and anonymous variables in
  English and French.

## 0.5.0 — 2026-10-26

- Agree the solve fact count in English and French, including singular and
  plural output; keep structured results unchanged.

- Render `explain` text as readable English or French sentences with Datalog
  facts, variable bindings and clear obstacles. Preserve JSON documents and
  typed records; add `--raw` for the original SDK document in text mode.

## 0.4.1 — 2026-10-26

- Fix Homebrew formula dependency ordering and use the supported installed-SDK
  path helper so formula lint permits bottle generation.

## 0.4.0 — 2026-10-26

- Translate diagnosed explanation messages and hints in French human output,
  while preserving canonical structured JSON and successful explanation text.

- Preserve diagnosed explanation failures, including the SDK message, hint and
  structured predicate/phase details; never reduce missing symbols to not_found.

- Accept an installed SDK at or above the pinned minimum, within public API 2
  and program ABI 2, verified by compiling its public headers. Reject older
  versions or incompatible contracts before linking.

- Clarify English and French help, required source operands and example paths;
  translate empty query results and verify the generated French manual file.
  Regenerate manuals when their date helper changes and preserve the last
  complete page if rendering fails.

- Include bounded catalog-generated invocation tests in make check, separately
  from the conformance kit and executable product examples.

- Add French human help, CLI diagnostic templates and a French manual while
  preserving canonical JSON and verbatim engine explanation documents.

- Generate and install the manual from the command catalog; expose the same
  manual as an optional MDX build artifact.

- Preserve machine-readable failure causes, reader locations and public SDK
  diagnostic fields in error.issues and x-datalog.

- Expand the startup-validated help examples for manifests, selected queries,
  structured absence explanations and symbol/integer/boolean terms.

- Adopt maelys-cli 0.12.4, agent-cli-spec 2.21.0, maelys-datalog SDK 0.26.0
  and maelys-release 0.65.1. Preserve the maelys-json 0.3.0 pin required by the
  framework and accept abbreviated optional switches in human help tests.

- Build the Homebrew CLI against the installed static `libmaelys-datalog` SDK,
  with explicit installed-version and profile checks.

- Add `inspect` with compiled policy counts, program limits, authorized queries
  and separately named inspection session capacities.

### Added

- Add typed `structure` to JSON explanations: proof steps and premises,
  Why-false obstacles, bindings, supports and exploration limits. Preserve the
  existing document and text output from the same prepared explanation lease.

### Changed

- Reserve one caller arena for the selected explanation kind before solving,
  instead of a session workspace plus a second prepared arena. Release the
  explanation before its result and retain typed values during serialization.

- Reserve only the requested Why-true or Why-false workspace for `explain`.
  Prepare `queries` sessions with zero input/derived fact capacities while
  retaining the compiled program's limits and authorized query surface.
- Add installed-SDK reservation, explanation lease/retry and allocator-disabled
  replay checks in SMALL and LARGE. Reservation sizes are not RSS or timings.

- Adopt the published v0.22.0 compatibility-freeze SDK. Preserve the explicit
  unsupported nonzero work-limit diagnostic for the reference backend.
- Replay caller-owned policy liveness and session lifetime against installed
  public SDK headers: released policy accessors return `INVALID_STATE` without
  changing outputs, while an existing session survives arena reuse.

## 0.3.1 — 2026-10-03

### Fixed

- Explain that a nonzero `--work-limit` requires the backend's `WORK_LIMIT`
  capability, which the reference backend does not support. Keep the
  `UNSUPPORTED` error code and exit status 1 in text and JSON reports, and
  document the restriction in the generated command help and reference.

## 0.3.0 — 2026-10-03

### Changed

- Pin `maelys-datalog` to v0.21.0, `maelys-cli` to v0.5.33 and the
  `maelys-release` socle to v0.62.3. The `maelys-json` v0.2.0 and
  `agent-cli-spec` v2.6.0 pins remain the latest published versions.
- Adopt the SDK's live empty-set contract directly. `check` and `queries`
  now return the deterministic engine policy fingerprint for an empty manifest
  instead of `null`; their data schemas require a fingerprint string. Remove
  the v0.20.0 empty-count compatibility probe. Nonempty policy identities and
  text output keep their existing behavior.
- Regenerate the CLI reference and release workflows with the updated socle.
  Homebrew bottle jobs now run the formula's tests on the poured bottle before
  publishing the formula to the tap.

## 0.2.0 — 2026-10-03

### Added

- Add `queries` to inspect the effectively authorized predicate/arity pairs of
  each enabled policy, including multi-domain manifests and empty whitelists,
  without solving facts. Text and JSON reports identify the policy and domain.
- Include enabled policy identifiers in `check` JSON reports.

### Changed

- Pin the `maelys-datalog` engine SDK to v0.20.0 and remove the obsolete engine
  CLI CMake option.
  Read-only program inspection uses the installed public `datalog_program.h`;
  provider and module headers remain forbidden.

### Fixed

- Accept successful manifests with no enabled policies in the `check` schema
  and report zero policies and rules with a null fingerprint, since the SDK
  does not fingerprint empty sets. The engine's empty policy handles are
  released normally.

## 0.1.1 — 2026-10-01

### Fixed

- Return success after rendering a complete Homebrew formula and keep its
  installation test within Homebrew's style limit, so the tap job can build
  bottles for the first CLI release.

## 0.1.0 — 2026-10-01

### Added

- Introduce the standalone `maelys-datalog` CLI with validation, fingerprints,
  solving and explanations on the v0.17.0 engine SDK.
- Publish the `maelys-datalog-domain-v1` JSON declaration and agent-cli/v2
  command schemas, with a Homebrew command formula and generated CLI reference.

### Fixed

- Print query facts and both fingerprints in text mode; report missing input
  files and invalid arguments with their proper CLI error codes.
- Accept escaped symbols in fact files and explanation queries, enforce fact
  arity in the solve schema, and derive the command version from `VERSION`.

## 0.0.0 — 2026-10-01

Repository initialized for the standalone command.
