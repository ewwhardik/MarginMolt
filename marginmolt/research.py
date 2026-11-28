"""Bounded metadata investigation and frozen Retraction Watch lookup."""
import gzip
import hashlib
import json
import os
import re
import time
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote, urlsplit

import requests

KINDS = {"retraction","expression-of-concern","reinstatement","correction","erratum","corrigendum"}
HOSTS = {"api.openalex.org","api.semanticscholar.org","www.ebi.ac.uk","api.datacite.org","api.keenable.ai"}

@lru_cache(maxsize=16)
def shard(key):
    path = Path(__file__).parent / "data" / (key + ".bin")
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)

def indexed(doi):
    return shard(hashlib.sha256(doi.encode()).hexdigest()[0]).get(doi, [])

def editorial(source, doi, notice, label, passage):
    paper, record = source.get(doi) or {}, source.get(notice) or {}
    kind = next(x["type"] for x in (paper.get("updated-by") or []) if isinstance(x, dict) and x.get("DOI","").lower()==notice and x.get("type") in KINDS)
    row = next((r for r in indexed(doi) if r[1]==notice),None)
    parts = ((record.get("published") or {}).get("date-parts") or [[]])[0] or []
    date = row[2] if row else "-".join(str(n).zfill(2) for n in parts)
    reason = row[3] if row else "Reason unavailable"
    risk, explanation = "MODERATE", "Check whether the editorial notice affects this use."
    if kind=="reinstatement": risk,explanation="REINSTATED","Verified reinstatement on record."
    elif kind=="expression-of-concern":risk,explanation="EXPRESSION_OF_CONCERN","An editorial concern is on record."
    elif label=="historical":risk,explanation="HISTORICAL","This passage documents the editorial history."
    elif kind=="retraction" and label=="dependent" and re.search("fabricat|falsif|manipulation of results|error in (data|results)",reason,re.I) and re.search("data|result|finding|effect|estimate|measur",passage,re.I):
        risk,explanation="CRITICAL","This passage relies on empirical evidence and the recorded reason concerns data or results."
    return dict(noticeType=kind,noticeTitle=next(iter(record.get("title") or []),""),retractionDate=date,retractionReason=reason,risk=risk,riskExplanation=explanation)

