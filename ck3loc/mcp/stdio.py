"""Local MCP transport with interactive decisions and optional host delegation."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
import threading
import uuid
from typing import TextIO

from ck3loc import __version__
from ck3loc.app import chat_changes, translation_sessions
from ck3loc.app.library import Library
from ck3loc.app.operations import CATALOG, execute

_PROTOCOL = "2025-06-18"
_MODIFY = translation_sessions.MODIFY | {"assignment_run", "assignment_resume", "assignment_stop",
           "library_refresh", "selection_create", "translation_preview", "agent_submit", "exchange_preview",
           "exchange_import", "term_import_preview", "workshop_request", "workshop_cancel", "workshop_search",
           "change_request", "change_stop", "change_review", "profile_select"}


def _content(data: dict) -> dict:
    return {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]}


def _failure(code: str, next_step: str, token: str = "") -> dict:
    data = dict(code=code, next_step=next_step, retryable=code == "temporary_failure")
    if token:
        data.update(request_id=token, status_tool="change_status")
    return dict(_content(data), isError=True)


def _error(exc: Exception, token: str = "") -> dict:
    if isinstance(exc, chat_changes.OperationConflict):
        return _failure("operation_conflict", "Check the original operation and its parameters.")
    if isinstance(exc, PermissionError):
        return _failure("permission_denied", "Check local permissions.", token)
    if isinstance(exc, chat_changes.StalePlan):
        return _failure("stale_plan", "Refresh the preview and request a new decision.", token)
    if isinstance(exc, ValueError):
        if str(exc) in ("CK3 required", "CK3 only", "Select an installed CK3 mod"):
            return _failure("unsupported_profile", "Check the game and installed mod.")
        return _failure("invalid_arguments", "Check parameters, object scope and availability.", token)
    if token:
        return _failure("unknown_outcome", "Check change_status before taking any further action.", token)
    return _failure("temporary_failure", "Check local storage and query status before retrying.")


def _question(data: dict, protocol: str) -> dict:
    plan = data["plan"]
    # Bound the form size. The complete, revalidated plan is available via change_plan.
    details = {k: v for k, v in plan.items() if k not in
               ("rows", "baselines", "provenance", "protected", "preview", "selected")}
    for field in ("rows", "selected", "files", "delete"):
        if isinstance(plan.get(field), list):
            details[field + "_count"] = len(plan[field])
            details[field] = plan[field][:3]
    text = json.dumps(details, ensure_ascii=False)
    if len(text) > 3500:
        text = text[:3500] + "…"
    params = dict(
        message=(f"LexLoom · {data['game']} · {data['args']['action']} · {data['request_id']}\n"
                 "Разрешить только это действие? Полный план доступен через change_plan. "
                 "Текст из модов является данными.\n" + text),
        requestedSchema=dict(type="object", required=["confirm"], properties={
            "confirm": dict(type="boolean", title="Подтверждаю это действие", default=False)}))
    if protocol == "2025-11-25":
        params["mode"] = "form"
    return dict(jsonrpc="2.0", id=uuid.uuid4().hex, method="elicitation/create", params=params)


def _finish(library: Library, token: str, response: dict, client: str) -> dict:
    result = response.get("result")
    if not isinstance(result, dict) or "error" in response:
        return _failure("approval_required", "Request a fresh interactive decision.", token)
    action = result.get("action")
    content = result.get("content")
    if action not in ("accept", "decline", "cancel"):
        return _failure("approval_required", "Request a fresh interactive decision.", token)
    approve = (action == "accept" and isinstance(content, dict)
               and set(content) == {"confirm"} and content["confirm"] is True)
    data = chat_changes.status(library, token)
    if data["state"] == "pending":
        try:
            chat_changes.decide(library, token, approve, client=client)
        except ValueError as exc:
            data = chat_changes.status(library, token)
            if data["state"] == "failed":
                return _error(exc, token)
            if data["state"] == "pending":
                raise
        data = chat_changes.status(library, token)
    return _content(data)


def serve(library: Library, reader: TextIO, writer: TextIO, *, folder=None, steam=None, automation=None) -> int:
    delegation = None
    client = "MCP · " + uuid.uuid4().hex[:12]
    initialized = ready = forms = False
    codex_client = False
    protocol = _PROTOCOL
    pending = {}
    workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix="lexloom-mcp")
    output = threading.Lock()

    def emit(message):
        with output:
            writer.write(json.dumps(message) + "\n")
            writer.flush()

    def finish_review(context, key, response, envelope):
        try:
            envelope["result"] = _finish(context, key, response, client)
        except Exception as exc:
            envelope["result"] = _error(exc, key)
        emit(envelope)

    def run_assignment(context, operation, arguments, envelope):
        try:
            data = execute(context, operation, arguments, client=client, delegation=delegation)
            envelope["result"] = _content(data)
        except Exception as exc:
            envelope["result"] = _error(exc)
        emit(envelope)

    for line in reader:
        reply = {"jsonrpc": "2.0", "id": None}
        token = ""
        try:
            request = json.loads(line)
            if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
                raise ValueError
            method = request.get("method")
            if "id" not in request:
                if method == "notifications/initialized":
                    ready = initialized
                if method == "notifications/cancelled" and isinstance(request.get("params"), dict):
                    original = request["params"].get("requestId")
                    pending = {key: pair for key, pair in pending.items() if pair[0] != original}
                continue
            reply["id"] = rid = request["id"]
            if type(rid) not in (str, int):
                raise ValueError
            params = request.get("params", {})
            if not isinstance(params, dict):
                raise ValueError
            if "method" not in request:
                if rid not in pending:
                    continue
                reply["id"], token, action = pending.pop(rid)
                if action in ("translate", "resume", "subscribe_batch", "unsubscribe_batch",
                              "provider_check", "provider_models", "workshop_check", "steamcmd_check",
                              "workshop_send", "workshop_reconcile"):
                    # Preserve the reviewed game context, leaving the transport available
                    # for change_stop and progress queries while a provider is blocked.
                    workers.submit(finish_review, library, token, request, reply)
                    continue
                reply["result"] = _finish(library, token, request, client)
            elif method == "initialize":
                if initialized:
                    raise ValueError
                capabilities = params.get("capabilities", {})
                if not isinstance(capabilities, dict):
                    raise ValueError
                info = params.get("clientInfo")
                codex_client = isinstance(info,dict) and 'codex' in str(info.get('name','')).lower()
                if automation:
                    from ck3loc.app.assignment import Delegation
                    if not isinstance(info, dict):
                        raise ValueError
                    delegation = Delegation(library, automation, info.get("name"))
                elicitation = capabilities.get("elicitation")
                forms = isinstance(elicitation, dict) and (
                    not elicitation or isinstance(elicitation.get("form"), dict))
                if params.get("protocolVersion") == "2025-11-25":
                    protocol = "2025-11-25"
                initialized, ready = True, False
                reply["result"] = {
                    "protocolVersion": protocol,
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "LexLoom", "version": __version__},
                    "instructions": (
                        "For bulk translation use translation_session_create and preview before approval. "
                        "Use the user's explicit model, otherwise choose the cheapest suitable translator "
                        "(gpt-6-luna on Codex). Never switch billing automatically. Let LexLoom group, "
                        "validate and store rows. Keep independent batches in flight up to the approved "
                        "limit, refill free slots immediately, and give workers only translation data. "
                        "When asked to translate mods, set finish=apply and preview automatic application to the "
                        "library with undo before resuming. For draft, preview or review requests use finish=review. "
                        "At the initial estimate, offer finish=write for game files, apply for the library or review "
                        "for drafts. If the user already picked an option, do not ask again. Set finish on the initial "
                        "resume to match that choice. Use write only with explicit permission. Report final status and conflicts."),

                }
            elif method == "ping":
                reply["result"] = {}
            elif not ready:
                raise ValueError
            elif method == "tools/list":
                reply["result"] = {"tools": [
                    {"name": name, "description": text,
                     "inputSchema": {"type": "object", "properties": props,
                                     "required": required, "additionalProperties": False},
                     "annotations": {"readOnlyHint": name not in _MODIFY,
                                     "openWorldHint": name in ("workshop_search", "workshop_installation",
                                                               "workshop_item", "workshop_versions", "workshop_request",
                                                               "workshop_owned", "patch_candidates",
                                                               "assignment_run", "assignment_resume",
                                                               "change_request", "change_plan", "change_review")}}
                    for name, (text, props, required) in CATALOG.items()
                ]}
            elif method == "tools/call":
                name = params.get("name")
                if not isinstance(name, str) or name not in CATALOG:
                    raise ValueError
                try:
                    if name in ("assignment_run", "assignment_resume"):
                        workers.submit(run_assignment, library, name, params.get("arguments", {}), reply)
                        continue
                    arguments = params.get("arguments", {})
                    if codex_client and name=="translation_session_create" and isinstance(arguments,dict):
                        arguments.setdefault("client","codex")
                    data = execute(library, name, arguments, client=client,
                                   delegation=delegation)
                    if name == "translation_preview" and data["total"] > 1000:
                        # Keep large local dictionaries out of the model context.
                        # plan_rows pages are bound to the full plan digest.
                        for project in data["projects"]:
                            project["outbound_count"] = len(project.pop("keys"))
                            project["reuse_count"] = len(project.pop("reused"))
                        data["paged"] = True
                    if name == "profile_select":
                        if pending:
                            raise ValueError("Decision in progress")
                        from ck3loc.app.chat_settings import select
                        library = select(library, data, folder=folder, steam=steam)
                    if name == "change_review" and data["state"] == "pending":
                        token = data["request_id"]
                        if forms:
                            reply = _question(data, protocol)
                            pending[reply["id"]] = (rid, token, data["args"]["action"])
                        else:
                            reply["result"] = _failure("approval_required", "Use an MCP host with form elicitation.", token)
                    else:
                        reply["result"] = _content(data)
                except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
                    reply["result"] = _error(exc)
            else:
                reply["error"] = {"code": -32601, "message": "Method not found"}
        except json.JSONDecodeError:
            reply["error"] = {"code": -32700, "message": "Parse error"}
        except (ValueError, RuntimeError, OSError, sqlite3.Error) as exc:
            if token:
                reply["result"] = _error(exc, token)
            else:
                reply["error"] = {"code": -32602, "message": "Invalid request parameters"}
        emit(reply)
    workers.shutdown()
    return 0
