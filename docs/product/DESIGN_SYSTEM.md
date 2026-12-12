# Mealth Design System

The permanent visual and interaction specification for Mealth. Code lives in
`android/app/src/main/java/com/mealth/app/core/designsystem/`.

## Character

Mealth should feel like a **calm, capable family companion**: premium, original, minimal,
conversational, family-centric, accessible and senior-friendly. It must never look like a
hospital dashboard, an admin panel or a collection of AI widgets.

| We are | We are not |
| --- | --- |
| Warm ivory paper, soft indigo ink | Clinical white and alarm red |
| Generous space, one idea per screen region | Dense grids of identical cards |
| A question box that invites conversation | Menus of "AI tools" |
| Plain words ("Mum's sugar test") | Jargon ("HbA1c panel result entity") |

## Colour

### Brand palette (fixed)

| Token | Hex | Role |
| --- | --- | --- |
| Midnight Indigo | `#171A35` | Primary ink in light theme; canvas in dark theme. |
| Indigo | `#8B78D9` | Brand accent for large or decorative elements only. |
| Lavender | `#C5B4FF` | Conversational surfaces (Ask bar), primary in dark theme. |
| Warm Ivory | `#F5F1EA` | Canvas in light theme; ink in dark theme. |
| Soft Mint | `#DCEFE5` | Positive, settled states (taken, up to date). |

### Supporting tones (derived)

| Token | Hex | Use |
| --- | --- | --- |
| Indigo Deep | `#5B4BB0` | Primary buttons and accent text on light surfaces. |
| Ink Muted | `#4A4D68` | Secondary text on light surfaces. |
| Mist Text | `#CAC6DC` | Secondary text on dark surfaces. |
| Mint Deep | `#2F6B4F` | Positive indicators on light surfaces. |
| Coral / Coral Soft / Coral Night | `#B3402F` / `#F7DDD6` / `#FFB4A6` | Errors and attention. Warm, not alarming. |
| Ivory Raised / Sunken / Line | `#FBF9F5` / `#EDE7DC` / `#DCD4C6` | Light surface layering and dividers. |
| Night Raised / High / Line | `#20244A` / `#2A2F5A` / `#3B4070` | Dark surface layering and dividers. |

### Verified contrast (WCAG 2.x)

| Foreground on background | Ratio | Result |
| --- | --- | --- |
| Midnight Indigo on Warm Ivory | 15.10 | AAA |
| Ink Muted on Warm Ivory | 7.31 | AAA |
| Indigo Deep on Warm Ivory (and reverse) | 6.06 | AA |
| Midnight Indigo on Lavender | 9.18 | AAA |
| Midnight Indigo on Soft Mint | 14.18 | AAA |
| Warm Ivory on Midnight Indigo | 15.10 | AAA |
| Mist Text on Midnight Indigo | 10.22 | AAA |
| Lavender on Indigo Night (`#332B66`) | 6.76 | AA |
| Coral on Warm Ivory | 5.05 | AA |
| Mint Deep on Warm Ivory | 5.59 | AA |
| **Indigo on Warm Ivory** | **3.22** | **Fails for body text** — large/decorative only |

Rules:

- Body text must be ≥ 4.5:1 against its background; aim for 7:1.
- Colour is never the only signal: every status has text (see `StatusLine`).
- Dynamic colour (Material You) is **not** used; the palette is part of the identity.

## Typography

- **Manrope** for display, headline and title styles: geometric, warm, confident.
- **Inter** for body and labels: highly legible at small sizes and in many scripts.
- Both are bundled as variable fonts under the SIL Open Font License
  (`res/font`, licences in `assets/licenses`), so typography works offline.

| Style | Font | Size / line height |
| --- | --- | --- |
| displaySmall | Manrope Bold | 34 / 40 sp |
| headlineLarge | Manrope Bold | 30 / 36 sp |
| titleLarge | Manrope SemiBold | 20 / 26 sp |
| bodyLarge | Inter Regular | **17 / 26 sp** (default body) |
| bodyMedium | Inter Regular | 16 / 24 sp |
| labelLarge | Inter SemiBold | 16 / 22 sp |

All sizes are `sp` and must reflow correctly at 200% system font scale. Indic and other
non-Latin scripts fall back to system fonts until localisation adds script-specific
families (tracked in the roadmap).

## Space, shape and size

- Spacing scale (4dp base): 4, 8, 12, 16, 24, 32, 48, 64. Screen gutter 24dp.
- Shapes: 8 / 12 / 20 / 28 / 36dp radii. Primary actions are pill-shaped.
- Primary actions are **≥ 56dp** tall; every touch target is ≥ 48dp.
- Reading content is capped at 640dp wide on tablets and foldables.
- Elevation is expressed with tonal surfaces, not shadows.

Use `MealthTheme.spacing` / `MealthTheme.sizing` tokens, never literal `dp` values in
feature code.

## Components (foundation)

| Component | Purpose |
| --- | --- |
| `MealthPrimaryButton` | The single emphasised action of a screen. |
| `MealthSecondaryButton` | Supporting actions. |
| `AskBar` | Signature conversational entry point: a lavender pill with "Ask Mealth anything…" and a microphone affordance. |
| `StatusLine` | Quiet one-line status with a coloured dot **and** text. |
| `ErrorNotice` | Plain-language problem plus one way forward; announced politely to screen readers. |
| `FeatureFoundation` | Temporary body for modules not yet built. It describes the module and never shows fake data. |

## Layout philosophy: no repeated card grids

Each module gets a layout that matches its content, and modules don't share one card template:

- **Home**: a conversation-first greeting, then the AskBar, then a few contextual moments.
- **Vault**: a document shelf grouped by person and time, with large thumbnails.
- **Timeline**: a vertical, date-anchored river; events are text-first, not boxed.
- **Medications**: a day schedule (morning / afternoon / evening / night) with large check targets.
- **Family**: people first: avatars and names, relationships, then permissions.
- **Ask**: a conversation with cited sources rendered as tappable document chips.

## Voice and tone

- Short sentences, second person, no medical jargon without explanation.
- Errors explain what happened and what to do; never blame the user.
- Never alarm without reason; never reassure without basis.
- AI-generated content is labelled and cites its source.

## Accessibility checklist (every screen)

- TalkBack: meaningful content descriptions; decorative icons have none; headings marked.
- Font scale 200%: no truncation of essential text; layouts scroll.
- Contrast per the table above; no colour-only signals.
- Touch targets ≥ 48dp, primary ≥ 56dp; no gestures without a button alternative.
- Motion: respect "Remove animations"; no essential information conveyed only by motion.
