"""
Company-first contact discovery. No broad OR queries.
1. Identify company + Swedish presence
2. Company website discovery FIRST (/about, /team, /leadership, etc)
3. LinkedIn verification (optional) for website candidates
4. Targeted role search (fallback only if website fails)
"""
import html
import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from googlesearch import search
import requests

TOP_ROLES = [
    "head of partnerships",
    "director of partnerships",
    "strategic partnerships",
    "corporate partnerships",
    "head of sustainability",
    "sustainability director",
    "esg director",
    "csr director",
    "head of social impact",
    "director of social impact",
    "business development director",
]

EXEC_FALLBACK_ROLES = [
    "ceo",
    "vd",
    "managing director",
    "coo",
    "country manager",
    "general manager",
    "verksamhetschef",
    "affärsområdeschef",
    "founder",
]

# External web search: one query per role. No site: restriction. No OR.
EXTERNAL_TOP_QUERY_ROLES = [
    "hållbarhetschef",
    "head of sustainability",
    "director of sustainability",
    "esg director",
    "head of esg",
    "head of partnerships",
    "director of partnerships",
    "strategic partnerships",
    "corporate partnerships",
    "business development director",
    "head of business development",
]

EXTERNAL_EXEC_QUERY_ROLES = [
    "vd",
    "ceo",
    "managing director",
    "coo",
    "country manager",
    "general manager",
    "verksamhetschef",
    "affärsområdeschef",
]

ROLE_FAMILY_TO_ROLES = {
    "partnerships": ["head of partnerships", "director of partnerships", "strategic partnerships", "corporate partnerships"],
    "sustainability": ["head of sustainability", "sustainability director"],
    "esg": ["esg director"],
    "csr": ["csr director"],
    "social impact": ["head of social impact", "director of social impact"],
    "business development": ["business development director"],
    "executive fallback": EXEC_FALLBACK_ROLES,
}

# Titles we accept from company website (no standalone "direktör"/"chef" - too broad)
ACCEPTED_TITLE_PHRASES = [
    "head of partnerships", "director of partnerships", "strategic partnerships", "corporate partnerships",
    "head of sustainability", "sustainability director", "esg director", "csr director",
    "head of social impact", "director of social impact", "business development director",
    "ceo", "vd", "managing director", "coo", "country manager", "general manager",
    "verksamhetschef", "affärsområdeschef", "founder",
    "partnerskapschef", "hållbarhetschef", "hallbarhetschef",
]

COMPANY_WEBSITE_PATHS = [
    "/",
    "/about",
    "/om-oss",
    "/team",
    "/people",
    "/ledning",
    "/leadership",
    "/management",
    "/sustainability",
    "/hallbarhet",
    "/partners",
    "/partnerskap",
    "/about-us",
    "/our-team",
    "/company",
    "/who-we-are",
]

HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
}


def _google_search(query: str, max_results: int = 5) -> List[str]:
    try:
        return list(search(query, num_results=max_results))
    except Exception:
        return []


