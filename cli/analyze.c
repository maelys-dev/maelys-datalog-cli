/* SPDX-License-Identifier: MPL-2.0 */
#include "analyze.h"

#include <stdlib.h>
#include <string.h>

typedef struct {
    maelys_datalog_predicate_t predicate;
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

static void atom_reference(maelys_cli_json_writer_t *json, const maelys_datalog_ir_atom_t *atom,
                           size_t body_index) {
    (void)maelys_cli_json_begin_object(json);
    predicate_json(json, atom->predicate, atom->arity);
    (void)maelys_cli_json_key_unsigned(json, "bodyIndex", body_index);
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

static int risk_json(maelys_cli_json_writer_t *json, const analysis_t *analysis, size_t rule_index,
                     size_t left, size_t right, uint32_t left_vars, uint32_t right_vars) {
    const rule_t *rule = &analysis->rules[rule_index];
    uint32_t shared = left_vars & right_vars;
    (void)maelys_cli_json_begin_object(json);
    (void)maelys_cli_json_key_string(json, "code", "CARDINALITY_RISK");
    (void)maelys_cli_json_key_unsigned(json, "ruleIndex", rule_index);
    (void)maelys_cli_json_key_string(json, "shape", shared ? "many-to-many" : "cartesian");
    (void)maelys_cli_json_key_boolean(json, "queryReachable", analysis->predicates[rule->head].reachable);
    (void)maelys_cli_json_key(json, "left");
    atom_reference(json, &rule->ir.body[left].atom, left);
    (void)maelys_cli_json_key(json, "right");
    atom_reference(json, &rule->ir.body[right].atom, right);
    variable_list(json, "sharedVariables", analysis, rule_index, shared);
    variable_list(json, "leftOnlyVariables", analysis, rule_index, left_vars & ~shared);
    variable_list(json, "rightOnlyVariables", analysis, rule_index, right_vars & ~shared);
    (void)maelys_cli_json_key(json, "conditionedBy");
    (void)maelys_cli_json_begin_array(json);
    int conditioned = 0;
    for (size_t i = 0; i < rule->ir.body_count; ++i) {
        if (i == left || i == right || !input_literal(analysis, rule, i)) continue;
        const maelys_datalog_ir_atom_t *atom = &rule->ir.body[i].atom;
        uint32_t bound = variables(atom);
        if (!(bound & left_vars & ~shared) || !(bound & right_vars & ~shared)) continue;
        (void)maelys_cli_json_begin_object(json);
        predicate_json(json, atom->predicate, atom->arity);
        (void)maelys_cli_json_key_unsigned(json, "bodyIndex", i);
        variable_list(json, "variables", analysis, rule_index, bound & (left_vars | right_vars));
        variable_list(json, "leftRemaining", analysis, rule_index, left_vars & ~(shared | bound));
        variable_list(json, "rightRemaining", analysis, rule_index, right_vars & ~(shared | bound));
        (void)maelys_cli_json_end_object(json);
        conditioned = 1;
    }
    (void)maelys_cli_json_end_array(json);
    (void)maelys_cli_json_end_object(json);
    return conditioned;
}

maelys_datalog_status_t datalog_cli_analyze(const maelys_datalog_program_t *program,
    size_t policy_index, maelys_cli_json_writer_t *json, datalog_cli_risk_fn report, void *user) {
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
    uint64_t limit = analysis.info.max_facts_per_predicate;
    (void)maelys_cli_json_key(json, "pairCombinationsUpperBound");
    if (limit && limit <= UINT64_MAX / limit)
        (void)maelys_cli_json_unsigned(json, limit * limit);
    else
        (void)maelys_cli_json_null(json);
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
        (void)maelys_cli_json_key_boolean(json, "authorizedQuery", entry->query);
        (void)maelys_cli_json_key_boolean(json, "queryReachable", entry->reachable);
        (void)maelys_cli_json_end_object(json);
    }
    (void)maelys_cli_json_end_array(json);
    rules_json(json, &analysis);
    (void)maelys_cli_json_key(json, "diagnostics");
    (void)maelys_cli_json_begin_array(json);
    for (size_t i = 0; i < analysis.info.rule_count; ++i) {
        const rule_t *rule = &analysis.rules[i];
        for (size_t left = 0; left < rule->ir.body_count; ++left) {
            if (rule->ir.body[left].kind != MAELYS_DATALOG_IR_ATOM) continue;
            uint32_t left_vars = variables(&rule->ir.body[left].atom);
            for (size_t right = left + 1; right < rule->ir.body_count; ++right) {
                if (rule->ir.body[right].kind != MAELYS_DATALOG_IR_ATOM) continue;
                uint32_t right_vars = variables(&rule->ir.body[right].atom);
                if (!(left_vars & ~right_vars) || !(right_vars & ~left_vars)) continue;
                int conditioned = risk_json(json, &analysis, i, left, right, left_vars, right_vars);
                report(user, i, &rule->ir, left, right,
                       analysis.predicates[rule->head].reachable, conditioned);
            }
        }
    }
    (void)maelys_cli_json_end_array(json);
    (void)maelys_cli_json_end_object(json);
done:
    free(analysis.rules);
    free(analysis.predicates);
    return rc;
}
