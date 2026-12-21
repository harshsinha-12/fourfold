"""One isolated, tool-free Claude call for a paper decision: the Anthropic API when
ANTHROPIC_API_KEY is set, otherwise the local Claude CLI."""
import functools
import json
import math
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import tempfile

import anthropic

from .ledger import LedgerError, canonical

MODEL = "claude-opus-5-5"
SYSTEM = """You manage a long-only Indian stock paper portfolio. The input contains anonymised labels
and numbers. Choose buys, sells or holds. Return only JSON: {"actions":[{"stock":"Stock A",
"action":"buy","weight":0.08,"reason":"Strong rank and trend"}]}. Weight is the target share
of total portfolio (0.08 is 8%). Buy only eligible top-30 names with zero holding; sell only
holdings with a lower target weight; omitted names hold. Use short reasons and no em dashes. Maximum 15 stocks,
10% per new holding, and 5 new stocks per month after the initial portfolio. Purchases are
subject to the market filter, cash, price, brake, sector and pairwise together caps. Mandatory
trims and taxes are applied separately. Use no external context or tools."""


USD_PER_MTOK = (4.0, 20.0)  # Opus 5.5 input and output list price, checked 21 Dec 2026
REPLY_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["actions"],
    "properties": {"actions": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["stock", "action", "weight", "reason"],
        "properties": {"stock": {"type": "string"}, "action": {"type": "string", "enum": ["buy", "sell", "hold"]},
                       "weight": {"type": "number"}, "reason": {"type": "string"}}}}},
}


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("duplicate key")
    return result


def invalid_constant(value):
    raise ValueError(f"Invalid JSON constant {value}")


def strict_json(raw):
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid_constant)


def parse(raw, labels, held, eligible):
    """Return a validated action list or an error. Invalid means hold the entire response."""
    try:
        result = strict_json(raw)
        if not isinstance(result, dict) or set(result) != {"actions"} or not isinstance(result["actions"], list):
            raise ValueError("expected an actions array")
        seen = set()
        out = []
        for row in result["actions"]:
            if not isinstance(row, dict) or set(row) != {"stock", "action", "weight", "reason"}:
                raise ValueError("invalid action fields")
            name, action, weight, reason = (row[k] for k in ("stock", "action", "weight", "reason"))
            if type(name) is not str or name not in labels or name in seen:
                raise ValueError("unknown or duplicate stock")
            j = labels[name]
            if action not in ("buy", "sell", "hold") or type(weight) not in (float, int) or not 0 <= weight <= 1:
                raise ValueError("invalid action or target weight")
            if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 240:
                raise ValueError("invalid reason")
            if action == "buy" and (j not in eligible or j in held or weight <= 0):
                raise ValueError("buy outside the available top 30")
            if action == "sell" and (j not in held or weight >= held[j]):
                raise ValueError("sell must reduce a holding")
            out.append((j, action, float(weight), reason.strip()))
            seen.add(name)
        return out, None
    except (ValueError, TypeError, RecursionError) as error:
        return [], str(error)


def api_invoke(prompt):
    """Return the same shape as a CLI run, so that both paths are recorded and read alike."""
    try:
        reply = anthropic.Anthropic(timeout=300).messages.create(
            model=MODEL, max_tokens=16000, system=SYSTEM, messages=[{"role": "user", "content": prompt}],
            output_config={"effort": "medium", "format": {"type": "json_schema", "schema": REPLY_SCHEMA}})
    except anthropic.APIError as error:
        return {"stdout": "", "stderr": f"{type(error).__name__}: {error}", "returncode": 1}
    usage = reply.usage
    cost = (usage.input_tokens * USD_PER_MTOK[0] + usage.output_tokens * USD_PER_MTOK[1]) / 1e6
    text = "".join(block.text for block in reply.content if block.type == "text")
    envelope = {"result": text, "total_cost_usd": cost, "is_error": reply.stop_reason != "end_turn",
                "stop_reason": reply.stop_reason, "model": reply.model}
    return {"stdout": json.dumps(envelope), "stderr": "", "returncode": 0}