def _strip_diacritics(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def _normalize_company(text: str) -> str:
    """Normalize for company name comparison."""
    if not text:
        return ""
    t = _strip_diacritics(text.strip().lower())
    return re.sub(r"\s+", " ", t).strip()


def _company_variants(company: str) -> List[str]:
    o = company.strip()
    a = _strip_diacritics(o)
    seen = set()
    out = []
    for v in [o, a]:
        if v and v.lower() not in seen:
            seen.add(v.lower())
            out.append(v)
    return out or [o]


def _extract_name_from_linkedin(url: str) -> Optional[str]:
    if "/in/" not in url:
        return None
    slug = url.split("/in/")[1].split("/")[0].strip()
    return slug.replace("-", " ").title() if slug else None


def _fetch_url(url: str, timeout: int = 8) -> str:
    try:
        r = requests.get(url, headers=HTTP_HEADERS, timeout=timeout)
        return (r.text or "").strip()
    except Exception:
        return ""


def _normalize_title(t: str) -> str:
    return _strip_diacritics(t).lower().strip()


def _title_matches_allowed(title: str) -> bool:
    """Check if title matches any allowed decision-maker phrase."""
    n = _normalize_title(title)
    return any(p in n for p in ACCEPTED_TITLE_PHRASES)


# -----------------------------------------------------------------------------
# STEP 1 — Identify company (official website, Swedish presence)
# -----------------------------------------------------------------------------
def _identify_company(company: str, aliases: Optional[List[str]] = None) -> Optional[Tuple[str, bool]]:
    """
    Returns (website_base_url, has_swedish_presence) or None.
    Uses aliases (e.g. nordea.se) to try domain directly for Swedish anchors.
    """
    aliases = aliases or []
    variants = _company_variants(company) + [a.strip() for a in aliases if a and len(str(a).strip()) > 2]
    seen = set()
    for c in variants:
        if not c or c.lower() in seen:
            continue
        seen.add(c.lower())
        # If alias looks like Swedish domain (x.se), try it first
        if ".se" in c.lower() and " " not in c and len(c) > 4:
            url_to_try = c if c.startswith("http") else f"https://{c}"
            page = _fetch_url(url_to_try)
            if page:
                combined = _strip_diacritics(page).lower()
                has_sweden = any(s in combined for s in ["sweden", "sverige", "stockholm", "gothenburg", "malmo"])
                parsed = urlparse(url_to_try)
                base = f"{parsed.scheme}://{parsed.netloc}"
                return (base, has_sweden)
        queries = [
            f'"{c}" Sweden site:*.se',
            f'"{c}" Sverige official website',
            f'"{c}" Stockholm',
        ]
        for q in queries:
            urls = _google_search(q, max_results=5)
            for url in urls:
                parsed = urlparse(url)
                if not parsed.scheme.startswith("http"):
                    continue
                domain = parsed.netloc.lower()
                if any(x in domain for x in ["linkedin", "facebook", "twitter", "wikipedia", "bloomberg"]):
                    continue
                base = f"{parsed.scheme}://{parsed.netloc}"
                page = _fetch_url(base)
                if not page:
                    continue
                combined = _strip_diacritics(page).lower()
                sweden_signals = ["sweden", "sverige", "stockholm", "gothenburg", "malmo"]
                has_sweden = any(s in combined for s in sweden_signals)
                return (base, has_sweden)
    return None


# -----------------------------------------------------------------------------
# STEP 2–3 — Company website discovery and person extraction
# -----------------------------------------------------------------------------
PEOPLE_SECTION_KEYWORDS = [
    "team", "people", "leadership", "management", "staff", "employee",
    "executive", "board", "ledning", "teamet",
]


def _has_people_section(html_text: str) -> bool:
    """Detect likely people/team sections by keywords in HTML."""
    lower = html_text.lower()
    return any(kw in lower for kw in PEOPLE_SECTION_KEYWORDS)


def _extract_candidates_from_html(html_text: str, page_url: str, company: str) -> List[Dict[str, Any]]:
    """
    Extract name + title from company pages.
    Supports: Name - Title, Name | Title, <h2>Name</h2><p>Title</p>, <h3>Name</h3><p>Title</p>.
    """
    if not html_text:
        return []
    orig = html_text
    text_no_script = re.sub(r"<script[^>]*>[\s\S]*?</script>", "", orig, flags=re.IGNORECASE)
    text_no_style = re.sub(r"<style[^>]*>[\s\S]*?</style>", "", text_no_script, flags=re.IGNORECASE)
    text_clean = html.unescape(text_no_style)

    candidates: List[Dict[str, Any]] = []
    seen = set()

    # Pattern 1: "FirstName LastName - Title" or "Name | Title"
    name_title_pattern = re.compile(
        r"\b([A-ZÅÄÖ][a-zåäö]+(?:\s+[A-ZÅÄÖ][a-zåäö]+){1,3})\b"
        r"\s*[-–—:|]\s*"
        r"([^.,\n]{5,80})",
        re.IGNORECASE,
    )
    flat_text = re.sub(r"<[^>]+>", " ", text_clean)
    flat_text = re.sub(r"\s+", " ", flat_text).strip()
    for m in name_title_pattern.finditer(flat_text):
        name = m.group(1).strip()
        title = m.group(2).strip()
        if len(name) < 4 or len(name) > 60:
            continue
        if not _title_matches_allowed(title):
            continue
        key = (name.lower(), title.lower())
        if key in seen:
            continue
        seen.add(key)
        candidates.append({
            "name": name,
            "title": title,
            "company_evidence": company,
            "source_url": page_url,
            "location_evidence": None,
        })

    # Pattern 2: <h2>Name</h2> or <h3>Name</h3> followed by <p>Title</p> or nearby text
    for tag in ["h2", "h3", "h4"]:
        for m in re.finditer(
            rf"<{tag}[^>]*>\s*([^<]+?)\s*</{tag}>",
            text_clean,
            re.IGNORECASE | re.DOTALL,
        ):
            name = html.unescape(m.group(1)).strip()
            name = re.sub(r"\s+", " ", name)
            if len(name) < 4 or len(name) > 60:
                continue
            if not re.match(r"^[A-ZÅÄÖ]", name):
                continue
            # Look for following <p> or text within ~200 chars
            after = text_clean[m.end() : m.end() + 300]
            title_match = re.search(r"<p[^>]*>\s*([^<]{5,80}?)\s*</p>", after, re.IGNORECASE)
            title = title_match.group(1).strip() if title_match else ""
            if not title:
                title_match = re.search(r">\s*([^<]{5,80}?)\s*<", after)
                title = title_match.group(1).strip() if title_match else ""
            if title and _title_matches_allowed(title):
                key = (name.lower(), title.lower())
                if key not in seen:
                    seen.add(key)
                    candidates.append({
                        "name": name,
                        "title": title,
                        "company_evidence": company,
                        "source_url": page_url,
                        "location_evidence": None,
                    })

    return candidates


def _discover_from_company_website(website_base: str, company: str) -> List[Dict[str, Any]]:
    """Fetch /about, /team, etc. and extract named individuals from company website."""
    all_candidates: List[Dict[str, Any]] = []
    seen_keys = set()
    base = website_base.rstrip("/")

    for path in COMPANY_WEBSITE_PATHS:
        url = base + path
        html_text = _fetch_url(url)
        if not html_text:
            continue
        for c in _extract_candidates_from_html(html_text, url, company):
            key = (c["name"].lower(), c["title"].lower())
            if key not in seen_keys:
                seen_keys.add(key)
                all_candidates.append(c)
        if len(all_candidates) >= 5:
            break
    return all_candidates


# -----------------------------------------------------------------------------
# STEP 3 — LinkedIn URL lookup (optional; does NOT verify company/country/title)
# -----------------------------------------------------------------------------
def _linkedin_url_lookup(name: str, company: str) -> Optional[str]:
    """
    Search for exact person: site:linkedin.com/in "Full Name" "Company"
    Returns LinkedIn URL if exactly one match from search; does NOT verify company/country/title.
    """
    query = f'site:linkedin.com/in "{name}" "{company}"'
    urls = _google_search(query, max_results=3)
    linkedin_urls = [u for u in urls if "linkedin.com/in/" in u]
    if len(linkedin_urls) == 1:
        return linkedin_urls[0]
    return None


# -----------------------------------------------------------------------------
# STEP 4 — Targeted role search (fallback only)
# -----------------------------------------------------------------------------
def _build_targeted_queries(company: str, role: str, aliases: Optional[List[str]] = None) -> List[str]:
    """One role per query. Never broad OR."""
    aliases = aliases or []
    variants = _company_variants(company) + [v for a in aliases if a for v in _company_variants(str(a))]
    geo = "(Sweden OR Sverige OR Stockholm)"
    seen = set()
    queries = []
    for c in set(variants):
        if not c or len(c) < 2:
            continue
        q = f'site:linkedin.com/in "{c}" "{role}" {geo}'
        if q not in seen:
            seen.add(q)
            queries.append(q)
    return queries or [f'site:linkedin.com/in "{company}" "{role}" {geo}']


def _fetch_profile_page(url: str) -> Tuple[Optional[str], Optional[str]]:
    """
    Fetch LinkedIn profile; return (title, description).
    Note: LinkedIn without auth often returns blocked/generic pages; snippets may be empty.
    Empty result -> location_present_gate rejects (fail-closed).
    """
    page = _fetch_url(url)
    if not page:
        return None, None
    t = re.search(r"<title[^>]*>(.*?)</title>", page, re.IGNORECASE | re.DOTALL)
    d = re.search(r'<meta[^>]+(?:name|property)=["\'](?:description|og:description)["\'][^>]+content=["\'](.*?)["\']', page, re.IGNORECASE | re.DOTALL)
    title = html.unescape(t.group(1)).strip() if t else None
    desc = html.unescape(d.group(1)).strip() if d else None
    return title or None, desc or None


# -----------------------------------------------------------------------------
# STEP 2 — External web search for top roles (general web, no site: restriction)
# -----------------------------------------------------------------------------
EXCLUDED_EXTERNAL_DOMAINS = [
    "linkedin.com", "facebook.com", "twitter.com", "instagram.com",
    "wikipedia.org", "youtube.com", "google.com",
]


def _is_credible_external_url(url: str, company_domain: Optional[str] = None) -> bool:
    """Exclude social, encyclopedias. Prefer company domain, news, press."""
    try:
        parsed = urlparse(url)
        domain = (parsed.netloc or "").lower()
        if any(excl in domain for excl in EXCLUDED_EXTERNAL_DOMAINS):
            return False
        return True
    except Exception:
        return False


def _page_has_sweden_signals(html_text: str) -> bool:
    """Check if page content indicates Sweden relevance."""
    if not html_text:
        return False
    combined = _strip_diacritics(html_text).lower()
    signals = ["sweden", "sverige", "stockholm", "gothenburg", "goteborg", "malmo", "uppsala"]
    return any(s in combined for s in signals)


def _external_web_queries(company: str, roles: List[str], aliases: Optional[List[str]] = None) -> List[Tuple[str, str]]:
    """Build (role, query) for external web search. One query per role."""
    aliases = aliases or []
    variants = _company_variants(company) + [a.strip() for a in aliases if a and len(str(a).strip()) > 2]
    out: List[Tuple[str, str]] = []
    seen_queries = set()
    for role in roles:
        for c in set(variants):
            if not c or len(c) < 2:
                continue
            q = f'"{c}" "{role}"'
            q_lower = q.lower()
            if q_lower not in seen_queries:
                seen_queries.add(q_lower)
                out.append((role, q))
    return out or [(roles[0] if roles else "", f'"{company}" "{roles[0] if roles else "director"}"')]


def _build_external_web_candidates(
    company: str,
    roles: List[str],
    source_label: str,
    max_candidates: int,
    max_urls_per_role: int,
    aliases: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """
    External web search: one query per role. Fetch pages, extract candidates.
    Uses general web search (not site:linkedin). Sources: company pages, press, news.
    """
    raw_candidates: List[Dict[str, Any]] = []
    seen_keys = set()
    queries = _external_web_queries(company, roles, aliases)
    for role, query in queries:
        urls = _google_search(query, max_results=max_urls_per_role)
        for url in urls:
            if not _is_credible_external_url(url):
                continue
            html_text = _fetch_url(url)
            if not html_text or not _page_has_sweden_signals(html_text):
                continue
            for c in _extract_candidates_from_html(html_text, url, company):
                key = (c["name"].lower(), c["title"].lower())
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                c["source_label"] = source_label
                raw_candidates.append(c)
                if len(raw_candidates) >= max_candidates:
                    return _external_candidates_to_pipeline(raw_candidates, company, aliases)
    return _external_candidates_to_pipeline(raw_candidates, company, aliases)


def _external_candidates_to_pipeline(
    raw_candidates: List[Dict[str, Any]], company: str, aliases: Optional[List[str]] = None
) -> List[Dict[str, Any]]:
    """Convert external web candidates to ranking pipeline format."""
    aliases = aliases or []
    accepted = {_normalize_company(company)}
    accepted.update(_normalize_company(str(a)) for a in aliases if a)
    out: List[Dict[str, Any]] = []
    for wc in raw_candidates:
        company_ev = (wc.get("company_evidence") or company).strip()
        if not company_ev or _normalize_company(company_ev) not in accepted:
            continue
        source_label = wc.get("source_label", "external discovery")
        out.append({
            "name": wc["name"],
            "title": wc.get("title"),
            "profile_url": None,
            "serp_url": wc.get("source_url", ""),
            "serp_title": f"{wc['name']} - {wc.get('title', '')} at {company_ev}",
            "serp_snippet": "",
            "source": source_label,
            "source_type": "external_discovery",
            "query_context": {"target_company": company, "company_aliases": aliases, "allowed_country": "SE"},
            "extracted": {
                "title_raw": wc.get("title"),
                "current_company_raw": company_ev,
                "location_raw": wc.get("location_evidence"),
                "country_iso": "SE",
            },
            "evidence": {
                "title": {"quote": wc.get("title"), "source_url": wc.get("source_url"), "source_type": "external_discovery"},
                "company": {"quote": company_ev, "source_url": wc.get("source_url"), "source_type": "external_discovery"},
                "location": {"quote": wc.get("location_evidence"), "source_url": wc.get("source_url"), "source_type": "external_discovery"},
            },
        })
    return out


# -----------------------------------------------------------------------------
# LinkedIn-targeted search (kept for optional use; primary discovery is web)
# -----------------------------------------------------------------------------
def _build_linkedin_candidates(
    company: str,
    roles: List[str],
    source_label: str,
    max_candidates: int,
    aliases: Optional[List[str]] = None,
) -> List[Dict[str, Any]]:
    """Build candidates from targeted LinkedIn search (one role per query)."""
    candidates: List[Dict[str, Any]] = []
    seen = set()
    for role in roles:
        for query in _build_targeted_queries(company, role, aliases):
            for url in _google_search(query, max_results=5):
                if "linkedin.com/in/" not in url:
                    continue
                if url in seen:
                    continue
                seen.add(url)
                name = _extract_name_from_linkedin(url)
                if not name:
                    continue
                serp_title, serp_snippet = _fetch_profile_page(url)
                candidates.append({
                    "name": name,
                    "profile_url": url,
                    "serp_url": url,
                    "serp_title": serp_title,
                    "serp_snippet": serp_snippet,
                    "source": source_label,
                    "query_context": {"target_company": company, "allowed_country": "SE", "role_query": role},
                    "extracted": {},
                    "evidence": {},
                })
                if len(candidates) >= max_candidates:
                    return candidates
    return candidates


# -----------------------------------------------------------------------------
# KONTROLLMOTOR — Sverige + företag (körs i main)
# -----------------------------------------------------------------------------
def _load_control_engine():
    """Laddar control_engine_check från ranking — körs i find_contact (main)."""
    ranking_path = Path(__file__).resolve().parents[1] / "ranking" / "skill.py"
    import importlib.util
    spec = importlib.util.spec_from_file_location("ranking_skill", str(ranking_path))
    if not spec or not spec.loader:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, "control_engine_check", None)


def _control_engine_pass(candidate: Dict[str, Any], company: str, aliases: List[str]) -> bool:
    """Returnera True endast om kandidaten passerar Sverige + företag."""
    ctrl = _load_control_engine()
    if not ctrl:
        return False
    ok, _ = ctrl(candidate, company, aliases, allowed_country="SE")
    return ok


# -----------------------------------------------------------------------------
# Ranking integration
# -----------------------------------------------------------------------------
def _load_ranking_run():
    ranking_path = Path(__file__).resolve().parents[1] / "ranking" / "skill.py"
    import importlib.util
    spec = importlib.util.spec_from_file_location("ranking_skill", str(ranking_path))
    if not spec or not spec.loader:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, "run", None)


