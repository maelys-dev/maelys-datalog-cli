/* SPDX-License-Identifier: MPL-2.0 */
#ifndef DATALOG_CLI_ANALYZE_H
#define DATALOG_CLI_ANALYZE_H
#include <maelys/cli.h>
#include <maelys/datalog_program.h>

typedef enum {
    DATALOG_CLI_UNCONDITIONED,
    DATALOG_CLI_PARTIALLY_CONDITIONED,
    DATALOG_CLI_INPUT_CONDITIONED,
    DATALOG_CLI_CONDITIONING_COUNT
} datalog_cli_conditioning_t;

typedef struct {
    size_t body_index;
    uint32_t bound, left_remaining, right_remaining;
    datalog_cli_conditioning_t kind;
} datalog_cli_join_condition_t;

typedef struct {
    size_t left, right;
    uint32_t shared, left_only, right_only;
    uint64_t left_bound, right_bound, pair_bound;
    int bound_available, fixed_relation, reachable;
    int compiled_pair_may_exceed_fact_limit;
    datalog_cli_conditioning_t conditioning;
    size_t condition_count;
    datalog_cli_join_condition_t conditions[MAELYS_DATALOG_IR_MAX_BODY];
} datalog_cli_join_t;

typedef struct {
    size_t counts[2][DATALOG_CLI_CONDITIONING_COUNT]; /* risk, bounded */
    size_t reachable_unconditioned_dynamic_pairs;
} datalog_cli_analysis_summary_t;

const char *datalog_cli_join_code(int fixed_relation);

typedef void (*datalog_cli_join_fn)(void *, const maelys_datalog_program_t *, size_t rule_index,
    const maelys_datalog_ir_rule_t *, const datalog_cli_join_t *);

maelys_datalog_status_t datalog_cli_analyze(const maelys_datalog_program_t *,
    size_t policy_index, maelys_cli_json_writer_t *, datalog_cli_join_fn, void *,
    datalog_cli_analysis_summary_t *);

#endif
