"""Verbatim quotes: check them, and give the quoting model one retry with feedback.

Wherever a model must quote a source verbatim (capture extraction quoting the patient, a judge quoting the context it
grades), the quotes are checked in code. If any is not in the source, the model is told exactly which ones failed and
gets ONE more try; whatever still fails after that is returned as unverified, for the caller to drop or flag. Every
retry is visible to the caller (and logged by the LLM ledger under the call's tag + ".retry").
"""

from __future__ import annotations

import re
from typing import Callable

_WS = re.compile(r"\s+")
_QUOTE_MARKS = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})


def norm(s: str) -> str:
    return _WS.sub(" ", (s or "").translate(_QUOTE_MARKS)).strip().lower()


def found(quote: str, source: str) -> bool:
    """True if the quote occurs in the source, ignoring case, whitespace and curly vs straight quote marks.
    An ellipsis splits a quote into parts that must each occur, in order."""
    parts = [norm(p) for p in re.split(r"\.\.\.|…", quote or "") if norm(p)]
    src, pos = norm(source), 0
    for p in parts:
        i = src.find(p, pos)
        if i < 0:
            return False
        pos = i + len(p)
    return bool(parts)


def feedback(failures: list[str]) -> str:
    listed = "\n".join(f"- \"{q}\"" for q in failures)
    return ("These quotes are not in the source text verbatim:\n" + listed + "\nReply again in full, in the same format, "
            "with every quote copied exactly from the source (character for character), or remove an item if you "
            "cannot find words that support it.")


def chat_with_retry(llm, messages: list[dict], parse: Callable[[str], object],
                    quotes_of: Callable[[object], list], source: str | None, tag: str,
                    check: Callable[[object], bool] | None = None, describe: Callable[[object], str] = str,
                    **kwargs) -> tuple[object, dict]:
    """Call the model, check its quotes against `source`, retry once with feedback if any fail.
    `check` replaces the plain search in `source` when quotes have their own sources (an item per quote, e.g.
    (message id, quote)); `describe` says how a failed item is shown in the feedback.
    Returns (parsed reply, info) with info = {"retried": bool, "unverified": [quotes still not found]}."""
    ok = check or (lambda q: found(q, source or ""))
    out = llm.chat(messages, tag=tag, **kwargs)
    text = out["message"].get("content") or ""
    parsed = parse(text)
    bad = [q for q in quotes_of(parsed) if q and not ok(q)]
    if not bad:
        return parsed, {"retried": False, "unverified": []}
    retry = messages + [{"role": "assistant", "content": text}, {"role": "user", "content": feedback([describe(q) for q in bad])}]
    out2 = llm.chat(retry, tag=tag + ".retry", **kwargs)
    parsed2 = parse(out2["message"].get("content") or "")
    still = [q for q in quotes_of(parsed2) if q and not ok(q)]
    return parsed2, {"retried": True, "unverified": still}
