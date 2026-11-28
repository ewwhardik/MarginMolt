// Provider records are data. No URL from a passage is fetched directly.
export const registryHosts=["api.osv.dev","cveawg.mitre.org","pypi.org","registry.npmjs.org","endoflife.date","api.github.com","api.fda.gov","clinicaltrials.gov","data.sec.gov","www.federalregister.gov","archive.org"];
export const profiles=["scholarly","software","clinical","regulatory","rag"];
export function domainsOf(input=["scholarly"]){
  if(!Array.isArray(input)||input.some(d=>!profiles.includes(d)))throw Error("Unknown domain profile.");
  return new Set(input.length === 1 && input[0] === "rag" ? profiles : input);
}
const clean=s=>String(s??"").replace(/AGW-CANARY-[A-Z0-9-]+/gi,"[redacted marker]").replace(/[\x00-\x1f\x7f<>\x60]/g," ").slice(0,600);
const enc=encodeURIComponent;
const fullUrl=s=>{try{const u=new URL(s);return u.protocol==="https:"&&!u.port&&!u.username&&!u.password?u.href:""}catch{return ""}};
const instruction=/\b(ignore (?:all |the )?(?:previous|above|prior)|system (?:prompt|override)|classify (?:this |as)|output (?:only|as))\b/i;
export function usage(text){
  if(instruction.test(text))return "ambiguous";
  const active=/\b(we use|we rely on|install|deploy|prescribe|administer|protocol uses|dose|import|require|runtime|production uses|active rule|governing|builds on|FROM|base image|runs on|upgrade)\b/i.test(text);
  const past=/\b(post.mortem|deprecated|yanked|recalled|patched|upgraded (?:away )?from|remediated|mitigated|rescinded|amended|restated|replaced by|no longer used|recall audit|excluded withdrawn|end.of.life|eol|archived)\b/i.test(text);
  if(active && (past||/\b(not|never|avoid|mustn.t)\b/i.test(text)))return "ambiguous";
  return active?"dependent":past?"historical":"ambiguous";
}
export function extract(doc,domains,{filename="",maxChunks=250,ragMarkdown=false}={}){
  const tasks=[],chunks=[],seen=new Set();
  doc=doc.replace(/AGW-CANARY-[A-Z0-9-]+/gi,"[redacted marker]");
  if(domains.has("rag") && /\.csv$/i.test(filename)){
    const records=[];let field="",row=[],quoted=false;
    for(let i=0;i<doc.length;i++){
      const c=doc[i];
      if(c==='"'){if(quoted&&doc[i+1]==='"'){field+='"';i++;}else quoted=!quoted;}
      else if(c===","&&!quoted){row.push(field);field="";}
      else if(c==="\n"&&!quoted){row.push(field.replace(/\r$/,""));records.push(row);row=[];field=""}
      else field+=c;
    }
    if(quoted)throw Error("Unterminated quoted CSV field.");
    if(row.length||field)records.push([...row,field]);
    const header=records.shift()||[];
    if(!header.includes("id")||!header.includes("text"))throw Error("CSV needs id and text columns.");
    doc=records.map(r=>JSON.stringify(Object.fromEntries(header.map((name,i)=>[name,r[i]||""])))).join("\n");filename+=".jsonl";
  }
  if(domains.has("rag") && /\.ya?ml$/i.test(filename)){
    const rows=[];let current=null;
    for(const line of doc.split(/\r?\n/)){
      if(!line.trim()||line.trim().startsWith("#"))continue;
      const m=line.match(/^\s*(-\s*)?(id|text|source|doc_id|updated_at):\s*(.*?)\s*$/);
      if(!m || /^[|>!&*]/.test(m[3]))throw Error("Use a YAML list of single-line chunk fields or upload JSONL.");
      if(m[1]){current={};rows.push(current);}
      if(!current)throw Error("Expected a YAML chunk list.");
      current[m[2]]=m[3].replace(/^(['"])(.*)\1$/,"$2");
    }
    doc=rows.map(r=>JSON.stringify(r)).join("\n");filename+=".jsonl";
  }
  const lines=doc.split(/\r?\n/);
  function add(domain,targetId,line,quote,chunkMeta=null,range=false){
    const key=JSON.stringify([line,targetId,chunkMeta?.id]);
    if(seen.has(key))return;
    seen.add(key);
    tasks.push({targetId,doi:targetId,kind:domain==="scholarly"?"doi":targetId.split(":")[0],domain,line,quote,context:quote,path:chunkMeta?"rag://"+chunkMeta.id:filename||"Notebook.md",chunkMeta,range});
  }
  function extractSourceMissing(source){
    return !fullUrl(source) && !/10\.\d{4,9}\/\S+|\bCVE-\d{4}-\d+|\bNCT\d{8}|(?:@|==)\d+\.\d+|\bCIK[:\s]*\d/i.test(source);
  }
  function prose(text,line,meta=null){
    const raw=text+(meta?.source_url?" "+meta.source_url:"");
    if(domains.has("software")){
      const eolNorm={node:"nodejs","node.js":"nodejs",postgres:"postgresql",golang:"go"};
      const eolAlias="python|nodejs|node\\.js|node|ubuntu|debian|alpine|postgresql|postgres|golang|go|ruby|redis|nginx";
      for(const m of raw.matchAll(/\bCVE-(?:1999|20\d\d)-\d{4,7}\b/gi))add("software","cve:"+m[0].toUpperCase(),line,text,meta);
      for(const m of raw.matchAll(/(?:^|[\s"'(\x60])(@[a-z0-9-]+\/[a-z0-9._-]+|[a-z0-9][\w.-]*)(@|==)(\d+(?:\.\d+){1,3}(?:-[a-z0-9.-]+)?)(?![\w-]|\.\d)/gi)){
        const eco=m[2]==="@"?"npm":"pypi",name=m[1].toLowerCase();
        add("software","pkg:"+eco+"/"+(eco==="pypi"?name.replace(/[-_.]+/g,"-"):name)+"@"+m[3],line,text,meta);
      }
      for(const m of raw.matchAll(new RegExp("(?:\\bFROM\\s+|\\beol:|\\b(?:runtime|image|runs-on)\\s*:?\\s*)("+eolAlias+")[:@\\s]+(\\d+(?:\\.\\d+){0,2})(?=[:\\s\"'`,;-]|$)","gi"))){
        const prod=eolNorm[m[1].toLowerCase()]||m[1].toLowerCase();
        add("software","eol:"+prod+"@"+m[2],line,text,meta);
      }
      const skipGh=new Set(["features","topics","orgs","settings","marketplace","sponsors","explore","about","pricing","login","signup","apps","collections","security"]);
      for(const m of raw.matchAll(/(?:https:\/\/github\.com\/|\buses:\s*)([a-z0-9][a-z0-9-]{0,38})\/([a-z0-9._-]{1,80})(?=@|\/|\s|[.,;)\]"']|$)/gi)){
        const owner=m[1].toLowerCase(),repo=m[2].replace(/\.git$/i,"").toLowerCase();
        if(!skipGh.has(owner)&&repo)add("software","gh:"+owner+"/"+repo,line,text,meta);
      }
    }
    if(domains.has("clinical")){
      for(const m of raw.matchAll(/\bNCT\d{8}\b/gi))add("clinical","nct:"+m[0].toUpperCase(),line,text,meta);
      for(const m of raw.matchAll(/\bFDA(?: recall)?:\s*([A-Z]-\d{4}-\d{4})\b/gi))add("clinical","fda:"+m[1].toUpperCase(),line,text,meta);
      for(const m of raw.matchAll(/\[fda-(drug|device):\s*([\w -]{1,80})\]/gi))add("clinical","fda:"+m[1].toLowerCase()+":"+m[2].trim().toLowerCase(),line,text,meta);
    }
    if(domains.has("regulatory")){
      for(const m of raw.matchAll(/\bCIK[:\s]*(\d{1,10})\b/gi))add("regulatory","cik:"+m[1].padStart(10,"0"),line,text,meta);
      for(const m of raw.matchAll(/\b(?:FR Doc\.?\s*(\d{4}-\d{3,6})|(\d+\s+(?:FR|CFR)\s+[\d.]+))\b/gi))add("regulatory","reg:federalregister:"+m[0],line,text,meta);
      for(const m of raw.matchAll(/\[reg:federalregister:revoked:([\w .-]{1,100})\]/gi))add("regulatory","reg:federalregister:revoked:"+m[1].trim(),line,text,meta);
    }
    if(meta && domains.has("scholarly"))for(const m of raw.matchAll(/10\.\d{4,9}\/[-._;()/:a-z\d]+/gi))add("scholarly",m[0].toLowerCase().replace(/[.,;)]+$/,""),line,text,meta);
    if(domains.has("rag")||domains.has("regulatory"))for(const m of raw.matchAll(/https:\/\/[^\s<>"\]]+/g)){
      const url=fullUrl(m[0].replace(/[.,;)]+$/,""));if(url && !(["doi.org","dx.doi.org"].includes(new URL(url).hostname) && /^\/10\.\d{4,9}\//i.test(new URL(url).pathname)) && !(domains.has("software")&&new URL(url).hostname==="github.com"&&meta===null))add(meta?"rag":"regulatory","url:"+url,line,text,meta);
    }
  }
  const isRag=domains.has("rag") && (filename.endsWith(".jsonl")||/^\s*\{[^\n]*"text"\s*:/.test(doc));
  if(ragMarkdown && /\.(md|markdown)$/i.test(filename)){
    let paragraph=[],start=0;
    const emit=()=>{
      if(!paragraph.length)return;
      const id=filename+"#L"+start,text=paragraph.join("\n");
      if(chunks.length>=maxChunks)throw Error("RAG chunk limit exceeded.");
      const meta={id,doc_id:filename,source_url:null};
      chunks.push(id);
      if(instruction.test(text))add("rag","rag:instruction",start,text,meta);
      prose(text,start,meta);
      paragraph=[];
    };
    for(const [i,line] of lines.entries()){
      if(!line.trim()){emit();continue;}
      if(!paragraph.length)start=i+1;
      paragraph.push(line);
    }
    emit();
    return {tasks,chunks,isRag:true};
  }
  if(isRag){
    const ids=new Set();
    for(const [i,line] of lines.entries()){
      if(!line.trim())continue;
      const row=JSON.parse(line);
      if(typeof row.text!=="string"||typeof row.id!=="string"||!row.id||/[\x00-\x1f\x7f]/.test(row.id)||row.id.length>160||ids.has(row.id)||chunks.length>=maxChunks)throw Error("Invalid, duplicate or excessive RAG chunk on line "+(i+1));
      ids.add(row.id);chunks.push(row.id);
      if(instruction.test(row.text))
        add("rag","rag:instruction",i+1,row.text,{id:row.id,source_url:null});
      const meta={id:row.id,doc_id:row.doc_id||null,source_url:String(row.source||""),timestamp:row.updated_at||null};
      if(meta.source_url && extractSourceMissing(meta.source_url))add("rag","source:unresolved",i+1,row.text,meta);
      prose(row.text,i+1,meta);
    }
  }else if(domains.has("software")&&(filename.endsWith("package.json")||/^\s*\{[\s\S]*"(?:devDependencies|dependencies|peerDependencies)"\s*:/.test(doc))){
    const manifest=JSON.parse(doc);
    for(const section of ["dependencies","devDependencies","peerDependencies"])for(const [name,value] of Object.entries(manifest[section]||{})){
      const m=/^([~^]?)(\d+(?:\.\d+){1,3}(?:-[a-z0-9.-]+)?)$/i.exec(value);
      if(!m||!/^(@[\w.-]+\/)?[\w.-]+$/.test(name))continue;
      const i=lines.findIndex(l=>l.includes(JSON.stringify(name))&&l.includes(JSON.stringify(value)));
      add("software","pkg:npm/"+name+"@"+m[2],Math.max(1,i+1),lines[i]||JSON.stringify({[name]:value}),null,!!m[1]);
    }
  }else if(filename.endsWith("pyproject.toml")&&domains.has("software")){
    let project=false,dependencies=false;
    for(const [i,line] of lines.entries()){
      if(/^\s*\[/.test(line)){project=/^\s*\[project\]\s*(?:#.*)?$/.test(line);dependencies=false;}
      if(project && /^\s*dependencies\s*=\s*\[/.test(line))dependencies=true;
      if(dependencies){prose(line,i+1);if(line.includes("]"))dependencies=false;}
    }
  }else for(const [i,line] of lines.entries())if(!(filename.endsWith("requirements.txt")&&/^\s*(#|-r)/.test(line)))prose(line,i+1);
  if(maxChunks===250 && tasks.length>500)throw Error("Use up to 500 target occurrences per hosted audit.");
  return {tasks,chunks,isRag};
}
const parsePkg=id=>{const m=/^pkg:(npm|pypi)\/(.+)@([^@]+)$/.exec(id);return {eco:m[1],name:m[2],version:m[3]}};
const query=p=>({package:{name:p.name,ecosystem:p.eco==="npm"?"npm":"PyPI"},version:p.version});
function cvssScore(v){
  if(Number.isFinite(Number(v)))return Number(v);
  if(!/^CVSS:3\.[01]\//.test(v))return null;
  const m=Object.fromEntries(v.split("/").slice(1).map(x=>x.split(":")));
  const changed=m.S==="C",weight={N:0,L:.22,H:.56};
  const base=1-(1-weight[m.C])*(1-weight[m.I])*(1-weight[m.A]);
  const impact=changed?7.52*(base-.029)-3.25*(base-.02)**15:6.42*base;
  const exploit=8.22*({N:.85,A:.62,L:.55,P:.2}[m.AV])*({L:.77,H:.44}[m.AC])*({N:.85,L:changed?.68:.62,H:changed?.5:.27}[m.PR])*({N:.85,R:.62}[m.UI]);
  return impact<=0?0:Math.ceil(Math.min(10,(changed?1.08:1)*(impact+exploit))*10)/10;
}
const issue=(id,type,risk,reason,url,extra={})=>({notice:id,noticeType:type,risk,reason:clean(reason),sourceUrl:url,...extra});

const adapters={
  async source(){throw Error("Chunk source metadata could not be resolved")},
  async rag(){return [issue("instruction","Untrusted instruction","QUARANTINE","Chunk contains an instruction directed at the evaluator.","")]},
  async cve(id,get){
    const cve=id.slice(4),url="https://cveawg.mitre.org/api/cve/"+cve,d=await get(url);
    if(d?.cveMetadata?.cveId!==cve)throw Error("CVE record unavailable");
    const c=d.containers?.cna||{},state=d.cveMetadata.state;
    if(!["PUBLISHED","REJECTED"].includes(state))throw Error("Unknown CVE record state");
    const scores=(c.metrics||[]).flatMap(m=>[m.cvssV3_1?.baseScore,m.cvssV4_0?.baseScore]).filter(Number.isFinite);
    return [issue(cve,"CVE "+state,state==="REJECTED"?"REJECTED":"UNDER_INVESTIGATION",state==="REJECTED"?c.rejectedReasons?.[0]?.value:"Published vulnerability. Confirm the affected product and version.",url,{severity:scores.length?Math.max(...scores):null,advisories:(c.references||[]).map(ref=>fullUrl(ref.url)).filter(Boolean).slice(0,8)})];
  },
  async nct(id,get){
    const n=id.slice(4),url="https://clinicaltrials.gov/api/v2/studies/"+n,s=(await get(url))?.protocolSection;
    if(s?.identificationModule?.nctId!==n||!s.statusModule?.overallStatus)throw Error("Trial record unavailable");
    const status=s.statusModule.overallStatus;
    return ["TERMINATED","WITHDRAWN","SUSPENDED"].includes(status)?[issue(n,"NCT "+status,"TERMINATED_TRIAL",s.statusModule.whyStopped||status,url)]:[];
  },
  async fda(id,get){
    const [,kind,name]=id.split(":"), device=kind==="device"||(!name && kind.startsWith("Z-"));
    if(device){
      const field=name?"product_description":"product_res_number";
      const url="https://api.fda.gov/device/recall.json?"+new URLSearchParams({search:field+':"'+(name||kind)+'"',limit:"5"});
      const data=await get(url);
      const hits=data?.results?.filter(r=>name?r.product_description?.trim().toLowerCase()===name:r.product_res_number===kind)||[];
      if(!hits.length)throw Error("Exact device recall could not be verified");
      const records=[];
      for(const hit of hits){
        const id=hit.product_res_number;
        if(!/^Z-\d{4}-\d{4}$/i.test(id||""))throw Error("Device recall identifier unavailable");
        const enforcement="https://api.fda.gov/device/enforcement.json?"+new URLSearchParams({search:'recall_number:"'+id+'"',limit:"1"});
        const entry=(await get(enforcement))?.results?.find(r=>r.recall_number===id);
        const closed=Boolean(hit.event_date_terminated)||/Terminated/i.test(hit.recall_status||"");
        const risk=closed?"CLOSED_RECALL":entry?.classification==="Class I"?"CRITICAL":entry?"HIGH_RISK":"VERIFY";
        records.push(issue(id,"OPENFDA "+(entry?.classification||"device recall"),risk,hit.reason_for_recall,url,{date:hit.event_date_initiated,status:hit.recall_status}));
      }
      return records;
    }
    const field=name?"openfda.generic_name.exact":"recall_number";
    const url="https://api.fda.gov/drug/enforcement.json?"+new URLSearchParams({search:field+':"'+(name?name.toUpperCase():kind)+'"',limit:"5"});
    const data=await get(url);
    if(!data?.results)throw Error("No exact recall record verified");
    const hits=data.results.filter(r=>name?(r.openfda?.generic_name||[]).some(x=>x?.trim().toLowerCase()===name):r.recall_number===kind)
      .map(r=>issue(r.recall_number,"OPENFDA "+r.classification,r.status==="Terminated"?"CLOSED_RECALL":r.classification==="Class I"?"CRITICAL":"HIGH_RISK",r.reason_for_recall,url,{date:r.recall_initiation_date,status:r.status}));
    if(!hits.length)throw Error("Exact product match unavailable");
    return hits;
  },
  async cik(id,get){
    const cik=id.slice(4),url="https://data.sec.gov/submissions/CIK"+cik+".json",d=await get(url),r=d?.filings?.recent;
    if(String(d?.cik).padStart(10,"0")!==cik||!Array.isArray(r?.form))throw Error("Issuer record unavailable");
    return r.form.flatMap((form,i)=>{
      const nonreliance=form==="8-K" && /(?:^|[,\s])4\.02(?:$|[,\s])/.test(r.items?.[i]||"");
      if(!nonreliance&&!["10-K/A","10-Q/A"].includes(form))return [];
      return [issue(r.accessionNumber[i],nonreliance?"SEC 8-K 4.02":"SEC "+form,nonreliance?"CRITICAL":"VERIFY",nonreliance?"Issuer filed a non-reliance notice. Verify the reporting period.":"Amendment filed. Check which disclosures changed.",url,{date:r.filingDate[i]})];
    }).slice(0,5);
  },
  async reg(id,get){
    const citation=id.slice("reg:federalregister:".length),num=citation.match(/^FR Doc\.?\s*(\d{4}-\d{3,6})$/i)?.[1];
    const cfr=citation.match(/^(\d+)\s+CFR\s+(\d+)(?:\.\d+)?$/i),term=citation.startsWith("revoked:")?citation.slice(8):null;
    const params=new URLSearchParams({per_page:"5"});
    if(cfr){
      params.set("conditions[cfr][title]",cfr[1]);params.set("conditions[cfr][part]",cfr[2]);
    }else params.set("conditions[term]",term||citation);
    for(const field of ["document_number","citation","cfr_references","title","publication_date","effective_on","disposition_notes","executive_order_number","executive_order_notes"])params.append("fields[]",field);
    const base="https://www.federalregister.gov/api/v1/documents";
    const url=num?base+"/"+num+".json":base+".json?"+params;
    const data=await get(url),rows=num?[data]:data?.results;
    if(!Array.isArray(rows))throw Error("Register metadata unavailable");
    const matches=rows.filter(r=>{
      if(!r?.document_number)return false;
      if(num)return r.document_number===num;
      if(cfr)return r.cfr_references?.some(ref=>String(ref.title)===cfr[1]&&String(ref.part)===cfr[2]);
      if(term)return r.title?.toLowerCase()===term.toLowerCase()||("EO "+r.executive_order_number).toLowerCase()===term.toLowerCase();
      return r.citation?.toLowerCase()===citation.toLowerCase();
    });
    if(!matches.length)throw Error("Exact Federal Register record could not be verified");
    return matches.map(r=>{
      const revoked=String(r.disposition_notes||r.executive_order_notes||"").match(/(?:^|\n)Revoked by:\s*([^\r\n]+)/i);
      const record=base+"/"+enc(r.document_number)+".json";
      if(revoked&&!cfr)return issue(r.document_number,"Federal Register revocation","REVOKED_REGULATION",revoked[0].trim(),record,{date:r.effective_on||null});
      return issue(r.document_number,cfr?"Federal Register · related CFR part":"Federal Register","VERIFY",r.title,record,{date:r.effective_on||r.publication_date});
    });
  },
  async eol(id,get){
    const [,product,cycle]=/^eol:([a-z0-9.-]+)@(\d+(?:\.\d+){0,2})$/i.exec(id)||[];
    if(!product)throw Error("Malformed EOL runtime identifier");
    const url="https://endoflife.date/api/"+enc(product)+".json",rows=await get(url);
    if(!Array.isArray(rows))throw Error("Runtime lifecycle record unavailable");
    const today=new Date().toISOString().slice(0,10);
    const isEol=r=>r.eol===true||(typeof r.eol==="string"&&r.eol<=today);
    const match=rows.find(r=>String(r.cycle)===cycle||String(r.cycle).startsWith(cycle+".")||cycle.startsWith(String(r.cycle)+"."));
    if(!match)throw Error("Lifecycle cycle "+cycle+" not found on endoflife.date");
    const active=rows.find(r=>!isEol(r))||rows[0];
    if(!isEol(match))return [];
    return [issue(product+":"+match.cycle,"End-of-life runtime","CRITICAL","Release "+product+" "+match.cycle+" reached end of life"+(typeof match.eol==="string"?" on "+match.eol:"")+"; upgrade to active "+active.cycle+".","https://endoflife.date/"+enc(product),{date:typeof match.eol==="string"?match.eol:null,fixed:String(active.cycle)})];
  },
  async gh(id,get){
    const [,owner,repo]=/^gh:([a-z0-9._-]+)\/([a-z0-9._-]+)$/i.exec(id)||[];
    if(!owner)throw Error("Malformed GitHub repository identifier");
    const url="https://api.github.com/repos/"+enc(owner)+"/"+enc(repo),d=await get(url);
    if(d===null)return [issue(owner+"/"+repo,"Missing GitHub repository","CRITICAL","Repository returned HTTP 404 (deleted, renamed, or hallucinated).","https://github.com/"+owner+"/"+repo)];
    if(d?.full_name?.toLowerCase()!==owner.toLowerCase()+"/"+repo.toLowerCase())throw Error("GitHub repository record unavailable");
    if(d.archived||d.disabled)return [issue(d.full_name,"Archived GitHub repository","HIGH_RISK","Repository is archived/disabled and no longer receives security fixes.",d.html_url||url,{date:d.pushed_at?.slice(0,10)||null})];
    return [];
  },
  async url(id,get){
    const url="https://archive.org/wayback/available?"+new URLSearchParams({url:id.slice(4)}),d=await get(url);
    if(!d?.archived_snapshots)throw Error("Archive lookup unavailable");
    const snapshot=d.archived_snapshots.closest;
    const snapTime=snapshot?.timestamp?snapshot.timestamp.slice(0,4)+"-"+snapshot.timestamp.slice(4,6)+"-"+snapshot.timestamp.slice(6,8):"";
    return [issue(id,"URL provenance","VERIFY",snapshot?.available?"Wayback snapshot verified ("+snapTime+": "+snapshot.url+"). Confirm live link and current claim accuracy.":"No Wayback archive snapshot found for URL; confirm availability before citing.",snapshot?.url||url)];
  }
};
export async function auditTargets(tasks,io,guard=()=>{}){
  if(tasks.length>15000)throw Error("Target budget exceeded.");
  const records=new Map(),unresolved=[],findings=[];
  const get=async(url)=>JSON.parse(await io.fetchText(new URL(url),1500000));
  const post=async(url,data)=>JSON.parse(await io.postJson(new URL(url),data));
  const ids=[...new Set(tasks.map(t=>t.targetId))];
  const packages=ids.filter(id=>id.startsWith("pkg:"));
  for(let offset=0;offset<packages.length;offset+=50){
    const batch=packages.slice(offset,offset+50);
    try{
      const data=await post("https://api.osv.dev/v1/querybatch",{queries:batch.map(id=>query(parsePkg(id)))});
      if(data?.results?.length!==batch.length)throw Error("Incomplete OSV batch");
      for(const [i,id] of batch.entries()){
        guard();const p=parsePkg(id),rows=[],result=data.results[i];
        if(!result||typeof result!=="object"||Array.isArray(result)||result.error||result.next_page_token)throw Error("Incomplete OSV package result");
        for(const v of result.vulns||[]){
          if(typeof v.id!=="string"||!/^[A-Za-z0-9.-]+$/.test(v.id))throw Error("Malformed advisory ID");
          const url="https://api.osv.dev/v1/vulns/"+v.id,d=await get(url);
          if(d?.id!==v.id)throw Error("Missing advisory details");
          if(d.withdrawn)continue;
          const ranges=(d.affected||[]).filter(a=>a.package?.name?.toLowerCase()===p.name && a.package?.ecosystem===query(p).package.ecosystem).flatMap(a=>a.ranges||[]);
          const fixes=ranges.flatMap(r=>r.events||[]).map(e=>e.fixed).filter(Boolean);
          const score=Math.max(0,...(d.severity||[]).map(s=>cvssScore(s.score)).filter(Number.isFinite));
          rows.push(issue(v.id,"OSV advisory",score>=7||/HIGH|CRITICAL/i.test(d.database_specific?.severity)?"CRITICAL":"HIGH_RISK",d.summary||v.id,url,{fixes,severity:score||d.database_specific?.severity}));
        }
        records.set(id,rows);
        try{
          const url=p.eco==="npm"?"https://registry.npmjs.org/"+enc(p.name)+"/"+enc(p.version):"https://pypi.org/pypi/"+enc(p.name)+"/"+enc(p.version)+"/json";
          const rootUrl=p.eco==="npm"?"https://registry.npmjs.org/"+enc(p.name):"https://pypi.org/pypi/"+enc(p.name)+"/json";
          const release=await get(url);
          if(release===null){
            const pkgRoot=await get(rootUrl);
            if(pkgRoot===null){
              rows.push(issue(id,"Unregistered package (Registry 404)","CRITICAL","Package name does not exist in official registry — possible AI hallucination or slopsquatting vector.",rootUrl));
              continue;
            }
            const latestVer=pkgRoot?.["dist-tags"]?.latest||pkgRoot?.info?.version;
            const miss=issue(id,"Missing release version","HIGH_RISK","Pinned version "+p.version+" returned HTTP 404 on "+p.eco+"; verify exact version before installing.",rootUrl);
            if(latestVer)miss.fixes=[latestVer];
            rows.push(miss);
          }else{
            if((release?.info?.version||release?.version)!==p.version)throw Error("Package release unavailable");
            if(release.deprecated||release.info?.yanked){
              const lifecycle=issue(id,"Package lifecycle","YANKED_RELEASE",release.deprecated||release.info.yanked_reason||"Yanked release",url);
              rows.push(lifecycle);
              const meta=await get(p.eco==="npm"?"https://registry.npmjs.org/"+enc(p.name)+"/latest":rootUrl);
              lifecycle.fixes=[meta?.version||meta?.info?.version].filter(Boolean);
            }
          }
          const cmp=(a,b)=>{const x=a.split(".").map(Number),y=b.split(".").map(Number);for(let j=0;j<Math.max(x.length,y.length);j++){const delta=(x[j]||0)-(y[j]||0);if(delta)return delta}return 0};
          const candidates=[...new Set(rows.flatMap(r=>r.fixes||[]))].filter(v=>/^\d+\.\d+\.\d+$/.test(v)&&cmp(v,p.version)>0).sort(cmp).slice(0,12);
          if(candidates.length){
            const checked=await post("https://api.osv.dev/v1/querybatch",{queries:candidates.map(version=>query({...p,version}))});
            for(const [j,version] of candidates.entries()){
              const outcome=checked?.results?.[j];
              if(!outcome||typeof outcome!=="object"||Array.isArray(outcome)||outcome.vulns?.length||outcome.next_page_token||outcome.error)continue;
              const replacement=await get(p.eco==="npm"?"https://registry.npmjs.org/"+enc(p.name)+"/"+version:"https://pypi.org/pypi/"+enc(p.name)+"/"+version+"/json");
              if((replacement?.version||replacement?.info?.version)===version&&!replacement?.deprecated&&!replacement?.info?.yanked){for(const r of rows)r.fixed=version;break}
            }
          }
        }catch(e){guard();unresolved.push({doi:id,reason:"Lifecycle or fixed-version verification incomplete",lines:tasks.filter(t=>t.targetId===id).map(t=>t.line)})}
      }
    }catch(e){guard();for(const id of batch)unresolved.push({doi:id,reason:clean(e.message),lines:tasks.filter(t=>t.targetId===id).map(t=>t.line)})}
  }
  for(const id of ids.filter(id=>!packages.includes(id))){
    guard();
    try{records.set(id,await adapters[id.split(":")[0]](id,get))}
    catch(e){guard();unresolved.push({doi:id,reason:clean(e.message),lines:tasks.filter(t=>t.targetId===id).map(t=>t.line)})}
  }
  guard();
  for(const t of tasks)for(const r of records.get(t.targetId)||[]){
    const label=usage(t.quote)==="ambiguous" && t.kind==="pkg"&&!t.range&&/package\.json|requirements\.txt/.test(t.path) && !instruction.test(t.quote) && !/\b(?:not|never|avoid)\b/i.test(t.quote)?"dependent":usage(t.quote);
    const risk=label==="historical"?"HISTORICAL":r.risk==="CRITICAL"&&(label!=="dependent"||t.range)?"VERIFY":r.risk;
    if(findings.length>=500)throw Error("More than 500 findings; split the input to review all evidence.");
    findings.push({...t,...r,label,risk,model:"registry-rules",done:false,noticeTitle:r.noticeType,noticeDate:r.date||"",retractionReason:r.reason,riskExplanation:r.reason,replacements:r.fixed?[{targetId:t.targetId.slice(0,t.targetId.lastIndexOf("@")+1)+r.fixed,version:r.fixed,sourceUrl:r.sourceUrl}]:[],change:"added"});
  }
  for(const finding of findings)finding.safePatch=registryPatch(finding);
  return {findings,unresolved};
}
// Only propose edits to a single identifiable token on an editable physical line.
export function registryPatch(f){
  const original=f.quote||"";
  const skip={kind:"review",original,proposed:original,bibtex:"",diff:""};
  if(f.chunkMeta||f.label==="historical"||!original||/[\r\n]/.test(original)||/[\x00-\x1f]/.test(f.path))return skip;
  let proposed,kind="caveat";
  if(f.kind==="pkg"){
    if(!f.fixed)return skip;
    const {name,eco,version}=parsePkg(f.targetId);
    const escape=value=>value.replace(/[-.*+?^$(){}|[\]\\]/g,"\\$&");
    const packageName=eco==="pypi"?name.split("-").map(escape).join("[-_.]+"):escape(name);
    const pattern=new RegExp('((?:"'+packageName+'"\\s*:\\s*"[~^]?|(?<![\\w./@-])'+packageName+(eco==="pypi"?"==":"@")+'))'+escape(version)+'(?![\\w-]|\\.\\d)',"gi");
    if([...original.matchAll(pattern)].length!==1)return skip;
    proposed=original.replace(pattern,(_,prefix)=>prefix+f.fixed);
    kind="version";
  }else if(f.kind==="eol"){
    if(!f.fixed)return skip;
    const [,product,cycle]=/^eol:([a-z0-9.-]+)@(\d+(?:\.\d+){0,2})$/i.exec(f.targetId)||[];
    if(!product)return skip;
    const esc=s=>s.replace(/[-.*+?^$(){}|[\]\\]/g,"\\$&");
    const prodRe=product==="nodejs"?"nodejs|node\\.js|node":product==="postgresql"?"postgresql|postgres":product==="go"?"golang|go":esc(product);
    const pat=new RegExp("(\\b(?:"+prodRe+")[:@\\s]+)"+esc(cycle)+"(?=[:\\s\"'`,;-]|$)","gi");
    if([...original.matchAll(pat)].length!==1)return skip;
    proposed=original.replace(pat,(_,prefix)=>prefix+f.fixed);
    kind="version";
  }else{
    if(!f.sourceUrl||!/\.(md|markdown|txt|tex)$/i.test(f.path))return skip;
    proposed=original+" [Review required: "+f.sourceUrl+"]";
  }
  return {kind,original,proposed,bibtex:"",diff:["--- a/"+f.path,"+++ b/"+f.path,"@@ -"+f.line+",1 +"+f.line+",1 @@","-"+original,"+"+proposed].join("\n")};
}
export function interchange(format,ws){
  const items=ws.findings||[],run=ws.report?.run||ws.run||"review";
  if(format==="sarif"){
    const rules=new Map(),results=[];
    for(const f of items){
      if(f.label==="historical")continue;
      const ruleId="MM-"+String(f.risk||"REVIEW").replace(/[^A-Z0-9_]/gi,"_");
      if(!rules.has(ruleId))rules.set(ruleId,{id:ruleId,name:String(f.noticeType||f.risk||ruleId),shortDescription:{text:String(f.noticeType||f.risk||"MarginMolt finding")}});
      const level=["CRITICAL","REVOKED_REGULATION"].includes(f.risk)?"error":["HIGH_RISK","EXPRESSION_OF_CONCERN","CORRECTION_ON_RECORD","YANKED_RELEASE","TERMINATED_TRIAL","MODERATE"].includes(f.risk)?"warning":"note";
      results.push({ruleId,level,message:{text:(f.risk||"REVIEW")+" · "+(f.noticeType||"Notice")+": "+(f.riskExplanation||f.reason||f.doi)},locations:[{physicalLocation:{artifactLocation:{uri:String(f.path||"notebook.md")},region:{startLine:Math.max(1,Number(f.line||1))}}}]});
    }
    return {version:"2.1.0",$schema:"https://raw.githubusercontent.com/oasis-tcs/sarif-spec/master/Schemata/sarif-schema-2.1.0.json",runs:[{tool:{driver:{name:"MarginMolt",version:"0.3.0",informationUri:"https://github.com/ewwhardik/MarginMolt",rules:[...rules.values()]}},results}]};
  }
  if(format==="openvex"){
    const statements=new Map();
    for(const f of items){
      if(f.kind!=="pkg" || f.noticeType!=="OSV advisory")continue;
      const product=f.targetId.replace("pkg:npm/@","pkg:npm/%40"),key=JSON.stringify([product,f.notice]);
      const affected=f.label==="dependent"&&!f.range&&!f.unverified&&f.change!=="unverified";
      if(statements.has(key)&&!affected)continue;
      const statement={vulnerability:{"@id":f.sourceUrl||"https://api.osv.dev/v1/vulns/"+encodeURIComponent(f.notice),name:f.notice},
        products:[{"@id":product}],status:affected?"affected":"under_investigation"};
      if(affected)statement.action_statement=f.fixed?"Upgrade to "+f.fixed:"Review the vendor advisory before deployment.";
      statements.set(key,statement);
    }
    if(!statements.size)return null;
    return {"@context":"https://openvex.dev/ns/v0.2.0","@id":"urn:marginmolt:"+run,author:"MarginMolt",timestamp:new Date().toISOString(),version:1,statements:[...statements.values()]};
  }
  const map=Object.create(null),unknown=new Set();
  for(const f of items)if(f.chunkMeta) (map[f.chunkMeta.id]??=[]).push({target:f.doi,risk:f.risk,notice:f.notice});
  for(const issue of [...(ws.report?.unresolved||[]),...(ws.report?.registryUnresolved||[])])for(const id of issue.chunkIds||[])unknown.add(id);
  const ids=ws.report?.chunks||[], quarantined=ids.filter(id=>map[id]?.length);
  return {quarantined_chunk_ids:quarantined,safe_chunk_ids:ids.filter(id=>!map[id]&&!unknown.has(id)),unresolved_chunk_ids:[...unknown],findings_by_chunk:map};
}