class Investigation:
    def __init__(self, source, checkpoint):
        self.source=source
        self.checkpoint=checkpoint
        self.cache={}
        self.chain_cache={}
        self.remaining=22

    def get(self,url,params=None):
        self.checkpoint()
        target=urlsplit(url)
        if target.scheme!="https" or target.hostname not in HOSTS or target.port or target.username or target.password:
            raise ValueError("Invalid research destination")
        key=(url,repr(params))
        if key in self.cache:return self.cache[key]
        if self.source.records is not None or self.remaining<=0:return {}
        self.remaining-=1
        started=time.monotonic()
        headers={"User-Agent":"MarginMolt/1.0 (https://github.com/ewwhardik/MarginMolt)"}
        if target.hostname=="api.semanticscholar.org" and os.getenv("SEMANTIC_SCHOLAR_API_KEY"):
            headers["x-api-key"]=os.getenv("SEMANTIC_SCHOLAR_API_KEY")
        if target.hostname=="api.openalex.org" and os.getenv("OPENALEX_MAILTO"):
            params={**(params or {}),"mailto":os.getenv("OPENALEX_MAILTO")}
        with self.source.session.get(url,params=params,headers=headers,timeout=(4,8),allow_redirects=False,stream=True) as response:
            if response.status_code!=200:return {}
            data=bytearray()
            for part in response.iter_content(16384):
                self.checkpoint()
                if len(data)+len(part)>320000 or time.monotonic()-started>12:return {}
                data.extend(part)
        self.cache[key]=json.loads(data)
        return self.cache[key]

    def post_json(self,url,payload,extra_headers=None):
        self.checkpoint()
        target=urlsplit(url)
        if target.scheme!="https" or target.hostname not in HOSTS or target.port or target.username or target.password:
            raise ValueError("Invalid research destination")
        key=(url,json.dumps(payload,sort_keys=True))
        if key in self.cache:return self.cache[key]
        if self.source.records is not None or self.remaining<=0:return {}
        self.remaining-=1
        started=time.monotonic()
        headers={"User-Agent":"MarginMolt/1.0 (https://github.com/ewwhardik/MarginMolt)","Content-Type":"application/json"}
        if extra_headers:headers.update(extra_headers)
        with self.source.session.post(url,json=payload,headers=headers,timeout=(4,8),allow_redirects=False,stream=True) as response:
            if response.status_code!=200:return {}
            data=bytearray()
            for part in response.iter_content(16384):
                self.checkpoint()
                if len(data)+len(part)>320000 or time.monotonic()-started>12:return {}
                data.extend(part)
        self.cache[key]=json.loads(data)
        return self.cache[key]

    def resolve(self, identifier):
        if identifier.startswith("pmid:"):
            num=identifier[5:]
            data=self.get("https://www.ebi.ac.uk/europepmc/webservices/rest/search",{"query":"EXT_ID:"+num+" AND SRC:MED","format":"json"}) or {}
            rows=((data.get("resultList") or {}).get("result") or [])
            return [r["doi"].lower() for r in rows if isinstance(r,dict) and str(r.get("id"))==num and r.get("source")=="MED" and r.get("doi")]
        if identifier.startswith("arxiv:"):
            doi="10.48550/arxiv."+identifier[6:]
            data=self.get("https://api.datacite.org/dois/"+quote(doi,safe="")) or {}
            links=(((data.get("data") or {}).get("attributes") or {}).get("relatedIdentifiers") or [])
            return [doi]+[r["relatedIdentifier"].lower() for r in links if isinstance(r,dict) and r.get("relatedIdentifierType")=="DOI" and r.get("relationType") in {"IsVersionOf","IsPreprintOf","IsPublishedIn"} and r.get("relatedIdentifier")][:2]
        if identifier.startswith("10.1101/"):
            links=(((self.source.get(identifier) or {}).get("relation") or {}).get("is-preprint-of") or [])
            return [identifier]+[r["id"].lower() for r in links if isinstance(r,dict) and r.get("id-type")=="doi" and r.get("id")][:2]
        return [identifier]

    def replacements(self,doi):
        from .sources import EvidenceError
        title=next(iter((self.source.get(doi) or {}).get("title") or []),"" )
        if not title:return []
        terms=set(re.findall("[a-z]{5,}",title.lower())) - {"study","paper","using","based","effect","effects","analysis","evidence","experiment"}
        candidates=[]
        data=self.get("https://api.openalex.org/works",{"search":title[:220],"filter":"is_retracted:false,type:article","per_page":10,"select":"doi,display_name,publication_year,cited_by_count,is_retracted,primary_location"}) or {}
        for row in data.get("results") or []:
            candidate=str(row.get("doi") or "").lower().removeprefix("https://doi.org/")
            name=row.get("display_name") or ""
            if not re.fullmatch(r"10\.\d{4,9}/[\w./;():-]+",candidate) or candidate==doi:continue
            if row.get("is_retracted") is not False or ((row.get("primary_location") or {}).get("source") or {}).get("type")!="journal":continue
            candidates.append((candidate,name,row.get("publication_year"),row.get("cited_by_count") or 0))
        if not candidates:
            s2=self.get("https://api.semanticscholar.org/graph/v1/paper/search",{"query":title[:220],"limit":8,"fields":"externalIds,title,year,citationCount,publicationTypes"})
            for row in s2.get("data",[]) or []:
                candidate=((row.get("externalIds") or {}).get("DOI") or "").lower()
                if not re.fullmatch(r"10\.\d{4,9}/[\w./;():-]+",candidate) or candidate==doi:continue
                candidates.append((candidate,row.get("title") or "",row.get("year"),row.get("citationCount") or 0))
        if not candidates:
            kkey=os.getenv("KEENABLE_API_KEY")
            kurl="https://api.keenable.ai/v1/search" if kkey else "https://api.keenable.ai/v1/search/public"
            khdr={"X-API-Key":kkey} if kkey else {"X-Keenable-Title":"MarginMolt"}
            kdata=self.post_json(kurl,{"query":f'"{title[:140]}" replication OR follow-up doi.org',"max_results":6,"disable_cards":True},khdr) or {}
            for row in kdata.get("results") or []:
                if not isinstance(row,dict):continue
                blob=f"{row.get('url','')} {row.get('snippet','')}"
                m=re.search(r"10\.\d{4,9}/[-._;()/:A-Z0-9]+",blob,re.I)
                candidate=m.group(0).rstrip(".,;)").lower() if m else ""
                if not re.fullmatch(r"10\.\d{4,9}/[\w./;():-]+",candidate) or candidate==doi:continue
                candidates.append((candidate,row.get("title") or candidate,None,0))
        ranked=[]
        for candidate,name,year,citations in candidates:
            overlap=len(terms.intersection(re.findall("[a-z]{5,}",name.lower())))
            if overlap<2:continue
            bonus=20 if re.search(r"replicat|systematic review|meta.analysis|follow.up",name,re.I) else 0
            ranked.append((bonus+overlap*3+(1 if citations>=5 else 0),citations,candidate,name,year))
        ranked.sort(reverse=True)
        out=[]
        for _,citations,candidate,name,year in ranked:
            if indexed(candidate):continue
            try:
                if list(self.source.notices(candidate)):continue
            except EvidenceError:
                continue
            out.append(dict(doi=candidate,title=name,year=year,citations=citations,note="Follow-up or topic-matched peer-reviewed study verified non-retracted."))
            if len(out)==3:break
        return out

    def chains(self, passage, reader):
        from .sources import EvidenceError
        if passage.doi not in self.chain_cache:
            parent=self.source.get(passage.doi) or {}
            ids=list(dict.fromkeys(str(ref.get("DOI","")).lower() for ref in (parent.get("reference") or []) if isinstance(ref,dict) and ref.get("DOI")))[:128]
            base=[]
            for doi in ids:
                self.checkpoint()
                if not indexed(doi):continue
                try:
                    notices=list(self.source.notices(doi))
                except EvidenceError as err:
                    base.append(dict(doi=doi,parent=passage.doi,notices=[],contexts=[],verdict="chain_unverified",reason=str(err)))
                    continue
                active={editorial(self.source,doi,n,"ambiguous","")["noticeType"] for n in notices}
                if "retraction" not in active or "reinstatement" in active:continue
                entry=dict(doi=doi,parent=passage.doi,notices=notices,contexts=[],has_dep=False,all_hist=False)
                data=self.get("https://api.semanticscholar.org/graph/v1/paper/DOI:"+quote(passage.doi,safe="")+"/references",{"fields":"externalIds,contexts,intents","limit":100}) or {}
                for edge in data.get("data") or []:
                    if not isinstance(edge,dict):continue
                    if (((edge.get("citedPaper") or {}).get("externalIds") or {}).get("DOI") or "").lower()!=doi:continue
                    for snippet in (edge.get("contexts") or [])[:3]:
                        if not isinstance(snippet,str) or not 0<len(snippet)<=1800:continue
                        label,_=reader.assess(snippet,target={"doi":doi})
                        entry["contexts"].append(dict(quote=snippet,label=label))
                labels=[c["label"] for c in entry["contexts"]]
                entry["has_dep"]="dependent" in labels
                entry["all_hist"]=bool(labels) and all(label=="historical" for label in labels)
                base.append(entry)
            self.chain_cache[passage.doi]=base
        out=[]
        for item in self.chain_cache[passage.doi]:
            chain=dict(doi=item["doi"],parent=passage.doi,line=passage.line,path=passage.path,notices=item["notices"],contexts=item["contexts"],verdict="chain_unverified")
            if "reason" in item:chain["reason"]=item["reason"]
            elif item["has_dep"]:
                if reader.assess(passage.context or passage.text,target={"doi":passage.doi})[0]=="dependent":
                    chain["verdict"]="chain_dependent"
                    if "replacements" not in item:item["replacements"]=self.replacements(item["doi"])
                    chain["replacements"]=item["replacements"]
                else:
                    chain["verdict"]="chain_referenced_retraction"
            elif item["all_hist"]:chain["verdict"]="chain_contrasting_or_historical"
            out.append(chain)
        return out
