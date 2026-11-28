function traceRows(trace) {
  const rows=[];
  rows.push({text:"Investigated "+trace.sources.length+" of "+trace.eligible+" eligible reference DOIs."});
  for(const parent of trace.parents){
    rows.push({text:"Notebook lines "+parent.lines.join(", ")+" · "+(parent.available?parent.selected+"/"+parent.eligible+" distinct reference DOIs selected; "+parent.withoutDoi+" entries without usable DOIs.":"Crossref bibliography unavailable."),doi:parent.doi});
  }
  for(const source of trace.sources){
    rows.push({text:(source.title||source.doi)+" · "+(source.error|| (source.notices.length?"Verified editorial notice":source.screened?"No match in the index snapshot":"No deposited notice found")),doi:source.doi});
    for(const doi of source.via)rows.push({text:"Cited by",doi});
    for(const doi of source.notices||[])rows.push({text:"Verified notice",doi});
  }
  return rows;
}
function svgEl(tag,attrs={}){
  const el=document.createElementNS("http://www.w3.org/2000/svg",tag);
  for(const [k,v] of Object.entries(attrs))el.setAttribute(k,String(v));
  return el;
}
function drawChainSvg(flags, parents){
  if(!flags.length)return null;
  const wrap=node("div",null,"chain-svg-wrap");
  const h=Math.max(120, flags.length*78+24);
  const svg=svgEl("svg",{viewBox:"0 0 840 "+h,class:"chain-svg",role:"img","aria-label":"Interactive 2-hop citation blast radius diagram"});
  const defs=svgEl("defs");
  const mk=svgEl("marker",{id:"mm-arrow",viewBox:"0 0 10 10",refX:"8",refY:"5",markerWidth:"6",markerHeight:"6",orient:"auto-start-reverse"});
  mk.append(svgEl("path",{d:"M 1 2 L 8 5 L 1 8 z",fill:"#5b766c"}));
  defs.append(mk);svg.append(defs);

  flags.forEach((src,idx)=>{
    const y=48+idx*76;
    const p=parents.find(x=>src.via.includes(x.doi));
    const chain=(src.chains||[]).find(c=>c.parent===p?.doi);
    const verdict=chain?.verdict||"chain_unverified";
    const isCrit=verdict==="chain_dependent", isHist=verdict==="chain_contrasting_or_historical";
    const accent=isCrit?"#b42318":isHist?"#1d624f":"#b54708";
    const bg=isCrit?"#fef3f2":isHist?"#ecfdf3":"#fffaeb";

    const p1=svgEl("path",{d:`M 116 ${y} C 152 ${y}, 156 ${y}, 190 ${y}`,fill:"none",stroke:"#7b968c","stroke-width":"1.8","marker-end":"url(#mm-arrow)",class:"svg-flow"});
    const p2=svgEl("path",{d:`M 406 ${y} C 434 ${y}, 438 ${y}, 466 ${y}`,fill:"none",stroke:accent,"stroke-width":"2","stroke-dasharray":isCrit?"0":"5 4","marker-end":"url(#mm-arrow)",class:"svg-flow"});
    svg.append(p1,p2);

    // Node 1: Line
    const g1=svgEl("g");
    g1.append(svgEl("rect",{x:14,y:y-18,width:98,height:36,rx:9,fill:"#eef2ec",stroke:"#b6c5bd"}));
    const t1=svgEl("text",{x:63,y:y+4,"text-anchor":"middle",fill:"#142024",class:"svg-node-text"});
    t1.textContent="Line "+(p?.lines?.join(",")||"?");g1.append(t1);svg.append(g1);

    // Node 2: Parent citing paper
    const g2=svgEl("g");
    g2.append(svgEl("rect",{x:194,y:y-20,width:208,height:40,rx:10,fill:"#ffffff",stroke:"#9db2a7"}));
    const t2=svgEl("text",{x:298,y:y-2,"text-anchor":"middle",fill:"#4f6468",class:"svg-node-kicker"});
    t2.textContent="CITING STUDY";
    const t2b=svgEl("text",{x:298,y:y+12,"text-anchor":"middle",fill:"#132c2f",class:"svg-node-mono"});
    t2b.textContent=(p?.doi||"").slice(0,28);g2.append(t2,t2b);svg.append(g2);

    // Node 3: Retracted source + Verdict
    const g3=svgEl("g");
    g3.append(svgEl("rect",{x:470,y:y-22,width:354,height:44,rx:11,fill:bg,stroke:accent,"stroke-width":"1.5"}));
    const t3=svgEl("text",{x:484,y:y-3,fill:accent,class:"svg-node-kicker"});
    t3.textContent=verdict.replaceAll("_"," ").toUpperCase();
    const t3b=svgEl("text",{x:484,y:y+13,fill:"#142024",class:"svg-node-mono"});
    t3b.textContent=src.doi.slice(0,38);
    const pulseDot=svgEl("circle",{cx:804,cy:y,r:5,fill:accent,class:isCrit?"svg-dot-pulse":""});
    g3.append(t3,t3b,pulseDot);svg.append(g3);
  });
  wrap.append(svg);
  return wrap;
}
function drawTrace(trace){
  el("reference-box").hidden=!trace;
  if(!trace)return;
  const fragment=document.createDocumentFragment();
  const flags=trace.sources.filter(source=>source.notices?.length);
  fragment.append(node("strong",flags.length+" referenced papers with verified editorial notices"),node("p","Inspected "+trace.sources.length+" of "+trace.eligible+" eligible reference DOIs."));
  const diagram=drawChainSvg(flags,trace.parents||[]);
  if(diagram)fragment.append(diagram);
  for(const source of flags){
    const row=node("div",null,"reference-chain");row.append(node("b",source.title));
    for(const p of trace.parents.filter(p=>source.via.includes(p.doi))){
      const path=node("p",null,"chain-graph");
      path.append(node("span","Line "+p.lines.join(", "),"tag")," → ",doiLink(p.doi,"Citing paper")," → ",doiLink(source.doi,"Referenced paper"));
      const chain=(source.chains||[]).find(c=>c.parent===p.doi);
      if(chain)path.append(" → ",node("span",chain.verdict.replaceAll("_"," "),"tag "+(chain.verdict==="chain_contrasting_or_historical"?"history":"ambiguous")));
      row.append(path);
    }
    for(const doi of source.notices)row.append(doiLink(doi,"Verified editorial notice"));
    for(const chain of source.chains||[]){
      const branch=node("details");branch.append(node("summary",chain.parent+" · "+chain.verdict.replaceAll("_"," ")));
      for(const context of chain.contexts)branch.append(node("blockquote",context.quote),node("small",context.label));
      if(!chain.contexts.length)branch.append(node("p",chain.reason||"Exact citation context unavailable."));
      row.append(branch);
    }
    for(const candidate of source.replacements||[]){
      const alt=node("p");
      alt.append("Replacement candidate: ",doiLink(candidate.doi,candidate.title+(candidate.year?" · "+candidate.year:"")));
      row.append(alt);
    }
    fragment.append(row);
  }
  const details=node("details");details.append(node("summary","Sources and coverage"));
  for(const item of traceRows(trace)){const row=node("p",item.text);if(item.doi)row.append(" · ",doiLink(item.doi,item.doi));details.append(row)}
  fragment.append(details);el("reference-body").replaceChildren(fragment);
}
el("brief").onclick=()=>{
  const {report,findings}=ui.state;
  if(!report)return;
  const plain=v=>String(v??"").replace(/[\r\n\x00-\x1f<>]/g," ").replace(/([\\\x60*_{}\[\]()#!|])/g,"\\$1");
  const safe=v=>String(v||"").replaceAll('"',"'");
  const lines=["# MarginMolt review brief","Run "+report.run,"","## Direct passage reviews"];
  for(const f of findings){
    if(f.domain && f.domain!=="scholarly"){
      lines.push("Line "+f.line+" | "+f.domain+" | "+f.risk, plain(f.targetId), plain(f.quote), plain(f.reason), f.sourceUrl||"Local chunk screen");
      if(f.fixed)lines.push("Checked upgrade: "+f.fixed);
      continue;
    }
    lines.push("Line "+f.line+" | "+f.label+" | "+f.change,f.quote,"Paper: https://doi.org/"+f.doi,(f.noticeTitle||"Editorial notice")+(f.noticeDate?" ("+f.noticeDate+")":"")+" · https://doi.org/"+f.notice);
    if(f.risk)lines.push(f.risk+" · "+f.riskExplanation);
    if(f.signals?.length)lines.push("Signals: "+f.signals.join(", "));
    if(f.inferredFrom)lines.push("Inferred from prose reference: "+f.inferredFrom);
    if(f.noticeType||f.retractionReason)lines.push((f.noticeType||"notice")+" · "+(f.retractionReason||""));
    for(const r of f.replacements||[])lines.push("Candidate: "+r.title+" ("+r.year+", "+r.citations+" citations) — https://doi.org/"+r.doi,r.note);
    if(!f.chunkMeta && f.safePatch?.diff)lines.push("```diff",f.safePatch.diff,"```");
    lines.push("");
  }
  for(const issue of report.unresolved||[])lines.push("Unresolved: "+issue.doi+" | lines "+issue.lines.join(", ")+" | "+issue.reason);
  if(report.trace){
    const hasChains=(report.trace.sources||[]).some(s=>s.chains?.length);
    lines.push("","## Bibliography investigation",hasChains?"Semantic Scholar citation context and 2-hop reliance audit.":"Inspect in-text citations to determine reliance.");
    for(const row of traceRows(report.trace))lines.push(row.text+(row.doi?" | https://doi.org/"+row.doi:""));
    lines.push("","```mermaid","flowchart LR");
    let edge=0;
    for(const src of report.trace.sources.filter(s=>s.notices?.length)){
      for(const c of src.chains||[]){
        const n=edge++;
        const parentLines=report.trace.parents.find(p=>p.doi===c.parent)?.lines?.join(", ")||"?";
        lines.push('L'+n+'["Line '+safe(parentLines)+'"] --> P'+n+'["'+safe(c.parent)+'"] --> R'+n+'["'+safe(src.doi)+' · '+safe(c.verdict)+'"]');
        for(const [i,r] of (src.replacements||[]).entries())lines.push('R'+n+' --> S'+n+'_'+i+'["'+safe(r.doi)+'"]');
      }
    }
    lines.push("```");
  }
  const url=URL.createObjectURL(new Blob([lines.join("\n")],{type:"text/markdown;charset=utf-8"})),link=node("a");
  link.href=url;link.download="marginmolt-review-"+report.run+".md";link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
if(el("patch-export"))el("patch-export").onclick=()=>{
  const findings=ui.state?.findings||[];
  const diffs=[], bibs=new Set();
  for(const f of findings){
    if(!f.chunkMeta && f.change!=="unverified" && f.safePatch?.diff && !diffs.includes(f.safePatch.diff))diffs.push(f.safePatch.diff);
    if(f.safePatch?.bibtex)bibs.add(f.safePatch.bibtex);
  }
  if(!diffs.length)return;
  const out=diffs.join("\n\n")+(bibs.size?"\n\n# Suggested BibTeX replacements\n"+[...bibs].join("\n\n"):"");
  const url=URL.createObjectURL(new Blob([out],{type:"text/x-diff;charset=utf-8"})),link=node("a");
  link.href=url;link.download="marginmolt-safe-revisions-"+(ui.state?.report?.run||"patch")+".diff";link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  showToast("Downloaded safe revision patch (.diff)");
};
