#!/usr/bin/env python3
"""Product behavior and data schemas; the spec kit covers the shared CLI."""
import hashlib
import json
import math
import os
import pathlib
import re
import shlex
import subprocess
import sys
import tempfile


os.environ["MAELYS_CLI_LANG"] = "en"  # Stable canonical golden text in every locale.

ROOT = pathlib.Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "cli/tests/fixtures"
BINARY = pathlib.Path(sys.argv[1])
SPEC = pathlib.Path(sys.argv[2])
sys.path.insert(0, str(SPEC / "conformance"))
from validate import validate  # noqa: E402


def run(command, *arguments, exit_code=0):
    process = subprocess.run(
        [str(BINARY), command,
         *([] if "--format" in arguments else ["--format", "json"]), "--compact",
         *map(str, arguments)],
        capture_output=True, text=True, cwd=ROOT, check=False,
    )
    assert process.returncode == exit_code, (command, process.stdout, process.stderr)
    payload = process.stderr if exit_code == 1 else process.stdout
    assert not (process.stdout if exit_code == 1 else process.stderr), process
    result = json.loads(payload)
    envelope = json.loads((SPEC / "schemas/envelope.json").read_text())
    assert not validate(result, envelope), validate(result, envelope)
    assert result["command"] == command
    assert result["exitCode"] == exit_code
    assert result["ok"] == (exit_code != 1)
    if exit_code != 1:
        schema = json.loads((ROOT / f"cli/schemas/{command}.json").read_text())
        assert not validate(result["data"], schema), validate(result["data"], schema)
    return result.get("data", result.get("error"))


def text(command, *arguments, exit_code=0):
    process = subprocess.run([str(BINARY), command, *map(str, arguments)],
                             capture_output=True, text=True, cwd=ROOT, check=False)
    assert process.returncode == exit_code, (process.stdout, process.stderr)
    if exit_code == 1:
        assert process.stderr.startswith("maelys-datalog: ["), process.stderr
        assert not process.stdout
    else:
        assert process.stdout and not process.stderr, process
    return process.stderr if exit_code == 1 else process.stdout


def inspection():
    domain = str(FIXTURE / "rbac.domain.json")
    policy = str(FIXTURE / "rbac.dl")
    result = run("inspect", "--domain", domain, policy)
    assert not validate(result, json.loads((ROOT / "cli/schemas/inspect.json").read_text()))
    queries = run("queries", "--domain", domain, policy)
    assert result["policyFingerprint"] == queries["policyFingerprint"]
    for record, expected in zip(result["policies"], queries["policies"]):
        assert record["queries"] == expected["queries"]
        assert record["counts"]["predicates"] > 0 and record["counts"]["rules"] > 0
        assert record["programLimits"]["inputFacts"] > 0
        assert record["programLimits"]["derivedFacts"] > 0
        assert record["inspectionCapacity"]["inputFacts"] == 0
        assert record["inspectionCapacity"]["derivedFacts"] == 0
        assert record["inspectionCapacity"]["symbols"] > 0
    assert "program limits" in text("inspect", "--domain", domain, policy)
    with tempfile.TemporaryDirectory() as temporary:
        manifest = pathlib.Path(temporary) / "empty.json"
        manifest.write_text(json.dumps({"policy_set_id": "empty", "policy_set_version": "1",
            "manifest_version": "1", "default_profile": "enforce", "created_for": "test",
            "strict_loading": True, "fail_closed": True, "capabilities": [], "policies": []}))
        empty = run("inspect", "--domain", domain, "--manifest", manifest)
        assert empty["policies"] == []
        assert not validate(empty, json.loads((ROOT / "cli/schemas/inspect.json").read_text()))



def help_catalog():
    catalog = json.loads(subprocess.check_output(
        [str(BINARY), "describe", "--format", "json"], text=True))["data"]
    overview = text("help")
    for command in catalog["commands"]:
        if command["id"] not in {"check", "queries", "inspect", "analyze", "fingerprint", "solve", "explain"}:
            continue
        # Match content, not alignment, wrapping, capitalization or line count.
        assert " ".join(command["pattern"]) in overview
        assert " ".join(command["purpose"].split()) in " ".join(overview.split())
        page = text("help", command["id"])
        assert " ".join(command["pattern"]) in page
        assert " ".join(command["purpose"].split()) in " ".join(page.split())
        # Human help may shorten optional switches to [options]. The complete
        # usage remains machine-readable in describe's command catalog.
        help_data = json.loads(subprocess.check_output(
            [str(BINARY), "help", command["id"], "--format", "json"], text=True))["data"]
        assert command["id"] in help_data["commands"]
        assert command["usage"].startswith(" ".join(command["pattern"]))
        assert help_data["text"].strip() == page.strip()
        if command["id"] in {"solve", "explain"}:
            assert command["input"]["operands"][0]["required"]
        assert command["examples"]
        for example in command["examples"]:
            rendered = []
            french_page = text("help", command["id"], "--lang", "fr")
            for line in (page + "\n" + french_page).splitlines():
                try:
                    words = shlex.split(line)
                except ValueError:
                    continue
                if words and words[0] == BINARY.name:
                    rendered.append(words[1:])
            assert rendered.count(example["words"]) == 2


def catalog_examples():
    catalog = json.loads(subprocess.check_output(
        [str(BINARY), "describe", "--format", "json"], text=True))["data"]
    for command in catalog["commands"]:
        if command["id"] not in {"check", "queries", "inspect", "analyze", "fingerprint", "solve", "explain"}:
            continue
        for example in command["examples"]:
            words = example["words"]
            result = run(words[0], *words[1:])
            if words[0] == "explain":
                assert result["structure"]["kind"] == "why-" + result["why"]
            if "--manifest" in words:
                assert len(result.get("policies", [])) == 2


def diagnostic_details():
    error = run("fingerprint", exit_code=1)
    assert error["code"] == "VALIDATION_FAILED"
    error = run("solve", "--domain", "missing.json", "--facts", "missing.dl", exit_code=1)
    assert error["code"] == "VALIDATION_FAILED"
    domain, policy, facts = (FIXTURE / ("rbac." + suffix) for suffix in
                            ("domain.json", "dl", "facts.dl"))
    missing = run("solve", "--domain", domain, "--facts", "missing-facts.dl", policy, exit_code=1)
    assert missing["code"] == "NOT_FOUND"
    assert missing["issues"][0]["code"] == "DATALOG_FACTS"
    assert missing["issues"][0]["path"] == "missing-facts.dl"
    with tempfile.TemporaryDirectory() as directory:
        bad = pathlib.Path(directory) / 'bad"facts.dl'
        bad.write_text('request("Leela",).')
        error = run("solve", "--domain", domain, "--facts", bad, policy, exit_code=1)
        assert error["issues"][0]["path"] == str(bad)
        assert error["issues"][0]["code"] == "DATALOG_FACTS"
        assert error["x-datalog"]["line"] == 1 and error["x-datalog"]["column"] > 0
        assert error["x-datalog"]["index"] == 0
        bad_domain = pathlib.Path(directory) / "domain.json"
        bad_domain.write_text('{')
        error = run("inspect", "--domain", bad_domain, policy, exit_code=1)
        assert error["issues"][0]["code"] == "DATALOG_DOMAIN"
        assert error["issues"][0]["path"] == str(bad_domain)
    error = run("explain", "--domain", domain, "--facts", facts, "--why", "true",
                policy, "unknown", '"Leela"', exit_code=1)
    assert error["code"] == "NOT_FOUND"
    assert error["issues"][0]["code"] == "DATALOG_QUERY_UNKNOWN"
    for terms, cause in [((), "DATALOG_QUERY_ARITY"), (("unquoted",), "DATALOG_QUERY_TERM")]:
        error = run("explain", "--domain", domain, "--facts", facts, "--why", "true",
                    policy, "can_deliver", *terms, exit_code=1)
        assert error["code"] == "VALIDATION_FAILED"
        assert error["issues"][0]["code"] == cause

    with tempfile.TemporaryDirectory() as directory:
        source = pathlib.Path(directory) / "bad.dl"
        source.write_text("allow( :-")
        error = run("inspect", "--domain", domain, source, exit_code=1)
        assert error["issues"][0]["code"] == "DATALOG_ENGINE"
        diagnostic = error["x-datalog"]["diagnostic"]
        assert diagnostic["code"] and diagnostic["phase"]



def diagnosed_explanations():
    domain, policy, facts = (FIXTURE / ("rbac." + suffix) for suffix in
                            ("domain.json", "dl", "facts.dl"))
    cases = [("explain-present", "true", "can_deliver", '\"Leela\"', 0),
             ("explain", "false", "can_deliver", '\"Mallory\"', 0),
             ("explain-not-derived", "true", "can_deliver", '\"Mallory\"', 0),
             ("explain-not-applicable", "false", "can_deliver", '\"Leela\"', 0),
             ("explain-unknown", "true", "unknown", '\"Leela\"', 1),
             ("explain-unseen", "true", "can_deliver", '\"UnseenSymbol\"', 1),
             ("explain-unseen", "false", "can_deliver", '\"UnseenSymbol\"', 1)]
    for name, why, predicate, term, status in cases:
        args = ("--domain", domain, "--facts", facts, "--why", why, policy, predicate, term)
        human = text("explain", *args, exit_code=status)
        assert "[NOT_FOUND] not_found" not in human
        assert re.sub(r"[0-9a-f]{64}", "<fingerprint>", human) == (FIXTURE / f"golden-{name}.txt").read_text()
        result = run("explain", *args, exit_code=status)
        if name == "explain-unseen":
            diagnostic = result["x-datalog"]["diagnostic"]
            assert diagnostic["phase"] == "explanation" and diagnostic["predicate"] == predicate
            assert diagnostic["hint"] == result["hint"] and result["message"] != "not_found"
        elif name == "explain":
            assert result["structure"]["obstacles"] and not result["present"]
        elif name == "explain-present":
            assert result["present"] and result["structure"]["steps"]
        for key in ("policyFingerprint", "executionFingerprint"):
            if key in result:
                result[key] = "<fingerprint>"
        assert result == json.loads((FIXTURE / f"golden-{name}.json").read_text())

        french = text("explain", *args, "--lang", "fr", exit_code=status)
        assert french == (FIXTURE / f"golden-{name}-fr.txt").read_text()
        assert "[NOT_FOUND] not_found" not in french
        localized = run("explain", *args, "--lang", "fr", exit_code=status)
        for key in ("policyFingerprint", "executionFingerprint"):
            if key in localized:
                localized[key] = "<fingerprint>"
        assert localized == result
        if not status:
            assert not human.startswith("MAELYS-DATALOG-v2")
            assert not french.startswith("MAELYS-DATALOG-v2")
            assert text("explain", *args, "--raw") == result["document"]
            assert text("explain", *args, "--raw", "--lang", "fr") == result["document"]

