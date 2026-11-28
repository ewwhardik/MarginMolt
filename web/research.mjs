import {EvidenceError, verifiedNotices} from "./references.mjs";

const hosts = new Set(["api.openalex.org","api.semanticscholar.org","www.ebi.ac.uk","api.datacite.org","raw.githubusercontent.com","api.keenable.ai"]);
const validDoi=id=>/^10\.\d{4,9}\/[\w./;():-]+$/i.test(id);
const STOPWORDS=new Set(["study","paper","using","based","effect","effects","analysis","evidence","experiment"]);
export async function boundedText(response, limit) {
  const reader=response.body?.getReader();
  if(!reader)throw new EvidenceError("Source returned an empty body.");
  const decoder=new TextDecoder();
  let bytes=0, text="";
  try {
    for(;;){
      const part=await reader.read();
      if(part.done)break;
      bytes+=part.value.length;
      if(bytes>limit){await reader.cancel();throw new EvidenceError("Source exceeded the response budget.");}
      text+=decoder.decode(part.value,{stream:true});
    }
    return text+decoder.decode();
  } finally {reader.releaseLock();}
}
export function researchTools(workspace,epoch,read){
  const shards=new Map(), cache=new Map();
  let remaining=22;
  async function fetchText(url,limit=320000){
    const target=new URL(url.toString());
    if(target.hostname==="api.openalex.org" && workspace.env.OPENALEX_MAILTO && !target.searchParams.has("mailto"))target.searchParams.set("mailto",workspace.env.OPENALEX_MAILTO);
    const key=target.toString();
    if(cache.has(key))return cache.get(key);
    workspace.guard(epoch);
    if(target.protocol!=="https:"||target.port||target.username||target.password||!hosts.has(target.hostname))throw Error("Invalid research destination.");
    if(--remaining<0)throw new EvidenceError("Research call budget exhausted.");
    const text=await workspace.tool(epoch,"Read "+target.hostname,async()=>{
      const headers=typeof window==="undefined"?{"User-Agent":"MarginMolt/1.0 (https://github.com/ewwhardik/MarginMolt)"}:{};
      if(target.hostname==="api.semanticscholar.org" && workspace.env.SEMANTIC_SCHOLAR_API_KEY)headers["x-api-key"]=workspace.env.SEMANTIC_SCHOLAR_API_KEY;
      const sig=typeof AbortSignal.any==="function"?AbortSignal.any([workspace.controller.signal,AbortSignal.timeout(9000)]):workspace.controller.signal;
      const response=await fetch(target,{headers,redirect:"manual",signal:sig});
      if(response.status===404)return null;
      if(!response.ok)throw new EvidenceError("Research provider returned HTTP "+response.status);
      return boundedText(response,limit);
    });
    cache.set(key,text);return text;
  }
  async function postJson(url,payload,extraHeaders={}){
    const target=new URL(url.toString());
    const key="POST:"+target.toString()+":"+JSON.stringify(payload);
    if(cache.has(key))return cache.get(key);
    workspace.guard(epoch);
    if(target.protocol!=="https:"||target.port||target.username||target.password||!hosts.has(target.hostname))throw Error("Invalid research destination.");
    if(--remaining<0)throw new EvidenceError("Research call budget exhausted.");
    const text=await workspace.tool(epoch,"Search "+target.hostname,async()=>{
      const base=typeof window==="undefined"?{"User-Agent":"MarginMolt/1.0 (https://github.com/ewwhardik/MarginMolt)"}:{};
      const headers={...base,"Content-Type":"application/json",...extraHeaders};
      const sig=typeof AbortSignal.any==="function"?AbortSignal.any([workspace.controller.signal,AbortSignal.timeout(9000)]):workspace.controller.signal;
      const response=await fetch(target,{method:"POST",headers,redirect:"manual",signal:sig,body:JSON.stringify(payload)});
      if(response.status===404)return null;
      if(!response.ok)throw new EvidenceError("Research provider returned HTTP "+response.status);
      return boundedText(response,320000);
    });
    cache.set(key,text);return text;
  }
  async function lookup(doi){
    if(!workspace.env.INDEX)return [];
    const hash=new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(doi)));
    workspace.guard(epoch);
    const key=(hash[0]>>4).toString(16);
    if(!shards.has(key)){
      const response=await workspace.env.INDEX.fetch("https://index.internal/"+key+".bin");
      if(!response.ok)throw Error("Integrity index shard unavailable.");
      const data=new Response(response.body.pipeThrough(new DecompressionStream("gzip")));
      shards.set(key,JSON.parse(await boundedText(data,4000000)));
    }
    workspace.guard(epoch);
    return shards.get(key)[doi]||[];
  }
  async function contexts(parent,target){
    const url=new URL("https://api.semanticscholar.org/graph/v1/paper/DOI:"+encodeURIComponent(parent)+"/references");
    url.search=new URLSearchParams({fields:"externalIds,contexts,intents",limit:"100"});
    const payload=JSON.parse(await fetchText(url));
    const edge=payload?.data?.find(r=>r.citedPaper?.externalIds?.DOI?.toLowerCase()===target);
    return (edge?.contexts||[]).filter(s=>typeof s==="string" && s.length<=1800).slice(0,3);
  }
  async function replacements(doi,paper){
    const title=String(paper?.title?.[0]||"").slice(0,220);
    if(!title)return [];
    const terms=t=>new Set((String(t).toLowerCase().match(/[a-z]{5,}/g)||[]).filter(w=>!STOPWORDS.has(w)));
    const topic=terms(title);
    const candidates=[];
    try{
      const url=new URL("https://api.openalex.org/works");
      url.search=new URLSearchParams({search:title,filter:"is_retracted:false,type:article",per_page:"10",select:"doi,display_name,publication_year,cited_by_count,type,primary_location,is_retracted"});
      const raw=await fetchText(url);
      const data=raw?JSON.parse(raw):null;
      for(const item of data?.results||[]){
        const id=String(item.doi||"").replace(/^https:\/\/doi\.org\//i,"").toLowerCase();
        if(!validDoi(id)||id===doi||item.is_retracted!==false||item.primary_location?.source?.type!=="journal")continue;
        candidates.push({id,title:item.display_name||"",year:item.publication_year,citations:item.cited_by_count||0});
      }
    }catch(err){if(!(err instanceof EvidenceError))throw err;}
    if(!candidates.length){
      try{
        const s2=new URL("https://api.semanticscholar.org/graph/v1/paper/search");
        s2.search=new URLSearchParams({query:title,limit:"8",fields:"externalIds,title,year,citationCount"});
        const raw=await fetchText(s2);
        const data=raw?JSON.parse(raw):null;
        for(const item of data?.data||[]){
          const id=String(item?.externalIds?.DOI||"").toLowerCase();
          if(!validDoi(id)||id===doi)continue;
          candidates.push({id,title:item.title||"",year:item.year,citations:item.citationCount||0});
        }
      }catch(err){if(!(err instanceof EvidenceError))throw err;}
    }
    if(!candidates.length){
      try{
        const hasKey=Boolean(workspace.env.KEENABLE_API_KEY);
        const kurl=hasKey?"https://api.keenable.ai/v1/search":"https://api.keenable.ai/v1/search/public";
        const khdr=hasKey?{"X-API-Key":workspace.env.KEENABLE_API_KEY}:{"X-Keenable-Title":"MarginMolt"};
        const raw=await postJson(kurl,{query:'"'+title.slice(0,140)+'" replication OR follow-up doi.org',max_results:6,disable_cards:true},khdr);
        const data=raw?JSON.parse(raw):null;
        for(const item of data?.results||[]){
          const blob=String(item?.url||"")+" "+String(item?.snippet||"");
          const match=blob.match(/10\.\d{4,9}\/[-._;()/:A-Z0-9]+/i);
          const id=match?match[0].replace(/[.,;)]+$/,"").toLowerCase():"";
          if(!validDoi(id)||id===doi)continue;
          candidates.push({id,title:item?.title||id,year:null,citations:0});
        }
      }catch(err){if(!(err instanceof EvidenceError))throw err;}
    }
    const ranked=[];
    for(const item of candidates){
      const overlap=[...terms(item.title)].filter(word=>topic.has(word));
      if(overlap.length<2)continue;
      const bonus=/replicat|systematic review|meta.analysis|follow.up/i.test(item.title)?20:0;
      ranked.push({score:bonus+overlap.length*3+(item.citations>=5?1:0),overlap,...item});
    }
    ranked.sort((a,b)=>b.score-a.score||b.citations-a.citations);
    const result=[];
    for(const item of ranked){
      if(workspace.env.INDEX && (await lookup(item.id)).length)continue;
      try{
        const current=await read(item.id);
        if(!current || (await verifiedNotices(item.id,current,read)).length)continue;
      }catch(err){if(err instanceof EvidenceError)continue;throw err;}
      result.push({doi:item.id,title:item.title,year:item.year,citations:item.citations,note:"Follow-up or topic-matched study sharing: "+item.overlap.slice(0,4).join(", ")+". Verify its findings before substituting it."});
      if(result.length===3)break;
    }
    return result;
  }
  async function resolve(id){
    if(id.startsWith("pmid:")){
      const url=new URL("https://www.ebi.ac.uk/europepmc/webservices/rest/search");
      url.search=new URLSearchParams({query:"EXT_ID:"+id.slice(5)+" AND SRC:MED",format:"json"});
      const rows=JSON.parse(await fetchText(url))?.resultList?.result||[];
      return rows.filter(r=>String(r.id)===id.slice(5)&&r.source==="MED").map(r=>String(r.doi||"").toLowerCase()).filter(validDoi);
    }
    const doi="10.48550/arxiv."+id.slice(6);
    const data=JSON.parse(await fetchText(new URL("https://api.datacite.org/dois/"+encodeURIComponent(doi))));
    const related=data?.data?.attributes?.relatedIdentifiers||[];
    return [doi,...related.filter(r=>["IsPublishedIn","IsVersionOf","IsPreprintOf"].includes(r.relationType)&&r.relatedIdentifierType==="DOI").map(r=>String(r.relatedIdentifier).toLowerCase()).filter(validDoi)].slice(0,3);
  }
  return {hasIndex:Boolean(workspace.env.INDEX),lookup,fetchText,contexts,replacements,resolve};
}

export function diagnosis(type,reason,label,passage){
  if(type==="reinstatement")return ["REINSTATED","A verified later notice records reinstatement."];
  if(type==="expression-of-concern")return ["EXPRESSION_OF_CONCERN","An editorial concern is on record. Review the notice before relying on this passage."];
  if(label==="historical")return ["HISTORICAL","The passage documents the editorial record."];
  if(type==="retraction" && label==="dependent" && /fabricat|falsif|manipulation of results|error in (data|results)/i.test(reason) && /data|result|finding|effect|estimate|measur/i.test(passage))
    return ["CRITICAL","The passage relies on empirical evidence and the recorded reason concerns the data or results."];
  return ["MODERATE","Compare the cited use with the scope of the editorial notice."];
}
