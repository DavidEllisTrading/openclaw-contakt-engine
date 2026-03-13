"""
Deterministic contact ranking skill.
Enforces Sweden-only + company-match. Fail-closed. No query-derived evidence.
"""
import logging
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("ranking")


# -----------------------------------------------------------------------------
# Evidence / provenance types (never "query")
# -----------------------------------------------------------------------------
EVIDENCE_SOURCE_TYPES = frozenset({"serp_snippet", "profile_page", "company_site"})


@dataclass
class EvidenceField:
    quote: Optional[str] = None
    source_url: Optional[str] = None
    source_type: Optional[str] = None  # serp_snippet | profile_page | company_site | null


@dataclass
class ExtractedFacts:
    title_raw: Optional[str] = None
    current_company_raw: Optional[str] = None
    location_raw: Optional[str] = None
    country_iso: Optional[str] = None


@dataclass
class Evidence:
    title: EvidenceField = field(default_factory=EvidenceField)
    company: EvidenceField = field(default_factory=EvidenceField)
    location: EvidenceField = field(default_factory=EvidenceField)


# -----------------------------------------------------------------------------
# Normalization helpers
# -----------------------------------------------------------------------------
def normalize(text: str) -> str:
    if not text:
        return ""
    text = text.strip().lower()
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9\s/-]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def contains_any(text: str, phrases: List[str]) -> bool:
    return any(normalize(p) in text for p in phrases)


# -----------------------------------------------------------------------------
# Sweden / country detection
# -----------------------------------------------------------------------------
SWEDEN_SIGNALS = [
    "sweden",
    "sverige",
    "stockholm",
    "goteborg",
    "gothenburg",
    "gothenberg",
    "malmo",
    "malmö",
    "uppsala",
    "swedish",
]

NON_SWEDEN_SIGNALS = [
    "north america",
    "united states",
    "usa",
    "uk",
    "united kingdom",
    "germany",
    "japan",
    "tokyo",
    "asia",
    "apac",
    "east asia",
    "north east asia",
    "middle east",
    "mena",
    "africa",
    "latin america",
    "latam",
    "lithuania",
    "vilnius",
    "latvia",
    "estonia",
    "poland",
    "luxembourg",
]

REJECT_TITLE_REGION_PHRASES = [
    "apac",
    "asia",
    "north east asia",
    "emea",
    "market area north east asia",
    "market area",
    "regional (outside sweden)",
    "regional director",
    "regional manager",
    "global head",
    "global director",
    "nordic and polish",
    "polish unit",
    "polish market",
]

REJECT_TITLE_WORDS = [
    "recruiter",
    "talent acquisition",
    "hr",
    "human resources",
    "support",
    "customer service",
    "sales representative",
    "account executive",
    "marketing manager",
    "store manager",
    "warehouse",
    "logistics",
    "assistant",
    "coordinator",
    "specialist",
    "intern",
    "trainee",
    "junior",
    "ninja",
    "wizard",
    "rockstar",
    "guru",
]

# Deterministic taxonomy tables
ROLE_FAMILY_MAP: Dict[str, List[str]] = {
    "partnerships": [
        "head of partnerships",
        "director of partnerships",
        "strategic partnerships",
        "corporate partnerships",
        "head of alliances",
        "director of alliances",
        "partnerskapschef",
        "chef partnerskap",
    ],
    "sustainability": [
        "head of sustainability",
        "sustainability director",
        "director of sustainability",
        "hallbarhetschef",
        "hållbarhetschef",
        "head of responsible business",
        "responsible business director",
    ],
    "esg": [
        "head of esg",
        "esg director",
        "director of esg",
    ],
    "csr": [
        "head of csr",
        "csr director",
        "director of csr",
    ],
    "social impact": [
        "head of social impact",
        "director of social impact",
        "social impact director",
    ],
    "business development": [
        "business development director",
        "head of business development",
        "director of business development",
    ],
    "executive fallback": [
        "ceo",
        "chief executive officer",
        "vd",
        "verkstallande direktor",
        "verkställande direktör",
        "managing director",
        "coo",
        "chief operating officer",
        "country manager",
        "general manager",
        "verksamhetschef",
        "affarsomradeschef",
        "affärsområdeschef",
        "founder",
    ],
}

