"""STDIO tools rooted in the notebook and state chosen by the operator."""
import json
import sys
from contextlib import redirect_stdout
from .agent import scan
from .operator import audit

TOOLS={"scan_notebook":"Scan the configured notebook and commit a review.","trace_citation_chain":"Investigate bibliography chains for the configured notebook.","suggest_replacements":"Scan for verified follow-up candidates and return matches.","get_audit_trail":"Read the committed findings and events."}

def serve(args):
    for line in sys.stdin.buffer:
        message=None
        try:
            if len(line)>64000:raise ValueError("Request too large")
            message=json.loads(line)
            if not isinstance(message,dict):raise ValueError("Invalid JSON-RPC request")
            if "id" not in message:continue
            method=message.get("method")
            if method=="initialize":result={"protocolVersion":"2025-06-18","capabilities":{"tools":{}},"serverInfo":{"name":"MarginMolt","version":"0.2"}}
            elif method=="ping":result={}
            elif method=="tools/list":result={"tools":[{"name":n,"description":d,"inputSchema":{"type":"object","properties":{},"additionalProperties":False}} for n,d in TOOLS.items()]}
            elif method=="tools/call":
                params=message.get("params")
                if not isinstance(params,dict):params={}
                name=params.get("name")
                if name not in TOOLS or (params.get("arguments") or {}):raise ValueError("Unknown tool or arguments")
                with redirect_stdout(sys.stderr):
                    if name!="get_audit_trail":scan(args.notebook,args.state,args.snapshot,deep=name=="trace_citation_chain")
                    value=audit(args.state)["workspace"]
                    if name=="trace_citation_chain":value=(value.get("report") or {}).get("chains",[])
                    if name=="suggest_replacements":value=[{"id":f["id"],"candidates":f.get("replacements",[])} for f in value.get("findings",[])]
                result={"content":[{"type":"text","text":json.dumps(value)}]}
            else:
                print(json.dumps({"jsonrpc":"2.0","id":message.get("id"),"error":{"code":-32601,"message":"Method not found"}}),flush=True);continue
            reply={"result":result}
        except Exception as exc:
            reply={"error":{"code":-32602,"message":str(exc)[:200]}}
        req_id=message.get("id") if isinstance(message,dict) else None
        print(json.dumps({"jsonrpc":"2.0","id":req_id,**reply}),flush=True)
