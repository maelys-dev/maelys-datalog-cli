/* SPDX-License-Identifier: MPL-2.0 */
#ifndef DATALOG_CLI_ANALYZE_H
#define DATALOG_CLI_ANALYZE_H
#include <maelys/cli.h>
#include <maelys/datalog_program.h>

typedef void (*datalog_cli_risk_fn)(void *, size_t rule_index,
    const maelys_datalog_ir_rule_t *, size_t left, size_t right, int reachable, int conditioned);

maelys_datalog_status_t datalog_cli_analyze(const maelys_datalog_program_t *,
    size_t policy_index, maelys_cli_json_writer_t *, datalog_cli_risk_fn, void *);

#endif
