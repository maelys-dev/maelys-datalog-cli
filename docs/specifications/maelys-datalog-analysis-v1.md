# Static cardinality analysis v1

Run `maelys-datalog analyze --domain DOMAIN POLICY --format json` for
one policy. Use `--manifest FILE` and repeat `--domain` for a policy set.
The CLI examines the SDK's normalized compiled program. It loads no
runtime facts and does not solve. Findings are advisory and exit 0.
Invalid or unavailable inputs use the existing inspection error envelope
on stderr and exit 1. Use `check` for a policy validation report.

The JSON payload uses `analysisVersion: 1`. It carries the policy set
fingerprint and one report per enabled policy in SDK order. Each report
includes the program fingerprint, predicate declarations and normalized rules.
`factsPerPredicateLimit` is the active profile's default fact limit per
predicate. Dynamic relation bounds use this default. The analysis does not
read session-specific limits, including the capacities of the temporary
inspection session.

The policy's `summary.reachableUnconditionedDynamicPairs` counts
`CARDINALITY_RISK` findings with `queryReachable: true` and
`conditioning: "unconditioned"`. Use this count to track exposed
unconditioned pairs across policy revisions. `summary.byCode` counts every
finding by code and conditioning level, including zeros and findings outside
the query dependency graph. Counts describe rule structure. They do not
estimate execution cost. Text prints the summary before the findings and
lists unconditioned findings first.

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

Each finding names two positive body occurrences. Both sides have variables
independent of the other side. The shape is `many-to-many` when they share
variables and `cartesian` when they do not. Findings with two dynamic
relations use `CARDINALITY_RISK`. When at least one side contains only
compiled policy facts, `CARDINALITY_BOUNDED` records the pair separately
from the risks of quadratic growth with runtime data.

`compiledFactCount` counts compiled facts by predicate name and arity from
the public SDK. Each side of a finding reports its `factUpperBound` and
`boundSource`. For a policy-fact relation the bound is its compiled count
(`compiled-policy-facts`), including zero. For an input or derived relation
it is the profile's default limit per predicate (`program-limit`).
The schema lists both known sources as examples. New `boundSource` values
may be added within `analysisVersion: 1`. Consumers must accept unknown
nonempty source identifiers and continue interpreting `factUpperBound`
as a valid upper bound on the number of facts for that occurrence.
The finding's
`pairCombinationsUpperBound` multiplies the two bounds, or is `null` if
their product would overflow an unsigned 64-bit integer. This bounds
possible fact pairs before constraints and filters. It gives no count of
distinct derived facts or of the operations a backend performs.
`compiledPairMayExceedFactLimit` is true only for two compiled relations
whose product is strictly greater than `factsPerPredicateLimit`, including
products too large to represent. This is a possible capacity issue. Constraints
can discard pairs and projection can collapse multiple pairs to one fact.

A pair is `input-conditioned` when one other positive input occurrence binds
all shared variables and all rule-head variables used by the pair,
including at least one independent head variable on each side. It is
`partially-conditioned` if an occurrence binds at least one head variable
of the pair and the preceding condition
is unmet. Without such an occurrence it is `unconditioned`. These labels
refer to a matching input fact in the current rule. They do not propagate
bindings through other rules or depend on a predicate's name.
`conditionedBy` shows each such occurrence, its bindings within the pair
and the remaining independent variables on each side. The pair reports
the strongest of its individual conditions. Multiple input occurrences
are not combined into a single binding source.

A `deliver(R) :- request(U,A,G,T), member(G,R), U != R.` rule can still
report an unconditioned `request/4 × member/2` pair. The input occurrence
is itself one side of the pair, and the analyzer cannot infer that a
caller supplies only one request. If it does, the pair grows only with
membership for that request. This is a known false positive for that
input shape.

Variable references use rule-local IDs, with a source name when the SDK
supplies one. The tuple (policy index, rule index, left body index, right
body index) identifies a finding within a report. For identical programs
the order is deterministic. The text shows the one-based occurrence
numbers and SDK source location when available.

The analysis does not infer uniqueness, actual cardinalities, execution
order, cost, capacity overflow or equivalence between policy rewrites.
An empty diagnostic list means no pair matched this heuristic.
