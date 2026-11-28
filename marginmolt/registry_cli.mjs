// JSON-lines bridge. Python owns all network access and cancellation.
import {createInterface} from "node:readline";
import {extract,domainsOf,auditTargets,interchange} from "./registry.mjs";
const input=createInterface({input:process.stdin,crlfDelay:Infinity})[Symbol.asyncIterator]();
const read=async()=>JSON.parse((await input.next()).value);
const job=await read();
async function request(method,url,payload){
  console.log(JSON.stringify({method,url:String(url),payload}));
  const result=await read();if(result.error)throw Error(result.error);
  return JSON.stringify(result.body);
}
if(job.format){
  console.log(JSON.stringify({result:interchange(job.format,job.workspace)}));
}else{
  const domains=domainsOf(job.domains);
  const chunks=[],tasks=[];
  for(const doc of job.documents){
    const corpus=extract(doc.text,domains,{filename:doc.filename,maxChunks:5000-chunks.length,ragMarkdown:job.domains.length===1 && job.domains[0]==="rag"});
    chunks.push(...corpus.chunks);tasks.push(...corpus.tasks);
  }
  if(new Set(chunks).size!==chunks.length)throw Error("Duplicate chunk ID across documents.");
  const extras=tasks.filter(t=>t.domain!=="scholarly");
  const result=await auditTargets(extras,{fetchText:u=>request("GET",u),postJson:(u,p)=>request("POST",u,p)});
  for(const issue of result.unresolved)issue.chunkIds=extras.filter(t=>t.chunkMeta&&t.doi===issue.doi).map(t=>t.chunkMeta.id);
  console.log(JSON.stringify({result:{...result,chunks,scholarly:tasks.filter(t=>t.domain==="scholarly")}}));
}
process.exitCode=0;
input.return?.();process.stdin.destroy();