def french_text():
    def invoke(words, env=None):
        return subprocess.run([str(BINARY), *map(str, words)], text=True,
                              capture_output=True, cwd=ROOT, env=env)
    help_fr = invoke(["help", "explain", "--lang", "fr"])
    assert help_fr.returncode == 0 and "expliquer pourquoi un fait" in help_fr.stdout
    env = dict(os.environ, MAELYS_CLI_LANG="fr")
    assert "UTILISATION" in invoke(["help", "solve"], env).stdout
    assert "USAGE" in invoke(["help", "solve", "--lang", "en"], env).stdout
    env.pop("MAELYS_CLI_LANG")
    env["LC_ALL"] = "fr_FR.UTF-8"
    assert "UTILISATION" in invoke(["help", "solve"], env).stdout
    assert "UTILISATION" in invoke(["help", "solve", "--lang", "fr-CA"]).stdout
    assert "USAGE" in invoke(["help", "solve", "--lang", "de"]).stdout
    domain, policy, facts = (FIXTURE / ("rbac." + suffix) for suffix in
                            ("domain.json", "dl", "facts.dl"))
    base = ["solve", "--domain", domain, "--facts", "missing-facts.dl", policy]
    translated = invoke([*base, "--lang", "fr"])
    assert translated.returncode == 1 and "fichier de faits introuvable" in translated.stderr
    assert invoke([*base, "--lang", "fr", "--format", "json"]).stderr == invoke(
        [*base, "--lang", "en", "--format", "json"]).stderr
    # A valid empty result must not leave an English marker in French text.
    with tempfile.TemporaryDirectory() as directory:
        empty = pathlib.Path(directory) / "empty.dl"
        empty.write_text("")
        empty_words = ["solve", "--domain", domain, "--facts", empty, policy]
        result = invoke([*empty_words, "--lang", "fr"])
        assert result.returncode == 0 and "(aucun fait)" in result.stdout
        assert "(none)" not in result.stdout
        assert invoke([*empty_words, "--lang", "fr", "--format", "json"]).stdout == invoke(
            [*empty_words, "--lang", "en", "--format", "json"]).stdout
    with tempfile.TemporaryDirectory() as directory:
        bad = pathlib.Path(directory) / "facts.dl"
        bad.write_text('request("Leela",).')
        error = invoke(["solve", "--domain", domain, "--facts", bad, policy, "--lang", "fr"])
        assert "fait 0 à 1:" in error.stderr and "symbole entre guillemets" in error.stderr
    base = ["solve", "--domain", domain, "--facts", facts, policy, "--format", "json"]
    assert invoke([*base, "--lang", "fr"]).stdout == invoke([*base, "--lang", "en"]).stdout
    base = ["explain", "--domain", domain, "--facts", facts, "--why", "true", policy,
            "can_deliver", '"Leela"', "--format", "json"]
    assert invoke([*base, "--lang", "fr"]).stdout == invoke([*base, "--lang", "en"]).stdout
    assert invoke(["describe", "--lang", "fr", "--format", "json"]).stdout == invoke(
        ["describe", "--lang", "en", "--format", "json"]).stdout


def solve_number_agreement():
    domain, policy, facts = (FIXTURE / ("rbac." + suffix) for suffix in
                            ("domain.json", "dl", "facts.dl"))
    words = ("--domain", domain, "--facts", facts, policy)
    assert text("solve", *words, "--lang", "fr") == (FIXTURE / "golden-solve-fr.txt").read_text()
    with tempfile.TemporaryDirectory() as directory:
        directory = pathlib.Path(directory)
        policy = directory / "policy.dl"
        policy.write_text("seen(X) :- input(X).\n")
        facts = directory / "facts.dl"
        for count in (0, 2):
            facts.write_text("".join(f"input({n}).\n" for n in range(1, count + 1)))
            words = ("--domain", FIXTURE / "typed.domain.json", "--facts", facts, policy)
            for lang in ("en", "fr"):
                name = f"golden-solve-count-{count}" + ("-fr" if lang == "fr" else "") + ".txt"
                assert text("solve", *words, "--lang", lang) == (FIXTURE / name).read_text()
            english = run("solve", *words, "--lang", "en")
            assert english == run("solve", *words, "--lang", "fr")
            assert len(english["queries"][0]["facts"]) == count


def temporary_file(directory, name, content):
    path = pathlib.Path(directory) / name
    path.write_bytes(content if isinstance(content, bytes) else content.encode())
    return path


def basic():
    domain = FIXTURE / "rbac.domain.json"
    policy = FIXTURE / "rbac.dl"
    facts = FIXTURE / "rbac.facts.dl"
    checked = run("check", "--domain", domain, policy)
    assert checked["valid"] and checked["normalizedRuleCount"] == 2
    assert checked["policyCount"] == 1
    assert checked["policies"][0]["policyId"] == "cli"
    assert checked["domains"][0]["predicates"][3]["query"] is True
    queries = run("queries", "--domain", domain, policy)
    assert queries["policyFingerprint"] == checked["policyFingerprint"]
    assert queries["policies"] == [{
        "index": 0, "policyId": "cli", "domain": "rbac_cli", "queries": [
            {"predicate": "allow", "arity": 2},
            {"predicate": "can_deliver", "arity": 1},
        ],
    }]
    named = run("check", "--domain", domain, "--policy-id", "named", policy)
    assert named["policies"][0]["policyId"] == "named"
    assert run("queries", "--domain", domain, "--policy-id", "named", policy)[
        "policies"][0]["policyId"] == "named"
    identity = run("fingerprint", "--domain", domain, policy)
    assert identity["policyFingerprint"] == checked["policyFingerprint"]
    assert text("fingerprint", "--domain", domain, policy) == (
        f'policyFingerprint: {identity["policyFingerprint"]}\n'
        f'executionFingerprint: {identity["executionFingerprint"]}\n')
    solved = run("solve", "--domain", domain, "--facts", facts, policy)
    assert solved["derivedFactCount"] == 2
    assert solved["policyFingerprint"] == identity["policyFingerprint"]
    assert solved["executionFingerprint"] == identity["executionFingerprint"]
    assert [q["predicate"] for q in solved["queries"]] == ["allow", "can_deliver"]
    assert solved["queries"][1]["facts"] == [[{"kind": "symbol", "value": "Leela"}]]
    selected = run("solve", "--domain", domain, "--facts", facts,
                   "--query", "can_deliver/1", policy)
    assert len(selected["queries"]) == 1
    assert text("solve", "--domain", domain, "--facts", facts,
                "--query", "can_deliver/1", policy) == (
                    'can_deliver/1 (1 fact):\n  can_deliver("Leela").\n')
    yes = run("explain", "--domain", domain, "--facts", facts,
              "--why", "true", policy, "can_deliver", '"Leela"')
    no = run("explain", "--domain", domain, "--facts", facts,
             "--why", "false", policy, "can_deliver", '"Mallory"')
    assert yes["present"] and "status=complete" in yes["document"]
    assert not no["present"] and "status=complete" in no["document"]
    assert "document=why-false" in no["document"]
    for command, args in (
        ("check", ("--domain", domain, policy)),
        ("queries", ("--domain", domain, policy)),
        ("fingerprint", ("--domain", domain, policy)),
        ("solve", ("--domain", domain, "--facts", facts, policy)),
        ("explain", ("--domain", domain, "--facts", facts,
                     "--why", "false", policy, "can_deliver", '"Mallory"')),
    ):
        output = text(command, *args)
        assert re.sub(r"[0-9a-f]{64}", "<fingerprint>", output) == (
            FIXTURE / f"golden-{command}.txt").read_text()
        result = run(command, *args)
        for key in ("policyFingerprint", "executionFingerprint"):
            if key in result:
                result[key] = "<fingerprint>"
        assert result == json.loads((FIXTURE / f"golden-{command}.json").read_text())
    assert run("solve", "--domain", domain, "--facts", facts,
               "--query", "missing", policy, exit_code=1)["code"] == "NOT_FOUND"
    assert run("explain", "--domain", domain, "--facts", facts,
               "--why", "false", policy, "can_deliver", exit_code=1)["code"] == "VALIDATION_FAILED"
    work_limit_message = (
        "--work-limit requires WORK_LIMIT capability; the reference backend "
        "does not support a nonzero work limit")
    for command, args in (
        ("fingerprint", ("--domain", domain, policy)),
        ("solve", ("--domain", domain, "--facts", facts, policy)),
        ("explain", ("--domain", domain, "--facts", facts,
                     "--why", "true", policy, "can_deliver", '"Leela"')),
    ):
        error = run(command, *args, "--work-limit", "1", exit_code=1)
        assert error["code"] == "UNSUPPORTED"
        assert error["message"] == work_limit_message
        assert work_limit_message in text(command, *args, "--work-limit", "1", exit_code=1)
    assert run("check", "--domain", domain, "--policy-id", "", policy,
               exit_code=1)["code"] == "VALIDATION_FAILED"
    version = subprocess.run([str(BINARY), "--version"], capture_output=True,
                             text=True, check=False)
    assert version.returncode == 0 and (ROOT / "VERSION").read_text().strip() in version.stdout


