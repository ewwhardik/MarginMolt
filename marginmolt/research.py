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
HOSTS = {"api.openalex.org","api.semanticscholar.org","www.ebi.ac.uk","api.datacite.org","api.keenable.ai","api.crossref.org"}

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
    elif kind in {"correction","erratum","corrigendum"} and label!="historical":
        risk,explanation="CORRECTION_ON_RECORD","An editorial correction or erratum is on record; verify whether this passage reflects corrected results."
    elif label=="historical":risk,explanation="HISTORICAL","This passage documents the editorial history."
    elif kind=="retraction" and label=="dependent" and re.search("fabricat|falsif|manipulation of results|error in (data|results)",reason,re.I) and re.search("data|result|finding|effect|estimate|measur",passage,re.I):
        risk,explanation="CRITICAL","This passage relies on empirical evidence and the recorded reason concerns data or results."
    return dict(noticeType=kind,noticeTitle=next(iter(record.get("title") or []),""),retractionDate=date,retractionReason=reason,risk=risk,riskExplanation=explanation)

_STOPWORDS = {
    "study", "paper", "using", "based", "effect", "effects", "analysis",
    "evidence", "toward", "towards", "between", "through", "after", "before",
    "about", "their", "these", "those", "other", "which", "where", "under",
    "among", "across", "results", "findings", "research", "article",
}


def _stem_terms(text):
    out = set()
    for word in re.findall(r"[a-z]{4,}", str(text or "").lower()):
        if word in _STOPWORDS:
            continue
        stem = re.sub(r"(?:ations?|ingly|edly|ies|ied|ing|ers|ly|ed|es|s)$", "", word)
        out.add(stem if len(stem) >= 4 else word)
    return out


HOSTS.update({"api.osv.dev","cveawg.mitre.org","pypi.org","registry.npmjs.org","endoflife.date","api.github.com","api.fda.gov","clinicaltrials.gov","data.sec.gov","www.federalregister.gov","archive.org"})

