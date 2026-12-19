/* SPDX-License-Identifier: MPL-2.0 */
#include "analyze.h"

#include <stdlib.h>
#include <string.h>

typedef struct {
    maelys_datalog_predicate_t predicate;
    size_t compiled_facts;
    int query;
    int reachable;
} predicate_t;

typedef struct {
    maelys_datalog_ir_rule_t ir;
    size_t head;
    size_t dependencies[MAELYS_DATALOG_IR_MAX_BODY];
} rule_t;

typedef struct {
    const maelys_datalog_program_t *program;
    maelys_datalog_program_info_t info;
    predicate_t *predicates;
    rule_t *rules;
} analysis_t;

static const char *dependency_kind(maelys_datalog_ir_literal_kind_t kind) {
    switch (kind) {
    case MAELYS_DATALOG_IR_ATOM: return "positive";
    case MAELYS_DATALOG_IR_NEGATION: return "negative";
    case MAELYS_DATALOG_IR_COUNT: return "count";
    case MAELYS_DATALOG_IR_MIN: return "min";
    case MAELYS_DATALOG_IR_MAX: return "max";
    case MAELYS_DATALOG_IR_SUM: return "sum";
    default: return NULL;
    }
}

static size_t predicate_index(const analysis_t *analysis, const char *name, size_t arity) {
    for (size_t i = 0; i < analysis->info.predicate_count; ++i) {
        const maelys_datalog_predicate_t *entry = &analysis->predicates[i].predicate;
        if (entry->arity == arity && strcmp(entry->name, name) == 0) return i;
    }
    return SIZE_MAX;
}

static maelys_datalog_status_t read_program(analysis_t *analysis) {
    maelys_datalog_status_t rc = maelys_datalog_program_info(analysis->program, &analysis->info);
    if (rc != MAELYS_DATALOG_STATUS_OK) return rc;
    analysis->predicates = calloc(analysis->info.predicate_count + 1u, sizeof *analysis->predicates);
    analysis->rules = calloc(analysis->info.rule_count + 1u, sizeof *analysis->rules);
    if (!analysis->predicates || !analysis->rules) return MAELYS_DATALOG_STATUS_INTERNAL;
    for (size_t i = 0; i < analysis->info.predicate_count; ++i) {
        rc = maelys_datalog_program_predicate(analysis->program, i, &analysis->predicates[i].predicate);
        if (rc != MAELYS_DATALOG_STATUS_OK) return rc;
    }
    for (size_t i = 0; i < analysis->info.fact_count; ++i) {
        maelys_datalog_ir_atom_t fact;
        rc = maelys_datalog_program_fact(analysis->program, i, &fact);
        if (rc != MAELYS_DATALOG_STATUS_OK) return rc;
        size_t index = predicate_index(analysis, fact.predicate, fact.arity);
        if (index == SIZE_MAX) return MAELYS_DATALOG_STATUS_INTERNAL;
        ++analysis->predicates[index].compiled_facts;
    }
    size_t query_count = 0;
    rc = maelys_datalog_program_query_count(analysis->program, &query_count);
    if (rc != MAELYS_DATALOG_STATUS_OK) return rc;
    for (size_t i = 0; i < query_count; ++i) {
        maelys_datalog_predicate_t query;
        rc = maelys_datalog_program_query(analysis->program, i, &query);
        if (rc != MAELYS_DATALOG_STATUS_OK) return rc;
        size_t index = predicate_index(analysis, query.name, query.arity);
        if (index == SIZE_MAX) return MAELYS_DATALOG_STATUS_INTERNAL;
        analysis->predicates[index].query = 1;
        analysis->predicates[index].reachable = 1;
    }
    for (size_t i = 0; i < analysis->info.rule_count; ++i) {
        rule_t *rule = &analysis->rules[i];
        rc = maelys_datalog_program_rule(analysis->program, i, &rule->ir);
        if (rc != MAELYS_DATALOG_STATUS_OK) return rc;
        rule->head = predicate_index(analysis, rule->ir.head.predicate, rule->ir.head.arity);
        if (rule->head == SIZE_MAX) return MAELYS_DATALOG_STATUS_INTERNAL;
        for (size_t j = 0; j < rule->ir.body_count; ++j) {
            const maelys_datalog_ir_literal_t *literal = &rule->ir.body[j];
            rule->dependencies[j] = SIZE_MAX;
            if (!dependency_kind(literal->kind)) continue;
            size_t index = predicate_index(analysis, literal->atom.predicate, literal->atom.arity);
            if (index == SIZE_MAX) return MAELYS_DATALOG_STATUS_INTERNAL;
            rule->dependencies[j] = index;
        }
    }
    return MAELYS_DATALOG_STATUS_OK;
}

