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
function drawTrace(trace){
  el("reference-box").hidden=!trace;
  if(!trace)return;
  const fragment=document.createDocumentFragment();
  const flags=trace.sources.filter(source=>source.notices?.length);
  fragment.append(node("strong",flags.length+" referenced papers with verified editorial notices"),node("p","Inspected "+trace.sources.length+" of "+trace.eligible+" eligible reference DOIs."));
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
  const safe=v=>String(v||"").replaceAll('"',"'");
  const lines=["# MarginMolt review brief","Run "+report.run,"","## Direct passage reviews"];
  for(const f of findings){
    lines.push("Line "+f.line+" | "+f.label+" | "+f.change,f.quote,"Paper: https://doi.org/"+f.doi,(f.noticeTitle||"Editorial notice")+(f.noticeDate?" ("+f.noticeDate+")":"")+" · https://doi.org/"+f.notice);
    if(f.risk)lines.push(f.risk+" · "+f.riskExplanation);
    if(f.noticeType||f.retractionReason)lines.push((f.noticeType||"notice")+" · "+(f.retractionReason||""));
    for(const r of f.replacements||[])lines.push("Candidate: "+r.title+" ("+r.year+", "+r.citations+" citations) — https://doi.org/"+r.doi,r.note);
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
