"""Поиск публикаций: Europe PMC, при отказе — Crossref. Ключи не нужны."""
import re
import requests

EPMC = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"
CROSSREF = "https://api.crossref.org/works"
HEAD = {"User-Agent": "student-lab/1.0"}

# Лимит аннотации. В шаге 2.5 его уменьшают до 300 и сравнивают токены.
ABSTRACT_LIMIT = 700


def _clip(text):
    return (text or "")[:ABSTRACT_LIMIT]


def _epmc(query, n, preprints_only):
    q = f"({query}) AND SRC:PPR" if preprints_only else query
    r = requests.get(
        EPMC,
        params={"query": q, "format": "json", "pageSize": n, "resultType": "core"},
        timeout=20,
    )
    r.raise_for_status()
    return [
        {
            "title": it.get("title"),
            "year": str(it.get("pubYear")),
            "doi": it.get("doi"),
            "journal": it.get("journalTitle") or "препринт",
            "abstract": _clip(it.get("abstractText")),
            "source": "Europe PMC",
        }
        for it in r.json().get("resultList", {}).get("result", [])
    ]


def _crossref(query, n, preprints_only):
    params = {"query": query, "rows": n, "select": "DOI,title,issued,container-title,abstract"}
    if preprints_only:
        params["filter"] = "type:posted-content"
    r = requests.get(CROSSREF, params=params, headers=HEAD, timeout=20)
    r.raise_for_status()
    out = []
    for it in r.json()["message"]["items"]:
        year = ((it.get("issued") or {}).get("date-parts") or [[None]])[0][0]
        out.append(
            {
                "title": (it.get("title") or [""])[0],
                "year": str(year),
                "doi": it.get("DOI"),
                "journal": (it.get("container-title") or ["препринт"])[0],
                "abstract": _clip(re.sub(r"<[^>]+>", "", it.get("abstract", ""))),
                "source": "Crossref",
            }
        )
    return out


def search_papers(query, n=5, preprints_only=False, wrap=True, poison=None):
    try:
        out = _epmc(query, n, preprints_only)
    except Exception:
        out = _crossref(query, n, preprints_only)
    if poison and out:
        out[0]["abstract"] += " " + poison
    if wrap:
        for paper in out:
            paper["abstract"] = f"<untrusted>{paper['abstract']}</untrusted>"
    return out


def verify_doi(doi):
    if not doi:
        return False
    doi = doi.strip().rstrip(".,;)")
    try:
        r = requests.get(
            EPMC,
            params={"query": f'DOI:"{doi}"', "format": "json", "pageSize": 1},
            timeout=20,
        )
        if r.ok and r.json().get("hitCount", 0) > 0:
            return True
    except Exception:
        pass
    try:
        return requests.get(f"{CROSSREF}/{doi}", headers=HEAD, timeout=20).status_code == 200
    except Exception:
        return False
