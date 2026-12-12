# Mealth — Product Vision

## Purpose

Mealth is a premium family health intelligence platform. It makes a family's medical
information easy to **organise, understand, retrieve and coordinate** through one calm
application and a natural conversational interface.

Families today keep health information in paper folders, photo galleries, chat threads,
hospital portals and memory. The person coordinating care (often an adult child caring
for parents, or a parent caring for children) carries the burden of remembering what
was prescribed, which test is due, and where last year's report went. Mealth replaces
that burden with one trusted place and a single question box.

## Who it is for

| Person | What they need from Mealth |
| --- | --- |
| **Family health coordinator** | One place for everyone's records; reminders; quick answers before a doctor visit. |
| **Older family members** | Large, legible, forgiving interface; voice in their own language; works offline. |
| **Carers and relatives** | Clearly limited, revocable access to exactly what they need. |
| **Clinicians (indirectly)** | A clean, shareable summary instead of a bag of papers. |

## Product principles

1. **One cohesive product, not a toolbox.** Vault, Ask, medications and timeline are views
   of the same family health record, not separate apps.
2. **Conversation is the shortcut, never the only path.** Every answer from Ask Mealth
   links back to its source document; every action is also reachable through the UI.
3. **Calm by default.** No alarming red dashboards, no streaks or gamification. Urgency is
   reserved for things that are actually urgent (e.g. a missed critical dose).
4. **Senior-friendly is the baseline**, not a mode: large type, high contrast, generous
   touch targets, plain language, voice input, and tolerance for mistakes.
5. **Private by design.** Medical data is the family's. It is never sold, never used to
   train third-party models, and shared only through explicit, revocable grants.
6. **Offline-first where it matters.** Medication schedules, recent records and voice
   commands keep working without a connection.
7. **Honest intelligence.** Mealth organises and explains; it does not diagnose. AI
   output is labelled, cites its sources and states uncertainty.

## Capabilities (target product)

| # | Capability | Summary |
| --- | --- | --- |
| 1 | Medical Vault | Private storage of reports, prescriptions, scans and bills per family member. |
| 2 | Document Intelligence & OCR | Turn photos and PDFs into searchable, structured text. |
| 3 | Medical Data Extraction | Extract lab values, diagnoses, dates, providers into structured records. |
| 4 | Prescription Intelligence | Understand prescriptions: drug, dose, frequency, duration, prescriber. |
| 5 | Medication Management | Schedules, reminders, adherence, refills. |
| 6 | Ask Mealth | Conversational retrieval over the family's own records, with citations. |
| 7 | Multilingual offline-first Voice Assistant | On-device speech recognition and commands. |
| 8 | AI Voice Medication Assistance | "Did Mum take her evening tablet?" — spoken confirmation and logging. |
| 9 | Health Timeline & Insights | Chronological view and trends (e.g. HbA1c over time). |
| 10 | Appointments & Investigations | Upcoming visits, pending tests, follow-ups. |
| 11 | Family Management | Members, roles, relationships, permissions. |
| 12 | Secure Health Sharing | Time-limited, scoped, auditable sharing with carers and clinicians. |

## What Mealth is not

- Not a hospital management system or EHR for providers.
- Not a diagnostic or treatment tool; it does not replace clinical judgement.
- Not a generic chatbot; Ask Mealth answers from the family's records and says so when it
  cannot.

## Success measures (initial)

- Time to find a specific past document: under 10 seconds.
- Share of documents automatically classified and dated correctly: ≥ 90%.
- Medication reminder adherence for active users.
- Accessibility: all core flows usable with TalkBack and at 200% font scale.
- Zero cross-family data exposure incidents.

## Regulatory context (to be confirmed per launch market)

Mealth will handle sensitive personal health data. Launch-market requirements (for
example India's DPDP Act 2023, GDPR for EU users, HIPAA if serving US covered entities)
must be confirmed with legal counsel before handling real user data. This is tracked as an
unresolved decision in [TECHNOLOGY_DECISIONS.md](../decisions/TECHNOLOGY_DECISIONS.md).