static void mark_query_dependencies(analysis_t *analysis) {
    int changed;
    do {
        changed = 0;
        for (size_t i = 0; i < analysis->info.rule_count; ++i) {
            const rule_t *rule = &analysis->rules[i];
            if (!analysis->predicates[rule->head].reachable) continue;
            for (size_t j = 0; j < rule->ir.body_count; ++j) {
                size_t index = rule->dependencies[j];
                if (index == SIZE_MAX || analysis->predicates[index].reachable) continue;
                analysis->predicates[index].reachable = 1;
                changed = 1;
            }
        }
    } while (changed);
}

static void predicate_json(maelys_cli_json_writer_t *json, const char *name, size_t arity) {
    (void)maelys_cli_json_key_string(json, "predicate", name);
    (void)maelys_cli_json_key_unsigned(json, "arity", arity);
}

static int compiled_relation(const predicate_t *entry) {
    return (entry->predicate.flags & MAELYS_DATALOG_PREDICATE_POLICY_FACT) != 0;
}

static uint64_t relation_bound(const analysis_t *analysis, const predicate_t *entry) {
    return compiled_relation(entry) ? entry->compiled_facts : analysis->info.max_facts_per_predicate;
}

static void atom_reference(maelys_cli_json_writer_t *json, const analysis_t *analysis,
                           const rule_t *rule, size_t index, uint64_t bound) {
    const predicate_t *entry = &analysis->predicates[rule->dependencies[index]];
    (void)maelys_cli_json_begin_object(json);
    predicate_json(json, entry->predicate.name, entry->predicate.arity);
    (void)maelys_cli_json_key_unsigned(json, "bodyIndex", index);
    (void)maelys_cli_json_key_unsigned(json, "factUpperBound", bound);
    (void)maelys_cli_json_key_string(json, "boundSource",
        compiled_relation(entry) ? "compiled-policy-facts" : "program-limit");
    (void)maelys_cli_json_end_object(json);
}

static uint32_t variables(const maelys_datalog_ir_atom_t *atom) {
    uint32_t mask = 0;
    for (size_t i = 0; i < atom->arity; ++i) {
        const maelys_datalog_ir_term_t *term = &atom->terms[i];
        if (term->kind == MAELYS_DATALOG_IR_VARIABLE)
            mask |= UINT32_C(1) << term->as.variable;
    }
    return mask;
}

static void variable_list(maelys_cli_json_writer_t *json, const char *key,
                          const analysis_t *analysis, size_t rule_index, uint32_t mask) {
    (void)maelys_cli_json_key(json, key);
    (void)maelys_cli_json_begin_array(json);
    for (uint32_t id = 0; id < MAELYS_DATALOG_IR_MAX_VARIABLES; ++id) {
        if (!(mask & (UINT32_C(1) << id))) continue;
        const char *name = NULL;
        (void)maelys_cli_json_begin_object(json);
        (void)maelys_cli_json_key_unsigned(json, "id", id);
        if (maelys_datalog_program_rule_variable_name(analysis->program, rule_index, id, &name)
                == MAELYS_DATALOG_STATUS_OK)
            (void)maelys_cli_json_key_string(json, "name", name);
        (void)maelys_cli_json_end_object(json);
    }
    (void)maelys_cli_json_end_array(json);
}

static int input_literal(const analysis_t *analysis, const rule_t *rule, size_t index) {
    return rule->ir.body[index].kind == MAELYS_DATALOG_IR_ATOM &&
        (analysis->predicates[rule->dependencies[index]].predicate.flags & MAELYS_DATALOG_PREDICATE_EDB);
}