class Investigation:
    def __init__(self, source, checkpoint):
        self.source=source
        self.checkpoint=checkpoint
        self.cache={}
        self.chain_cache={}
        self.remaining=36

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
        if target.hostname=="data.sec.gov":headers["User-Agent"]="MarginMolt/1.0 ("+(os.getenv("SEC_CONTACT") or "audit@marginmolt.dev")+")"
        if target.hostname=="api.semanticscholar.org" and os.getenv("SEMANTIC_SCHOLAR_API_KEY"):
            headers["x-api-key"]=os.getenv("SEMANTIC_SCHOLAR_API_KEY")
        if target.hostname=="api.openalex.org" and os.getenv("OPENALEX_MAILTO"):
            params={**(params or {}),"mailto":os.getenv("OPENALEX_MAILTO")}
        with self.source.session.get(url,params=params,headers=headers,timeout=(4,8),allow_redirects=False,stream=True) as response:
            if response.status_code==404:
                self.cache[key]=None
                return None
            if response.status_code!=200:return {}
            data=bytearray()
            for part in response.iter_content(16384):
                self.checkpoint()
                if len(data)+len(part)>1500000 or time.monotonic()-started>12:return {}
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
                if len(data)+len(part)>1500000 or time.monotonic()-started>12:return {}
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

    def resolve_author_year(self, author1, author2, year):
        """Strict opt-in Author-Year resolver accepting only unambiguous surname+year matches."""
        from .sources import DOI, identifier
        a1 = author1.lower().strip()
        a2 = author2.lower().strip() if author2 else None
        yr = int(year)
        if self.source.records is not None:
            hits = []
            for doi, rec in self.source.records.items():
                if not isinstance(rec, dict) or not DOI.fullmatch(doi):
                    continue
                pub_yr = (((rec.get("published") or {}).get("date-parts") or [[None]])[0] or [None])[0]
                if pub_yr != yr:
                    continue
                surnames = {str(a.get("family") or "").lower() for a in (rec.get("author") or []) if isinstance(a, dict)}
                if a1 in surnames and (not a2 or a2 in surnames):
                    hits.append((int(rec.get("is-referenced-by-count") or 0), doi, next(iter(rec.get("title") or []), doi)))
            hits.sort(reverse=True)
            if len(hits) == 1 or (len(hits) >= 2 and hits[0][0] >= max(5, 5 * hits[1][0])):
                return hits[0][1], hits[0][2]
            return None, "ambiguous"
        q = f"{author1} {author2 or ''}".strip()
        data = self.get("https://api.openalex.org/works", {"search": q, "filter": f"publication_year:{yr},type:article", "per_page": 6, "select": "doi,display_name,publication_year,cited_by_count,authorships"}) or {}
        matches = []
        for row in data.get("results") or []:
            if not isinstance(row, dict) or row.get("publication_year") != yr:
                continue
            cid = identifier(str(row.get("doi") or "").removeprefix("https://doi.org/"))
            if not DOI.fullmatch(cid):
                continue
            authors_text = " ".join(str(((au.get("author") or {}).get("display_name") or "")).lower() for au in (row.get("authorships") or []))
            surnames = set(re.findall(r"[a-z'-]{2,}", authors_text))
            if a1 in surnames and (not a2 or a2 in surnames):
                matches.append((int(row.get("cited_by_count") or 0), cid, row.get("display_name") or cid))
        matches.sort(reverse=True)
        if len(matches) == 1 or (len(matches) >= 2 and matches[0][0] >= max(5, 5 * matches[1][0])):
            return matches[0][1], matches[0][2]
        return None, "ambiguous"

    def replacements(self,doi):
        from .sources import DOI, EvidenceError, identifier
        paper = self.source.get(doi) or {}
        title=next(iter(paper.get("title") or []),"" )
        if not title:return []
        terms = _stem_terms(title)
        raw_words = [w for w in re.findall(r"[a-z]{5,}", title.lower()) if w not in _STOPWORDS]
        candidates = []
        seen = {doi} | {str(x.get("DOI") or "").lower() for x in (paper.get("updated-by") or []) if isinstance(x, dict)}

        def add_candidate(cid,name,year,citations,from_cites=False,from_keenable=False,extra_text=""):
            cid=identifier(str(cid or "").removeprefix("https://doi.org/"))
            if not DOI.fullmatch(cid) or cid in seen:return
            seen.add(cid)
            candidates.append((cid,name or cid,year,citations or 0,from_cites,from_keenable,extra_text))

        work=self.get("https://api.openalex.org/works/https://doi.org/"+quote(doi,safe=""),{"select":"id,related_works"}) or {}
        short_id=str(work.get("id") or "").rsplit("/",1)[-1] if isinstance(work,dict) else ""
        if short_id and re.fullmatch(r"W\d+",short_id):
            cited=self.get("https://api.openalex.org/works",{"filter":f"cites:{short_id},is_retracted:false,type:article","sort":"cited_by_count:desc","per_page":8,"select":"doi,display_name,publication_year,cited_by_count,is_retracted,primary_location,abstract_inverted_index"}) or {}
            for row in cited.get("results") or []:
                if not isinstance(row,dict) or row.get("is_retracted") is not False:continue
                src_type=((row.get("primary_location") or {}).get("source") or {}).get("type")
                if src_type not in (None,"journal"):continue
                idx=row.get("abstract_inverted_index") or {}
                snippet=" ".join(idx.keys()) if isinstance(idx,dict) else ""
                add_candidate(row.get("doi"),row.get("display_name") or "",row.get("publication_year"),row.get("cited_by_count"),from_cites=True,extra_text=snippet)

        data=self.get("https://api.openalex.org/works",{"search":title[:220],"filter":"is_retracted:false,type:article","per_page":10,"select":"doi,display_name,publication_year,cited_by_count,is_retracted,primary_location"}) or {}
        for row in data.get("results") or []:
            if not isinstance(row,dict) or row.get("is_retracted") is not False:continue
            src_type=((row.get("primary_location") or {}).get("source") or {}).get("type")
            if src_type not in (None,"journal"):continue
            add_candidate(row.get("doi"),row.get("display_name") or "",row.get("publication_year"),row.get("cited_by_count"))

        def score_candidates():
            scored=[]
            for candidate,name,year,citations,from_cites,from_keenable,extra_text in candidates:
                overlap=terms.intersection(_stem_terms(f"{name} {extra_text}"))
                if not overlap and from_cites and citations>=50 and re.search(r"replicat|irregular|reproduc|retract|follow",f"{name} {extra_text}",re.I):
                    pass
                elif len(overlap)<(1 if (from_cites or from_keenable) else 2):
                    continue
                bonus=(20 if re.search(r"replicat|systematic review|meta.analysis|follow.up|irregular|reproduc",name,re.I) else 0)+(12 if from_cites else 0)+(10 if citations>=20 else 6 if citations>=5 else 0)
                scored.append((bonus+len(overlap)*3,citations,candidate,name,year,sorted(overlap)))
            scored.sort(key=lambda item:(item[0],item[1]),reverse=True)
            return scored

        def collect_verified(scored_list, out):
            seen_out = {x["doi"] for x in out}
            for _, citations, candidate, name, year, overlap in scored_list:
                if candidate in seen_out or indexed(candidate):
                    continue
                try:
                    current = self.source.get(candidate)
                    if list(self.source.notices(candidate)):
                        continue
                except EvidenceError:
                    continue
                if any(isinstance(u, dict) and u.get("type") in KINDS for u in (current.get("update-to") or [])):
                    continue
                title_out = next(iter(current.get("title") or []), "") or name
                if re.match(r"^(?:retraction|erratum|corrigendum|expression of concern|withdrawn|science retracts)\b", title_out, re.I):
                    continue
                title_overlap = sorted(terms.intersection(_stem_terms(title_out)))
                if not title_overlap and not re.search(r"replicat|reproduc|irregular|reanaly|follow.up", title_out, re.I):
                    continue
                year = year or (((current.get("published") or {}).get("date-parts") or [[None]])[0] or [None])[0]
                citations = citations or int(current.get("is-referenced-by-count") or 0)
                why = (", ".join((title_overlap or overlap)[:4]) if (title_overlap or overlap) else "cites target work")
                out.append(dict(doi=candidate, title=title_out, year=year, citations=citations, note=f"Follow-up or topic-matched peer-reviewed study ({why}) verified non-retracted."))
                seen_out.add(candidate)
                if len(out) == 3:
                    break

        out = []
        collect_verified(score_candidates(), out)
        if not out:
            s2 = self.get("https://api.semanticscholar.org/graph/v1/paper/search", {"query": title[:220], "limit": 8, "fields": "externalIds,title,year,citationCount,publicationTypes"}) or {}
            for row in s2.get("data", []) or []:
                if not isinstance(row, dict):
                    continue
                add_candidate(((row.get("externalIds") or {}).get("DOI") or ""), row.get("title") or "", row.get("year"), row.get("citationCount"))
            collect_verified(score_candidates(), out)
        if not out:
            kkey = os.getenv("KEENABLE_API_KEY")
            kurl = "https://api.keenable.ai/v1/search" if kkey else "https://api.keenable.ai/v1/search/public"
            khdr = {"X-API-Key": kkey} if kkey else {"X-Keenable-Title": "MarginMolt"}
            query_terms = " ".join(raw_words[:6]) if raw_words else title[:140]
            kdata = self.post_json(kurl, {"query": f"{query_terms} replication OR follow-up doi.org", "max_results": 6, "disable_cards": True}, khdr) or {}
            for row in kdata.get("results") or []:
                if not isinstance(row, dict):
                    continue
                blob = f"{row.get('url','')} {row.get('snippet','')}"
                for found in DOI.findall(blob):
                    add_candidate(found, row.get("title") or "", None, 0, from_keenable=True, extra_text=row.get("snippet") or "")
            collect_verified(score_candidates(), out)
        if not out and self.source.records is None:
            pub_yr = (((paper.get("published") or {}).get("date-parts") or [[None]])[0] or [None])[0]
            cr_filter = f"type:journal-article,from-pub-date:{int(pub_yr)}-01-01" if isinstance(pub_yr, int) else "type:journal-article"
            cr_data = (self.get("https://api.crossref.org/works", {"query.title": title[:220], "rows": "12", "filter": cr_filter, "select": "DOI,title,published,is-referenced-by-count,updated-by,update-to"}) or {}).get("message") or {}
            for row in cr_data.get("items") or []:
                if not isinstance(row, dict) or row.get("updated-by") or row.get("update-to"):
                    continue
                cites = int(row.get("is-referenced-by-count") or 0)
                row_title = next(iter(row.get("title") or []), "")
                if cites < 3 or (row_title and row_title.isupper()):
                    continue
                row_yr = (((row.get("published") or {}).get("date-parts") or [[None]])[0] or [None])[0]
                add_candidate(row.get("DOI"), row_title, row_yr, cites)
            collect_verified(score_candidates(), out)
        return out

    def chains(self, passage, reader):
        from .sources import EvidenceError
        if passage.doi not in self.chain_cache:
            parent=self.source.get(passage.doi) or {}
            parent_title=next(iter(parent.get("title") or []),"" )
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
                        entry["contexts"].append(dict(quote=snippet,label=label,source="s2"))
                if not entry["contexts"]:
                    target_rec=self.source.get(doi) or {}
                    target_author=str(((target_rec.get("author") or [{}])[0] or {}).get("family") or "")
                    target_terms=_stem_terms(next(iter(target_rec.get("title") or []),"" ))
                    kkey=os.getenv("KEENABLE_API_KEY")
                    kurl="https://api.keenable.ai/v1/search" if kkey else "https://api.keenable.ai/v1/search/public"
                    khdr={"X-API-Key":kkey} if kkey else {"X-Keenable-Title":"MarginMolt"}
                    q=f'{parent_title[:80]} "{target_author}" {doi}'.strip() if target_author else f"{parent_title[:80]} {passage.doi} {doi}".strip()
                    kdata=self.post_json(kurl,{"query":q,"max_results":5,"disable_cards":True},khdr) or {}
                    for row in kdata.get("results") or []:
                        if not isinstance(row,dict):continue
                        snippet=re.sub(r"\s+"," ",str(row.get("snippet") or "")).strip()
                        if not 0<len(snippet)<=1800:continue
                        low=snippet.lower()
                        if not (doi in low or (target_author and target_author.lower() in low and re.search(r"retract|irregular|cite|replicat|previous|follow",low))):continue
                        label,_=reader.assess(snippet,target={"doi":doi})
                        entry["contexts"].append(dict(quote=snippet,label=label,source="keenable"))
                        if len(entry["contexts"])>=2:break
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

    def topic_watch(self, query_or_orcid, limit=12):
        """Monitor retracted literature matching a keyword topic or ORCID author ID."""
        from .sources import DOI, EvidenceError, identifier
        q = str(query_or_orcid or "").strip()
        if not q or len(q) > 200:
            raise ValueError("Provide a topic keyword or ORCID ID (1-200 characters)")
        self.checkpoint()
        orcid_m = re.fullmatch(r"(?:https?://orcid\.org/)?(\d{4}-\d{4}-\d{4}-\d{3}[\dX])", q, re.I)
        if orcid_m:
            params = {
                "filter": f"author.orcid:{orcid_m.group(1).upper()},is_retracted:true",
                "sort": "publication_date:desc",
                "per_page": str(min(limit, 15)),
                "select": "doi,display_name,publication_year,publication_date,cited_by_count,primary_location",
            }
        else:
            params = {
                "search": q,
                "filter": "is_retracted:true",
                "sort": "cited_by_count:desc",
                "per_page": str(min(limit, 15)),
                "select": "doi,display_name,publication_year,publication_date,cited_by_count,primary_location",
            }
        try:
            data = self.get("https://api.openalex.org/works", params) or {}
        except Exception:
            data = {}
        results = []
        seen_topic = set()

        def push_topic(doi, title, year, dt, citations, journal, verified_notices=None):
            doi = identifier(str(doi or "").removeprefix("https://doi.org/"))
            if not DOI.fullmatch(doi) or doi in seen_topic:
                return
            seen_topic.add(doi)
            idx = indexed(doi)
            notices = list(verified_notices or [])
            if not notices:
                try:
                    if self.source.records is None or doi in self.source.records:
                        notices = list(self.source.notices(doi))
                except EvidenceError:
                    pass
            reason = idx[0][3] if idx else ("Verified Crossref notice" if notices else "Flagged retracted in scholarly index")
            results.append(dict(
                doi=doi,
                title=title or doi,
                year=year,
                date=dt or "",
                citations=int(citations or 0),
                journal=journal or "",
                notices=notices or ([r[1] for r in idx] if idx else []),
                verified=bool(notices),
                reason=reason,
            ))

        for row in data.get("results") or []:
            if not isinstance(row, dict):
                continue
            source_name = ((row.get("primary_location") or {}).get("source") or {}).get("display_name") or ""
            push_topic(row.get("doi"), row.get("display_name"), row.get("publication_year"), row.get("publication_date"), row.get("cited_by_count"), source_name)

        if not results and not orcid_m and self.source.records is None:
            cand_dois = []
            try:
                cr = (self.get("https://api.crossref.org/works", {"query": q, "rows": "10", "filter": "update-type:retraction", "select": "DOI,update-to"}) or {}).get("message") or {}
                for row in cr.get("items") or []:
                    if not isinstance(row, dict):
                        continue
                    for u in row.get("update-to") or []:
                        if isinstance(u, dict) and u.get("type") in KINDS and u.get("DOI"):
                            cand_dois.append(u["DOI"])
            except Exception:
                pass
            kkey = os.getenv("KEENABLE_API_KEY")
            kurl = "https://api.keenable.ai/v1/search" if kkey else "https://api.keenable.ai/v1/search/public"
            khdr = {"X-API-Key": kkey} if kkey else {"X-Keenable-Title": "MarginMolt"}
            kdata = self.post_json(kurl, {"query": f"{q} retracted study doi.org", "max_results": 6, "disable_cards": True}, khdr) or {}
            for row in kdata.get("results") or []:
                if isinstance(row, dict):
                    cand_dois.extend(DOI.findall(f"{row.get('url','')} {row.get('snippet','')}"))
            for d in dict.fromkeys(identifier(x) for x in cand_dois):
                idx = indexed(d)
                try:
                    notices = list(self.source.notices(d))
                    doc = self.source.get(d)
                except EvidenceError:
                    continue
                if idx or notices:
                    pub_yr = (((doc.get("published") or {}).get("date-parts") or [[None]])[0] or [None])[0]
                    push_topic(d, next(iter(doc.get("title") or []), d), pub_yr, "", doc.get("is-referenced-by-count") or 0, next(iter(doc.get("container-title") or []), ""), notices)
                    if len(results) >= limit:
                        break
        return results


