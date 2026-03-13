---
name: find_contact
description: Company-first contact discovery for Swedish companies. Find the correct person first, then optionally enrich with LinkedIn.
---

# CORE RULE

This skill must behave as a **company-first contact discovery engine**.

The primary goal is to identify the correct person.

LinkedIn is optional enrichment only.

A valid result may be returned even if no LinkedIn profile is found.

Never use LinkedIn as the first discovery source.

Never construct contacts from raw search results outside the skill pipeline.

Only return the result produced by `run()`.

If `run()` returns `null`, return `null`.

---

# REQUIRED PIPELINE

The skill must always work in this order:

1. Company identification
2. Company website discovery
3. Candidate extraction
4. Validation
5. Deterministic ranking

If no valid candidate is found:

6. External web role search
7. Candidate extraction
8. Validation
9. Deterministic ranking

If still no valid candidate is found:

10. Executive fallback search
11. Candidate extraction
12. Validation
13. Deterministic ranking

Only after a candidate has been selected:

14. Optional LinkedIn enrichment
15. Final output

---

# STEP 1 — IDENTIFY COMPANY

Determine:

- official company name
- official company website
- Swedish presence

Prefer:

- Swedish legal entity
- Swedish operating unit
- Swedish business presence

If no Swedish presence exists:
return `null`

---

# STEP 2 — COMPANY WEBSITE AS PRIMARY SOURCE

The company website must always be the first discovery source.

Search likely people pages such as:

- /
- /about
- /about-us
- /om-oss
- /team
- /people
- /our-team
- /ledning
- /leadership
- /management
- /company
- /who-we-are
- /sustainability
- /hallbarhet
- /partners
- /partnerskap

Extract candidates directly from the company website.

Each website candidate must contain:

- name
- title
- source_url
- company evidence
- optional location evidence

Website candidates must go through the same validation and ranking engine as all other candidates.

No website candidate may be returned directly.

---

# STEP 3 — EXTERNAL WEB ROLE SEARCH

Only if website discovery yields no valid candidate.

Use general web search.

One query per role.

Examples:

- "Company Name" "hållbarhetschef"
- "Company Name" "Head of Sustainability"
- "Company Name" "Director of Partnerships"
- "Company Name" "Business Development Director"

Use credible sources such as:

- company pages
- press releases
- leadership pages
- news articles
- other trustworthy corporate sources

Do not use broad OR queries.

---

# STEP 4 — EXECUTIVE FALLBACK

Only if top-role searches yield no valid candidate.

Examples:

- "Company Name" "VD"
- "Company Name" "CEO"
- "Company Name" "Managing Director"
- "Company Name" "COO"
- "Company Name" "Country Manager"

These candidates must still go through the same validation and ranking engine.

---

# STEP 5 — LINKEDIN ENRICHMENT

LinkedIn may only be used after a candidate has already been selected.

LinkedIn must never be used to introduce a new candidate.

Allowed lookup:

site:linkedin.com/in "Full Name" "Company Name"

Optional:

site:linkedin.com/in "Full Name" "Company Name" "Job Title"

If a safe LinkedIn match is found:
attach the LinkedIn URL

If no safe LinkedIn match is found:
set `"linkedin": null`

The chosen person must remain the same.

---

## OUTPUT FORMAT

Return exactly one JSON object or `null`.

### Example: company website only

```json
{
  "name": "...",
  "title": "...",
  "linkedin": null,
  "email": null,
  "source": "company website"
}
```

### Example: company website + LinkedIn

```json
{
  "name": "...",
  "title": "...",
  "linkedin": "https://linkedin.com/in/...",
  "email": null,
  "source": "company website + linkedin search"
}
```

### Example: external discovery only

```json
{
  "name": "...",
  "title": "...",
  "linkedin": null,
  "email": null,
  "source": "external discovery"
}
```

### Example: external discovery + LinkedIn

```json
{
  "name": "...",
  "title": "...",
  "linkedin": "https://linkedin.com/in/...",
  "email": null,
  "source": "external discovery + linkedin search"
}
```

### If no valid candidate exists

```
null
```