def malformed():
    domain = FIXTURE / "rbac.domain.json"
    policy = FIXTURE / "rbac.dl"
    with tempfile.TemporaryDirectory() as temp:
        bad_policy = temporary_file(temp, "bad.dl", "allow(X) :- missing(X).\n")
        report = run("check", "--domain", domain, bad_policy, exit_code=2)
        assert not report["valid"] and report["diagnostics"][0]["line"] == 1
        text("check", "--domain", domain, bad_policy, exit_code=2)
        assert run("queries", "--domain", domain, bad_policy,
                   exit_code=1)["code"] == "VALIDATION_FAILED"

        bad_domain = json.loads(domain.read_text())
        bad_domain["unknown"] = 1
        path = temporary_file(temp, "unknown.json", json.dumps(bad_domain))
        report = run("check", "--domain", path, policy, exit_code=2)
        assert report["diagnostics"][0]["code"] == "DOMAIN_INVALID"
        assert run("solve", "--domain", path, "--facts",
                   FIXTURE / "rbac.facts.dl", policy, exit_code=1)["code"] == "VALIDATION_FAILED"
        assert run("queries", "--domain", path, policy,
                   exit_code=1)["code"] == "VALIDATION_FAILED"
        for name, content in (
            ("truncated.json", b'{"format":'),
            ("duplicate.json", b'{"format":"x","format":"y"}'),
            ("nul.json", b'{"name":"\\u0000"}'),
            ("utf8.json", b'{"name":"\xff"}'),
        ):
            path = temporary_file(temp, name, content)
            assert run("check", "--domain", path, policy, exit_code=1)["code"] == "VALIDATION_FAILED"
        bad_domain = json.loads(domain.read_text())
        bad_domain["predicates"].append(bad_domain["predicates"][0])
        path = temporary_file(temp, "duplicate-predicate.json", json.dumps(bad_domain))
        assert run("check", "--domain", path, policy, exit_code=2)["diagnostics"][0]["index"] == 5
        bad_domain = json.loads(domain.read_text())
        bad_domain["atoms"].append("admin")
        path = temporary_file(temp, "duplicate-atom.json", json.dumps(bad_domain))
        assert run("check", "--domain", path, policy, exit_code=2)["diagnostics"][0]["index"] == 3
        for name, content in (
            ("unterminated.dl", 'request("Leela).'),
            ("overflow.dl", "request(9223372036854775808, true)."),
            ("arity.dl", 'request("a", "b", "c", "d", "e").'),
            ("utf8.dl", b'request("\xff", "b").'),
            ("nul.dl", b'request("a", "b").\x00'),
        ):
            path = temporary_file(temp, name, content)
            error = run("solve", "--domain", domain, "--facts", path,
                        policy, exit_code=1)
            assert error["code"] == "VALIDATION_FAILED"
        missing = pathlib.Path(temp) / "missing.json"
        for command, args in (
            ("check", ("--domain", missing, policy)),
            ("solve", ("--domain", missing, "--facts",
                       FIXTURE / "rbac.facts.dl", policy)),
        ):
            error = run(command, *args, exit_code=1)
            assert error["code"] == "NOT_FOUND"
            assert error["message"] == f"domain file not found: {missing}"
        for command, args, message in (
            ("check", ("--domain", domain, missing), "policy file not found"),
            ("fingerprint", ("--domain", domain, missing), "policy file not found"),
            ("solve", ("--domain", domain, "--facts", missing, policy),
             "facts file not found"),
            ("check", ("--domain", domain, "--manifest", missing),
             "manifest file not found"),
            ("queries", ("--domain", domain, "--manifest", missing),
             "manifest file not found"),
        ):
            error = run(command, *args, exit_code=1)
            assert error["code"] == "NOT_FOUND"
            assert error["message"] == f"{message}: {missing}"
        blank = temporary_file(temp, "blank.dl", "\n\nrequest(\"Leela\", \"billing:read\").\n")
        assert run("solve", "--domain", domain, "--facts", blank,
                   policy)["derivedFactCount"] == 2


def escaped_symbols():
    with tempfile.TemporaryDirectory() as temp:
        domain = temporary_file(temp, "domain.json", json.dumps({
            "format": "maelys-datalog-domain-v1", "name": "escaped_cli",
            "predicates": [
                {"name": "input", "arity": 1, "role": "edb"},
                {"name": "output", "arity": 1, "role": "idb", "query": True},
            ], "atoms": [],
        }))
        policy = temporary_file(temp, "policy.dl", "output(X) :- input(X).\n")
        facts = temporary_file(temp, "facts.dl", 'input("quote\\" slash\\\\ alpha\\u03b1").')
        expected = 'quote" slash\\ alphaα'
        result = run("solve", "--domain", domain, "--facts", facts, policy)
        assert result["queries"][0]["facts"] == [[{"kind": "symbol", "value": expected}]]
        human = text("solve", "--domain", domain, "--facts", facts, policy)
        assert human == 'output/1 (1 fact):\n  output("quote\\" slash\\\\ alphaα").\n'
        assert run("explain", "--domain", domain, "--facts", facts,
                   "--why", "true", policy, "output",
                   '"quote\\" slash\\\\ alpha\\u03b1"')["present"]
        controls = temporary_file(temp, "controls.dl",
                                  'input("line\\u000afeed \\uD83D\\uDE00").')
        control_result = run("solve", "--domain", domain, "--facts", controls, policy)
        assert control_result["queries"][0]["facts"][0][0]["value"] == "line\nfeed 😀"
        assert 'output("line\\u000afeed 😀").' in text(
            "solve", "--domain", domain, "--facts", controls, policy)
        assert 'output("line\\u000afeed 😀").' in text(
            "explain", "--domain", domain, "--facts", controls, "--why", "true",
            policy, "output", json.dumps("line\nfeed 😀"))
        for name, literal in (("bad-escape", '"bad\\x"'),
                              ("bad-surrogate", '"bad\\uD800"'),
                              ("nul", '"bad\\u0000"')):
            invalid = temporary_file(temp, f"{name}.dl", f"input({literal}).")
            assert run("solve", "--domain", domain, "--facts", invalid,
                       policy, exit_code=1)["code"] == "VALIDATION_FAILED"


def schema_arity():
    schema = json.loads((ROOT / "cli/schemas/solve.json").read_text())
    valid = run("solve", "--domain", FIXTURE / "rbac.domain.json", "--facts",
                FIXTURE / "rbac.facts.dl", FIXTURE / "rbac.dl")
    assert not validate(valid, schema)
    invalid = json.loads(json.dumps(valid))
    invalid["queries"][0]["facts"][0].pop()
    assert validate(invalid, schema)
    invalid = json.loads(json.dumps(valid))
    invalid["queries"][0]["facts"][0].extend(invalid["queries"][0]["facts"][0] * 2)
    assert validate(invalid, schema)


