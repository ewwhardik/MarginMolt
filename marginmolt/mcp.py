"""STDIO MCP server v2: interactive citation auditing, chain checks, and safe patch proposals."""
import json
import re
import sys
from contextlib import redirect_stdout
from .agent import scan, stop_check
from .model import Reader
from .operator import audit, compute_signals, propose_rewrite
from .research import Investigation, editorial
from .sources import Crossref, DOI, EvidenceError, Passage, identifier

TOOLS = {
    "scan_notebook": {
        "description": "Scan the configured notebook and commit a verified review.",
        "schema": {"type": "object", "properties": {
            "deep": {"type": "boolean"},
            "resolve_prose": {"type": "boolean"},
            "domains": {"type": "array", "items": {"type": "string", "enum": ["scholarly", "software", "clinical", "regulatory", "rag"]}},
        }, "additionalProperties": False},
    },
    "trace_citation_chain": {
        "description": "Investigate bibliography chains for the configured notebook or a single DOI.",
        "schema": {"type": "object", "properties": {"doi": {"type": "string"}}, "additionalProperties": False},
    },
    "suggest_replacements": {
        "description": "Find verified non-retracted replacement studies for flagged citations or a specific DOI.",
        "schema": {"type": "object", "properties": {"doi": {"type": "string"}}, "additionalProperties": False},
    },
    "audit_rag_chunks":{"description":"Audit JSONL chunks in the configured notebook and return their quarantine manifest.","schema":{"type":"object","properties":{},"additionalProperties":False}},
    "verify_agent_plan": {
        "description": "Pre-flight guardrail for coding and research agents: verify proposed packages, containers, repos, trials, filings, citations and chunks before execution.",
        "schema": {
            "type": "object",
            "properties": {
                "plan_text": {"type": "string"},
                "filename": {"type": "string"},
                "domains": {"type": "array", "items": {"type": "string", "enum": ["scholarly", "software", "clinical", "regulatory", "rag"]}},
            },
            "required": ["plan_text"],
            "additionalProperties": False,
        },
    },
    "check_passage": {
        "description": "Check scholarly citations, packages, CVEs, recalls, trial identifiers, filing identifiers and URLs in one passage.",
        "schema": {"type": "object", "properties": {"text": {"type": "string"}, "doi": {"type": "string"}}, "required": ["text"], "additionalProperties": False},
    },
    "propose_safe_rewrite": {
        "description": "Propose a non-destructive unified diff and BibTeX snippet for a finding ID or text/DOI pair.",
        "schema": {"type": "object", "properties": {"finding_id": {"type": "string"}, "text": {"type": "string"}, "doi": {"type": "string"}}, "additionalProperties": False},
    },
    "get_audit_trail": {
        "description": "Read the committed findings and execution events from the workspace state.",
        "schema": {"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 200}}, "additionalProperties": False},
    },
}


def _patch_result(finding):
    from .domains import bridge

    patch = dict(propose_rewrite(finding))
    if finding.get("kind") == "pkg" and finding.get("noticeType") == "OSV advisory":
        patch["openvex"] = bridge({"format": "openvex", "workspace": {"findings": [finding]}})
    if finding.get("chunkMeta"):
        chunk_id = finding["chunkMeta"]["id"]
        patch["quarantine"] = bridge({"format": "quarantine", "workspace": {
            "findings": [finding], "report": {"chunks": [chunk_id]}}})
    return patch


def _run_tool(name, arguments, args):
    if not isinstance(arguments, dict):
        raise ValueError("Tool arguments must be an object")
    schema = TOOLS[name]["schema"]
    allowed = set(schema.get("properties", {}))
    if not set(arguments).issubset(allowed):
        raise ValueError("Unsupported tool arguments")
    for req in schema.get("required", []):
        if req not in arguments:
            raise ValueError(f"Missing required argument: {req}")

    if name=="audit_rag_chunks":
        from .domains import bridge, PROFILES
        scan(args.notebook,args.state,args.snapshot,domains=sorted(PROFILES))
        ws=audit(args.state)["workspace"]
        ws["report"]["unresolved"]=ws["report"].get("registryUnresolved",[])
        return bridge({"format":"quarantine","workspace":ws})
    if name == "verify_agent_plan":
        from .domains import bridge, PROFILES
        plan_text = str(arguments.get("plan_text") or "").strip()
        if not plan_text or len(plan_text) > 16000:
            raise ValueError("plan_text must be 1-16000 characters")
        domains = list(arguments.get("domains") or sorted(PROFILES))
        if not set(domains) <= PROFILES:
            raise ValueError("Unknown domain profile")
        fname = str(arguments.get("filename") or "agent-plan.md")[:120]
        src = Crossref(args.snapshot)
        inv = Investigation(src, lambda: stop_check(args.state))
        try:
            extra = bridge({"domains": [d for d in domains if d != "scholarly"] or domains, "documents": [{"text": plan_text, "filename": fname}]}, inv)
            all_findings = list(extra["findings"])
            all_unresolved = list(extra["unresolved"])
            if "scholarly" in domains:
                dois = list(dict.fromkeys(identifier(m) for m in DOI.findall(plan_text[:4000])))[:6]
                reader = Reader() if dois else None
                for doi in dois:
                    try:
                        notices = list(src.notices(doi))
                    except EvidenceError as err:
                        all_unresolved.append({"doi": doi, "reason": str(err)})
                        continue
                    paper = src.get(doi)
                    label, scores = reader.assess(plan_text[:4000], target={"doi": doi, "title": paper.get("title", [])})
                    for notice in notices:
                        meta = editorial(src, doi, notice, label, plan_text[:4000])
                        reps = inv.replacements(doi) if label == "dependent" and meta["risk"] != "REINSTATED" else []
                        item = {"doi": doi, "domain": "scholarly", "notice": notice, "quote": plan_text[:400], "label": label, "scores": scores, "replacements": reps, **meta}
                        item["signals"] = compute_signals(item, paper)
                        all_findings.append(item)
            blocking = [f for f in all_findings if f.get("label") != "historical" and f.get("risk") not in ("HISTORICAL", "REINSTATED", "VERIFY")]
            ws = {"findings": all_findings, "report": {"chunks": extra.get("chunks", []), "unresolved": all_unresolved}}
            return {
                "allowed": len(blocking) == 0,
                "blocking_count": len(blocking),
                "findings": all_findings,
                "unresolved": all_unresolved,
                "sarif": bridge({"format": "sarif", "workspace": ws}),
                "openvex": bridge({"format": "openvex", "workspace": ws}),
            }
        finally:
            src.session.close()
    if name == "get_audit_trail":
        ws = audit(args.state)["workspace"]
        limit = arguments.get("limit")
        if isinstance(limit, int):
            ws["findings"] = ws["findings"][:limit]
            ws["events"] = ws["events"][-limit:]
        return ws

    if name == "scan_notebook":
        domains = tuple(arguments.get("domains") or ("scholarly",))
        scan(args.notebook, args.state, args.snapshot, deep=bool(arguments.get("deep", False)), resolve_prose=bool(arguments.get("resolve_prose", False)), domains=domains)
        return audit(args.state)["workspace"]

    if name == "trace_citation_chain":
        doi_arg = arguments.get("doi")
        if doi_arg:
            doi = identifier(str(doi_arg).removeprefix("https://doi.org/"))
            if not DOI.fullmatch(doi):
                raise ValueError("Invalid DOI")
            src = Crossref(args.snapshot)
            try:
                inv = Investigation(src, lambda: stop_check(args.state))
                return inv.chains(Passage("mcp://inline", 1, f"Cited {doi}", doi), Reader())
            finally:
                src.session.close()
        scan(args.notebook, args.state, args.snapshot, deep=True)
        return (audit(args.state)["workspace"].get("report") or {}).get("chains", [])

    if name == "suggest_replacements":
        doi_arg = arguments.get("doi")
        if doi_arg:
            doi = identifier(str(doi_arg).removeprefix("https://doi.org/"))
            if not DOI.fullmatch(doi):
                raise ValueError("Invalid DOI")
            src = Crossref(args.snapshot)
            try:
                inv = Investigation(src, lambda: stop_check(args.state))
                return [{"doi": doi, "candidates": inv.replacements(doi)}]
            finally:
                src.session.close()
        scan(args.notebook, args.state, args.snapshot, deep=False)
        ws = audit(args.state)["workspace"]
        return [{"id": f["id"], "candidates": f.get("replacements", [])} for f in ws.get("findings", [])]

    if name == "check_passage":
        text = str(arguments.get("text") or "").strip()
        if not text or len(text) > 4000:
            raise ValueError("Passage text must be 1-4000 characters")
        dois = []
        if arguments.get("doi"):
            d = identifier(str(arguments["doi"]).removeprefix("https://doi.org/"))
            if not DOI.fullmatch(d):
                raise ValueError("Invalid DOI")
            dois.append(d)
        else:
            dois = list(dict.fromkeys(identifier(m) for m in DOI.findall(text)))[:6]
        src = Crossref(args.snapshot)
        inv = Investigation(src, lambda: stop_check(args.state))
        results = []
        try:
            if not arguments.get("doi"):
                from .domains import bridge
                extra = bridge({"domains": ["software", "clinical", "regulatory"],
                                "documents": [{"text": text, "filename": "passage.md"}]}, inv)
                results.extend(extra["findings"])
                results.extend({"doi": row["doi"], "error": row["reason"]} for row in extra["unresolved"])
            reader = Reader() if dois else None
            for doi in dois:
                try:
                    notices = list(src.notices(doi))
                except EvidenceError as err:
                    results.append({"doi": doi, "error": str(err)})
                    continue
                paper = src.get(doi)
                label, scores = reader.assess(text, target={"doi": doi, "title": paper.get("title", [])})
                for notice in notices:
                    meta = editorial(src, doi, notice, label, text)
                    reps = inv.replacements(doi) if label == "dependent" and meta["risk"] != "REINSTATED" else []
                    item = {"doi": doi, "notice": notice, "quote": text, "label": label, "scores": scores, "replacements": reps, **meta}
                    item["signals"] = compute_signals(item, paper)
                    results.append(item)
                if not notices:
                    results.append({"doi": doi, "notices": [], "label": label, "scores": scores, "risk": "CLEAR"})
        finally:
            src.session.close()
        return results

    if name == "propose_safe_rewrite":
        fid = arguments.get("finding_id")
        if fid:
            ws = audit(args.state)["workspace"]
            match = next((f for f in ws.get("findings", []) if f.get("id") == fid), None)
            if not match:
                raise ValueError("Unknown finding_id")
            return _patch_result(match)
        checked = _run_tool("check_passage", {"text": arguments.get("text", ""), **({"doi": arguments["doi"]} if "doi" in arguments else {})}, args)
        actionable = next((r for r in checked if r.get("notice")), None)
        if not actionable:
            return {"kind": "none", "diff": "", "message": "No verified notice with an editable passage."}
        return _patch_result(actionable)

    raise ValueError("Unknown tool")


def serve(args):
    for line in sys.stdin.buffer:
        message = None
        try:
            if len(line) > 64000:
                raise ValueError("Request too large")
            message = json.loads(line)
            if not isinstance(message, dict):
                raise ValueError("Invalid JSON-RPC request")
            if "id" not in message:
                continue
            method = message.get("method")
            if method == "initialize":
                result = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "MarginMolt", "version": "0.3"}}
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": [{"name": n, "description": cfg["description"], "inputSchema": cfg["schema"]} for n, cfg in TOOLS.items()]}
            elif method == "tools/call":
                params = message.get("params")
                if not isinstance(params, dict):
                    params = {}
                name = params.get("name")
                if name not in TOOLS:
                    raise ValueError("Unknown tool")
                arguments = params.get("arguments") or {}
                with redirect_stdout(sys.stderr):
                    value = _run_tool(name, arguments, args)
                result = {"content": [{"type": "text", "text": json.dumps(value)}]}
            else:
                print(json.dumps({"jsonrpc": "2.0", "id": message.get("id"), "error": {"code": -32601, "message": "Method not found"}}), flush=True)
                continue
            reply = {"result": result}
        except Exception as exc:
            reply = {"error": {"code": -32602, "message": str(exc)[:200]}}
        req_id = message.get("id") if isinstance(message, dict) else None
        print(json.dumps({"jsonrpc": "2.0", "id": req_id, **reply}), flush=True)
