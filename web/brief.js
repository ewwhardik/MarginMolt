function traceRows(trace) {
  const rows=[];
  rows.push({text:"Investigated "+trace.sources.length+" of "+trace.eligible+" eligible reference DOIs."});
  for(const parent of trace.parents){
    rows.push({text:"Notebook lines "+parent.lines.join(", ")+" · "+(parent.available?parent.selected+"/"+parent.eligible+" distinct reference DOIs selected; "+parent.withoutDoi+" entries without usable DOIs.":"Crossref bibliography unavailable."),doi:parent.doi});
  }
  for(const source of trace.sources){
    rows.push({text:(source.title||source.doi)+" · "+(source.error|| (source.notices.length?"Retraction verified":"No deposited retraction relation found")),doi:source.doi});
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
  fragment.append(node("strong",flags.length+" referenced papers with verified retractions"),node("p","Inspected "+trace.sources.length+" of "+trace.eligible+" eligible reference DOIs."));
  for(const source of flags){
    const row=node("div",null,"reference-chain");row.append(node("b",source.title));
    for(const p of trace.parents.filter(p=>source.via.includes(p.doi))){
      const path=node("p");path.append("Notebook lines "+p.lines.join(", ")+" → ",doiLink(p.doi,"Citing paper")," → ",doiLink(source.doi,"Referenced paper"));row.append(path);
    }
    for(const doi of source.notices)row.append(doiLink(doi,"Verified retraction notice"));
    row.append(node("p","Read the in-text citation in the citing paper to determine whether its argument relies on this source."));fragment.append(row);
  }
  const details=node("details");details.append(node("summary","Sources and coverage"));
  for(const item of traceRows(trace)){const row=node("p",item.text);if(item.doi)row.append(" · ",doiLink(item.doi,item.doi));details.append(row)}
  fragment.append(details);el("reference-body").replaceChildren(fragment);
}
el("brief").onclick=()=>{
  const {report,findings}=ui.state;
  const lines=["MarginMolt review brief","Run "+report.run,"","Direct passage reviews"];
  for(const f of findings)lines.push("Line "+f.line+" | "+f.label+" | "+f.change,f.quote,"Paper: https://doi.org/"+f.doi,(f.noticeTitle||"Retraction notice")+(f.noticeDate?" ("+f.noticeDate+")":"")+" · https://doi.org/"+f.notice,"");
  for(const issue of report.unresolved)lines.push("Unresolved: "+issue.doi+" | lines "+issue.lines.join(", ")+" | "+issue.reason);
  lines.push("","Bibliography investigation","Inspect in-text citations to determine reliance.");
  for(const row of traceRows(report.trace))lines.push(row.text+(row.doi?" | https://doi.org/"+row.doi:""));
  const url=URL.createObjectURL(new Blob([lines.join("\n")],{type:"text/plain;charset=utf-8"})),link=node("a");
  link.href=url;link.download="marginmolt-review-"+report.run+".txt";link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
};