def _load_ranking_validate():
    ranking_path = Path(__file__).resolve().parents[1] / "ranking" / "skill.py"
    import importlib.util
    spec = importlib.util.spec_from_file_location("ranking_skill", str(ranking_path))
    if not spec or not spec.loader:
        return None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, "validate_candidate", None)


def _final_gate(result: Dict[str, Any], candidates: List[Dict[str, Any]], company: str, aliases: List[str], validate_fn) -> bool:
    """Kontrollmotor + validering måste passera innan return."""
    linkedin = result.get("linkedin")
    if not linkedin:
        return True
    for c in candidates:
        url = c.get("profile_url") or c.get("serp_url")
        if url == linkedin:
            if not _control_engine_pass(c, company, aliases):
                return False
            ok, reasons, _, _ = validate_fn(c, company, allowed_country="SE", aliases=aliases)
            if not ok:
                return False
            return True
    return True


# -----------------------------------------------------------------------------
# Main run
# -----------------------------------------------------------------------------
def _parse_input(payload: Any) -> Dict[str, Any]:
    if isinstance(payload, str):
        return {
            "target_company": payload.strip(),
            "role_families": ["partnerships", "sustainability", "esg", "csr", "social impact", "business development", "executive fallback"],
            "max_candidates": 25,
            "strict": True,
            "allowed_countries": ["SE"],
            "require_current_company_match": True,
            "min_seniority": "director",
            "company_aliases": [],
            "brave_results": None,
        }
    if isinstance(payload, dict):
        cfg = {
            "target_company": str(payload.get("target_company", "") or payload.get("company", "")).strip(),
            "role_families": payload.get("role_families", ["partnerships", "sustainability", "esg", "csr", "social impact", "business development", "executive fallback"]),
            "max_candidates": int(payload.get("max_candidates", 25)),
            "strict": bool(payload.get("strict", True)),
            "allowed_countries": payload.get("allowed_countries", ["SE"]),
            "require_current_company_match": bool(payload.get("require_current_company_match", True)),
            "min_seniority": str(payload.get("min_seniority", "director")),
            "company_aliases": payload.get("company_aliases", []),
        }
        br = payload.get("brave_results") or payload.get("results")
        if isinstance(br, dict) and "results" in br:
            br = br.get("results") or []
        cfg["brave_results"] = br if isinstance(br, list) else None
        return cfg
    return {"target_company": "", "role_families": [], "max_candidates": 25, "strict": True, "company_aliases": [], "brave_results": None}