def integers_and_manifest():
    with tempfile.TemporaryDirectory() as temp:
        d1 = {
            "format": "maelys-datalog-domain-v1", "name": "numbers_cli",
            "predicates": [
                {"name": "input", "arity": 1, "role": "edb"},
                {"name": "allow", "arity": 1, "role": "idb", "query": True},
            ], "atoms": [],
        }
        domain = temporary_file(temp, "numbers.json", json.dumps(d1))
        source = "allow(X) :- input(X).\n"
        policy = temporary_file(temp, "numbers.dl", source)
        facts = temporary_file(temp, "bounds.dl",
                               "input(-9223372036854775808). input(9223372036854775807).")
        solved = run("solve", "--domain", domain, "--facts", facts, policy)
        assert [row[0]["value"] for row in solved["queries"][0]["facts"]] == [
            -9223372036854775808, 9223372036854775807]
        overflow = temporary_file(temp, "overflow.dl", "input(9223372036854775808).")
        assert "fact 0" in run("solve", "--domain", domain, "--facts", overflow,
                               policy, exit_code=1)["message"]
        d2 = dict(d1, name="numbers_two_cli")
        domain2 = temporary_file(temp, "numbers-two.json", json.dumps(d2))
        source2 = "allow(X) :- input(X).\n"
        policy2 = temporary_file(temp, "numbers-two.dl", source2)
        manifest = {
            "policy_set_id": "numbers", "policy_set_version": "1",
            "manifest_version": "1", "default_profile": "enforce",
            "created_for": "test", "strict_loading": True, "fail_closed": True,
            "capabilities": [], "policies": []
        }
        for index, (name, file, src) in enumerate((
            ("numbers_cli", policy, source), ("numbers_two_cli", policy2, source2))):
            manifest["policies"].append({
                "policy_id": f"policy{index}", "domain": name,
                "file": file.name, "sha256": hashlib.sha256(src.encode()).hexdigest(),
                "mode": "enforce", "enabled": True, "description": "CLI test",
                "queries": [{"name": "allow", "arity": 1}],
            })
        manifest_path = temporary_file(temp, "manifest.json", json.dumps(manifest))
        report = run("check", "--domain", domain, "--domain", domain2,
                     "--manifest", manifest_path)
        assert report["valid"] and report["policyCount"] == 2
        assert [p["policyId"] for p in report["policies"]] == ["policy0", "policy1"]
        queries = run("queries", "--domain", domain, "--domain", domain2,
                      "--manifest", manifest_path)
        assert queries["policies"] == [
            {"index": index, "policyId": f"policy{index}", "domain": name,
             "queries": [{"predicate": "allow", "arity": 1}]}
            for index, name in enumerate(("numbers_cli", "numbers_two_cli"))]
        assert run("check", "--domain", domain, "--domain", domain2,
                   "--manifest", manifest_path, "--policy-id", "x",
                   exit_code=1)["code"] == "VALIDATION_FAILED"

        # A domain query flag does not bypass an absent or empty whitelist.
        manifest["policies"][0]["queries"] = []
        del manifest["policies"][1]["queries"]
        manifest_path.write_text(json.dumps(manifest))
        queries = run("queries", "--domain", domain, "--domain", domain2,
                      "--manifest", manifest_path)
        assert all(not p["queries"] for p in queries["policies"])
        assert text("queries", "--domain", domain, "--domain", domain2,
                    "--manifest", manifest_path).count("no authorized queries") == 2

        # Disabled entries are omitted and enabled-policy indices stay compact.
        manifest["policies"][0]["enabled"] = False
        manifest_path.write_text(json.dumps(manifest))
        checked = run("check", "--domain", domain, "--domain", domain2,
                      "--manifest", manifest_path)
        assert checked["policies"] == [
            {"index": 0, "policyId": "policy1", "normalizedRuleCount": 1}]
        assert run("queries", "--domain", domain, "--domain", domain2,
                   "--manifest", manifest_path)["policies"][0]["policyId"] == "policy1"

        # A successful empty policy handle is a valid result, not a schema error.
        manifest["policies"][1]["enabled"] = False
        manifest_path.write_text(json.dumps(manifest))
        checked = run("check", "--domain", domain, "--domain", domain2,
                      "--manifest", manifest_path)
        assert checked["valid"] and checked["policyCount"] == 0
        fingerprint = checked["policyFingerprint"]
        assert re.fullmatch(r"[0-9a-f]{64}", fingerprint)
        assert checked["policies"] == [] and checked["normalizedRuleCount"] == 0
        invalid_empty = dict(checked, policyFingerprint=None)
        assert validate(invalid_empty, json.loads((ROOT / "cli/schemas/check.json").read_text()))
        empty = run("queries", "--domain", domain, "--domain", domain2,
                    "--manifest", manifest_path)
        assert empty["policies"] == [] and empty["policyFingerprint"] == fingerprint
        assert validate(dict(empty, policyFingerprint=None),
                        json.loads((ROOT / "cli/schemas/queries.json").read_text()))
        assert text("queries", "--domain", domain, "--domain", domain2,
                    "--manifest", manifest_path) == "No enabled policies.\n"
        # Disabled entries and manifest formatting do not change the SDK identity.
        manifest["policies"] = []
        manifest_path.write_text(json.dumps(manifest, indent=2))
        assert run("check", "--domain", domain, "--domain", domain2,
                   "--manifest", manifest_path)["policyFingerprint"] == fingerprint
        assert run("queries", "--domain", domain, "--domain", domain2,
                   "--manifest", manifest_path)["policyFingerprint"] == fingerprint


def manifest_query_whitelist():
    with tempfile.TemporaryDirectory() as temp:
        domain = FIXTURE / "rbac.domain.json"
        source = (FIXTURE / "rbac.dl").read_text()
        temporary_file(temp, "policy.dl", source)
        manifest = {
            "policy_set_id": "rbac", "policy_set_version": "1",
            "manifest_version": "1", "default_profile": "enforce",
            "created_for": "test", "strict_loading": True, "fail_closed": True,
            "capabilities": [], "policies": [{
                "policy_id": "restricted", "domain": "rbac_cli",
                "file": "policy.dl", "sha256": hashlib.sha256(source.encode()).hexdigest(),
                "mode": "enforce", "enabled": True, "description": "whitelist",
                "queries": [{"name": "can_deliver", "arity": 1}],
            }],
        }
        path = temporary_file(temp, "manifest.json", json.dumps(manifest))
        result = run("queries", "--domain", domain, "--manifest", path)
        assert result["policies"][0]["queries"] == [
            {"predicate": "can_deliver", "arity": 1}]
        invalid = dict(result, policyFingerprint=None)
        assert validate(invalid, json.loads((ROOT / "cli/schemas/queries.json").read_text()))
        assert text("queries", "--domain", domain, "--manifest", path) == (
            'policy "restricted" (domain rbac_cli):\n  can_deliver/1\n')
        assert run("queries", "--domain", domain, "--manifest", path,
                   "--policy-id", "other", exit_code=1)["code"] == "VALIDATION_FAILED"

        inline = run("queries", "--domain", domain, pathlib.Path(temp) / "policy.dl")
        sdk_order = inline["policies"][0]["queries"]
        assert sdk_order == [{"predicate": "allow", "arity": 2},
                             {"predicate": "can_deliver", "arity": 1}]
        manifest["policies"][0]["queries"] = [
            {"name": item["predicate"], "arity": item["arity"]} for item in reversed(sdk_order)
        ]
        path.write_text(json.dumps(manifest))
        args = ("--domain", domain, "--manifest", path)
        assert run("queries", *args)["policies"][0]["queries"] == sdk_order
        assert run("inspect", *args)["policies"][0]["queries"] == sdk_order
        manifest["policies"][0]["queries"][0]["arity"] = 2
        path.write_text(json.dumps(manifest))
        assert not run("check", *args, exit_code=2)["valid"]


def structured_explanations():
    domain, policy, facts = (str(FIXTURE / f"rbac.{suffix}") for suffix in
                             ("domain.json", "dl", "facts.dl"))
    yes = run("explain", "--domain", domain, "--facts", facts, "--why", "true",
              policy, "can_deliver", '"Leela"')
    no = run("explain", "--domain", domain, "--facts", facts, "--why", "false",
             policy, "can_deliver", '"Mallory"')
    for result, who in ((yes, "Leela"), (no, "Mallory")):
        structure = result["structure"]
        assert structure["query"] == {"predicate": "can_deliver", "terms": [
            {"kind": "symbol", "value": who}]}
        assert structure["found"] == result["present"]
        assert structure["status"] == "complete" and not structure["truncated"]
        assert text("explain", "--domain", domain, "--facts", facts, "--why",
                    result["why"], policy, "can_deliver", json.dumps(who), "--raw") == result["document"]
    assert yes["structure"]["kind"] == "why-true"
    premises = [p for step in yes["structure"]["steps"] for p in step["premises"]]
    assert {p["origin"] for p in premises} == {"policy-fact", "edb", "idb"}
    for p in premises:
        if p["parentStep"] is not None:
            parent = yes["structure"]["steps"][p["parentStep"]]
            assert parent["fact"]["predicate"] == p["atom"]["predicate"]
            assert parent["fact"]["terms"] == p["atom"]["terms"]
    assert not yes["structure"]["obstacles"]
    assert no["structure"]["kind"] == "why-false" and not no["structure"]["steps"]
    assert {o["kind"] for o in no["structure"]["obstacles"]} == {"positive-no-match"}
    assert any(binding["value"] == {"kind": "symbol", "value": "Mallory"}
               for obstacle in no["structure"]["obstacles"] for binding in obstacle["bindings"])
    absent = run("explain", "--domain", domain, "--facts", facts, "--why", "true",
                 policy, "can_deliver", '"Mallory"')
    assert absent["structure"]["status"] == "not-derived" and not absent["structure"]["found"]
    present_false = run("explain", "--domain", domain, "--facts", facts, "--why", "false",
                       policy, "can_deliver", '"Leela"')
    assert present_false["structure"]["status"] == "not-applicable"
    assert present_false["structure"]["found"] and not present_false["structure"]["obstacles"]