static void rules_json(maelys_cli_json_writer_t *json, const analysis_t *analysis) {
    (void)maelys_cli_json_key(json, "rules");
    (void)maelys_cli_json_begin_array(json);
    for (size_t i = 0; i < analysis->info.rule_count; ++i) {
        const rule_t *rule = &analysis->rules[i];
        const maelys_datalog_ir_atom_t *head = &rule->ir.head;
        (void)maelys_cli_json_begin_object(json);
        (void)maelys_cli_json_key_unsigned(json, "ruleIndex", i);
        (void)maelys_cli_json_key(json, "head");
        (void)maelys_cli_json_begin_object(json);
        predicate_json(json, head->predicate, head->arity);
        (void)maelys_cli_json_end_object(json);
        (void)maelys_cli_json_key_boolean(json, "queryReachable",
                                           analysis->predicates[rule->head].reachable);
        if (rule->ir.source.line && rule->ir.source.column) {
            (void)maelys_cli_json_key(json, "location");
            (void)maelys_cli_json_begin_object(json);
            (void)maelys_cli_json_key_unsigned(json, "line", rule->ir.source.line);
            (void)maelys_cli_json_key_unsigned(json, "column", rule->ir.source.column);
            (void)maelys_cli_json_end_object(json);
        }
        (void)maelys_cli_json_key(json, "dependencies");
        (void)maelys_cli_json_begin_array(json);
        for (size_t j = 0; j < rule->ir.body_count; ++j) {
            if (rule->dependencies[j] == SIZE_MAX) continue;
            const maelys_datalog_ir_literal_t *literal = &rule->ir.body[j];
            (void)maelys_cli_json_begin_object(json);
            predicate_json(json, literal->atom.predicate, literal->atom.arity);
            (void)maelys_cli_json_key_unsigned(json, "bodyIndex", j);
            (void)maelys_cli_json_key_string(json, "kind", dependency_kind(literal->kind));
            (void)maelys_cli_json_end_object(json);
        }
        (void)maelys_cli_json_end_array(json);
        (void)maelys_cli_json_key(json, "inputBindings");
        (void)maelys_cli_json_begin_array(json);
        for (size_t j = 0; j < rule->ir.body_count; ++j) {
            if (!input_literal(analysis, rule, j)) continue;
            const maelys_datalog_ir_atom_t *atom = &rule->ir.body[j].atom;
            uint32_t bound = variables(atom);
            (void)maelys_cli_json_begin_object(json);
            predicate_json(json, atom->predicate, atom->arity);
            (void)maelys_cli_json_key_unsigned(json, "bodyIndex", j);
            variable_list(json, "variables", analysis, i, bound);
            variable_list(json, "headVariables", analysis, i, bound & variables(head));
            (void)maelys_cli_json_end_object(json);
        }
        (void)maelys_cli_json_end_array(json);
        (void)maelys_cli_json_end_object(json);
    }
    (void)maelys_cli_json_end_array(json);
}

const char *datalog_cli_join_code(int fixed_relation) {
    return fixed_relation ? "CARDINALITY_BOUNDED" : "CARDINALITY_RISK";
}

static const char *datalog_cli_conditioning_name(datalog_cli_conditioning_t kind) {
    switch (kind) {
    case DATALOG_CLI_INPUT_CONDITIONED: return "input-conditioned";
    case DATALOG_CLI_PARTIALLY_CONDITIONED: return "partially-conditioned";
    case DATALOG_CLI_UNCONDITIONED: return "unconditioned";
    case DATALOG_CLI_CONDITIONING_COUNT: break;
    }
    return "unconditioned";
}

static void condition_join(const analysis_t *analysis, const rule_t *rule,
                           datalog_cli_join_t *join) {
    uint32_t head_vars = variables(&rule->ir.head);
    uint32_t left_keys = head_vars & join->left_only;
    uint32_t right_keys = head_vars & join->right_only;
    uint32_t head_keys = left_keys | right_keys | (head_vars & join->shared);
    for (size_t i = 0; i < rule->ir.body_count; ++i) {
        if (i == join->left || i == join->right || !input_literal(analysis, rule, i)) continue;
        uint32_t bound = variables(&rule->ir.body[i].atom);
        if (!(bound & head_keys)) continue;
        datalog_cli_conditioning_t kind = DATALOG_CLI_PARTIALLY_CONDITIONED;
        if (left_keys && right_keys && !((head_keys | join->shared) & ~bound))
            kind = DATALOG_CLI_INPUT_CONDITIONED;
        join->conditions[join->condition_count++] = (datalog_cli_join_condition_t){
            .body_index = i, .kind = kind,
            .bound = bound & (join->shared | join->left_only | join->right_only),
            .left_remaining = join->left_only & ~bound,
            .right_remaining = join->right_only & ~bound,
        };
        if (kind > join->conditioning) join->conditioning = kind;
    }
}