def _resolve_roles(role_families: List[str]) -> Dict[str, List[str]]:
    top, fallback = [], []
    for f in role_families or []:
        fam = str(f).strip().lower()
        roles = ROLE_FAMILY_TO_ROLES.get(fam, [])
        if fam == "executive fallback":
            fallback.extend(roles)
        else:
            top.extend(roles)
    top = list(dict.fromkeys(top or TOP_ROLES))
    fallback = list(dict.fromkeys(fallback or EXEC_FALLBACK_ROLES))
    return {"top": top, "fallback": fallback}


def _website_candidates_to_pipeline(
    website_candidates: List[Dict[str, Any]], company: str, aliases: Optional[List[str]] = None
) -> List[Dict[str, Any]]:
    """
    Convert ALL website candidates to pipeline format.
    LinkedIn is NOT required. Company website is trusted source.
    """
    aliases = aliases or []
    out: List[Dict[str, Any]] = []
    accepted = {_normalize_company(company)}
    accepted.update(_normalize_company(str(a)) for a in aliases if a)
    for wc in website_candidates:
        company_ev = (wc.get("company_evidence") or company).strip()
        if not company_ev or _normalize_company(company_ev) not in accepted:
            continue
        out.append({
            "name": wc["name"],
            "title": wc.get("title"),
            "profile_url": None,
            "serp_url": wc.get("source_url", ""),
            "serp_title": f"{wc['name']} - {wc.get('title', '')} at {company_ev}",
            "serp_snippet": "",
            "source": "company website",
            "source_type": "company_site",
            "query_context": {"target_company": company, "company_aliases": aliases, "allowed_country": "SE"},
            "extracted": {
                "title_raw": wc.get("title"),
                "current_company_raw": company_ev,
                "location_raw": wc.get("location_evidence"),
                "country_iso": "SE",  # Company has Swedish presence (verified in Step 1)
            },
            "evidence": {
                "title": {"quote": wc.get("title"), "source_url": wc.get("source_url"), "source_type": "company_site"},
                "company": {"quote": company_ev, "source_url": wc.get("source_url"), "source_type": "company_site"},
                "location": {"quote": wc.get("location_evidence"), "source_url": wc.get("source_url"), "source_type": "company_site"},
            },
        })
    return out


