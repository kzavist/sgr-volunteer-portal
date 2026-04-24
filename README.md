# SGR Volunteer & Camper Management System

A locally-hosted operations and data management system built to replace fully manual processes at a community youth music education nonprofit. Designed, scoped, and prototyped by a non-developer PM with healthcare domain experience, SQL background, and a focus on privacy-first, scalable architecture.

---

## The Problem

In year two of operations, all volunteer and camper data was tracked manually — across email threads, paper forms, and memory. There was no single source of truth, no way to query compliance status, no history of who attended what year, and no infrastructure to support growth.

As Program and Operations Lead, I needed to move toward automation while building a foundation that could scale — without locking the organization into decisions that would be hard to undo later.

---

## What This Project Demonstrates

This is not a tutorial project. It was built to solve a real operational problem with real constraints:

- **Privacy-first architecture** — All data including background checks, medical information, and minor (camper) records stays local. No cloud database, no third-party services, no PII exposure risk.
- **PM thinking in code** — Every design decision has a rationale: schema normalization to support longitudinal queries, SGR IDs as permanent identifiers to survive email/name changes, generated columns for compliance date math, change history logging for safety-critical fields.
- **Iterative scoping** — Features were prioritized by operational urgency, not technical interest. Background check compliance before dashboards. Core data import before automation. Foundations before analytics.
- **Honest tradeoffs** — SQLite over Postgres because the org doesn't have a server yet and simplicity beats capability at this stage. Local HTML portal over a hosted app for the same reason. These are documented decisions, not accidents.

---

## Tech Stack

| Layer | Technology | Why |
|---|---|---|
| Database | SQLite | Zero infrastructure, single file, portable, HIPAA-adjacent for local PII |
| Import pipeline | Python 3 | Cross-platform, no dependencies beyond stdlib |
| Admin portal | Vanilla HTML/CSS/JS | No framework overhead, runs locally without a build step |
| Local API | Python HTTPServer | Bridges the portal to the DB without external dependencies |
| Query interface | DB Browser for SQLite | Accessible to non-developers on the team |

---

## Architecture Overview

```
Google Forms (Volunteer)       Google Forms (Camper)
        ↓ (CSV export)                ↓ (CSV export)
        └──────────────sgr_sync.py───┘
                            ↓ runs in sequence
               ├── import_volunteers.py  ← Volunteer import: upserts, change history, duplicate resolution
               └── import_campers.py    ← Camper import: name+email dedup, guardian-volunteer linking
                            ↓
                     sgr_people.db       ← Single SQLite file, never leaves local machine
                            ↑
                     sgr_server.py       ← Local HTTP API (localhost:5050)
                            ↑
                     sgr_admin.html      ← Admin portal: BG checks, certifications, outreach tracker
```

---

## Database Design Highlights

**20 tables, 7 pre-built views.** Key design decisions:

- **`people` as master record** — Volunteers and campers share one table with flags. A former camper who becomes a volunteer has one continuous record, not two. The pipeline from camper to volunteer is queryable.
- **Permanent `sgr_id`** — Format `SGR-0001`. Never changes even if email, name, or role changes. Solves the UUID problem without requiring a login system.
- **`background_checks` as separate table with full history** — Not a field on the volunteer record. Each check is its own row with type, date, result, and auto-calculated expiry. Multiple check types per person supported.
- **`people_change_history`** — Any update to safety-critical fields (medical conditions, allergies, interference notes) is logged with old value, new value, timestamp, and a `is_safety_critical` flag. Audit trail without complexity.
- **`camp_attendance` for longitudinal tracking** — One row per person per year per role. Supports "how many camps has this volunteer attended" and "what year did this camper first come" without any aggregation gymnastics.
- **Camper-volunteer guardian linking** — When a volunteer's email matches a camper's parent email on import, the relationship is auto-detected and stored. Queryable without manual entry.

---

## Admin Portal Features

The portal runs locally in any browser. No internet connection required after initial load of Google Fonts.