static void join_json(maelys_cli_json_writer_t *json, const analysis_t *analysis, size_t rule_index,
                      const datalog_cli_join_t *join) {
    const rule_t *rule = &analysis->rules[rule_index];
    (void)maelys_cli_json_begin_object(json);
    (void)maelys_cli_json_key_string(json, "code", datalog_cli_join_code(join->fixed_relation));
    (void)maelys_cli_json_key_unsigned(json, "ruleIndex", rule_index);
    (void)maelys_cli_json_key_string(json, "shape", join->shared ? "many-to-many" : "cartesian");
    (void)maelys_cli_json_key_boolean(json, "queryReachable", join->reachable);
    (void)maelys_cli_json_key_string(json, "conditioning", datalog_cli_conditioning_name(join->conditioning));
    (void)maelys_cli_json_key_boolean(json, "compiledPairMayExceedFactLimit",
                                           join->compiled_pair_may_exceed_fact_limit);
    (void)maelys_cli_json_key(json, "pairCombinationsUpperBound");
    if (join->bound_available) (void)maelys_cli_json_unsigned(json, join->pair_bound);
    else (void)maelys_cli_json_null(json);
    (void)maelys_cli_json_key(json, "left");
    atom_reference(json, analysis, rule, join->left, join->left_bound);
    (void)maelys_cli_json_key(json, "right");
    atom_reference(json, analysis, rule, join->right, join->right_bound);
    variable_list(json, "sharedVariables", analysis, rule_index, join->shared);
    variable_list(json, "leftOnlyVariables", analysis, rule_index, join->left_only);
    variable_list(json, "rightOnlyVariables", analysis, rule_index, join->right_only);
    (void)maelys_cli_json_key(json, "conditionedBy");
    (void)maelys_cli_json_begin_array(json);
    for (size_t i = 0; i < join->condition_count; ++i) {
        const datalog_cli_join_condition_t *condition = &join->conditions[i];
        const maelys_datalog_ir_atom_t *atom = &rule->ir.body[condition->body_index].atom;
        (void)maelys_cli_json_begin_object(json);
        predicate_json(json, atom->predicate, atom->arity);
        (void)maelys_cli_json_key_unsigned(json, "bodyIndex", condition->body_index);
        (void)maelys_cli_json_key_string(json, "conditioning", datalog_cli_conditioning_name(condition->kind));
        variable_list(json, "variables", analysis, rule_index, condition->bound);
        variable_list(json, "leftRemaining", analysis, rule_index, condition->left_remaining);
        variable_list(json, "rightRemaining", analysis, rule_index, condition->right_remaining);
        (void)maelys_cli_json_end_object(json);
    }
    (void)maelys_cli_json_end_array(json);
    (void)maelys_cli_json_end_object(json);
}

static void analyze_joins(const analysis_t *analysis, maelys_cli_json_writer_t *json,
                          datalog_cli_join_fn report, void *user,
                          datalog_cli_analysis_summary_t *summary) {
    for (size_t i = 0; i < analysis->info.rule_count; ++i) {
        const rule_t *rule = &analysis->rules[i];
        for (size_t left = 0; left < rule->ir.body_count; ++left) {
            if (rule->ir.body[left].kind != MAELYS_DATALOG_IR_ATOM) continue;
            uint32_t left_vars = variables(&rule->ir.body[left].atom);
            for (size_t right = left + 1; right < rule->ir.body_count; ++right) {
                if (rule->ir.body[right].kind != MAELYS_DATALOG_IR_ATOM) continue;
                uint32_t right_vars = variables(&rule->ir.body[right].atom);
                if (!(left_vars & ~right_vars) || !(right_vars & ~left_vars)) continue;
                const predicate_t *a = &analysis->predicates[rule->dependencies[left]];
                const predicate_t *b = &analysis->predicates[rule->dependencies[right]];
                datalog_cli_join_t join = {
                    .left = left, .right = right,
                    .shared = left_vars & right_vars,
                    .left_only = left_vars & ~right_vars,
                    .right_only = right_vars & ~left_vars,
                    .left_bound = relation_bound(analysis, a),
                    .right_bound = relation_bound(analysis, b),
                    .fixed_relation = compiled_relation(a) || compiled_relation(b),
                    .reachable = analysis->predicates[rule->head].reachable,
                };
                join.bound_available = !join.right_bound || join.left_bound <= UINT64_MAX / join.right_bound;
                if (join.bound_available) join.pair_bound = join.left_bound * join.right_bound;
                join.compiled_pair_may_exceed_fact_limit = compiled_relation(a) &&
                    compiled_relation(b) && (!join.bound_available ||
                        join.pair_bound > analysis->info.max_facts_per_predicate);
                condition_join(analysis, rule, &join);
                ++summary->counts[join.fixed_relation][join.conditioning];
                if (!join.fixed_relation && join.reachable && join.conditioning == DATALOG_CLI_UNCONDITIONED)
                    ++summary->reachable_unconditioned_dynamic_pairs;
                join_json(json, analysis, i, &join);
                report(user, analysis->program, i, &rule->ir, &join);
            }
        }
    }
}