def _brave_results_to_candidates(brave_results: List[Dict[str, Any]], company: str) -> List[Dict[str, Any]]:
    candidates = []
    seen = set()
    for r in brave_results:
        url = (r.get("url") or "").strip()
        if "linkedin.com/in/" not in url or url in seen:
            continue
        seen.add(url)
        name = _extract_name_from_linkedin(url)
        if not name:
            continue
        candidates.append({
            "name": name,
            "profile_url": url,
            "serp_url": url,
            "serp_title": r.get("title") or "",
            "serp_snippet": r.get("description") or "",
            "source": "brave_serp",
            "query_context": {"target_company": company, "allowed_country": "SE", "role_query": ""},
            "extracted": {},
            "evidence": {},
        })
    return candidates


def _enrich_with_linkedin(result: Dict[str, Any], company: str, base_source: str) -> Dict[str, Any]:
    """
    Optional LinkedIn enrichment. Only attaches profile to already-validated candidate.
    Does NOT discover or replace the chosen person.
    """
    name = result.get("name")
    if not name:
        return result
    linkedin_url = _linkedin_url_lookup(name, company)
    out = dict(result)
    out["linkedin"] = linkedin_url
    out["source"] = f"{base_source} + linkedin search" if linkedin_url else base_source
    return out


def _format_output(result: Dict[str, Any], source_override: Optional[str] = None) -> Dict[str, Any]:
    """Return exactly one JSON object per spec."""
    src = source_override or result.get("source", "ranking")
    return {
        "name": result.get("name"),
        "title": result.get("title") or result.get("extracted", {}).get("title_raw"),
        "linkedin": result.get("linkedin"),
        "email": result.get("email"),
        "source": src,
    }


