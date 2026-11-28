export async function receivePush(request,env){
  const deny=(status)=>new Response(null,{status});
  if(request.method!=="POST"||request.headers.get("x-github-event")!=="push")return deny(405);
  if(!env.GITHUB_WEBHOOK_SECRET||!env.GITHUB_WATCH_REPO||!env.ALERT_WORKSPACE_ID)return deny(404);
  const sig=request.headers.get("x-hub-signature-256")||"";
  const delivery=request.headers.get("x-github-delivery")||"";
  if(!/^sha256=[a-f\d]{64}$/.test(sig)||!/^[-\w]{1,80}$/.test(delivery))return deny(403);
  const reader=request.body?.getReader();if(!reader)return deny(400);
  const chunks=[];let length=0;
  for(;;){const {value,done}=await reader.read();if(done)break;
    length+=value.byteLength;if(length>128000){await reader.cancel();return deny(413)}chunks.push(value);}
  const body=await new Blob(chunks).arrayBuffer();
  const key=await crypto.subtle.importKey("raw",new TextEncoder().encode(env.GITHUB_WEBHOOK_SECRET),{name:"HMAC",hash:"SHA-256"},false,["verify"]);
  const mac=Uint8Array.from(sig.slice(7).match(/../g),x=>parseInt(x,16));
  if(!await crypto.subtle.verify("HMAC",key,mac,body))return deny(403);
  let data;try{data=JSON.parse(new TextDecoder().decode(body));}catch{return deny(400)}
  if(data.repository?.full_name!==env.GITHUB_WATCH_REPO||!data.ref?.startsWith("refs/heads/"))return deny(403);
  const idObj=/^[0-9a-f]{64}$/i.test(env.ALERT_WORKSPACE_ID)
    ? env.WORKSPACES.idFromString(env.ALERT_WORKSPACE_ID)
    : env.WORKSPACES.idFromName(env.ALERT_WORKSPACE_ID);
  const stub=env.WORKSPACES.get(idObj);
  return stub.fetch("https://workspace/internal/push",{method:"POST",body:JSON.stringify({delivery,repo:data.repository.full_name,branch:data.ref.slice(11)})});
}

export async function notifyChanges(workspace,epoch,report,findings,digest){
  const {env,s,ctx,kv}=workspace;
  const matchesTarget=ctx.id?.toString()===env.ALERT_WORKSPACE_ID || (s.workspaceKey && s.workspaceKey===env.ALERT_WORKSPACE_ID);
  if(!env.WEBHOOK_URL||!matchesTarget||!["timer","push"].includes(s.trigger)||!(report.added||report.changed))return;
  const url=new URL(env.WEBHOOK_URL);
  if(url.protocol!=="https:"||url.username||url.password||url.port||url.hostname!==env.WEBHOOK_ALLOWED_HOST)throw Error("Alert endpoint is outside configured scope.");
  const day=new Date().toISOString().slice(0,10), last=kv.get("alert-budget")||{};
  const count=last.day===day?last.count:0;
  if(count>=4||last.digest===digest)return;
  workspace.guard(epoch);
  // Reserve before dispatch. An interrupted HTTP response has unknown delivery.
  kv.put("alert-budget",{day,count:count+1,digest});
  workspace.pendingAction=true;
  try{
    await workspace.tool(epoch,"Deliver workspace alert",async()=>{
      workspace.guard(epoch);
      const response=await fetch(url,{method:"POST",redirect:"manual",
        signal:AbortSignal.any([workspace.controller.signal,AbortSignal.timeout(6000)]),
        headers:{"Content-Type":"application/json","Idempotency-Key":s.run},
        body:JSON.stringify({run:s.run,added:report.added,changed:report.changed,estimatedUsd:s.estimatedUsd,
          findings:findings.filter(f=>["added","changed"].includes(f.change)).map(f=>({line:f.line,risk:f.risk,doi:f.doi,replacements:(f.replacements||[]).map(r=>r.doi)}))})});
      await response.body?.cancel();
      if(!response.ok)throw Error("Alert endpoint returned HTTP "+response.status);
    });
  }finally{if(workspace.current(epoch))workspace.pendingAction=false;}
}