def structured_cases():
    with tempfile.TemporaryDirectory() as temp:
        declaration = {"format": "maelys-datalog-domain-v1", "name": "structured_cases",
                       "atoms": ["alice", "a", "z"], "predicates": [
                           {"name": "seed", "arity": 1, "role": "edb"},
                           {"name": "blocked", "arity": 1, "role": "edb"},
                           {"name": "enabled", "arity": 1, "role": "policy_fact"},
                           {"name": "seen", "arity": 1, "role": "idb", "query": True}]}
        domain = temporary_file(temp, "domain.json", json.dumps(declaration))
        policy = pathlib.Path(temp) / "policy.dl"
        facts = pathlib.Path(temp) / "facts.dl"
        def explain(source, inputs, why, term):
            policy.write_text(source)
            facts.write_text(inputs)
            result = run("explain", "--domain", domain, "--facts", facts, "--why", why,
                         policy, "seen", "--", term)
            assert text("explain", "--domain", domain, "--facts", facts, "--why", why,
                        policy, "seen", "--raw", "--", term) == result["document"]
            human = text("explain", "--domain", domain, "--facts", facts, "--why", why,
                         policy, "seen", "--", term)
            assert not human.startswith("MAELYS-DATALOG-v2")
            assert not any(token in human for token in ("binding=", "body=", "obstacle="))
            return result
        source = "enabled(true). seen(X) :- seed(X), X >= 2, not(blocked(X)), enabled(true)."
        inputs = "seed(1). seed(3). seed(4). blocked(4)."
        yes = explain(source, inputs, "true", "3")["structure"]
        premises = [p for step in yes["steps"] for p in step["premises"]]
        comparison = next(p["comparison"] for p in premises if p["kind"] == "comparison-true")
        assert comparison == {"operator": "greater-or-equal", "lhs": {"kind": "integer", "value": 3},
                              "rhs": {"kind": "integer", "value": 2}}
        assert any(p["kind"] == "negated-absence" for p in premises)
        args = ("--domain", domain, "--facts", facts, "--why", "true", policy, "seen", "3")
        assert "Required absence confirmed: blocked(3)." in text("explain", *args)
        assert "Absence requise confirmée : blocked(3)." in text("explain", *args, "--lang", "fr")
        assert any(p.get("atom", {}).get("terms") == [{"kind": "boolean", "value": True}]
                   for p in premises)
        low = explain(source, inputs, "false", "1")["structure"]
        assert any(o["kind"] == "comparison-false" for o in low["obstacles"])
        blocked = explain(source, inputs, "false", "4")["structure"]
        assert any(o["kind"] == "negative-contradicted" for o in blocked["obstacles"])
        boolean = explain("seen(X) :- seed(X).", "seed(true).", "true", "true")["structure"]
        assert boolean["query"]["terms"] == [{"kind": "boolean", "value": True}]
        for prefix, why, expected in (("a", "true", "filter-true"), ("z", "false", "filter-false")):
            result = explain(f'seen(X) :- seed(X), starts_with(X, "{prefix}").',
                             'seed("alice").', why, '"alice"')["structure"]
            records = ([p for step in result["steps"] for p in step["premises"]]
                       if why == "true" else result["obstacles"])
            record = next(p for p in records if p["kind"] == expected)
            assert record["filter"]["value"] == {"kind": "symbol", "value": "alice"}
        negative = explain("seen(X) :- seed(X).", "seed(-3).", "true", "-3")
        assert negative["structure"]["query"]["terms"] == [{"kind": "integer", "value": -3}]
        # Exercise every aggregate presentation and empty min/max groups.
        for op, expected in (("count", 2), ("min", 1), ("max", 3), ("sum", 4)):
            aggregate_source = f"seen(N) :- {op}(X, seed(X), N)."
            present = explain(aggregate_source, "seed(1). seed(3).", "true", str(expected))
            assert present["structure"]["query"]["terms"] == [{"kind": "integer", "value": expected}]
            assert any(p["kind"] == op for step in present["structure"]["steps"] for p in step["premises"])
            args = ("--domain", domain, "--facts", facts, "--why", "true",
                    policy, "seen", str(expected))
            assert f"Observed value: {expected}." in text("explain", *args)
            assert f"Valeur observée : {expected}." in text("explain", *args, "--lang", "fr")
            premise = next(p for step in present["structure"]["steps"] for p in step["premises"] if p["kind"] == op)
            assert premise["atom"]["terms"] == [{"kind": "variable", "value": 23, "name": "X"}]
            absent = explain(aggregate_source, "seed(1). seed(3).", "false", "9")["structure"]
            assert any(o["kind"] == op + "-mismatch" for o in absent["obstacles"])
            args = ("--domain", domain, "--facts", facts, "--why", "false", policy, "seen", "9")
            assert f"Observed {expected}; expected 9." in text("explain", *args)
            assert f"Valeur observée : {expected}. Valeur attendue : 9." in text(
                "explain", *args, "--lang", "fr")
            if op == "count":
                assert "distinct projected values" in text("explain", *args)
        for op in ("min", "max"):
            empty = explain(f"seen(N) :- {op}(X, seed(X), N).", "", "false", "9")["structure"]
            assert any(o["kind"] == op + "-empty" for o in empty["obstacles"])
        missing = explain("enabled(true).", 'seed("alice").', "false", '"alice"')["structure"]
        assert missing["summary"] == "no-candidate-rule" and not missing["obstacles"]
        recursive = explain("seen(X) :- seen(X).", 'seed("alice").', "false", '"alice"')["structure"]
        assert any(o["kind"] == "recursive-no-base-support" for o in recursive["obstacles"])
        truncated = explain("seen(X) :- seed(X), blocked(X).\n" * 17,
                            'seed("alice").', "false", '"alice"')
        assert truncated["structure"]["truncated"] and truncated["structure"]["status"] == "truncated"
        assert truncated["structure"]["limits"] and "status=truncated" in truncated["document"]
        args = ("--domain", domain, "--facts", facts, "--why", "false", policy, "seen", '\"alice\"')
        output = text("explain", *args)
        for label in ("Exploration counts:", "diagnostics", "This does not prove"):
            assert label in output
        assert "Use --raw for the original document" in " ".join(text("help", "explain").split())


def course_diagnostics():
    for command in ("check", "solve", "queries", "explain", "inspect", "fingerprint"):
        output = " ".join(text("help", command).split())
        assert "stderr" in output and "2>&1" in output
    assert "ok: true, valid: false" in " ".join(text("help", "check").split())
    with tempfile.TemporaryDirectory() as directory:
        domain = FIXTURE / "rbac.domain.json"
        policy = temporary_file(directory, "invalid.dl", "can_deliver(U) :- request(V, R).")
        args = ("--domain", domain, policy)
        report = run("check", *args, exit_code=2)["diagnostics"][0]
        assert report["file"] == str(policy)
        output = text("check", *args, exit_code=2)
        assert report["code"] in output
        assert f"{policy}:{report['line']}:{report['column']}" in output
        assert report["hint"] in output
        assert "Hint:" in output

        many = temporary_file(directory, "many.dl", 'right("Leela", "billing:read").\n' * 3000)
        args = ("--domain", domain, many)
        report = run("check", *args, exit_code=2)["diagnostics"][0]
        assert report["observedCount"] == report["limit"] + 1
        output = text("check", *args, exit_code=2)
        assert str(report["observedCount"]) in output
        assert str(report["limit"]) in output

        facts = temporary_file(directory, "large.dl", 'request("Leela", "billing:read").\n' * 100000)
        output = text("solve", "--domain", domain, "--facts", facts,
                      FIXTURE / "rbac.dl", exit_code=1)
        assert "max_edb_facts" in output.lower() and "observed" in output and "limit" in output
        error = run("solve", "--domain", domain, "--facts", facts,
                    FIXTURE / "rbac.dl", exit_code=1)["x-datalog"]
        assert error["observedCount"] == error["limit"] + 1

        declarations = json.loads(domain.read_text())
        declarations["predicates"][0]["role"] = "invalid-role"
        invalid_domain = temporary_file(directory, "invalid.json", json.dumps(declarations))
        output = text("check", "--domain", invalid_domain, policy, exit_code=2)
        assert "[DOMAIN_INVALID]" in output and "invalid-role" in output
        assert declarations["predicates"][0]["name"] in output

        declarations = json.loads(domain.read_text())
        declarations["atoms"] = [f"atom{i}" for i in range(3000)]
        invalid_domain.write_text(json.dumps(declarations))
        diagnostic = run("check", "--domain", invalid_domain, policy, exit_code=2)["diagnostics"][0]
        assert diagnostic["observedCount"] == len(declarations["atoms"])
        assert "MAX_POLICY_ATOMS" in text("check", "--domain", invalid_domain, policy, exit_code=2)

        manifest = json.loads((FIXTURE / "examples.manifest.json").read_text())
        manifest["policies"] = manifest["policies"][:1]
        manifest["policies"][0]["file"] = "missing.dl"
        path = temporary_file(directory, "manifest.json", json.dumps(manifest))
        output = text("check", "--domain", domain, "--manifest", path, exit_code=1)
        assert str(path.parent / "missing.dl") in output
        assert "relative to the manifest" in output

        (path.parent / "rbac.dl").write_bytes((FIXTURE / "rbac.dl").read_bytes())
        manifest["policies"][0]["file"] = "rbac.dl"
        manifest["policies"][0]["sha256"] = "0" * 64
        path.write_text(json.dumps(manifest))
        args = ("--domain", domain, "--manifest", path)
        report = run("check", *args, exit_code=2)["diagnostics"][0]
        output = text("check", *args, exit_code=2)
        assert report["code"] in output and report["hint"] in output

        manifest["policies"][0]["sha256"] = hashlib.sha256((path.parent / "rbac.dl").read_bytes()).hexdigest()
        manifest["policies"][0]["mode"] = "test_only"
        path.write_text(json.dumps(manifest))
        report = run("check", *args, exit_code=2)["diagnostics"][0]
        output = text("check", *args, exit_code=2)
        assert "test-only policy rejected" in output
        assert report["code"] in output and report["hint"] in output

        typed = FIXTURE / "typed.domain.json"
        cycle = temporary_file(directory, "cycle.dl", "seen(X) :- input(X), not(seen(X)).")
        report = run("check", "--domain", typed, cycle, exit_code=2)
        assert not report["valid"]
        assert report["diagnostics"][0]["code"] == "policy_not_stratifiable", report
        invalid_solve = temporary_file(directory, "solve.dl", 'seen(X) :- input(X), X > 1.')
        inputs = temporary_file(directory, "solve-facts.dl", 'input("text").')
        args = ("--domain", typed, "--facts", inputs, invalid_solve)
        error = run("solve", *args, exit_code=1)
        assert error["code"] == "VALIDATION_FAILED"
        diagnostic = error["x-datalog"]["diagnostic"]
        assert (diagnostic["code"], diagnostic["phase"], diagnostic["status"]) == (
            "solve_comparison_type_error", "solve", "invalid_field"), diagnostic
        assert diagnostic.get("hint") and error.get("hint") == diagnostic["hint"], error
        assert "solve_comparison_type_error" in text("solve", *args, exit_code=1)


def comparison_variable_location():
    domain = FIXTURE / "typed.domain.json"
    with tempfile.TemporaryDirectory() as directory:
        unsafe = temporary_file(directory, "unsafe.dl",
            "seen(1) :- input(LongName) or input(Y),\n"
            "  input(Z) or input(LongName),\n"
            "  LongName > 0.\n")
        args = ("--domain", domain, unsafe)
        report = run("check", *args, exit_code=2)
        assert not report["valid"]
        diagnostic, = report["diagnostics"]
        assert diagnostic["file"] == str(unsafe), diagnostic
        assert (diagnostic["code"], diagnostic["phase"], diagnostic["status"]) == (
            "parser_unsafe_variable", "parser", "invalid_field"), diagnostic
        assert (diagnostic["token"], diagnostic["line"], diagnostic["column"]) == (
            "LongName", 3, 3), diagnostic
        assert "parser_unsafe_variable" in text("check", *args, exit_code=2)
        assert run("check", *args, "--lang", "fr", exit_code=2) == report

        for body in ("input(LongName)", "input(LongName) or input(LongName)"):
            safe = temporary_file(directory, "safe.dl",
                                  f"seen(LongName) :- {body}, LongName > 0.\n")
            args = ("--domain", domain, safe)
            assert run("check", *args)["valid"]
            for source, rows in (("input(3). input(0).", [[{"kind": "integer", "value": 3}]]),
                                 ("input(0).", [])):
                facts = temporary_file(directory, "facts.dl", source)
                result = run("solve", *args, "--facts", facts)
                assert result["derivedFactCount"] == len(rows)
                assert result["queries"] == [{"predicate": "seen", "arity": 1, "facts": rows}]