def invoke(prompt, command=None):
    command = command or os.environ.get("FOURFOLD_CLAUDE_COMMAND")
    if not command and os.environ.get("ANTHROPIC_API_KEY"):
        return api_invoke(prompt)
    argv = shlex.split(command or "claude")
    executable = shutil.which(argv[0]) if argv else None
    if not executable:
        return {"stdout": "", "stderr": "Claude executable not found", "returncode": 127}
    args = [str(Path(executable).absolute()), *argv[1:],
            "--print", "--model", MODEL, "--output-format", "json", "--tools", "",
            "--safe-mode", "--restricted", "--strict-mcp-config", "--mcp-config", '{"mcpServers":{}}',
            "--setting-sources", "", "--disable-slash-commands", "--no-session-persistence",
            "--permission-mode", "dontAsk", "--permission-prompts", "none", "--no-chrome",
            "--system-prompt", SYSTEM]
    env = dict(os.environ)
    env.pop("CLAUDECODE", None)
    env.pop("CLAUDE_CODE_ENTRYPOINT", None)
    secret_keys = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_OAUTH_TOKEN")
    secrets = [env[k] for k in secret_keys if env.get(k)]

    def redact(message):
        for secret in secrets:
            message = message.replace(secret, "[redacted credential]")
        return message

    with tempfile.TemporaryDirectory(prefix="fourfold-claude-") as cwd:
        env["PWD"] = cwd
        env.pop("OLDPWD", None)
        try:
            run = subprocess.run(args, input=prompt, text=True, encoding="utf-8", errors="replace",
                                 capture_output=True, timeout=180, cwd=cwd, env=env)
            return {"stdout": redact(run.stdout), "stderr": redact(run.stderr), "returncode": run.returncode}
        except subprocess.TimeoutExpired as error:
            return {"stdout": redact((error.stdout or b"").decode("utf-8", "replace")),
                    "stderr": redact((error.stderr or b"").decode("utf-8", "replace")) + "\nClaude timed out",
                    "returncode": 124}
        except OSError as error:
            return {"stdout": "", "stderr": str(error), "returncode": 126}


def unwrap(reply):
    """The CLI envelope carries the text reply and the metering estimate."""
    try:
        outer = strict_json(reply["stdout"])
        if not isinstance(outer, dict):
            raise ValueError("expected a CLI result object")
        usd = outer.get("total_cost_usd", 0)
        if type(usd) not in (float, int) or usd < 0 or not math.isfinite(usd):
            raise ValueError("invalid cost")
        if outer.get("api_error") == "no_credential":
            return "", usd, "Claude has no credential"
        if reply["returncode"]:
            return "", usd, f"Claude exited with status {reply['returncode']}"
        if outer.get("is_error") or not isinstance(outer.get("result"), str):
            return "", usd, "Claude did not return a text result"
        return outer["result"], usd, None
    except (ValueError, OverflowError, RecursionError) as error:
        if reply["returncode"]:
            return "", 0.0, f"Claude exited with status {reply['returncode']}"
        return "", 0.0, f"Invalid CLI reply: {error}"


@functools.lru_cache(maxsize=None)
def require_working_cli():
    """A reply is sealed for good, so ask one throwaway question first. Catches a missing or
    logged-out CLI, a bad API key, an empty balance, a retired model and no network."""
    output = invoke("Reply with the word OK.", None)
    error = unwrap(output)[2]
    if error:
        detail = output["stderr"].strip()[:200]
        raise RuntimeError(f"Claude cannot answer ({error}{'. ' + detail if detail else ''}). Check the login or API key, then run monthly again; "
                           "no AI decision has been recorded.")


def request(ledger, key, inputs, command, replay, demo=False, labels=None, accept=None):
    prompt = canonical(inputs)
    logging = {"model": MODEL, "system": SYSTEM, "prompt": prompt}
    old = ledger.entries.get(("prompt", key))
    reply = ledger.entries.get(("reply", key))
    if old is not None:
        changed = any(old[k] != v for k, v in logging.items())
        if changed and not accept:
            raise LedgerError(f"Rebuilt inputs changed the AI prompt for {key}")
        labels = old.get("labels", labels)
        if reply is not None:
            return reply, labels
        if replay:
            raise LedgerError(f"Missing recorded AI reply for {key}")
        output = {"stdout": "", "stderr": "Interrupted after request was saved; holding", "returncode": 125}
        rate = old["rupees_per_dollar"]
    else:
        if replay:
            raise LedgerError(f"Missing recorded AI prompt for {key}")
        metered = os.environ.get("FOURFOLD_AI_BILLING", "metered" if os.environ.get("ANTHROPIC_API_KEY")
                                else "subscription")
        if metered not in ("metered", "subscription"):
            raise ValueError("FOURFOLD_AI_BILLING must be metered or subscription")
        rate = float(os.environ.get("FOURFOLD_AI_USD_INR", "0")) if metered == "metered" and not demo else 0.0
        if not demo and metered == "metered" and (not math.isfinite(rate) or rate <= 0):
            raise ValueError("Set FOURFOLD_AI_USD_INR to the billing conversion rate for metered calls")
        if not demo and command is None and not os.environ.get("FOURFOLD_CLAUDE_COMMAND"):
            require_working_cli()
        ledger.append("prompt", key, dict(logging, rupees_per_dollar=rate, labels=labels))
        output = ({"stdout": "", "stderr": "DEMO: no call", "returncode": 125}
                  if demo else invoke(prompt, command))
    raw, usd, error = unwrap(output)
    ledger.append("reply", key, dict(output, raw=raw, cost=usd * rate, error=error))
    return ledger.entries["reply", key], labels