SENIORITY_MAP: Dict[str, List[str]] = {
    "c-level": ["ceo", "coo", "chief executive officer", "chief operating officer", "chief"],
    "svp": ["svp", "senior vice president"],
    "vp": ["vp", "vice president"],
    "head": ["head of", "head "],
    "director": ["director", "direktor", "direktör", "vd", "managing director"],
}

SENIORITY_WEIGHT = {"c-level": 20, "svp": 15, "vp": 12, "head": 10, "director": 8}
ROLE_FAMILY_WEIGHT = {
    "partnerships": 100,
    "sustainability": 98,
    "esg": 97,
    "csr": 96,
    "social impact": 95,
    "business development": 93,
    "executive fallback": 80,
}


# -----------------------------------------------------------------------------
# normalize_country: deterministic, NEVER default to SE
# -----------------------------------------------------------------------------
def normalize_country(location_raw: Optional[str]) -> Optional[str]:
    """
    Deterministic country derivation. Never default to SE.
    Only return 'SE' if location_raw contains clear Sweden markers.
    """
    if not location_raw or not isinstance(location_raw, str):
        return None
    loc = normalize(location_raw)
    if not loc:
        return None
    # Reject non-Sweden first
    if contains_any(loc, NON_SWEDEN_SIGNALS):
        return "OTHER"
    if contains_any(loc, SWEDEN_SIGNALS):
        return "SE"
    return None


# -----------------------------------------------------------------------------
# reject_by_title_region: non-Swedish regional ownership
# -----------------------------------------------------------------------------
def reject_by_title_region(title_raw: Optional[str]) -> bool:
    """Reject if title implies non-Swedish region ownership."""
    if not title_raw or not isinstance(title_raw, str):
        return False  # no title -> handled elsewhere
    t = normalize(title_raw)
    return contains_any(t, REJECT_TITLE_REGION_PHRASES)


def title_rejected(title_raw: Optional[str]) -> bool:
    """Reject operational/junior/support titles."""
    if not title_raw:
        return True
    return contains_any(normalize(title_raw), REJECT_TITLE_WORDS)


# -----------------------------------------------------------------------------
# KONTROLLMOTOR: Sverige + företag — centraliserad validering
# -----------------------------------------------------------------------------
def _is_company_site_candidate(candidate: Dict[str, Any]) -> bool:
    """True if candidate comes from trusted source (company website or external discovery)."""
    return (candidate.get("source_type") or candidate.get("source") or "").lower() in (
        "company_site",
        "company website",
        "external_discovery",
        "external discovery",
    )


def control_engine_check(
    candidate: Dict[str, Any],
    target_company: str,
    aliases: Optional[List[str]] = None,
    allowed_country: str = "SE",
) -> Tuple[bool, List[str]]:
    """
    Kontrollmotor: verifierar företag + Sverige.
    company_site candidates: skip serp gates, use pre-populated extracted/evidence.
    """
    reasons: List[str] = []
    aliases = aliases or []
    is_company_site = _is_company_site_candidate(candidate)

    if is_company_site:
        # Website candidates: extracted/evidence already set by find_contact
        extracted = candidate.get("extracted") or {}
        company_raw = (extracted.get("current_company_raw") or "").strip()
        accepted = {normalize(target_company)}
        accepted.update(normalize(a) for a in aliases if a)
        if not company_raw or normalize(company_raw) not in accepted:
            reasons.append("company_mismatch")
            return False, reasons
        country = extracted.get("country_iso")
        if country != allowed_country:
            reasons.append(f"country_not_{allowed_country}: got {country}")
            return False, reasons
        return True, []

    # LinkedIn/external candidates: full serp-based checks
    if not company_mention_gate(candidate, target_company, aliases):
        reasons.append("company_not_in_serp")
        return False, reasons
    if not location_present_gate(candidate):
        reasons.append("location_not_in_snippet")
        return False, reasons

    extracted = candidate.get("extracted") or {}
    if not extracted:
        extract_from_serp(candidate)
        extracted = candidate.get("extracted") or {}

    company_raw = (extracted.get("current_company_raw") or "").strip()
    accepted = {normalize(target_company)}
    accepted.update(normalize(a) for a in aliases if a)
    if not company_raw or normalize(company_raw) not in accepted:
        reasons.append("company_mismatch")
        return False, reasons

    country = extracted.get("country_iso")
    if country != allowed_country:
        reasons.append(f"country_not_{allowed_country}: got {country}")
        return False, reasons

    ev_ok, ev_reason = evidence_verbatim_check(candidate)
    if not ev_ok:
        reasons.append(ev_reason)
        return False, reasons

    return True, []


