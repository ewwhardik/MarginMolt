const DOI = /^10\.\d{4,9}\/[\w./;():-]+$/i;
const kinds=new Set(["retraction","expression-of-concern","correction","erratum","corrigendum","reinstatement"]);
export function noticeType(paper,notice){
  return paper?.["updated-by"]?.find(x=>x.DOI?.toLowerCase()===notice && kinds.has(x.type))?.type;
}
export class EvidenceError extends Error {}

export async function verifiedNotices(doi, paper, read) {
  if (!paper) throw new EvidenceError("Crossref could not verify "+doi);
  const updates = paper["updated-by"] || [];
  const notices = [...new Set(updates.filter(x=>kinds.has(x.type)).map(x=>String(x.DOI).toLowerCase()))];
  if (notices.length>3) throw new EvidenceError("Notice count exceeds the evidence budget.");
  for (const notice of notices) {
    if (!DOI.test(notice)) throw new EvidenceError("Malformed notice identifier.");
    const record = await read(notice);
    if (!record?.["update-to"]?.some(x=>x.type===noticeType(paper,notice) && x.DOI?.toLowerCase()===doi))
      throw new EvidenceError("Reciprocal notice could not be verified.");
  }
  return notices;
}

// Prioritize links to already verified retractions. Interleave the remaining
// bibliographies so a long first reference list cannot consume the whole run.
export async function traceReferences(tasks, records, findings, read, research) {
  const parents = new Map();
  for (const {doi,line} of tasks) {
    if (!parents.has(doi)) parents.set(doi,{doi,lines:[],ids:[]});
    parents.get(doi).lines.push(line);
  }
  for (const parent of parents.values()) {
    const paper = records.get(parent.doi);
    const refs = Array.isArray(paper?.reference) ? paper.reference : [];
    parent.listed = refs.length;
    parent.available = Array.isArray(paper?.reference);
    const ids = refs.map(r=>String(r?.DOI||"").trim().toLowerCase());
    parent.withoutDoi = ids.filter(id=>!DOI.test(id)).length;
    parent.ids = [...new Set(ids.filter(id=>id!==parent.doi && DOI.test(id)))];
  }
  const eligible = new Set([...parents.values()].flatMap(p=>p.ids));
  const hasIndex=Boolean(research?.hasIndex);
  const LIMIT=hasIndex?128:6;
  const selected = new Set(findings.map(f=>f.doi).filter(id=>eligible.has(id)).slice(0,LIMIT));
  for (let i=0; selected.size<Math.min(eligible.size,LIMIT); i++) {
    for (const p of parents.values()) {
      if (p.ids[i]) selected.add(p.ids[i]);
      if (selected.size===LIMIT) break;
    }
  }
  const sources = [];
  for (const doi of selected) {
    const via = [...parents.values()].filter(p=>p.ids.includes(doi)).map(p=>p.doi);
    try {
      const indexed=hasIndex?await research.lookup(doi):[];
      if(hasIndex && !indexed.length && !findings.some(f=>f.doi===doi)){
        sources.push({doi,via,notices:[],screened:true});continue;
      }
      const paper = await read(doi);
      const notices = await verifiedNotices(doi,paper,read);
      if(indexed.length && !notices.length)throw new EvidenceError("Indexed editorial notice lacks reciprocal live metadata.");
      const types=notices.map(id=>noticeType(paper,id));
      sources.push({doi,via,notices,types,title:String(paper.title?.[0]||doi).slice(0,240)});
    } catch (err) {
      if (!(err instanceof EvidenceError)) throw err;
      sources.push({doi,via,error:err.message});
    }
  }
  return {eligible:eligible.size,sources, parents:[...parents.values()].map(({ids,...p})=>({...p,eligible:ids.length,selected:ids.filter(id=>selected.has(id)).length}))};
}
