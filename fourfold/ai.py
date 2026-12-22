"""One isolated, tool-free model call for a paper decision, through the OpenAI API."""
import functools
import json
import math
import os
import shlex
import subprocess

import openai

from .ledger import LedgerError, canonical

MODEL = "gpt-6.2-sol"
SYSTEM = """You manage a long-only Indian stock paper portfolio. The input contains anonymised labels
and numbers. Choose buys, sells or holds. Return only JSON: {"actions":[{"stock":"Stock A",
"action":"buy","weight":0.08,"reason":"Strong rank and trend"}]}. Weight is the target share
of total portfolio (0.08 is 8%). Buy only eligible top-30 names with zero holding; sell only
holdings with a lower target weight; omitted names hold. Use short reasons and no em dashes. Maximum 15 stocks,
10% per new holding, and 5 new stocks per month after the initial portfolio. Purchases are
subject to the market filter, cash, price, brake, sector and pairwise together caps. Mandatory
trims and taxes are applied separately. Use no external context or tools."""


USD_PER_MTOK = (2.0, 10.0)  # gpt-6.2-sol input and output list price, checked 22 Dec 2026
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
    try:
        reply = openai.OpenAI(timeout=300).responses.create(
            model=MODEL, instructions=SYSTEM, input=prompt, reasoning={"effort": "medium"},
            max_output_tokens=16000, store=False,
            text={"format": {"type": "json_schema", "name": "actions", "schema": REPLY_SCHEMA, "strict": True}})
    except openai.OpenAIError as error:
        return {"stdout": "", "stderr": f"{type(error).__name__}: {error}", "returncode": 1}
    usage = reply.usage
    cost = (usage.input_tokens * USD_PER_MTOK[0] + usage.output_tokens * USD_PER_MTOK[1]) / 1e6
    text = reply.output_text  # empty for a refusal
    envelope = {"result": text, "total_cost_usd": cost, "is_error": reply.status != "completed" or not text,
                "status": reply.status, "model": reply.model}
    return {"stdout": json.dumps(envelope), "stderr": "", "returncode": 0}


def invoke(prompt, command=None):
    """command is a stand-in program for tests: prompt on stdin, the same JSON envelope on stdout."""
    command = command or os.environ.get("FOURFOLD_AI_COMMAND")
    if not command:
        return api_invoke(prompt)
    try:
        run = subprocess.run(shlex.split(command), input=prompt, text=True, capture_output=True, timeout=180)
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"stdout": "", "stderr": str(error), "returncode": 126}
    return {"stdout": run.stdout, "stderr": run.stderr, "returncode": run.returncode}


def unwrap(reply):
    """The envelope carries the text reply and what the call cost."""
    try:
        outer = strict_json(reply["stdout"])
        if not isinstance(outer, dict):
            raise ValueError("expected a result object")
        usd = outer.get("total_cost_usd", 0)
        if type(usd) not in (float, int) or usd < 0 or not math.isfinite(usd):
            raise ValueError("invalid cost")
        if reply["returncode"]:
            return "", usd, f"Model call exited with status {reply['returncode']}"
        if outer.get("is_error") or not isinstance(outer.get("result"), str):
            return "", usd, "The model did not return a complete text result"
        return outer["result"], usd, None
    except (ValueError, OverflowError, RecursionError) as error:
        if reply["returncode"]:
            return "", 0.0, f"Model call exited with status {reply['returncode']}"
        return "", 0.0, f"Invalid model reply: {error}"


@functools.lru_cache(maxsize=None)
def require_working_model():
    """A reply is sealed for good, so ask one throwaway question first. Catches a missing or bad
    API key, an empty balance, a retired model and no network."""
    output = invoke("Reply with an empty actions list.")
    error = unwrap(output)[2]
    if error:
        detail = output["stderr"].strip()[:200]
        raise RuntimeError(f"OpenAI cannot answer ({error}{'. ' + detail if detail else ''}). Check OPENAI_API_KEY, "
                           "then run monthly again; no AI decision has been recorded.")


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
        rate = 0.0 if demo else float(os.environ.get("FOURFOLD_AI_USD_INR") or 0)
        if not demo and (not math.isfinite(rate) or rate <= 0):
            raise ValueError("Set FOURFOLD_AI_USD_INR to your rupees per dollar, so model costs can be charged")
        if not demo and command is None and not os.environ.get("FOURFOLD_AI_COMMAND"):
            require_working_model()
        ledger.append("prompt", key, dict(logging, rupees_per_dollar=rate, labels=labels))
        output = ({"stdout": "", "stderr": "DEMO: no call", "returncode": 125}
                  if demo else invoke(prompt, command))
    raw, usd, error = unwrap(output)
    ledger.append("reply", key, dict(output, raw=raw, cost=usd * rate, error=error))
    return ledger.entries["reply", key], labels