def manifest_loading():
    with tempfile.TemporaryDirectory() as directory:
        domain = FIXTURE / "rbac.domain.json"
        manifest = json.loads((FIXTURE / "examples.manifest.json").read_text())
        entry = manifest["policies"][0]
        manifest["policies"] = [entry]
        valid_source = (FIXTURE / "rbac.dl").read_bytes()
        policy = pathlib.Path(directory) / entry["file"]
        path = pathlib.Path(directory) / "manifest.json"
        args = ("--domain", domain, "--manifest", path)
        for strict_loading in (False, True):
            for fail_closed in (False, True):
                manifest.update(strict_loading=strict_loading, fail_closed=fail_closed)
                for source, status in ((valid_source, 0), (b"can_deliver(U) :- request(V, R).", 2)):
                    policy.write_bytes(source)
                    entry["sha256"] = hashlib.sha256(source).hexdigest()
                    path.write_text(json.dumps(manifest))
                    report = run("check", *args, exit_code=status)
                    assert report["valid"] == (status == 0)
                    if status == 2:
                        diagnostic, = report["diagnostics"]
                        assert diagnostic["phase"] == "parser", diagnostic
                        assert diagnostic["status"] == "invalid_field", diagnostic
                        error = run("inspect", *args, exit_code=1)
                        assert error["issues"][0]["code"] == "DATALOG_ENGINE", error

        policy.write_bytes(valid_source)
        entry.update(sha256=hashlib.sha256(valid_source).hexdigest(), mode="test_only")
        path.write_text(json.dumps(manifest))
        assert not run("check", *args, exit_code=2)["valid"]
        assert run("check", *args, "--allow-test-only")["valid"]

        manifest["policies"].append(dict(entry, policy_id="disabled", enabled=False,
                                         file="missing.dl"))
        path.write_text(json.dumps(manifest))
        assert run("check", *args, "--allow-test-only")["policyCount"] == 1
        manifest["policies"] = manifest["policies"][1:]
        path.write_text(json.dumps(manifest))
        assert run("check", *args)["policyCount"] == 0
        assert run("queries", *args)["policies"] == []
        assert run("inspect", *args)["policies"] == []


