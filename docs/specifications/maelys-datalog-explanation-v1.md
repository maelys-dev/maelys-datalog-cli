# Structured CLI explanations

`explain --format json` retains the SDK `document` string and typed `structure`,
described by `cli/schemas/explain.json`. Default text renders the same prepared
explanation as English or French sentences with Datalog facts and variable
bindings. `--raw` selects the original SDK document in text mode; in JSON mode
the document is always available and `--raw` changes no data.

All three representations come from the same prepared explanation and retained
result; the CLI does not parse the text document to reconstruct proof records.
Variable IDs are rule-local identifiers, not a mapping to letters A–Z. Text
shows a variable's source spelling when the SDK returns it through
`maelys_datalog_program_rule_variable_name` (SDK 0.27.0). Text omits local
existential bindings and renders these variables as `_` in patterns. A named
variable whose spelling the SDK omitted keeps its `?N` reference. JSON
bindings and variable terms in patterns also carry the optional `name` when
the SDK returns one. JSON variable IDs and the raw document do not change.

A truncated absence explanation is explicitly incomplete and never presented as
proof that no derivation exists.

The common fields are `kind` (`why-true` or `why-false`), `found`, `truncated`,
`status`, the requested ground `query`, `steps`, and `obstacles`. Values retain
`symbol`, `integer`, or `boolean` kinds; patterns may additionally contain
`variable` terms. Integers stay integers and booleans stay booleans.

Why-true steps contain the derived fact, normalized `ruleId` and typed
`premises`. A premise identifies its kind, origin and body position. Positive
facts, negated absences and aggregate sources carry an `atom`; comparisons
carry an operator and typed operands; filters carry their program index and
value. Aggregates retain the SDK's unsigned `aggregateValue` and projected
variable. `parentStep` is a zero-based index in this explanation's `steps`, or
`null` when there is no parent proof step. A missing derivation has status
`not-derived`; a bounded proof may have status `truncated`.

Why-false obstacles contain the target, rule and depth, typed variable bindings
and already established supports. Each obstacle has its kind, origin and body
position, with a pattern, comparison or filter when applicable. The unbound
term mask identifies unresolved pattern positions. Status is `complete`,
`truncated`, or `not-applicable` when the query is present. `summary` records
`none` or `no-candidate-rule`. Search counts, `filterCostUnits`, named `limits`
and the original `limitHits` mask are present only for Why-false. They describe
bounded engine exploration, not time or memory measurements.

Step indices, variable IDs, normalized rule IDs and filter program indices
belong to the current explanation/program. They are not durable identifiers
across policy edits or SDK releases. The JSON names correspond to the SDK document as follows.

| SDK document | JSON |
| --- | --- |
| `origin=none` | `origin: "not-applicable"` |
| `kind=positive` | `kind: "positive-fact"` |

| `limitHits` bit | Entry in `limits` |
| --- | --- |
| 1 | `candidate-rules` |
| 2 | `substitutions` |
| 4 | `depth` |
| 8 | `diagnostics` |
| 16 | `filter-cost` |

The CLI reserves one caller-owned arena for the requested kind before solving.
It keeps that arena and the result alive through text rendering and structured
reads, releases the prepared explanation first, then releases the result and
session. There is no duplicate session-owned explanation workspace. The
reference engine's preparation, accessors and text writing do not allocate;
the CLI's arena, text and JSON conversions still allocate. This is not a
whole-command zero-allocation or performance claim.
