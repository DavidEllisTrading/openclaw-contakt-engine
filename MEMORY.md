# MEMORY.md — Long-Term Context

## System Purpose

This workspace is used to build a **B2B contact discovery engine**.

The goal is to identify the **best decision-maker contact inside companies**, primarily in Sweden.

Accuracy is more important than coverage.

Returning the wrong contact is worse than returning null.

---

## Contact Priorities

Primary roles:

1. Partnerships leadership
2. Sustainability / ESG leadership
3. Social impact leadership
4. Business development leadership

Fallback roles:

• CEO / VD  
• Managing Director  
• COO  
• Country Manager  

---

## Discovery Sources

Primary discovery sources:

• company websites  
• leadership pages  
• sustainability pages  
• external web search  

LinkedIn may be used **only for enrichment after a candidate is identified**.

---

## Output Standard

The system returns **exactly one contact or null**.

Example output:

{
"name": "...",
"title": "...",
"linkedin": "...",
"email": null,
"source": "company website"
}

If no reliable contact exists:

null