def per_predicate_capacity():
    with tempfile.TemporaryDirectory() as directory:
        domain = temporary_file(directory, "hierarchy.json", json.dumps({
            "format": "maelys-datalog-domain-v1", "name": "hierarchy_cli", "atoms": [],
            "predicates": [
                {"name": "request", "arity": 3, "role": "edb"},
                {"name": "role", "arity": 3, "role": "edb"},
                {"name": "role_rank", "arity": 2, "role": "edb"},
                {"name": "hierarchy", "arity": 3, "role": "idb"},
                {"name": "outranks", "arity": 3, "role": "idb", "query": True},
            ],
        }))
        comparison = "role(G,U,R1), role(G,D,R2), role_rank(R1,N1), role_rank(R2,N2), N1 > N2."
        full = temporary_file(directory, "full.dl", f"hierarchy(G,U,D) :- {comparison}\n"
                             "outranks(G,U,D) :- request(G,U,D), hierarchy(G,U,D).\n")
        direct = temporary_file(directory, "direct.dl",
                                f"outranks(G,U,D) :- request(G,U,D), {comparison}\n")
        expected_queries = [{"predicate": "outranks", "arity": 3}]
        for policy in (full, direct):
            args = ("--domain", domain, policy)
            checked = run("check", *args)
            queried = run("queries", *args)
            inspected = run("inspect", *args)
            assert checked["valid"]
            assert checked["policyFingerprint"] == queried["policyFingerprint"] == inspected["policyFingerprint"]
            assert queried["policies"][0]["queries"] == expected_queries
            info, = inspected["policies"]
            assert info["queries"] == expected_queries
            assert info["inspectionCapacity"]["inputFacts"] == info["inspectionCapacity"]["derivedFacts"] == 0
            limit = info["programLimits"]["factsPerPredicate"]
            assert info["programLimits"]["inputFacts"] >= limit
            assert info["programLimits"]["derivedFacts"] > limit

        def solve(policy, members, status=0):
            facts = temporary_file(directory, "facts.dl", "".join(
                f"role(1,{i},{2 if i < members // 2 else 1}).\n" for i in range(members))
                + f"role_rank(2,20). role_rank(1,10). request(1,0,{members - 1}).\n")
            return run("solve", "--domain", domain, policy, "--facts", facts, exit_code=status)

        def assert_success(policy, members, derived):
            result = solve(policy, members)
            row = [{"kind": "integer", "value": i} for i in (1, 0, members - 1)]
            assert result["queries"] == [dict(expected_queries[0], facts=[row])], result
            assert result["derivedFactCount"] == derived, result

        at_limit = 2 * math.isqrt(limit)
        assert (at_limit // 2) ** 2 == limit
        assert_success(full, at_limit, limit + 1)
        assert_success(direct, at_limit + 1, 1)
        assert_success(direct, limit, 1)
        for policy, members, phase, code in (
                (full, at_limit + 1, "solve", "solve_idb_overflow"),
                (direct, limit + 1, "input", "operation_rejected")):
            error = solve(policy, members, status=1)
            assert error["issues"][0]["code"] == "DATALOG_ENGINE", error
            diagnostic = error["x-datalog"]["diagnostic"]
            assert (diagnostic["phase"], diagnostic["code"], diagnostic["status"]) == (
                phase, code, "payload_too_large"), diagnostic
            # Public SDK diagnostic mask and append-only MAX_FACTS_PER_PRED identifier.
            assert diagnostic["present"] & (1 << 2), diagnostic
            assert (diagnostic["observedCount"], diagnostic["limit"], diagnostic["limitKind"]) == (
                limit + 1, limit, 10), diagnostic


def explanation_omitted_variable_names():
    with tempfile.TemporaryDirectory() as directory:
        # Enough distinct spellings to exercise the bounded name pool in 0.28.1.
        # A future SDK with a larger pool may return the actual spellings.
        rules = []
        for index in range(128):
            names = [f"Variable{index:03}{slot:02}" + "x" * 50 for slot in range(4)]
            atoms = ", ".join(f"input({name})" for name in names)
            rules.append(f"seen({index + 10}) :- {atoms}, {names[-1]} > 8.")
        policy = temporary_file(directory, "names.dl", "\n".join(rules))
        facts = temporary_file(directory, "facts.dl", "input(3).")
        args = ("--domain", FIXTURE / "typed.domain.json", "--facts", facts,
                "--why", "false", policy, "seen", "137")
        data = run("explain", *args)
        obstacle, = data["structure"]["obstacles"]
        assert obstacle["kind"] == "comparison-false", obstacle
        assert len(obstacle["bindings"]) == len(names), obstacle
        output = [(lang, text("explain", *args, "--lang", lang)) for lang in ("en", "fr")]
        for binding in obstacle["bindings"]:
            identifier = binding["variable"]
            assert binding.get("name", names[identifier]) == names[identifier], binding
            display = binding.get("name", f"?{identifier}")
            for lang, rendered in output:
                assert f"{display} = 3" in rendered, (lang, rendered)
        assert run("explain", *args, "--lang", "fr") == data
        assert text("explain", *args, "--raw") == data["document"]


def static_cardinality_analysis():
    domain = FIXTURE / "cardinality.domain.json"

    def example(form):
        policy = FIXTURE / f"cardinality-{form}.dl"
        args = ("--domain", domain, policy)
        report = run("analyze", *args)
        inspection = run("inspect", *args)
        assert report["policyFingerprint"] == inspection["policyFingerprint"]
        assert report["analysisVersion"] == 1
        assert report["confidence"] == "structural-heuristic"
        assert report["assumptions"] and report["limitations"]
        entry, = report["policies"]
        inspected, = inspection["policies"]
        assert entry["programFingerprint"] == inspected["programFingerprint"]
        limit = inspected["programLimits"]["factsPerPredicate"]
        assert entry["factsPerPredicateLimit"] == limit
        assert inspected["inspectionCapacity"]["inputFacts"] == 0
        assert [p["predicate"] for p in entry["predicates"] if p["authorizedQuery"]] == ["outranks"]
        assert run("analyze", *args, "--lang", "fr") == report
        return entry

    def names(variables):
        return {variable["name"] for variable in variables}

    def pairs(entry, predicate):
        return [d for d in entry["diagnostics"]
                if d["left"]["predicate"] == d["right"]["predicate"] == predicate]

    full = example("full")
    risk, = pairs(full, "role")
    rule = full["rules"][risk["ruleIndex"]]
    assert risk["code"] == "CARDINALITY_RISK" and risk["shape"] == "many-to-many", risk
    assert risk["queryReachable"] and rule["head"] == {"predicate": "hierarchy", "arity": 3}
    assert rule["location"]["line"] == 1, rule
    assert names(risk["sharedVariables"]) == {"G"}
    assert names(risk["leftOnlyVariables"]) == {"U", "R1"}
    assert names(risk["rightOnlyVariables"]) == {"D", "R2"}
    assert risk["conditioning"] == "unconditioned"
    assert risk["conditionedBy"] == []
    assert risk["pairCombinationsUpperBound"] == full["factsPerPredicateLimit"] ** 2
    hierarchy, = [p for p in full["predicates"] if p["predicate"] == "hierarchy"]
    assert hierarchy["role"] == "idb" and hierarchy["queryReachable"]
    assert not hierarchy["authorizedQuery"]

    direct = example("direct")
    risk, = pairs(direct, "role")
    assert names(risk["sharedVariables"]) == {"G"}
    condition, = risk["conditionedBy"]
    assert condition["predicate"] == "request"
    assert names(condition["variables"]) == {"G", "U", "D"}
    assert names(condition["leftRemaining"]) == {"R1"}
    assert names(condition["rightRemaining"]) == {"R2"}
    request, = [binding for binding in direct["rules"][0]["inputBindings"]
                if binding["predicate"] == "request"]
    assert names(request["headVariables"]) == {"G", "U", "D"}
    split = example("split")
    assert not pairs(split, "role")
    assert {p["predicate"] for p in split["predicates"]
            if p["role"] == "idb" and p["queryReachable"]} == {
                "outranks", "src_role", "src_rank", "dst_role", "dst_rank"}

    args = ("--domain", domain, FIXTURE / "cardinality-full.dl")
    assert "[CARDINALITY_RISK]" in text("analyze", *args)
    assert "Analyse statique de cardinalité" in text("analyze", *args, "--lang", "fr")
    run("analyze", *args, "--facts", "no-facts.dl", exit_code=1)

    with tempfile.TemporaryDirectory() as temp:
        # Suppress the only query via the manifest while leaving the rule and
        # its cardinality risk visible in the full candidate program.
        policy = temporary_file(temp, "policy.dl", (FIXTURE / "cardinality-full.dl").read_bytes())
        manifest = json.loads((FIXTURE / "examples.manifest.json").read_text())
        entry = manifest["policies"][0]
        entry.update(domain="hier", file=policy.name, sha256=hashlib.sha256(policy.read_bytes()).hexdigest(),
                     queries=[])
        manifest["policies"] = [entry]
        path = temporary_file(temp, "manifest.json", json.dumps(manifest))
        args = ("--domain", domain, "--manifest", path)
        entry["queries"] = [{"name": "outranks", "arity": 3}]
        path.write_text(json.dumps(manifest))
        assert [p["predicate"] for p in run("analyze", *args)["policies"][0]["predicates"]
                if p["authorizedQuery"]] == ["outranks"]
        entry["queries"][0]["arity"] = 2
        path.write_text(json.dumps(manifest))
        run("analyze", *args, exit_code=1)
        entry["queries"] = []
        path.write_text(json.dumps(manifest))
        report = run("analyze", *args)
        assert report["policyFingerprint"] == run("queries", *args)["policyFingerprint"]
        entry_report, = report["policies"]
        assert not any(p["queryReachable"] or p["authorizedQuery"] for p in entry_report["predicates"])
        assert not any(rule["queryReachable"] for rule in entry_report["rules"])
        assert entry_report["summary"]["reachableUnconditionedDynamicPairs"] == 0
        assert entry_report["summary"]["byCode"]["CARDINALITY_RISK"]["unconditioned"] > 0
        risk, = pairs(entry_report, "role")
        assert not risk["queryReachable"]
        entry.pop("queries")
        path.write_text(json.dumps(manifest))
        assert run("analyze", *args) == report
        entry.update(enabled=False, file="missing.dl")
        path.write_text(json.dumps(manifest))
        assert run("analyze", *args)["policies"] == []

        declarations = json.loads(domain.read_text())
        declarations["predicates"] += [
            {"name": "seed", "arity": 2, "role": "edb"},
            {"name": "blocked", "arity": 1, "role": "edb"},
            {"name": "reach", "arity": 2, "role": "idb", "query": True},
            {"name": "counts", "arity": 2, "role": "idb", "query": True},
        ]
        domain = temporary_file(temp, "deps.domain.json", json.dumps(declarations))
        source = ("reach(X,Y) :- seed(X,Y), not(blocked(Y)).\n"
                  "reach(X,Z) :- reach(X,Y), seed(Y,Z).\n"
                  "reach(X,Y) :- seed(X,Y) or seed(Y,X).\n"
                  "counts(X,N) :- blocked(X), count(Y, seed(X,Y), N).\n")
        policy.write_text(source)
        args = ("--domain", domain, policy)
        report = run("analyze", *args)
        rule_report = report["policies"][0]["rules"]
        assert len([r for r in rule_report if r["head"]["predicate"] == "reach"]) == 4
        edges = {(r["head"]["predicate"], d["kind"], d["predicate"])
                 for r in rule_report for d in r["dependencies"]}
        assert ("reach", "positive", "reach") in edges
        assert ("reach", "negative", "blocked") in edges
        assert ("counts", "count", "seed") in edges
        assert all(rule["queryReachable"] for rule in rule_report)
        policy.write_text("reach(X,Y) :- seed(X,Y), seed(X,Y).\n")
        assert run("analyze", *args)["policies"][0]["diagnostics"] == []
        policy.write_text("reach(X,Z) :- seed(X,_), seed(Z,_).\n")
        risk, = run("analyze", *args)["policies"][0]["diagnostics"]
        assert risk["shape"] == "cartesian" and not risk["sharedVariables"], risk
        assert any("name" not in var for var in risk["leftOnlyVariables"]), risk
        policy.write_text("reach(X,Y) :- seed(X,Z).\n")
        error = run("analyze", *args, exit_code=1)
        assert error["issues"][0]["code"] == "DATALOG_ENGINE", error
        policy.unlink()
        assert run("analyze", *args, exit_code=1)["code"] == "NOT_FOUND"


def cardinality_bound_source_contract():
    args = ("--domain", FIXTURE / "cardinality-request4.domain.json",
            FIXTURE / "cardinality-request4.dl")
    english = ("Dynamic relations use the profile's default fact limit per predicate. "
               "This analysis does not read session-specific limits.")
    french = ("Les relations dynamiques utilisent le plafond de faits par défaut du profil pour chaque prédicat. "
              "Cette analyse ne lit pas les plafonds propres à une session.")
    report = run("analyze", *args)
    assert english in report["assumptions"]
    assert run("analyze", *args, "--lang", "fr") == report
    for lang, assumption in (("en", english), ("fr", french)):
        assert assumption in text("analyze", *args, "--lang", lang).splitlines()

    schema = json.loads((ROOT / "cli/schemas/analyze.json").read_text())
    policy, = report["policies"]
    side = next(finding["left"] for finding in policy["diagnostics"]
                if finding["left"]["boundSource"] == "program-limit")
    assert side["factUpperBound"] == policy["factsPerPredicateLimit"]
    side["boundSource"] = "future-source"
    assert report["analysisVersion"] == 1
    assert not validate(report, schema), validate(report, schema)
    for invalid in ("", 42):
        side["boundSource"] = invalid
        assert validate(report, schema)


def cardinality_compiled_facts():
    with tempfile.TemporaryDirectory() as temp:
        predicates = [
            {"name": "p", "arity": 1, "role": "policy_fact"},
            {"name": "q", "arity": 1, "role": "edb"},
            {"name": "ok", "arity": 1, "role": "idb", "query": True},
            {"name": "total", "arity": 1, "role": "idb", "query": True},
        ]
        domain = temporary_file(temp, "domain.json", json.dumps({
            "format": "maelys-datalog-domain-v1", "name": "compiled_bounds",
            "predicates": predicates, "atoms": [],
        }))
        inputs = temporary_file(temp, "facts.dl", "")
        for count in (0, 64, 65, 128):
            source = "".join(f"p({i}).\n" for i in range(count))
            policy = temporary_file(temp, "counts.dl", source +
                "ok(1) :- p(X), p(Y).\ntotal(N) :- count(X, p(X), N).\n")
            args = ("--domain", domain, policy)
            entry, = run("analyze", *args)["policies"]
            assert "pairCombinationsUpperBound" not in entry
            p, = [item for item in entry["predicates"] if item["predicate"] == "p"]
            assert p["compiledFactCount"] == count
            risk, = entry["diagnostics"]
            assert risk["code"] == "CARDINALITY_BOUNDED"
            assert risk["pairCombinationsUpperBound"] == count ** 2, risk
            for side in ("left", "right"):
                assert risk[side]["factUpperBound"] == count
                assert risk[side]["boundSource"] == "compiled-policy-facts"
            total = run("solve", *args, "--facts", inputs, "--query", "total")["queries"]
            assert total[0]["facts"] == [[{"kind": "integer", "value": count}]]

            policy.write_text(source + "ok(1) :- p(X), q(Y).\n")
            entry, = run("analyze", *args)["policies"]
            mixed, = entry["diagnostics"]
            limit = entry["factsPerPredicateLimit"]
            assert mixed["code"] == "CARDINALITY_BOUNDED"
            assert mixed["left"]["factUpperBound"] == count
            assert mixed["left"]["boundSource"] == "compiled-policy-facts"
            assert mixed["right"]["factUpperBound"] == limit
            assert mixed["right"]["boundSource"] == "program-limit"
            assert mixed["pairCombinationsUpperBound"] == limit * count, mixed
            assert mixed["compiledPairMayExceedFactLimit"] is False


def cardinality_compiled_pair_limit():
    with tempfile.TemporaryDirectory() as temp:
        domain = temporary_file(temp, "domain.json", json.dumps({
            "format": "maelys-datalog-domain-v1", "name": "pair_limit", "atoms": [],
            "predicates": [
                {"name": "p", "arity": 1, "role": "policy_fact"},
                {"name": "q", "arity": 1, "role": "policy_fact"},
                {"name": "pair", "arity": 2, "role": "idb", "query": True},
            ],
        }))
        policy = temporary_file(temp, "policy.dl", "pair(X,Y) :- p(X), p(Y).\n")
        args = ("--domain", domain, policy)
        limit = run("inspect", *args)["policies"][0]["programLimits"]["factsPerPredicate"]
        # 257 is prime and cannot be factored into two allowed compiled counts.
        equal, above = {64: ((4, 16), (5, 13)), 256: ((16, 16), (6, 43))}[limit]
        warning = "Compiled pairs could exceed the per-predicate fact limit"
        for (left, right), exceeds in ((equal, False), (above, True)):
            policy.write_text("".join(f"p({i}).\n" for i in range(left)) +
                              "".join(f"q({i}).\n" for i in range(right)) +
                              "pair(X,Y) :- p(X), q(Y).\n")
            finding, = run("analyze", *args)["policies"][0]["diagnostics"]
            assert finding["pairCombinationsUpperBound"] == left * right
            assert finding["compiledPairMayExceedFactLimit"] is exceeds
            assert (warning in text("analyze", *args)) is exceeds

        compiled = "".join(f"p({i}).\n" for i in range(128))
        policy.write_text(compiled + "pair(X,Y) :- p(X), p(Y).\n")
        finding, = run("analyze", *args)["policies"][0]["diagnostics"]
        assert finding["pairCombinationsUpperBound"] == 16384
        assert finding["compiledPairMayExceedFactLimit"] is True
        assert "pourraient dépasser le plafond par prédicat" in text("analyze", *args, "--lang", "fr")
        inputs = temporary_file(temp, "empty.dl", "")
        error = run("solve", *args, "--facts", inputs, exit_code=1)
        diagnostic = error["x-datalog"]["diagnostic"]
        assert (diagnostic["code"], diagnostic["phase"], diagnostic["status"]) == (
            "solve_idb_overflow", "solve", "payload_too_large"), diagnostic
        assert (diagnostic["limit"], diagnostic["observedCount"]) == (limit, limit + 1), diagnostic

        # Projection can collapse all 16,384 pairs to one result.
        policy.write_text(compiled + "pair(1,1) :- p(X), p(Y).\n")
        finding, = run("analyze", *args)["policies"][0]["diagnostics"]
        assert finding["compiledPairMayExceedFactLimit"] is True
        assert run("solve", *args, "--facts", inputs)["derivedFactCount"] == 1


def cardinality_request_bindings():
    domain = FIXTURE / "cardinality-request4.domain.json"
    policy = FIXTURE / "cardinality-request4.dl"
    args = ("--domain", domain, policy)
    entry, = run("analyze", *args)["policies"]
    baseline, = run("analyze", "--domain", domain, FIXTURE / "cardinality-unconditioned.dl")["policies"]
    for report, expected in ((baseline, 1), (entry, 0)):
        summary = report["summary"]
        assert summary["reachableUnconditionedDynamicPairs"] == expected, summary
        for code, levels in summary["byCode"].items():
            for level, count in levels.items():
                assert count == sum(d["code"] == code and d["conditioning"] == level
                                    for d in report["diagnostics"]), summary
    assert "Reachable unconditioned dynamic pairs: 1" in text(
        "analyze", "--domain", domain, FIXTURE / "cardinality-unconditioned.dl")
    ranks, = [p for p in entry["predicates"] if p["predicate"] == "role_rank"]
    assert ranks["compiledFactCount"] == 3
    role_pair, = [d for d in entry["diagnostics"]
                  if d["left"]["predicate"] == d["right"]["predicate"] == "role"]
    assert role_pair["code"] == "CARDINALITY_RISK"
    assert role_pair["conditioning"] == "input-conditioned"
    request, = role_pair["conditionedBy"]
    assert (request["predicate"], request["arity"]) == ("request", 4)
    assert request["conditioning"] == "input-conditioned"
    assert {v["name"] for v in request["variables"]} == {"G", "U", "D"}
    assert {v["name"] for v in request["leftRemaining"] + request["rightRemaining"]} == {"R1", "R2"}
    for finding in entry["diagnostics"]:
        if "role_rank" in (finding["left"]["predicate"], finding["right"]["predicate"]):
            assert finding["code"] == "CARDINALITY_BOUNDED", finding
    rank_pair, = [d for d in entry["diagnostics"]
                  if d["left"]["predicate"] == d["right"]["predicate"] == "role_rank"]
    assert rank_pair["pairCombinationsUpperBound"] == 9

    english = text("analyze", *args, "--lang", "en")
    french = text("analyze", *args, "--lang", "fr")
    for rendered, summary_line in (
            (english, "Reachable unconditioned dynamic pairs: 0"),
            (french, "Paires dynamiques accessibles sans conditionnement : 0")):
        assert rendered.index(summary_line) < rendered.index("  CARDINALITY_RISK")
        assert rendered.index("  CARDINALITY_RISK") < rendered.index("[CARDINALITY_BOUNDED]")
        assert rendered.index("role_rank/2 × role_rank/2") < rendered.index("role/3 × role/3")
    assert "role/3 × role/3" in english and "Source: line 5" in english
    assert "Conditioned by input request/4" in english
    assert "Shared variables: G" in english and "Free variables: R1, R2" in english
    assert "Conditionnée par l’entrée request/4" in french
    assert "Source : ligne 5" in french
    assert "Variables communes : G" in french and "Variables libres : R1, R2" in french

    with tempfile.TemporaryDirectory() as temp:
        partial = temporary_file(temp, "partial.dl",
            "outranks(G,U,D) :- request(G,U,Other,Action), role(G,U,R1), role(G,D,R2).\n")
        report, = run("analyze", "--domain", domain, partial)["policies"]
        risk, = [d for d in report["diagnostics"]
                 if d["left"]["predicate"] == d["right"]["predicate"] == "role"]
        assert risk["conditioning"] == "partially-conditioned"
        condition, = risk["conditionedBy"]
        assert {v["name"] for v in condition["variables"]} == {"G", "U"}
        assert {v["name"] for v in condition["rightRemaining"]} == {"D", "R2"}

        partial.write_text(
            "outranks(G,U,D) :- request(G,First,Second,Action), role(G,U,R1), role(G,D,R2).\n")
        report, = run("analyze", "--domain", domain, partial)["policies"]
        risk, = [d for d in report["diagnostics"]
                 if d["left"]["predicate"] == d["right"]["predicate"] == "role"]
        assert risk["conditioning"] == "partially-conditioned"
        condition, = risk["conditionedBy"]
        assert {v["name"] for v in condition["variables"]} == {"G"}


def course_commands():
    rbac = FIXTURE / "rbac.domain.json"
    typed = FIXTURE / "typed.domain.json"
    manifest = FIXTURE / "examples.manifest.json"
    args = ("--domain", rbac, "--domain", typed, "--manifest", manifest)
    result = run("fingerprint", *args)
    inspection = run("inspect", *args)
    assert result["policyFingerprint"] == inspection["policyFingerprint"]
    assert result["policies"] == [
        {key: record[key] for key in ("policyId", "programFingerprint")}
        for record in inspection["policies"]
    ]
    assert result["policyFingerprint"] in text("fingerprint", *args)
    for policy in result["policies"]:
        assert policy["policyId"] in text("fingerprint", *args)
        assert policy["programFingerprint"] in text("fingerprint", *args)

    policy = FIXTURE / "rbac.dl"
    facts = FIXTURE / "rbac.facts.dl"
    output = text("inspect", "--domain", rbac, policy)
    assert "No facts are loaded or derived during inspection." in output
    assert "compiled program" in " ".join(text("help", "queries").split())
    with tempfile.TemporaryDirectory() as temp:
        first = temporary_file(temp, "first.dl", "")
        second = temporary_file(temp, "second.dl", facts.read_text())
        args = ("--domain", rbac, "--facts", first, "--facts", second, policy)
        combined = ("--domain", rbac, "--facts", facts, policy)
        assert run("solve", *args) == run("solve", *combined)
        assert run("explain", *args, "--why", "true", "can_deliver", '"Leela"') == run(
            "explain", *combined, "--why", "true", "can_deliver", '"Leela"')

        direct = ("--domain", typed, FIXTURE / "typed.dl")
        ordered = temporary_file(temp, "ordered.dl", "input(1). input(2). input(3).")
        expected = run("solve", *direct, "--facts", ordered)
        assert expected["queries"] == [{"predicate": "seen", "arity": 1,
            "facts": [[{"kind": "integer", "value": value}] for value in (1, 2, 3)]}]
        first.write_text("input(3). input(1). input(3).")
        second.write_text("input(2). input(1).")
        assert run("solve", *direct, "--facts", first, "--facts", second) == expected

        first.write_text(facts.read_text())
        second.write_text("broken(")
        error = run("solve", *args, exit_code=1)
        assert error["issues"][0]["path"] == str(second)
        assert error["x-datalog"]["line"] == 1
        assert error["x-datalog"]["index"] > 0

        limit = run("inspect", "--domain", rbac, policy)["policies"][0]["programLimits"]["inputFacts"]
        first.write_text('request("Leela", "billing:read").\n' * limit)
        second.write_text('request("Leela", "billing:read").\n')
        error = run("solve", *args, exit_code=1)
        assert error["issues"][0]["path"] == str(second)
        assert error["x-datalog"]["index"] == limit


if __name__ == "__main__":
    course_diagnostics()
    comparison_variable_location()
    manifest_loading()
    per_predicate_capacity()
    static_cardinality_analysis()
    cardinality_bound_source_contract()
    cardinality_compiled_facts()
    cardinality_compiled_pair_limit()
    cardinality_request_bindings()
    explanation_omitted_variable_names()
    course_commands()
    basic()
    inspection()
    structured_explanations()
    structured_cases()
    malformed()
    escaped_symbols()
    schema_arity()
    integers_and_manifest()
    manifest_query_whitelist()
    help_catalog()
    catalog_examples()
    diagnostic_details()
    diagnosed_explanations()

    french_text()
    solve_number_agreement()
    print("cli behavior and schemas: PASS")