def _strict_company_match(raw_text: str, target: str) -> bool:
    """
    For short names (<=4 chars): require word-boundary or structured context
    (at X, Experience: X, Company: X, – X |) to avoid false positives (e.g. "seb" in "Sebastian").
    For longer names: word-boundary substring match.
    """
    target = (target or "").strip()
    if not target or len(target) < 2:
        return False
    raw_lower = raw_text.lower()
    target_norm = normalize(target)
    if len(target_norm) <= 4:
        # Short names: require structured context to avoid substring-in-name false positives
        escaped = re.escape(target)
        patterns = [
            rf"\bat\s+{escaped}\b",
            rf"experience:\s*{escaped}\b",
            rf"company:\s*{escaped}\b",
            rf"[\s–-]\s*{escaped}\s*[|\-·]",
        ]
        return any(re.search(p, raw_lower, re.IGNORECASE) for p in patterns)
    # Longer names: word-boundary substring
    return bool(re.search(rf"\b{re.escape(target_norm)}\b", raw_lower))


def company_mention_gate(
    candidate: Dict[str, Any],
    target_company: str,
    aliases: Optional[List[str]] = None,
) -> bool:
    """
    Deterministic: reject if none of target_company or aliases appear in title+description.
    Uses strict matching for short names (SEB, ICA, SAS) to avoid false positives.
    """
    raw_title = str(candidate.get("serp_title") or "").strip()
    raw_snippet = str(candidate.get("serp_snippet") or candidate.get("description") or "").strip()
    raw_text = _sanitize_serp_text(raw_title) + " " + _sanitize_serp_text(raw_snippet)
    check = [target_company] + (aliases or [])
    check = [c.strip() for c in check if c and len(str(c).strip()) > 1]
    if not check:
        return False
    return any(_strict_company_match(raw_text, c) for c in check)


# -----------------------------------------------------------------------------
# location_present_gate: require location evidence in snippet (fail-closed)
# -----------------------------------------------------------------------------
def _has_location_evidence(combined: str) -> bool:
    """
    Check for location indicators. Accepts: Location:, plats:, baserad i, located in, etc.
    """
    lower = combined.lower()
    patterns = [
        "location:",
        "plats:",
        "baserad i",
        "located in",
        "based in",
    ]
    if any(p in lower for p in patterns):
        return True
    # Emoji + Sweden signals (Location often uses pin)
    if "\N{round pushpin}" in combined or "📍" in combined:
        if any(s in lower for s in SWEDEN_SIGNALS):
            return True
    return False


def location_present_gate(candidate: Dict[str, Any]) -> bool:
    """
    Strict: if no location evidence in title+description, we cannot get Sweden evidence.
    Accepts Location:, plats:, baserad i, located in, based in, pin + Sweden.
    """
    raw_title = str(candidate.get("serp_title") or "").strip()
    raw_snippet = str(candidate.get("serp_snippet") or candidate.get("description") or "").strip()
    combined = _sanitize_serp_text(raw_title) + " " + _sanitize_serp_text(raw_snippet)
    return _has_location_evidence(combined)


