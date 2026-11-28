const doiPattern = /10\.\d{4,9}\/[-._;()/:A-Z0-9]+/ig;
function normalize(value) {
  let id = value.toLowerCase().replace(/[.,;:]+$/, "");
  while (id.endsWith(")") && id.split(")").length > id.split("(").length) id = id.slice(0,-1);
  return id;
}
export function plan(text, bibliography=new Map()) {
  if (typeof text !== "string" || !text.trim() || text.length > 24000) throw Error("Enter 1–24,000 characters of Markdown.");
  const work = [];
  let lines = [], first = 0, fence = "";
  function flush() {
    const quote = lines.join(" ").trim();
    const segments=quote.split(/(?<!\bet al\.)(?<!\be\.g\.)(?<!\bi\.e\.)(?<!\bFig\.)(?<!\bDr\.)(?<!\bpp\.)(?<!\bp\.)(?<=[.!?])\s+(?=[A-Z0-9"'(\[])/);
    const contexts=new Map();
    for(const segment of segments){
      const ids=new Set((segment.match(doiPattern)||[]).map(normalize));
      for(const match of segment.matchAll(/\bPMID:\s*(\d{1,9})\b|pubmed\.ncbi\.nlm\.nih\.gov\/(\d{4,9})/gi))ids.add("pmid:"+(match[1]||match[2]));
      for(const match of segment.matchAll(/(?:\barxiv:\s*|arxiv\.org\/abs\/)(\d{4}\.\d{4,5})(?:v\d+)?\b/gi))ids.add("arxiv:"+match[1]);
      for(const id of [...ids])if(/^10\.1101\//i.test(id)){const clean=id.replace(/(?:v\d+)?(?:\.(?:full|abstract|pdf))+$|v\d+$/i,"");if(clean!==id){ids.delete(id);ids.add(clean);}}
      for(const match of segment.matchAll(/\[\[([^\]]+)\]\]|\[([^\]]+)\]/g)){
        const bracket=match[1]||match[2];
        const keys=[bracket,...Array.from(bracket.matchAll(/@([\w:.-]+)/g),m=>"@"+m[1])];
        for(const key of keys){
          const doi=definitions.get(key.toLowerCase())||definitions.get("@"+key.toLowerCase());
          if(doi)ids.add(doi);
        }
      }
      for(const doi of ids){
        if(!contexts.has(doi))contexts.set(doi,[]);
        contexts.get(doi).push(segment);
      }
    }
    if(contexts.size && quote.length>4000)throw Error("Split cited paragraphs longer than 4,000 characters.");
    for(const [doi,context] of contexts)work.push({doi,quote,line:first,mixed:contexts.size>1,context:contexts.size>1?context.join(" "):quote});
    lines = [];
  }
  const sourceLines=text.split(/\r?\n/);
  const definitions=new Map(bibliography), definitionLines=new Set();
  let block="";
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
  sourceLines.forEach((line, i) => {
    if(definitionLines.has(i)){flush();return;}
    const mark = line.match(/^ {0,3}(`{3,}|~{3,})/);
    if (mark && !fence) {flush(); fence = mark[1]; return;}
    if (fence) {if (line.trim().startsWith(fence) && /^(`+|~+)$/.test(line.trim())) fence=""; return;}
    if (!line.trim() || /^ {0,3}#{1,6}(?:\s|$)/.test(line)) {flush(); return;}
    if (/^\s*(?:[-+*]|\d{1,9}[.)])\s+/.test(line)) flush();
    if (!lines.length) first = i+1;
    lines.push(line.replace(/`[^`]*`/g,""));
  });
  flush();
  if (work.length > 12 || new Set(work.map(x=>x.doi)).size > 6) throw Error("Use up to 12 citation contexts and 6 distinct DOIs per notebook.");
  return work;
}

export function bibKeys(text, keys=new Map()){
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
  }
  return keys;
}
