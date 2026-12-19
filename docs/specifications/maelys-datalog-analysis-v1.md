# Static cardinality analysis v1

Run `maelys-datalog analyze --domain DOMAIN POLICY --format json` for
one policy. Use `--manifest FILE` and repeat `--domain` for a policy set.
The CLI examines the SDK's normalized compiled program. It loads no
runtime facts and does not solve. Findings are advisory and exit 0.
Invalid or unavailable inputs use the existing inspection error envelope
on stderr and exit 1. Use `check` for a policy validation report.

The JSON payload uses `analysisVersion: 1`. It carries the policy set
fingerprint and one report per enabled policy in SDK order. Each report
includes the program fingerprint, the program's `factsPerPredicateLimit`,
predicate declarations and normalized rules. The fact limit is separate
from the temporary inspection session's capacities.

`authorizedQuery` comes from the SDK's effective query list, including
manifest restrictions. `queryReachable` marks the predicates and rules in
the transitive dependencies of those queries. The graph follows positive,
negative and aggregate body occurrences, with cycles and normalized
alternatives preserved. A reachable rule can contribute to a query. Rules
outside the graph can still execute during a full solve.

Each rule has a zero-based `ruleIndex`, a head name/arity, a source
`location` when supplied by the SDK, and dependencies keyed by zero-based
`bodyIndex`. `inputBindings` lists the variables bound by each matching
positive input atom, with their intersection with the rule head in
`headVariables`. These sets describe bindings for one matching fact.
They imply neither a single request nor uniqueness in any predicate.

A `CARDINALITY_RISK` names two positive body occurrences. Both sides
have variables that are independent of the other side. The shape is
`many-to-many` when there are shared variables and `cartesian` when
there are none. `conditionedBy` identifies other positive input atoms
that bind at least one independent variable on each side. It also
lists the remaining independent variables on each side after that binding.
These are local observations for one normalized rule. Variable references
use rule-local IDs, with a source name only when the SDK supplies one.
The tuple (policy index, rule index, left body index, right body index)
identifies a finding within a report. For identical programs the order is
deterministic.

The policy report's `pairCombinationsUpperBound` is the square of its
per-predicate fact ceiling when available and representable, or `null`.
It bounds potential pairs of facts in two positive occurrences under that
ceiling. It does not predict distinct derived facts, a capacity overflow
or the number of operations a backend performs. A finding assumes that
both sides can have multiple matching facts. Other atoms, constants,
filters, repeated variables or the input distribution can reduce the
combinations. The CLI does not infer join order, cost, runtime
cardinalities, keys or equivalence between policy rewrites. An empty
diagnostic list means no pair matched this heuristic.
