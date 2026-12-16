"""The core HTTP API (docs/IDENTITY.md: MCP, A2A and a command line are thin adapters over it).

The portal serves this API under /api on the same store (`python -m remembrane.portal`), which is how it is deployed.
It can also run alone:

    python -m remembrane.server init <person>                         # creates the person, prints the owner's token
    python -m remembrane.server serve [--host 127.0.0.1] [--port 8765]  # REMEMBRANE_DB=path/to/store.sqlite

Every request carries `Authorization: Bearer <token>`. A token is one agent acting for one person; what the agent may
see is the policy it is bound to, never anything it says in the request.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sys

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse
from starlette.routing import Route

from remembrane import context as ctx
from remembrane import checkin, ehr, ingest, policy
from remembrane.store import Store

_store: Store | None = None
_llm = None
_public_url: str | None = None


def use_store(s: Store) -> None:
    """Serve this API on an existing store (the portal's), instead of opening REMEMBRANE_DB."""
    global _store
    _store = s


def set_public_url(url: str | None) -> None:
    """The address people and agents use (the portal's REMEMBRANE_PUBLIC_URL), for the approval links the API returns."""
    global _public_url
    _public_url = url.rstrip("/") if url else None


def _site(request: Request) -> str:
    return _public_url or str(request.base_url).rstrip("/").removesuffix("/api")


def _accounts():
    from remembrane.portal.accounts import Accounts      # the person's settings, approval links: kept by the portal
    return Accounts(store())


def delegation(person: str) -> str:
    """How much the person's own agent may decide alone (docs/IDENTITY.md): ask_me (the default), assign_roles or
    full_control. Only the person sets it, in the portal."""
    return _accounts().setting(person, "delegation", "ask_me")


def store() -> Store:
    global _store
    if _store is None:
        _store = Store(os.environ.get("REMEMBRANE_DB", "data/remembrane.sqlite"))
    return _store


def llm():
    global _llm
    if _llm is None:
        from remembrane.llm import LLM
        _llm = LLM(run_id="server")
    return _llm


def _today() -> str:
    return dt.date.today().isoformat()


class Denied(Exception):
    def __init__(self, status: int, message: str):
        self.status, self.message = status, message


def _who(request: Request, owner: bool = False) -> tuple[str, str, dict]:
    auth = request.headers.get("authorization", "")
    found = store().token(auth.removeprefix("Bearer ").strip()) if auth.startswith("Bearer ") else None
    if not found:
        raise Denied(401, "a valid bearer token is required")
    person, requester = found
    pid = store().binding(person, requester)
    if pid is None:
        raise Denied(403, "this agent has no access to this person")
    pol = store().policy(person, pid)
    if owner and pol["class"] != "owner":
        raise Denied(403, "only the person's own agent can do this")
    return person, requester, pol


def _handler(fn, owner: bool = False):
    async def run(request: Request):
        try:
            person, requester, pol = _who(request, owner)
            body = await request.json() if request.method in ("POST", "PUT") else {}
            return await fn(request, person, requester, pol, body)
        except Denied as d:
            return JSONResponse({"error": d.message}, status_code=d.status)
        except ValueError as e:
            return JSONResponse({"error": str(e)}, status_code=400)
        except RuntimeError as e:          # e.g. capture asked of a server with no model key configured
            return JSONResponse({"error": str(e)}, status_code=503)
    return run


# --- reading ---------------------------------------------------------------------------------------------------------
async def post_context(request, person, requester, pol, body):
    qs = [q for q in body.get("questions") or [] if isinstance(q, str) and q.strip()]
    if not qs:
        raise ValueError("questions: a list of one or more questions")
    as_of = body.get("as_of") if os.environ.get("REMEMBRANE_ALLOW_AS_OF") == "1" else None   # evaluation only
    r = ctx.context(store(), person, pol["id"], qs, as_of=as_of or _today(), budget=body.get("budget"),
                    requester=requester, llm=llm())
    return PlainTextResponse(r.text)


async def get_questions(request, person, requester, pol, body):
    return JSONResponse({"questions": pol.get("questions") or []})


async def get_notices(request, person, requester, pol, body):
    """What happened to the person's account (grants, approvals, policy changes), unread, for their own agent to pass
    on. Only the person's own agent reads them: they say who else has access and under which policy."""
    return JSONResponse({"notices": store().notices(person, requester)})


async def post_notices_read(request, person, requester, pol, body):
    ids = body.get("ids")
    if ids is not None and not (isinstance(ids, list) and all(isinstance(i, int) for i in ids)):
        raise ValueError('ids: a list of notice ids, or leave it out to mark every unread notice as read')
    return JSONResponse({"marked_read": store().acknowledge_notices(person, ids)})


# --- the owner's controls ------------------------------------------------------------------------------------------
async def get_policies(request, person, requester, pol, body):
    out = {}
    for pid in policy.templates():
        p = store().policy(person, pid)
        out[pid] = {"name": p.get("name"), "class": p["class"], "version": p["version"]}
    return JSONResponse({"policies": out})


async def get_policy(request, person, requester, pol, body):
    p = store().policy(person, request.path_params["pid"])
    if p is None:
        return JSONResponse({"error": "no such policy"}, status_code=404)
    return JSONResponse({"policy": p, "versions": [v["version"] for v in
                                                   store().policy_versions(person, request.path_params["pid"])]})


async def put_policy(request, person, requester, pol, body):
    if delegation(person) != "full_control":
        raise Denied(403, "your person's delegation level doesn't let you change policies (only Full control does); "
                          "they can change them in the portal")
    body = {**body, "id": request.path_params["pid"]}
    version = store().save_policy(person, body, note=f"edited by {requester}")
    store().add_notice(person, None, "policy.changed", {"policy": body["id"], "version": version, "by": requester})
    return JSONResponse({"version": version})


async def post_binding(request, person, requester, pol, body):
    """Give another agent access, as far as the person's delegation level allows (docs/IDENTITY.md). Under Ask me the
    grant waits for the person: the reply is a one-time approval link to hand them, and once they approve, the new
    agent's token is collected with GET /approvals/<request>."""
    a = body.get("agent") or {}
    if not a.get("provider") or not a.get("id") or not body.get("policy"):
        raise ValueError("agent {provider, id, verified_how} and policy are required")
    target = store().policy(person, body["policy"])
    if target is None:
        raise ValueError(f"no policy {body['policy']!r}")
    if target["class"] == "owner":
        raise Denied(403, "owner rights are never granted through the API; the person connects another personal agent "
                          "in the portal")
    key = store().add_agent(a["provider"], a["id"], a.get("verified_how"), a.get("name"))
    until = body.get("until")
    if delegation(person) == "ask_me":
        what = {"provider": a["provider"], "id": a["id"], "verified_how": a.get("verified_how"), "name": a.get("name"),
                "policy": body["policy"], "until": until, "requested_by": requester}
        cur = store().db.execute("INSERT INTO approval_requests (person, asked_by, what, created_at) VALUES (?,?,?,?)",
                                 (person, key, json.dumps(what), dt.datetime.now(dt.timezone.utc).isoformat(
                                     timespec="seconds")))
        rid = cur.lastrowid
        link = _accounts().new_link(person, "approval", str(rid))
        store().add_notice(person, None, "approval.waiting", {"agent": key, "policy": body["policy"], "request": rid})
        return JSONResponse({"status": "pending", "agent": key, "request": rid,
                             "approval_link": f"{_site(request)}/approve/{link}",
                             "next": "Hand approval_link to your person; only they can approve. Then collect the "
                                     f"token with GET /api/approvals/{rid}."}, status_code=202)
    store().bind(person, key, body["policy"], granted_by=requester, granted_how="api, " + delegation(person),
                 until=until)
    store().add_notice(person, None, "access.granted", {"agent": key, "policy": body["policy"], "until": until,
                                                        "by": requester})
    return JSONResponse({"status": "granted", "agent": key, "token": store().issue_token(person, key)})


async def get_approval(request, person, requester, pol, body):
    """A grant waiting for the person: its status, and once approved, the new agent's token (given out once)."""
    r = store().db.execute("SELECT * FROM approval_requests WHERE id = ? AND person = ?",
                           (request.path_params["rid"], person)).fetchone()
    if r is None:
        return JSONResponse({"error": "no such request"}, status_code=404)
    what = json.loads(r["what"])
    out = {"request": r["id"], "status": r["status"], "agent": r["asked_by"], "policy": what.get("policy")}
    if r["status"] == "approved":
        if what.get("token_issued"):
            out["note"] = "the token was already collected; to replace it, end this agent's access and grant it again"
        elif store().binding(person, r["asked_by"]) is not None:
            what["token_issued"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
            store().db.execute("UPDATE approval_requests SET what = ? WHERE id = ?", (json.dumps(what), r["id"]))
            out["token"] = store().issue_token(person, r["asked_by"])
    return JSONResponse(out)


async def delete_binding(request, person, requester, pol, body):
    """End an agent's access, as the portal's End access does: the binding and its tokens, with a notice."""
    agent = request.path_params["agent"]
    if store().binding(person, agent) is None:
        return JSONResponse({"error": "this agent has no access to end"}, status_code=404)
    store().revoke(person, agent)
    store().db.execute("UPDATE tokens SET revoked = ? WHERE person = ? AND requester = ? AND revoked IS NULL",
                       (dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), person, agent))
    store().add_notice(person, None, "access.ended", {"agent": agent, "by": requester})
    return JSONResponse({"revoked": agent})


async def get_audit(request, person, requester, pol, body):
    grants = [r for r in store().capture_log() if r["person"] == person and r["event"].startswith("binding.")]
    return JSONResponse({"disclosures": store().disclosures(person), "grants": grants})


async def post_capture(request, person, requester, pol, body):
    from remembrane.gate import Gate
    rec = ingest.capture(body.get("conversation") or body, person, store(), llm(), Gate(run_id="server"),
                         captured_through=requester)
    return JSONResponse({"status": rec["status"], "extractions": len(rec.get("extractions") or [])})


async def get_checkin(request, person, requester, pol, body):
    return JSONResponse({"questions": checkin.questions(store(), person, _today())})


async def post_checkin(request, person, requester, pol, body):
    from remembrane.gate import Gate
    answers = body.get("answers")
    if not isinstance(answers, list):
        raise ValueError('answers: a list of {"question": ..., "answer": ...}; leave out the ones the person skipped')
    out = checkin.run(store(), person, answers, _today(), llm(), Gate(run_id="server"), captured_through=requester)
    return JSONResponse(out)


async def post_ehr(request, person, requester, pol, body):
    r = ehr.import_bundle(body.get("bundle") or body, person, store(), llm(), source=body.get("source"))
    return JSONResponse({"items_created": len(r.items_created), "mentions": len(r.mentions_written),
                         "skipped": len(r.skipped)})


async def health(request):
    return JSONResponse({"ok": True})


ROUTES = [
    Route("/health", health),
    Route("/context", _handler(post_context), methods=["POST"]),
    Route("/questions", _handler(get_questions)),
    Route("/notices", _handler(get_notices, owner=True)),
    Route("/notices/read", _handler(post_notices_read, owner=True), methods=["POST"]),
    Route("/policies", _handler(get_policies, owner=True)),
    Route("/policies/{pid}", _handler(get_policy, owner=True)),
    Route("/policies/{pid}", _handler(put_policy, owner=True), methods=["PUT"]),
    Route("/bindings", _handler(post_binding, owner=True), methods=["POST"]),
    Route("/bindings/{agent:path}", _handler(delete_binding, owner=True), methods=["DELETE"]),
    Route("/approvals/{rid:int}", _handler(get_approval, owner=True)),
    Route("/audit", _handler(get_audit, owner=True)),
    Route("/capture", _handler(post_capture, owner=True), methods=["POST"]),
    Route("/ehr", _handler(post_ehr, owner=True), methods=["POST"]),
    Route("/checkin", _handler(get_checkin, owner=True)),
    Route("/checkin", _handler(post_checkin, owner=True), methods=["POST"]),
]
app = Starlette(routes=ROUTES)


def init(person: str) -> str:
    """Create the person and their owner agent; returns the owner's token (shown once)."""
    s = store()
    s.add_person(person)
    key = s.add_agent("remembrane", f"owner:{person}", "created at setup")
    s.bind(person, key, "owner", granted_by="setup", granted_how="init")
    return s.issue_token(person, key)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "init":
        print(init(sys.argv[2]))
    elif len(sys.argv) >= 2 and sys.argv[1] == "serve":
        import uvicorn
        from pathlib import Path
        os.environ.setdefault("REMEMBRANE_CALL_LOG",       # serving never adds to the evaluation's record
                              str(Path(os.environ.get("REMEMBRANE_DB", "data/remembrane.sqlite")).parent / "llm_calls.jsonl"))
        port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else 8765
        host = sys.argv[sys.argv.index("--host") + 1] if "--host" in sys.argv else "127.0.0.1"
        uvicorn.run(app, host=host, port=port)
    else:
        print(__doc__)
