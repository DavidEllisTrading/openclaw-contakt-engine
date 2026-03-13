---


```md
---
name: ranking
description: Deterministically validate and rank contact candidates. Return one verified contact or null.
---

# CORE PURPOSE

This skill is the deterministic validation and ranking engine.

It is the final decision authority.

Discovery does not choose the winner.
This skill chooses the winner.

All candidates from all discovery steps must pass through this engine.

This includes candidates from:

- company website
- external discovery
- LinkedIn / SERP-based search

If no candidate passes validation:
return `null`

---

# VALIDATION PRINCIPLE

This skill is fail-closed.

If required evidence is missing or ambiguous:
reject the candidate.

Never guess.

Never best-guess missing fields.

---

# CANDIDATE SOURCES

This skill must support multiple candidate types:

## 1. company_site
Trusted company website candidate.

Expected fields may already be pre-populated:

- extracted.title_raw
- extracted.current_company_raw
- extracted.location_raw
- extracted.country_iso
- evidence.title
- evidence.company
- evidence.location

## 2. external_discovery
Candidate extracted from general web pages such as:

- press releases
- leadership pages
- articles
- corporate pages

These candidates must still pass deterministic validation.

## 3. serp / profile candidates
Candidates extracted from SERP snippets or profile pages.

These require stricter snippet-based checks.

---

# VALIDATION CONTRACT

A candidate is valid only if all required conditions are met:

1. Company match
2. Allowed role family
3. Allowed seniority
4. Sweden validity
5. Acceptable evidence provenance

---

# COMPANY MATCH

The candidate must match:

- `target_company`
or
- one of `company_aliases`

Exact normalized company match is required.

For short company names such as:
- SEB
- ICA
- SAS

strict matching rules must apply to avoid false positives.

---

# ROLE FAMILY

Allowed role families:

- partnerships
- sustainability
- esg
- csr
- social impact
- business development
- executive fallback

If the title does not map to one of these families:
reject

---

# SENIORITY

Allowed seniority levels:

- director
- head
- vp
- svp
- c-level

If the title does not map to an allowed seniority:
reject

---

# GEOGRAPHY / SWEDEN RULE

The candidate must be valid for Sweden.

Accepted outcome:
`country_iso == SE`

Non-Sweden candidates must be rejected.

Examples:
- Luxembourg → reject
- Lithuania → reject
- Japan → reject

---

# EVIDENCE RULES

Evidence must come from trusted candidate data, not from query intent.

Accepted evidence types include:

- company_site
- external_discovery
- serp_snippet
- profile_page

Evidence must never come from:
- query text
- inferred intent
- best-guess completion

If evidence provenance is invalid:
reject

---

# SOURCE HANDLING

## company_site candidates
These are trusted website candidates.
They may bypass snippet-specific SERP gates,
but must still pass company match, title match, seniority, and Sweden checks.

## external_discovery candidates
These are valid candidate types.
They must still pass the same validation and ranking logic.

## SERP/profile candidates
These require snippet-based company and location evidence.

---

# RANKING

Only validated candidates may be ranked.

Ranking should prioritize:

1. role family score
2. seniority score
3. company website trust
4. external discovery trust
5. LinkedIn trust

Suggested trust order:

- company_site
- external_discovery
- linkedin / serp

This skill must return exactly one best validated candidate or `null`.

Never return multiple contacts.

---

# OUTPUT

Return one verified candidate object or `null`.

Example fields may include:

```json
{
  "name": "...",
  "title": "...",
  "company": "...",
  "location": "...",
  "linkedin": null,
  "email": null,
  "source": "company website",
  "evidence": {
    "title_snippet": "...",
    "company_snippet": "...",
    "location_snippet": "..."
  }
}