**Background Check Tracker**
- Log PATCH, FBI, Child Abuse, Sex Offender, or custom check types
- Status tracking: Pending / Clean / Failed / Banned
- Request date, completion date, received date
- Auto-calculated expiry (5 years from completion) stored as a generated column
- Status table sorted by urgency: Banned → Failed → Pending → Expiring → Valid

**Certification Tracker**
- Nursing License, Nurse Liability Insurance, CPR, First Aid, DEI Training, LGTBQIA+ Counseling, custom
- License/policy number and issuing organization
- Auto-suggested expiry by cert type with override
- Verified vs. self-reported flag

**Outreach Tracker**
- Email sent toggle + date
- Role confirmed / Schedule confirmed per volunteer
- Follow Up Needed flag — surfaces volunteers who haven't responded
- Day-by-day availability entry for camp week
- Instrument teaching assignments with multi-select skill levels
- Sort: Follow Up needed → Not emailed → Emailed (alphabetical)
- Summary bar: total volunteers, emailed count, BG clean count, follow up count, needs action count

---

## Import Pipeline

```bash
python3 sgr_sync.py
```

Runs both volunteer and camper imports in sequence. Safe to run repeatedly — existing records are updated, not duplicated.

**Duplicate handling:**
- Volunteers (`import_volunteers.py`): matched by email. Multiple submissions resolved to latest timestamp.
- Campers (`import_campers.py`): matched by first name + parent email. Handles middle name variations (e.g. a camper submitted twice with and without a middle name resolves to the same record).
- All changes logged to `people_change_history`. Safety-critical field changes flagged separately.

---

## Query Library

`sgr_queries.sql` contains 30 saved queries covering:

- Background check compliance and expiry alerts
- Full nurse medical reference sheet with emergency contacts
- Volunteer roster by role, availability tier, and training status
- Camper instrument journey (brought from home vs. discovered at camp)
- Demographic summary for sponsor reporting
- Camper-to-volunteer pipeline tracking
- Year-over-year headcount (built for longitudinal growth, currently year 2)
- T-shirt size counts for both populations

---

## What's Next

**Operational roadmap:**
- Camper check-in / check-out portal for camp week
- Band assignment tracking (which campers and volunteers are in which band)
- Training attendance confirmation workflow
- Automated email triggers for background check reminders

**Technical roadmap:**
- Google Forms API integration to replace CSV export step
- Role-based access so volunteers can update their own availability
- Migration path to hosted DB when org infrastructure is ready (schema is portable)
- Dashboard layer for sponsor-facing reporting

---

## Setup

**Requirements:** Python 3.8+, DB Browser for SQLite (optional but recommended)

```bash
# 1. Create the database
# Open DB Browser → New Database → Execute SQL tab → paste scranton_girls_rock.sql → run

# 2. Export your Google Forms responses as CSV and place in this folder

# 3. Run the import
python3 sgr_sync.py

# 4. Start the admin portal server
python3 sgr_server.py

# 5. Open sgr_admin.html in your browser
```

**Note:** This system is designed for local use. The `.db` file and CSV exports contain PII and are excluded from this repository via `.gitignore`. Never commit them.

---

## Context

Built for a youth music education nonprofit in its second year of operation. The org runs an annual week-long camp serving girls and gender-expansive youth, with 20+ volunteers across Soul Squad and Roadies Crew roles, and 20+ campers per session.

The system was designed to grow with the organization — not to over-engineer year two, but to avoid decisions that would require rebuilding in year five.

---

## Author

Program and Operations Lead at the organization. Background in healthcare operations, EDI analysis, and product management across startups and enterprise. Google Data Analytics Certificate. Machine Learning for Product Managers (Duke). This project was built using Claude as a development collaborator — the product decisions, architectural tradeoffs, and operational requirements are mine.
# sgr-volunteer-portal
# sgr-volunteer-portal
# sgr-volunteer-portal
