import {domainsOf, extract, auditTargets, usage, registryHosts} from "../marginmolt/registry.mjs";
import {EvidenceError, verifiedNotices} from "./references.mjs";

const hosts = new Set([...registryHosts,"api.openalex.org","api.semanticscholar.org","www.ebi.ac.uk","api.datacite.org","raw.githubusercontent.com","api.keenable.ai","api.crossref.org"]);
const validDoi=id=>/^10\.\d{4,9}\/[\w./;():-]+$/i.test(id);
const doiRe=/10\.\d{4,9}\/[-._;()/:A-Z0-9]+/ig;
const STOPWORDS=new Set(["study","paper","using","based","effect","effects","analysis","evidence","toward","towards","between","through","after","before","about","their","these","those","other","which","where","under","among","across","results","findings","research","article"]);
export function stemTerms(text){
  const out=new Set();
  for(const word of String(text||"").toLowerCase().match(/[a-z]{4,}/g)||[]){
    if(STOPWORDS.has(word))continue;
    const stem=word.replace(/(?:ations?|ingly|edly|ies|ied|ing|ers|ly|ed|es|s)$/,"");
    out.add(stem.length>=4?stem:word);
  }
  return out;
}
function cleanDoi(raw){
  let id=String(raw||"").replace(/^https:\/\/doi\.org\//i,"").toLowerCase().replace(/[.,;:]+$/,"");
  while(id.endsWith(")") && id.split(")").length>id.split("(").length)id=id.slice(0,-1);
  return id;
}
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
  let remaining=36;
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
      if(target.hostname==="data.sec.gov" && typeof window==="undefined")headers["User-Agent"]="MarginMolt/1.0 ("+(workspace.env.SEC_CONTACT||"audit@marginmolt.dev")+")";
      if(target.hostname==="api.semanticscholar.org" && workspace.env.SEMANTIC_SCHOLAR_API_KEY)headers["x-api-key"]=workspace.env.SEMANTIC_SCHOLAR_API_KEY;
      const sig=typeof AbortSignal.any==="function"?AbortSignal.any([workspace.controller.signal,AbortSignal.timeout(9000)]):workspace.controller.signal;
      let response;
      try{response=await fetch(target,{headers,redirect:"manual",signal:sig});}
      catch(err){
        if(typeof window!=="undefined" && target.hostname==="data.sec.gov")throw new EvidenceError("SEC EDGAR requires server or CLI execution (browser cannot set SEC User-Agent header).");
        throw err;
      }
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
  async function contexts(parent,target,parentPaper,targetPaper){
    let found=[];
    try{
      const url=new URL("https://api.semanticscholar.org/graph/v1/paper/DOI:"+encodeURIComponent(parent)+"/references");
      url.search=new URLSearchParams({fields:"externalIds,contexts,intents",limit:"100"});
      const payload=JSON.parse(await fetchText(url));
      const edge=payload?.data?.find(r=>r.citedPaper?.externalIds?.DOI?.toLowerCase()===target);
      found=(edge?.contexts||[]).filter(s=>typeof s==="string" && s.length<=1800).slice(0,3);
    }catch(err){if(!(err instanceof EvidenceError))throw err;}
    if(found.length)return found;
    try{
      const hasKey=Boolean(workspace.env.KEENABLE_API_KEY);
      const kurl=hasKey?"https://api.keenable.ai/v1/search":"https://api.keenable.ai/v1/search/public";
      const khdr=hasKey?{"X-API-Key":workspace.env.KEENABLE_API_KEY}:{"X-Keenable-Title":"MarginMolt"};
      const pTitle=String(parentPaper?.title?.[0]||"").slice(0,90);
      const tAuthor=String(targetPaper?.author?.[0]?.family||"");
      const tTerms=stemTerms(String(targetPaper?.title?.[0]||""));
      const query=(tAuthor?[pTitle,'"'+tAuthor+'"',target]:[pTitle,parent,target]).filter(Boolean).join(" ").trim();
      const raw=await postJson(kurl,{query,max_results:5,disable_cards:true},khdr);
      const data=raw?JSON.parse(raw):null;
      for(const row of data?.results||[]){
        const snippet=String(row?.snippet||"").replace(/\s+/g," ").trim();
        if(!snippet || snippet.length>1800)continue;
        const low=snippet.toLowerCase();
        if(!(low.includes(target)||(tAuthor&&low.includes(tAuthor.toLowerCase())&&/retract|irregular|cite|replicat|previous|follow/i.test(low))))continue;
        found.push(snippet);
        if(found.length>=2)break;
      }
    }catch(err){if(!(err instanceof EvidenceError))throw err;}
    return found;
  }
  async function replacements(doi,paper){
    const title=String(paper?.title?.[0]||"").slice(0,220);
    if(!title)return [];
    const topic=stemTerms(title);
    const rawWords=(title.toLowerCase().match(/[a-z]{5,}/g)||[]).filter(w=>!STOPWORDS.has(w));
    const seen=new Set([doi,...(Array.isArray(paper?.["updated-by"])?paper["updated-by"].map(x=>String(x?.DOI||"").toLowerCase()).filter(Boolean):[])]);
    const candidates=[];
    const pushCand=(cid,name,year,citations,fromCites=false,fromKeenable=false,extraText="")=>{
      const id=cleanDoi(cid);
      if(!validDoi(id)||seen.has(id))return;
      seen.add(id);
      candidates.push({id,title:name||id,year:year??null,citations:citations||0,fromCites,fromKeenable,extraText});
    };

    try{
      const wurl=new URL("https://api.openalex.org/works/https://doi.org/"+encodeURIComponent(doi));
      wurl.search=new URLSearchParams({select:"id,related_works"});
      const wraw=await fetchText(wurl);
      const wdata=wraw?JSON.parse(wraw):null;
      const wid=String(wdata?.id||"").split("/").pop();
      if(wid && /^W\d+$/.test(wid)){
        const curl=new URL("https://api.openalex.org/works");
        curl.search=new URLSearchParams({filter:`cites:${wid},is_retracted:false,type:article`,sort:"cited_by_count:desc",per_page:"8",select:"doi,display_name,publication_year,cited_by_count,is_retracted,primary_location,abstract_inverted_index"});
        const craw=await fetchText(curl);
        const cdata=craw?JSON.parse(craw):null;
        for(const item of cdata?.results||[]){
          const srcType=item.primary_location?.source?.type;
          if(item.is_retracted!==false||(srcType&&srcType!=="journal"))continue;
          const idx=item.abstract_inverted_index&&typeof item.abstract_inverted_index==="object"?Object.keys(item.abstract_inverted_index).join(" "):"";
          pushCand(item.doi,item.display_name||"",item.publication_year,item.cited_by_count,true,false,idx);
        }
      }
    }catch(err){if(!(err instanceof EvidenceError))throw err;}

    try{
      const url=new URL("https://api.openalex.org/works");
      url.search=new URLSearchParams({search:title,filter:"is_retracted:false,type:article",per_page:"10",select:"doi,display_name,publication_year,cited_by_count,type,primary_location,is_retracted"});
      const raw=await fetchText(url);
      const data=raw?JSON.parse(raw):null;
      for(const item of data?.results||[]){
        const srcType=item.primary_location?.source?.type;
        if(item.is_retracted!==false||(srcType&&srcType!=="journal"))continue;
        pushCand(item.doi,item.display_name||"",item.publication_year,item.cited_by_count);
      }
    }catch(err){if(!(err instanceof EvidenceError))throw err;}

    const rankCandidates=()=>{
      const out=[];
      for(const item of candidates){
        const candTerms=stemTerms(item.title+" "+item.extraText);
        const overlap=[...candTerms].filter(word=>topic.has(word));
        const strongCiteMatch=item.fromCites && item.citations>=50 && /replicat|irregular|reproduc|retract|follow/i.test(item.title+" "+item.extraText);
        if(!strongCiteMatch && overlap.length<(item.fromCites||item.fromKeenable?1:2))continue;
        const bonus=(/replicat|systematic review|meta.analysis|follow.up|irregular|reproduc/i.test(item.title)?20:0)+(item.fromCites?12:0)+(item.citations>=20?10:item.citations>=5?6:0);
        out.push({score:bonus+overlap.length*3,overlap,...item});
      }
      out.sort((a,b)=>b.score-a.score||b.citations-a.citations);
      return out;
    };

    const result=[], seenOut=new Set();
    const collectVerified=async()=>{
      const ranked=rankCandidates();
      for(const item of ranked){
        if(seenOut.has(item.id))continue;
        if(workspace.env.INDEX && (await lookup(item.id)).length)continue;
        let current;
        try{
          current=await read(item.id);
          if(!current || (await verifiedNotices(item.id,current,read)).length)continue;
        }catch(err){if(err instanceof EvidenceError)continue;throw err;}
        if(Array.isArray(current?.["update-to"])&&current["update-to"].some(u=>u?.type))continue;
        const outTitle=String(current?.title?.[0]||"").trim()||item.title;
        if(/^(?:retraction|erratum|corrigendum|expression of concern|withdrawn|science retracts)\b/i.test(outTitle))continue;
        const titleOverlap=[...stemTerms(outTitle)].filter(w=>topic.has(w));
        if(!titleOverlap.length && !/replicat|reproduc|irregular|reanaly|follow.up/i.test(outTitle))continue;
        seenOut.add(item.id);
        const year=item.year||current?.published?.["date-parts"]?.[0]?.[0]||null;
        const citations=item.citations||Number(current?.["is-referenced-by-count"]||0);
        const usedTerms=titleOverlap.length?titleOverlap:item.overlap;
        const why=usedTerms.length?usedTerms.slice(0,4).join(", "):"cites target work";
        result.push({doi:item.id,title:outTitle,year,citations,note:"Follow-up or topic-matched study ("+why+"). Verify its findings before substituting it."});
        if(result.length===3)return true;
      }
      return result.length>0;
    };

    if(await collectVerified())return result;
    try{
      const s2=new URL("https://api.semanticscholar.org/graph/v1/paper/search");
      s2.search=new URLSearchParams({query:title,limit:"8",fields:"externalIds,title,year,citationCount"});
      const raw=await fetchText(s2);
      const data=raw?JSON.parse(raw):null;
      for(const item of data?.data||[]){
        pushCand(item?.externalIds?.DOI||"",item.title||"",item.year,item.citationCount);
      }
    }catch(err){if(!(err instanceof EvidenceError))throw err;}
    if(await collectVerified())return result;

    try{
      const hasKey=Boolean(workspace.env.KEENABLE_API_KEY);
      const kurl=hasKey?"https://api.keenable.ai/v1/search":"https://api.keenable.ai/v1/search/public";
      const khdr=hasKey?{"X-API-Key":workspace.env.KEENABLE_API_KEY}:{"X-Keenable-Title":"MarginMolt"};
      const q=rawWords.length?rawWords.slice(0,6).join(" ")+" replication OR follow-up doi.org":title.slice(0,140)+" replication OR follow-up doi.org";
      const raw=await postJson(kurl,{query:q,max_results:6,disable_cards:true},khdr);
      const data=raw?JSON.parse(raw):null;
      for(const item of data?.results||[]){
        const blob=String(item?.url||"")+" "+String(item?.snippet||"");
        for(const m of blob.matchAll(doiRe)){
          pushCand(m[0],item?.title||"",null,0,false,true,item?.snippet||"");
        }
      }
    }catch(err){if(!(err instanceof EvidenceError))throw err;}
    if(await collectVerified())return result;

    try{
      const cr=new URL("https://api.crossref.org/works");
      const pubYr=Number(paper?.published?.["date-parts"]?.[0]?.[0]||0);
      const filter=pubYr>=1900?`type:journal-article,from-pub-date:${pubYr}-01-01`:"type:journal-article";
      cr.search=new URLSearchParams({"query.title":title,rows:"12",filter,select:"DOI,title,published,is-referenced-by-count,updated-by,update-to"});
      const raw=await fetchText(cr);
      const data=raw?JSON.parse(raw):null;
      for(const row of data?.message?.items||[]){
        if((row?.["updated-by"]||[]).length||(row?.["update-to"]||[]).length)continue;
        const cites=Number(row?.["is-referenced-by-count"]||0);
        const rowTitle=String(row?.title?.[0]||"");
        if(cites<3||(rowTitle&&rowTitle===rowTitle.toUpperCase()))continue;
        const yr=row?.published?.["date-parts"]?.[0]?.[0]||null;
        pushCand(row?.DOI||"",rowTitle,yr,cites);
      }
    }catch(err){if(!(err instanceof EvidenceError))throw err;}
    await collectVerified();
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
  async function resolveAuthorYear(author1,author2,year){
    const a1=String(author1||"").toLowerCase().trim(), a2=author2?String(author2).toLowerCase().trim():null, yr=Number(year);
    if(!a1||!yr)return null;
    try{
      const url=new URL("https://api.openalex.org/works");
      url.search=new URLSearchParams({search:[author1,author2].filter(Boolean).join(" "),filter:`publication_year:${yr},type:article`,per_page:"6",select:"doi,display_name,publication_year,cited_by_count,authorships"});
      const raw=await fetchText(url);
      const data=raw?JSON.parse(raw):null;
      const matches=[];
      for(const row of data?.results||[]){
        if(row.publication_year!==yr)continue;
        const cid=cleanDoi(row.doi);
        if(!validDoi(cid))continue;
        const surnames=new Set((row.authorships||[]).flatMap(au=>String(au?.author?.display_name||"").toLowerCase().match(/[a-z'-]{2,}/g)||[]));
        if(surnames.has(a1)&&(!a2||surnames.has(a2)))matches.push({doi:cid,title:row.display_name||cid,citations:Number(row.cited_by_count||0)});
      }
      matches.sort((a,b)=>b.citations-a.citations);
      if(matches.length===1||(matches.length>=2&&matches[0].citations>=Math.max(5,5*matches[1].citations)))return matches[0];
    }catch(err){if(!(err instanceof EvidenceError))throw err;}
    return null;
  }
  async function topicWatch(queryOrOrcid,limit=12){
    const q=String(queryOrOrcid||"").trim();
    if(!q||q.length>200)throw Error("Provide a topic keyword or ORCID ID (1–200 characters).");
    const orcidM=q.match(/^(?:https?:\/\/orcid\.org\/)?(\d{4}-\d{4}-\d{4}-\d{3}[\dX])$/i);
    const out=[], seen=new Set();
    const pushTopic=async(doi,title,year,dt,citations,journal,knownNotices=null)=>{
      const cid=cleanDoi(doi);
      if(!validDoi(cid)||seen.has(cid))return;
      seen.add(cid);
      const idx=workspace.env.INDEX?(await lookup(cid)):[];
      let notices=Array.isArray(knownNotices)?knownNotices:[];
      if(!notices.length && read){
        try{const doc=await read(cid);if(doc)notices=await verifiedNotices(cid,doc,read);}catch(err){if(!(err instanceof EvidenceError))throw err;}
      }
      const reason=idx?.[0]?.[3]||(notices.length?"Verified Crossref notice":"Flagged retracted in scholarly index");
      out.push({doi:cid,title:title||cid,year:year||null,date:dt||"",citations:Number(citations||0),journal:journal||"",notices:notices.length?notices:(idx||[]).map(r=>r[1]),verified:notices.length>0,reason});
    };
    try{
      const url=new URL("https://api.openalex.org/works");
      url.search=new URLSearchParams(orcidM
        ? {filter:`author.orcid:${orcidM[1].toUpperCase()},is_retracted:true`,sort:"publication_date:desc",per_page:String(Math.min(limit,15)),select:"doi,display_name,publication_year,publication_date,cited_by_count,primary_location"}
        : {search:q,filter:"is_retracted:true",sort:"cited_by_count:desc",per_page:String(Math.min(limit,15)),select:"doi,display_name,publication_year,publication_date,cited_by_count,primary_location"});
      const raw=await fetchText(url);
      const data=raw?JSON.parse(raw):null;
      for(const row of data?.results||[]){
        await pushTopic(row?.doi,row.display_name,row.publication_year,row.publication_date,row.cited_by_count,row?.primary_location?.source?.display_name||"");
      }
    }catch(err){if(!(err instanceof EvidenceError))throw err;}

    if(!out.length && !orcidM){
      const candDois=[];
      try{
        const hasKey=Boolean(workspace.env.KEENABLE_API_KEY);
        const kurl=hasKey?"https://api.keenable.ai/v1/search":"https://api.keenable.ai/v1/search/public";
        const khdr=hasKey?{"X-API-Key":workspace.env.KEENABLE_API_KEY}:{"X-Keenable-Title":"MarginMolt"};
        const raw=await postJson(kurl,{query:q+" retracted study doi.org",max_results:6,disable_cards:true},khdr);
        const data=raw?JSON.parse(raw):null;
        for(const item of data?.results||[]){
          for(const m of (String(item?.url||"")+" "+String(item?.snippet||"")).matchAll(doiRe))candDois.push(cleanDoi(m[0]));
        }
      }catch(err){if(!(err instanceof EvidenceError))throw err;}
      try{
        const cr=new URL("https://api.crossref.org/works");
        cr.search=new URLSearchParams({query:q,rows:"10",filter:"update-type:retraction",select:"DOI,update-to"});
        const raw=await fetchText(cr);
        const data=raw?JSON.parse(raw):null;
        for(const row of data?.message?.items||[]){
          for(const u of row?.["update-to"]||[]){
            if(u?.DOI)candDois.push(cleanDoi(u.DOI));
          }
        }
      }catch(err){if(!(err instanceof EvidenceError))throw err;}
      for(const d of [...new Set(candDois)].filter(validDoi)){
        const idx=workspace.env.INDEX?(await lookup(d)):[];
        let notices=[], doc=null;
        if(read){
          try{doc=await read(d);if(doc)notices=await verifiedNotices(d,doc,read);}catch(err){if(!(err instanceof EvidenceError))throw err;}
        }
        if(idx.length||notices.length){
          const yr=doc?.published?.["date-parts"]?.[0]?.[0]||null;
          await pushTopic(d,String(doc?.title?.[0]||d),yr,"",doc?.["is-referenced-by-count"]||0,String(doc?.["container-title"]?.[0]||""),notices);
          if(out.length>=limit)break;
        }
      }
    }
    return out;
  }
  return {hasIndex:Boolean(workspace.env.INDEX),lookup,fetchText,postJson,contexts,replacements,resolve,resolveAuthorYear,topicWatch};
}

export function buildAtomFeed(query,items){
  const esc=s=>String(s??"").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;").replace(/'/g,"&apos;");
  const firstDate=String(items?.[0]?.date||(items?.[0]?.year?items[0].year+"-01-01":"2026-01-01"));
  const updated=firstDate.length===10?firstDate+"T00:00:00Z":firstDate;
  const lines=['<?xml version="1.0" encoding="utf-8"?>','<feed xmlns="http://www.w3.org/2005/Atom">',`  <title>MarginMolt Integrity Watch — ${esc(query)}</title>`,`  <id>urn:marginmolt:watch:${esc(String(query||"").replace(/[^a-zA-Z0-9._-]/g,"_"))}</id>`,`  <updated>${esc(updated)}</updated>`];
  for(const item of items||[]){
    const dt=String(item.date||(item.year?item.year+"-01-01":"2026-01-01"));
    const iso=dt.length===10?dt+"T00:00:00Z":dt;
    lines.push("  <entry>",`    <title>${esc(item.title||item.doi)}</title>`,`    <link href="https://doi.org/${esc(item.doi)}"/>`,`    <id>https://doi.org/${esc(item.doi)}</id>`,`    <updated>${esc(iso)}</updated>`,`    <summary>${esc(`Citations: ${item.citations??0} | Notices: ${(item.notices||[]).length} | ${item.reason||""}`)}</summary>`,"  </entry>");
  }
  lines.push("</feed>");
  return lines.join("\n");
}

export function diagnosis(type,reason,label,passage){
  if(type==="reinstatement")return ["REINSTATED","A verified later notice records reinstatement."];
  if(type==="expression-of-concern")return ["EXPRESSION_OF_CONCERN","An editorial concern is on record. Review the notice before relying on this passage."];
  if(["correction","erratum","corrigendum"].includes(type)&&label!=="historical")return ["CORRECTION_ON_RECORD","An editorial correction or erratum is on record; verify whether this passage reflects corrected results."];
  if(label==="historical")return ["HISTORICAL","The passage documents the editorial record."];
  if(type==="retraction" && label==="dependent" && /fabricat|falsif|manipulation of results|error in (data|results)/i.test(reason) && /data|result|finding|effect|estimate|measur/i.test(passage))
    return ["CRITICAL","The passage relies on empirical evidence and the recorded reason concerns the data or results."];
  return ["MODERATE","Compare the cited use with the scope of the editorial notice."];
}

export function computeSignals(finding, paper){
  const out=[], ntype=String(finding?.noticeType||"").toLowerCase();
  const updates=Array.isArray(paper?.["updated-by"])?paper["updated-by"]:[];
  if(["correction","erratum","corrigendum"].includes(ntype)||updates.some(u=>["correction","erratum","corrigendum"].includes(String(u?.type||"").toLowerCase())))out.push("CORRECTION_ON_RECORD");
  const reps=Array.isArray(finding?.replacements)?finding.replacements:[];
  if(reps.length)out.push("REPLICATION_AVAILABLE");
  if(reps.some(r=>/comment|critique|irregular|pubpeer|reply|reanaly/i.test((r.title||"")+" "+(r.note||""))))out.push("POST_PUBLICATION_COMMENTARY");
  if(finding?.inferredFrom)out.push("INFERRED_AUTHOR_YEAR");
  const abs=String(paper?.abstract||"").replace(/<[^>]+>/g," ");
  if(abs && finding?.label==="dependent"){
    const claimTerms=stemTerms(finding.quote||""), srcTerms=stemTerms((paper?.title?.[0]||"")+" "+abs);
    if(claimTerms.size>=4 && ![...claimTerms].some(t=>srcTerms.has(t)))out.push("CLAIM_ABSTRACT_LOW_OVERLAP");
  }
  return [...new Set(out)];
}

export function proposeSafeRewrite(finding){
  const doi=String(finding?.doi||""), notice=String(finding?.notice||""), ntype=String(finding?.noticeType||"editorial notice");
  const original=String(finding?.quote||"").replace(/\s+/g," ").trim();
  const path=String(finding?.path||"notebook.md"), line=Number(finding?.line||1);
  const reps=Array.isArray(finding?.replacements)?finding.replacements:[];
  let proposed=original, bibtex="", kind="caveat";
  if(reps.length){
    const top=reps[0], rdoi=String(top.doi||""), rtitle=String(top.title||rdoi), ryear=String(top.year||"verified");
    const citeKey="mm_"+rdoi.replace(/[^a-z0-9]/gi,"").slice(-10);
    if(proposed.toLowerCase().includes(doi)){
      const escaped=doi.replace(/[.*+?^${}()|[\]\\]/g,"\\$&");
      proposed=proposed.replace(new RegExp(escaped,"gi"),rdoi)+" [Verified replacement for retracted "+doi+" (notice "+notice+"): \""+rtitle+"\" ("+ryear+")]";
    }else{
      proposed+=" [Replace "+doi+" (retracted, notice "+notice+") with verified follow-up: \""+rtitle+"\" ("+ryear+") https://doi.org/"+rdoi+" (@"+citeKey+")]";
    }
    proposed=proposed.replace(/\brelies on (?:the|this) study\b/gi,"builds cautiously on the replacement study").replace(/\brely on (?:the|this) study\b/gi,"cite the replacement study");
    bibtex="@article{"+citeKey+",\n  title={"+rtitle+"},\n  year={"+(/^\d{4}$/.test(ryear)?ryear:"2024")+"},\n  doi={"+rdoi+"}\n}";
    kind="replace";
  }else{
    proposed+=" *(Editorial caveat: "+doi+" carries a "+ntype+" ["+notice+"]; verify independent support before relying on its empirical findings.)*";
  }
  const diff=["--- a/"+path,"+++ b/"+path,"@@ -"+line+",1 +"+line+",1 @@","- "+original,"+ "+proposed].join("\n");
  return {kind,original,proposed,bibtex,diff};
}