# -----------------------------------------------------------------------------
# evidence_verbatim_check: evidence quote must be substring of raw SERP text
# -----------------------------------------------------------------------------
def evidence_verbatim_check(candidate: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Reject if any evidence quote is not a verbatim substring of raw title+description.
    Stops fabricated/LLM-contaminated evidence (e.g. "Experience: Viaplay Group" from query).
    Returns (ok, reason). Normalizes whitespace for comparison.
    """
    raw_title = str(candidate.get("serp_title") or "").strip()
    raw_snippet = str(candidate.get("serp_snippet") or candidate.get("description") or "").strip()
    raw_text = _sanitize_serp_text(raw_title) + " " + _sanitize_serp_text(raw_snippet)
    raw_lower = re.sub(r"\s+", " ", raw_text.lower())
    evidence = candidate.get("evidence") or {}
    for field in ("title", "company", "location"):
        ev = evidence.get(field) or {}
        quote = (ev.get("quote") or "").strip()
        if not quote:
            continue
        quote_norm = re.sub(r"\s+", " ", quote.lower())
        if quote_norm not in raw_lower:
            return False, f"evidence_{field}_not_verbatim_in_serp"
    return True, ""


# -----------------------------------------------------------------------------
# sanitize_serp_text: strip wrappers and HTML
# -----------------------------------------------------------------------------
def _sanitize_serp_text(text: str) -> str:
    """Strip <<<EXTERNAL_UNTRUSTED_CONTENT...>>> wrappers, keep inner content. Strip HTML."""
    if not text:
        return ""
    # Replace wrapper blocks with their inner content (between >>> and <<<END)
    def _repl(m):
        inner = m.group(1) or ""
        return inner
    text = re.sub(
        r"<<<EXTERNAL_UNTRUSTED_CONTENT[^>]*>>>\s*([\s\S]*?)\s*<<<END_EXTERNAL_UNTRUSTED_CONTENT[^>]*>>>",
        _repl,
        text,
        flags=re.IGNORECASE,
    )
    # Remove leftover "Source: Web Search" and "---"
    text = re.sub(r"Source:\s*Web\s*Search\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"---\s*", "", text)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _parse_linkedin_serp_title(title: str) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """
    Parse 'Name - Title - Company | LinkedIn' or 'Name - Headline | LinkedIn'.
    Returns (name, title, company). Company may be None for 2-segment format.
    """
    if not title:
        return None, None, None
    # Drop | LinkedIn suffix
    parts = re.split(r"\s*\|\s*LinkedIn\s*$", title, flags=re.IGNORECASE)
    main = parts[0].strip() if parts else ""
    if not main:
        return None, None, None
    segments = [s.strip() for s in re.split(r"\s+-\s+", main) if s.strip()]
    if len(segments) >= 3:
        return segments[0], segments[1], segments[2]
    if len(segments) == 2:
        return segments[0], segments[1], None
    if len(segments) == 1:
        return segments[0], None, None
    return None, None, None


def _parse_experience_location(description: str) -> tuple[Optional[str], Optional[str]]:
    """Extract Experience: X and Location: Y from Brave-style description."""
    if not description:
        return None, None
    company = None
    location = None
    # Experience: Company Name · or Experience: Company Name
    m = re.search(r"Experience:\s*([^·\n]+?)(?:\s*·|$)", description, re.IGNORECASE)
    if m:
        company = m.group(1).strip()
    # Location: City / Country · or Location: City
    m = re.search(r"Location:\s*([^·\n]+?)(?:\s*·|$)", description, re.IGNORECASE)
    if m:
        location = m.group(1).strip()
    return company, location


# -----------------------------------------------------------------------------
# extract_from_serp: parse title/company/location from serp_title + serp_snippet
# Only set when clearly present. Never guess. Attach evidence with source_type.
# -----------------------------------------------------------------------------
def extract_from_serp(candidate: Dict[str, Any]) -> None:
    """
    Mutates candidate: populates extracted + evidence from serp_title and serp_snippet.
    Sanitizes <<<EXTERNAL_UNTRUSTED_CONTENT>>> wrappers first.
    Parses: Name - Title - Company | LinkedIn, and Experience:/Location: from description.
    Only fills when value is clearly present. Never uses query intent.
    source_type: serp_snippet or profile_page.
    """
    serp_url = candidate.get("serp_url") or candidate.get("profile_url") or ""
    raw_title = candidate.get("serp_title") or ""
    raw_snippet = candidate.get("serp_snippet") or ""
    serp_title = _sanitize_serp_text(str(raw_title))
    serp_snippet = _sanitize_serp_text(str(raw_snippet))
    combined = " ".join(x for x in [serp_title, serp_snippet] if x).strip()

    source_type = "profile_page" if "linkedin.com" in str(serp_url).lower() else "serp_snippet"

    extracted: Dict[str, Any] = candidate.get("extracted") or {}
    evidence: Dict[str, Any] = candidate.get("evidence") or {}

    for k in ("title", "company", "location"):
        if k not in evidence or not isinstance(evidence[k], dict):
            evidence[k] = {"quote": None, "source_url": None, "source_type": None}

    # 1) Parse "Name - Title - Company | LinkedIn" (company from segment 2)
    name_parsed, title_from_title, company_from_title = _parse_linkedin_serp_title(serp_title)
    if company_from_title and len(company_from_title) > 2 and company_from_title.lower() not in ("linkedin",):
        extracted["current_company_raw"] = company_from_title
        evidence["company"] = {"quote": company_from_title, "source_url": serp_url, "source_type": source_type}
    if title_from_title:
        extracted["title_raw"] = title_from_title
        evidence["title"] = {"quote": title_from_title, "source_url": serp_url, "source_type": source_type}

    # 2) Parse "Experience: X · Location: Y" from description (Brave format)
    exp_company, exp_location = _parse_experience_location(serp_snippet)
    if exp_company and not extracted.get("current_company_raw"):
        extracted["current_company_raw"] = exp_company
        evidence["company"] = {"quote": exp_company, "source_url": serp_url, "source_type": source_type}
    if exp_location:
        extracted["location_raw"] = exp_location
        evidence["location"] = {"quote": exp_location, "source_url": serp_url, "source_type": source_type}

    # 3) Fallback: regex "Title at Company" or "at Company"
    if not extracted.get("current_company_raw"):
        for pat in [
            r"\bat\s+([A-ZÅÄÖa-zåäö0-9\s&.,\-']+?)(?:\s*\|\s*LinkedIn|\s*-\s|\s*\.\s|$)",
        ]:
            found = re.search(pat, combined, re.IGNORECASE)
            if found:
                c = found.group(1).strip()
                if 2 < len(c) < 80 and c.lower() not in ("linkedin", "profile", "connections"):
                    extracted["current_company_raw"] = c
                    evidence["company"] = {"quote": c, "source_url": serp_url, "source_type": source_type}
                    break

    # 4) REMOVED: target_company found verbatim in page - created false company matches.
    #    Only structured parses (1-3) count. If none -> current_company_raw stays null -> reject.

    # 5) Location: require explicit "Location:" in snippet only (no fallback to random Sweden in text)
    # Strict Sweden-only: if snippet has no "Location: X", location stays null -> reject.
    # Do NOT infer from Sweden keywords elsewhere (prevents query contamination).

    # country_iso: Luxembourg etc -> reject. Never default to SE.
    extracted["country_iso"] = normalize_country(extracted.get("location_raw"))

    candidate["extracted"] = extracted
    candidate["evidence"] = evidence


# -----------------------------------------------------------------------------
# validate_candidate: fail-closed, returns (ok, reasons)
# -----------------------------------------------------------------------------
def validate_candidate(
    candidate: Dict[str, Any],
    target_company: str,
    allowed_country: str = "SE",
    aliases: Optional[List[str]] = None,
) -> Tuple[bool, List[str], int, Dict[str, Any]]:
    """
    Fail-closed validation. Returns (ok, reasons, score, debug).
    """
    reasons: List[str] = []
    aliases = aliases or []

    if not isinstance(candidate, dict):
        return False, ["invalid_object"], -1000, {}

    # KONTROLLMOTOR: Sverige + företag (centraliserad check)
    ctrl_ok, ctrl_reasons = control_engine_check(
        candidate, target_company, aliases, allowed_country=allowed_country
    )
    if not ctrl_ok:
        return False, ctrl_reasons, -1000, {}

    extracted = candidate.get("extracted") or {}
    evidence = candidate.get("evidence") or {}
    title_raw = extracted.get("title_raw")
    profile_url = str(candidate.get("profile_url") or candidate.get("serp_url") or "").strip()
    is_company_site = _is_company_site_candidate(candidate)

    if not title_raw or not str(title_raw).strip():
        return False, ["title_raw_missing"], -1000, {}
    if not is_company_site and (not profile_url or "linkedin.com/in/" not in profile_url.lower()):
        return False, ["invalid_profile_url"], -1000, {}

    # Evidence source_type: must NOT be query
    for field_name in ("title", "company", "location"):
        ev = evidence.get(field_name) or {}
        src = (ev.get("source_type") or "").strip().lower()
        if src == "query":
            return False, [f"evidence_{field_name}_from_query_forbidden"], -994, {}

    # Title region reject
    if reject_by_title_region(title_raw):
        reasons.append("title_implies_non_swedish_region")
        return False, reasons, -970, {}

    if title_rejected(title_raw):
        reasons.append("rejected_title")
        return False, reasons, -969, {}

    # Role family + seniority
    family = map_role_family(title_raw)
    seniority = map_seniority(title_raw)
    if not family:
        reasons.append("role_family_not_allowed")
        return False, reasons, -940, {}
    if not seniority:
        reasons.append("seniority_not_allowed")
        return False, reasons, -930, {}

    score = ROLE_FAMILY_WEIGHT.get(family, 0) + SENIORITY_WEIGHT.get(seniority, 0)
    if (candidate.get("source_type") or "").lower() == "company_site":
        score += 15  # Company website is most trusted
    elif _is_company_site_candidate(candidate):
        score += 10  # External discovery (press, news, etc.)
    elif "linkedin.com/in/" in profile_url.lower():
        score += 5

    debug = {"family": family, "seniority": seniority, "score": score}
    return True, [], score, debug


def map_role_family(title: str) -> Optional[str]:
    t = normalize(title)
    for family, phrases in ROLE_FAMILY_MAP.items():
        if contains_any(t, phrases):
            return family
    return None


def map_seniority(title: str) -> Optional[str]:
    t = normalize(title)
    for level in ["c-level", "svp", "vp", "head", "director"]:
        if contains_any(t, SENIORITY_MAP[level]):
            return level
    return None


# -----------------------------------------------------------------------------
# run: extract -> validate -> rank -> return best or null
# -----------------------------------------------------------------------------
def _coerce_input(payload: Any) -> Tuple[str, List[str], str, bool, str, bool, List[Dict[str, Any]]]:
    if isinstance(payload, dict):
        target_company = payload.get("target_company", "") or ""
        aliases = payload.get("company_aliases", []) or []
        allowed_countries = payload.get("allowed_countries", ["SE"]) or ["SE"]
        allowed_country = str(allowed_countries[0]).strip().upper() if allowed_countries else "SE"
        if allowed_country == "SE":
            allowed_country = "SE"
        require_current_company_match = bool(payload.get("require_current_company_match", True))
        min_seniority = str(payload.get("min_seniority", "director"))
        strict = bool(payload.get("strict", True))
        candidates = payload.get("candidates", []) or []
        if not isinstance(aliases, list):
            aliases = []
        if not isinstance(candidates, list):
            candidates = []
        return target_company, aliases, allowed_country, require_current_company_match, min_seniority, strict, candidates
    if isinstance(payload, list):
        return "", [], "SE", True, "director", True, payload
    return "", [], "SE", True, "director", True, []


def run(payload: Any) -> Optional[Dict[str, Any]]:
    """
    1. extract_from_serp for each candidate
    2. filter by validate_candidate (only validated proceed)
    3. rank deterministically
    4. return best or null (no final gate here - caller does it)
    """
    (
        target_company,
        company_aliases,
        allowed_country,
        require_current_company_match,
        min_seniority,
        strict,
        candidates,
    ) = _coerce_input(payload)

    if not candidates:
        return None
    if not target_company.strip():
        return None
    if strict and allowed_country != "SE":
        return None

    # Split: company_site candidates bypass serp gates
    company_site = [c for c in candidates if _is_company_site_candidate(c)]
    serp_candidates = [c for c in candidates if not _is_company_site_candidate(c)]

    # Step 0a–b: For serp candidates only - company mention + location gates
    serp_candidates = [c for c in serp_candidates if company_mention_gate(c, target_company, company_aliases)]
    serp_candidates = [c for c in serp_candidates if location_present_gate(c)]

    candidates = company_site + serp_candidates
    if not candidates:
        return None

    # Step 1: extract from SERP for serp candidates (company_site already has extracted)
    for c in candidates:
        if not _is_company_site_candidate(c):
            extract_from_serp(c)

    # Step 2: validate and filter
    validated: List[Tuple[int, Dict[str, Any]]] = []
    for c in candidates:
        ok, reasons, score, debug = validate_candidate(
            c, target_company, allowed_country=allowed_country, aliases=company_aliases
        )
        if not ok:
            profile_url = c.get("profile_url") or c.get("serp_url") or "?"
            snippet = (c.get("serp_snippet") or "")[:120]
            logger.info(
                "REJECTED profile_url=%s reasons=%s snippet_trunc=%s",
                profile_url,
                reasons,
                snippet,
            )
            continue
        if min_seniority and debug:
            levels = ["director", "head", "vp", "svp", "c-level"]
            wanted = normalize(min_seniority)
            got = normalize(str(debug.get("seniority", "")))
            if wanted in levels and got in levels:
                if levels.index(got) < levels.index(wanted):
                    continue
        validated.append((score, c))

    if not validated:
        return None

    validated.sort(key=lambda x: x[0], reverse=True)
    _, best = validated[0]

    # FINAL GATE: revalidate chosen result (defense in depth)
    recheck_ok, recheck_reasons, _, _ = validate_candidate(
        best, target_company, allowed_country=allowed_country, aliases=company_aliases
    )
    if not recheck_ok:
        logger.info("FINAL_GATE_REJECTED profile_url=%s reasons=%s", best.get("profile_url") or best.get("serp_url"), recheck_reasons)
        return None

    extracted = best.get("extracted") or {}
    evidence = best.get("evidence") or {}

    def _ev_quote(field: str) -> Optional[str]:
        ev = evidence.get(field) or {}
        return (ev.get("quote") or "").strip() or None

    profile_url = best.get("profile_url") or best.get("serp_url")
    linkedin = profile_url if (profile_url and "linkedin.com/in/" in str(profile_url).lower()) else None

    return {
        "name": best.get("name"),
        "title": extracted.get("title_raw"),
        "company": extracted.get("current_company_raw"),
        "location": extracted.get("location_raw"),
        "linkedin": linkedin,
        "email": best.get("email"),
        "source": best.get("source", "ranking"),
        "evidence": {
            "title_snippet": _ev_quote("title"),
            "company_snippet": _ev_quote("company"),
            "location_snippet": _ev_quote("location"),
        },
    }