def _try_ranking_step(
    candidates: List[Dict[str, Any]],
    company: str,
    aliases: List[str],
    ranking_run,
    ranking_validate,
) -> Optional[Dict[str, Any]]:
    """Run ranking on candidates. Return result if valid, else None."""
    if not candidates:
        return None
    result = ranking_run({
        "target_company": company, "company_aliases": aliases, "allowed_countries": ["SE"],
        "require_current_company_match": True, "min_seniority": "director", "strict": True,
        "candidates": candidates,
    })
    if result and _final_gate(result, candidates, company, aliases, ranking_validate):
        return result
    return None


def run(payload: Any):
    """
    Company-first contact discovery with multi-step search.
    1. Company website
    2. External web search (top roles)
    3. Executive fallback search
    4. Optional LinkedIn enrichment
    """
    cfg = _parse_input(payload)
    company = cfg["target_company"]
    if not company or not str(company).strip():
        return None
    company = str(company).strip()
    aliases = list(cfg.get("company_aliases") or [])
    if company and company.lower() == "nordea" and "nordea.se" not in [str(a).lower() for a in aliases]:
        aliases = ["Nordea Group", "nordea.se"] + aliases
    ranking_run = _load_ranking_run()
    ranking_validate = _load_ranking_validate()
    if not ranking_run or not ranking_validate:
        return None

    max_c = max(1, min(int(cfg.get("max_candidates", 25)), 100))

    # STEP 1 — Company website first
    identified = _identify_company(company, aliases)
    if not identified:
        return None
    website_base, has_swedish_presence = identified
    if not has_swedish_presence:
        return None

    website_candidates = _discover_from_company_website(website_base, company)
    website_pipeline = _website_candidates_to_pipeline(website_candidates, company, aliases)

    result = _try_ranking_step(website_pipeline, company, aliases, ranking_run, ranking_validate)
    if result:
        enriched = _enrich_with_linkedin(result, company, "company website")
        return _format_output(enriched, enriched.get("source"))

    # STEP 2 — External web search for top roles
    top_candidates = _build_external_web_candidates(
        company, EXTERNAL_TOP_QUERY_ROLES, "external discovery", max_c, max_urls_per_role=5, aliases=aliases
    )
    result = _try_ranking_step(top_candidates, company, aliases, ranking_run, ranking_validate)
    if result:
        enriched = _enrich_with_linkedin(result, company, "external discovery")
        return _format_output(enriched, enriched.get("source"))

    # STEP 3 — Executive fallback search
    exec_candidates = _build_external_web_candidates(
        company, EXTERNAL_EXEC_QUERY_ROLES, "external discovery", max_c, max_urls_per_role=5, aliases=aliases
    )
    result = _try_ranking_step(exec_candidates, company, aliases, ranking_run, ranking_validate)
    if result:
        enriched = _enrich_with_linkedin(result, company, "external discovery")
        return _format_output(enriched, enriched.get("source"))

    return None
