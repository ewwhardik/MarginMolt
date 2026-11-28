const doiPattern = /10\.\d{4,9}\/[-._;()/:A-Z0-9]+/ig;
const proseCiteRe = /(?:\(([A-Z][a-zA-Z'-]{1,24})(?:\s*(?:&|and)\s*([A-Z][a-zA-Z'-]{1,24})|\s+et\s+al\.?)?,?\s+((?:19|20)\d{2})\))|(?:\b([A-Z][a-zA-Z'-]{1,24})(?:\s*(?:&|and)\s*([A-Z][a-zA-Z'-]{1,24})|\s+et\s+al\.?)?\s+\(((?:19|20)\d{2})\))/g;
const PROSE_SKIP = new Set(["fig","figure","table","section","chapter","equation","january","february","march","april","may","june","july","august","september","october","november","december","see","since","circa"]);
export function extractProseRefs(segment) {
  const out = [], seen = new Set();
  for (const m of String(segment || "").matchAll(proseCiteRe)) {
    const raw = m[0], a1 = m[1] || m[4], a2 = m[2] || m[5] || "", yr = Number(m[3] || m[6]);
    if (!a1 || !yr || PROSE_SKIP.has(a1.toLowerCase())) continue;
    const key = raw + "|" + a1.toLowerCase() + "|" + a2.toLowerCase() + "|" + yr;
    if (!seen.has(key)) { seen.add(key); out.push({ raw, author1: a1, author2: a2 || null, year: yr }); }
  }
  return out;
}
function normalize(value) {
  let id = value.toLowerCase().replace(/[.,;:]+$/, "");
  while (id.endsWith(")") && id.split(")").length > id.split("(").length) id = id.slice(0,-1);
  return id;
}
function normalizeTeX(raw) {
  return raw
    .replace(/\\(?:cite[a-z*]*)\s*(?:\[[^\]]*\]){0,2}\{([^}]+)\}/gi, (_, list) => "[" + list.split(",").map(k => "@" + k.trim()).filter(k => k.length > 1).join(", ") + "]")
    .replace(/\\(?:href|url)\{([^}]+)\}(?:\{[^}]*\})?/gi, " $1 ")
    .replace(/\\(?:textbf|textit|emph|text|mathrm)\{([^}]*)\}/gi, "$1");
}
export function plan(text, bibliography=new Map(), limits={}) {
  const maxChars=limits.maxChars??24000, maxDois=limits.maxDois??6, maxContexts=limits.maxContexts??12;
  const resolveProse=Boolean(limits.resolveProse), bibMeta=Array.isArray(limits.bibMeta)?limits.bibMeta:[];
  if (typeof text !== "string" || !text.trim() || text.length > maxChars) throw Error("Enter 1–"+maxChars.toLocaleString()+" characters of text.");
  const work = [];
  let lines = [], first = 0, fence = "";
  const isTeX = /\\(?:documentclass|begin|section|subsection|cite[a-z*]*|usepackage)\b/i.test(text);
  const definitions = new Map(bibliography);
  for (const [k, v] of bibliography.entries()) {
    if (k.startsWith("@")) definitions.set(k.slice(1), v);
  }
  function flush() {
    const rawQuote = lines.join(" ").trim();
    if (!rawQuote) { lines = []; return; }
    const quote = isTeX ? normalizeTeX(rawQuote) : rawQuote;
    const segments=quote.split(/(?<!\bet al\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bFig\.)(?<!\bDr\.)(?<!\bpp\.)(?<!\bp\.)(?<=[.!?])\s+(?=[A-Z0-9"'(\[])/);
    const contexts=new Map();
    const proseMap=new Map();
    const inferredMap=new Map();
    for(const segment of segments){
      const ids=new Set((segment.match(doiPattern)||[]).map(normalize));
      for(const match of segment.matchAll(/\bPMID:\s*(\d{1,9})\b|pubmed\.ncbi\.nlm\.nih\.gov\/(\d{4,9})/gi))ids.add("pmid:"+(match[1]||match[2]));
      for(const match of segment.matchAll(/(?:\barxiv:\s*|arxiv\.org\/(?:abs|pdf)\/)(\d{4}\.\d{4,5})(?:v\d+)?\b/gi))ids.add("arxiv:"+match[1]);
      for(const id of [...ids])if(/^10\.1101\//i.test(id)){const clean=id.replace(/(?:v\d+)?(?:\.(?:full|abstract|pdf))+$|v\d+$/i,"");if(clean!==id){ids.delete(id);ids.add(clean);}}
      for(const match of segment.matchAll(/\[\[([^\]]+)\]\]|\[([^\]]+)\]/g)){
        const bracket=match[1]||match[2];
        const keys=[bracket,...Array.from(bracket.matchAll(/@([\w:.-]+)/g),m=>"@"+m[1])];
        for(const key of keys){
          const doi=definitions.get(key.toLowerCase())||definitions.get("@"+key.toLowerCase());
          if(doi)ids.add(doi);
        }
      }
      if(resolveProse){
        for(const ref of extractProseRefs(segment)){
          const hits=bibMeta.filter(m=>m.year===ref.year && m.authors.has(ref.author1.toLowerCase()) && (!ref.author2 || m.authors.has(ref.author2.toLowerCase())));
          const uniq=[...new Set(hits.map(h=>h.doi))];
          if(uniq.length===1){
            ids.add(uniq[0]);
            if(!inferredMap.has(uniq[0]))inferredMap.set(uniq[0],ref.raw);
          }else{
            const key="prose:"+ref.raw;
            ids.add(key);
            proseMap.set(key,ref);
          }
        }
      }
      for(const doi of ids){
        if(!contexts.has(doi))contexts.set(doi,[]);
        contexts.get(doi).push(segment);
      }
    }
    if(contexts.size && quote.length>4000)throw Error("Split cited paragraphs longer than 4,000 characters.");
    for(const [doi,context] of contexts){
      const entry={doi,quote,line:first,mixed:contexts.size>1,context:contexts.size>1?context.join(" "):quote};
      if(inferredMap.has(doi))entry.inferredFrom=inferredMap.get(doi);
      if(proseMap.has(doi)){entry.proseRef=proseMap.get(doi);entry.inferredFrom=proseMap.get(doi).raw;}
      work.push({...entry,domain:"scholarly",kind:entry.doi.startsWith("pmid:")?"pmid":entry.doi.startsWith("arxiv:")?"arxiv":"doi",targetId:entry.doi});
    }
    lines = [];
  }
  const sourceLines=text.split(/\r?\n/);
  const definitionLines=new Set();
  let block="";
  if (!isTeX) {
    for(const [i,line] of sourceLines.entries()){
      const mark=line.match(/^ {0,3}(`{3,}|~{3,})/);
      if(block){if(line.trim().startsWith(block) && /^(`+|~+)$/.test(line.trim()))block="";continue;}
      if(mark){block=mark[1];continue;}
      const definition=line.match(/^ {0,3}\[(\^?[\w.-]+|@[\w.:-]+)\]:\s+(.*)$/);
      if(!definition)continue;
      const ids=[...new Set((definition[2].match(doiPattern)||[]).map(normalize))];
      if(ids.length){
        const key=definition[1].toLowerCase();
        if(ids.length!==1 || (definitions.has(key)&&definitions.get(key)!==ids[0]))throw Error("Ambiguous citation definition on line "+(i+1)+".");
        definitions.set(key,ids[0]);definitionLines.add(i);
      }
    }
  }
  let texEnv="";
  sourceLines.forEach((rawLine, i) => {
    const line = isTeX ? rawLine.replace(/(?<!\\)%.*$/, "") : rawLine;
    if (!isTeX && definitionLines.has(i)) { flush(); return; }
    if (isTeX) {
      if (texEnv) { if (new RegExp("\\\\end\\{" + texEnv + "\\}").test(line)) texEnv=""; return; }
      const env = line.match(/\\begin\{(verbatim|lstlisting|minted|comment)\}/);
      if (env) { flush(); texEnv = env[1]; return; }
      if (!line.trim()) { flush(); return; }
      if (/^\s*\\(?:section|subsection|subsubsection|chapter|paragraph|part|item|begin|end)\b/.test(line) && lines.length) flush();
      if (!lines.length) first = i + 1;
      lines.push(line);
      return;
    }
    const mark = line.match(/^ {0,3}(`{3,}|~{3,})/);
    if (mark && !fence) {flush(); fence = mark[1]; return;}
    if (fence) {if (line.trim().startsWith(fence) && /^(`+|~+)$/.test(line.trim())) fence=""; return;}
    if (!line.trim() || /^ {0,3}#{1,6}(?:\s|$)/.test(line)) {flush(); return;}
    if (/^\s*(?:[-+*]|\d{1,9}[.)])\s+/.test(line)) flush();
    if (!lines.length) first = i+1;
    lines.push(line.replace(/`[^`]*`/g,""));
  });
  flush();
  if (work.length > maxContexts || new Set(work.map(x=>x.doi)).size > maxDois) throw Error("Use up to "+maxContexts+" citation contexts and "+maxDois+" distinct DOIs per notebook.");
  return work;
}

export function bibKeys(text, keys=new Map(), meta=null){
  // Limit scanning to individual records. Match DOI and URL fields only.
  for(const record of text.split(/(?=@[a-z]+\s*[{(])/gim)){
    const key=record.match(/^\s*@\w+\s*[{(]\s*([\w:.-]+)\s*,/i)?.[1];
    if(!key)continue;
    const doiField=record.match(/(?:^|,)\s*doi\s*=\s*[{"]([^}"]+)/i);
    const urlField=record.match(/(?:^|,)\s*url\s*=\s*[{"]([^}"]+)/i);
    const doi=doiField?.[1].match(doiPattern)?.map(normalize)[0] || urlField?.[1].match(doiPattern)?.map(normalize)[0];
    if(!doi)continue;
    const name="@"+key.toLowerCase();
    if(keys.has(name)&&keys.get(name)!==doi)throw Error("Conflicting companion bibliography keys.");
    keys.set(name,doi);
    if(Array.isArray(meta)){
      const yr=Number(record.match(/(?:^|,)\s*year\s*=\s*[{"]?\s*((?:19|20)\d{2})/i)?.[1]||0);
      const authorRaw=record.match(/(?:^|,)\s*author\s*=\s*[{"]([^}"]+)/i)?.[1]||"";
      const authors=new Set((authorRaw.toLowerCase().match(/[a-z'-]{2,}/g)||[]));
      if(yr&&authors.size)meta.push({doi,authors,year:yr});
    }
  }
  return keys;
}