static void summary_json(maelys_cli_json_writer_t *json, const datalog_cli_analysis_summary_t *summary) {
    (void)maelys_cli_json_key(json, "summary");
    (void)maelys_cli_json_begin_object(json);
    (void)maelys_cli_json_key_unsigned(json, "reachableUnconditionedDynamicPairs",
                                           summary->reachable_unconditioned_dynamic_pairs);
    (void)maelys_cli_json_key(json, "byCode");
    (void)maelys_cli_json_begin_object(json);
    for (int fixed = 0; fixed < 2; ++fixed) {
        (void)maelys_cli_json_key(json, datalog_cli_join_code(fixed));
        (void)maelys_cli_json_begin_object(json);
        for (int kind = 0; kind < DATALOG_CLI_CONDITIONING_COUNT; ++kind)
            (void)maelys_cli_json_key_unsigned(json, datalog_cli_conditioning_name(kind),
                                                   summary->counts[fixed][kind]);
        (void)maelys_cli_json_end_object(json);
    }
    (void)maelys_cli_json_end_object(json);
    (void)maelys_cli_json_end_object(json);
}

maelys_datalog_status_t datalog_cli_analyze(const maelys_datalog_program_t *program,
    size_t policy_index, maelys_cli_json_writer_t *json, datalog_cli_join_fn report, void *user,
    datalog_cli_analysis_summary_t *summary) {
    *summary = (datalog_cli_analysis_summary_t){0};
    analysis_t analysis = {.program = program};
    maelys_datalog_status_t rc = read_program(&analysis);
    if (rc != MAELYS_DATALOG_STATUS_OK) goto done;
    mark_query_dependencies(&analysis);
    (void)maelys_cli_json_begin_object(json);
    (void)maelys_cli_json_key_unsigned(json, "index", policy_index);
    (void)maelys_cli_json_key_string(json, "policyId", analysis.info.policy_id);
    (void)maelys_cli_json_key_string(json, "domain", analysis.info.domain);
    (void)maelys_cli_json_key_string(json, "programFingerprint", analysis.info.fingerprint);
    (void)maelys_cli_json_key_unsigned(json, "factsPerPredicateLimit", analysis.info.max_facts_per_predicate);
    (void)maelys_cli_json_key(json, "predicates");
    (void)maelys_cli_json_begin_array(json);
    for (size_t i = 0; i < analysis.info.predicate_count; ++i) {
        const predicate_t *entry = &analysis.predicates[i];
        unsigned flags = entry->predicate.flags;
        const char *role = flags & MAELYS_DATALOG_PREDICATE_EDB ? "edb" :
            flags & MAELYS_DATALOG_PREDICATE_IDB ? "idb" : "policy-fact";
        (void)maelys_cli_json_begin_object(json);
        predicate_json(json, entry->predicate.name, entry->predicate.arity);
        (void)maelys_cli_json_key_string(json, "role", role);
        (void)maelys_cli_json_key_unsigned(json, "compiledFactCount", entry->compiled_facts);
        (void)maelys_cli_json_key_boolean(json, "authorizedQuery", entry->query);
        (void)maelys_cli_json_key_boolean(json, "queryReachable", entry->reachable);
        (void)maelys_cli_json_end_object(json);
    }
    (void)maelys_cli_json_end_array(json);
    rules_json(json, &analysis);
    (void)maelys_cli_json_key(json, "diagnostics");
    (void)maelys_cli_json_begin_array(json);
    analyze_joins(&analysis, json, report, user, summary);
    (void)maelys_cli_json_end_array(json);
    summary_json(json, summary);
    (void)maelys_cli_json_end_object(json);
done:
    free(analysis.rules);
    free(analysis.predicates);
    return rc;
}