def build_atom_feed(query, items):
    """Build a standalone RFC 4287 Atom 1.0 XML feed for retracted topic/ORCID alerts."""
    from xml.sax.saxutils import escape
    updated = items[0].get("date") or "2026-01-01" if items else "2026-01-01"
    if len(updated) == 10:
        updated += "T00:00:00Z"
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<feed xmlns="http://www.w3.org/2005/Atom">',
        f'  <title>MarginMolt Integrity Watch — {escape(str(query))}</title>',
        f'  <id>urn:marginmolt:watch:{escape(re.sub(r"[^a-zA-Z0-9._-]", "_", str(query)))}</id>',
        f'  <updated>{escape(updated)}</updated>',
    ]
    for item in items:
        doi = item["doi"]
        dt = item.get("date") or (f"{item['year']}-01-01" if item.get("year") else "2026-01-01")
        if len(dt) == 10:
            dt += "T00:00:00Z"
        summary = f"Citations: {item.get('citations', 0)} | Verified Crossref notices: {len(item.get('notices') or [])} | {item.get('reason', '')}"
        lines.extend([
            "  <entry>",
            f"    <title>{escape(str(item.get('title') or doi))}</title>",
            f'    <link href="https://doi.org/{escape(doi)}"/>',
            f"    <id>https://doi.org/{escape(doi)}</id>",
            f"    <updated>{escape(dt)}</updated>",
            f"    <summary>{escape(summary)}</summary>",
            "  </entry>",
        ])
    lines.append("</feed>")
    return "\n".join(lines)
