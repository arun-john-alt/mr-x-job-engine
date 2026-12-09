---
name: mr.x job search
description: A restrained workspace for reviewing marketing roles and employer evidence.
colors:
  paper: "#f5f5ef"
  surface: "#fff"
  ink: "#23342c"
  muted: "#58675f"
  line: "#dce2d8"
  green: "#22372d"
  accent: "#e0edb7"
  warning: "#755329"
  focus: "#55752c"
  nav-active: "#3b5042"
  nav-hover: "#344b3c"
  tag-bg: "#f1f4ed"
  tag-text: "#435741"
typography:
  headline:
    fontFamily: 'Inter, ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "34px"
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: "-0.03em"
  title:
    fontFamily: 'Inter, ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "19px"
    fontWeight: 600
    lineHeight: 1.35
    letterSpacing: "-0.015em"
  body:
    fontFamily: 'Inter, ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: 'Inter, ui-sans-serif, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
    fontSize: "12px"
    fontWeight: 400
    lineHeight: 1.5
rounded:
  tag: "4px"
  save: "6px"
  quiet-button: "7px"
  control: "8px"
  container: "12px"
spacing:
  compact: "8px"
  control: "12px"
  inset: "24px"
  document: "32px"
  workspace: "48px"
components:
  button-quiet:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.quiet-button}"
    padding: "8px 12px"
  button-save:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.save}"
    padding: "6px 12px"
  button-save-selected:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.ink}"
    rounded: "{rounded.save}"
    padding: "6px 12px"
  role-list:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.container}"
  skill-tag:
    backgroundColor: "{colors.tag-bg}"
    textColor: "{colors.tag-text}"
    rounded: "{rounded.tag}"
    padding: "3px 7px"
---

# Design System: mr.x job search

## Overview

The established direction is a restrained workspace. Deep-green navigation anchors a warm off-white canvas; flat white rows keep role titles, evidence and actions readable. Compact metadata supports comparison without competing with the role title.

The candidate identity is always mr.x. Keep identifying candidate information out of interface examples and design assets.

Key characteristics:

- Quiet borders and tonal surface separation.
- Compact controls with explicit text labels.
- Inline evidence and visible saved states.

## Colors

Primary colors are deep green for navigation and pale green for saved feedback and text selection. The green focus color marks keyboard position. Neutral paper, white surfaces, ink and muted text establish the reading hierarchy; fine lines divide content.

Navigation has separate active and hover greens. Skill tags use their own soft green background and darker text. Warning brown accompanies confirmation gaps and source problems. Notices and loading errors use muted green and warm tan treatments respectively; each also states its meaning in text.

## Typography

The same Inter/system sans-serif stack handles headings, body and labels. Inter is named in CSS but is not bundled or fetched, so the available system font may render instead.

Page headings use the headline role; role titles use the title role. Supporting text ranges from compact labels (11–13px) to body text. Scores use tabular numerals (27px, weight 550); source counts and evidence dates also use tabular numerals. Headings use sentence case and slightly tightened spacing.

At mobile widths, page headings use 27px, role titles 19px and evidence-match scores 14px. Supporting paragraphs have observed reading limits of 65–75ch, depending on context.

## Layout

Desktop navigation is fixed at 232px wide. The main workspace has matching left offset, 48px side padding and a 1650px maximum width. Its top bar is 85px tall. Company headings group related roles. Each role summary places its title beside a compact evidence-match score on desktop, followed by bullets for location, supported experience, published pay and a gap to check. Read details and Save sit in the action row. Summaries have 24px padding.

At widths up to 1100px, navigation narrows to 200px, main padding becomes 28px, headings stack and search occupies a full filter row. At widths up to 760px, navigation is fixed at the bottom with safe-area padding, visible counts and labelled icons. The brand and refresh action share the top strip; main padding is 16px and role-summary padding is 20px by 18px. Titles occupy the full width and the score moves below them. Profile facts stack; source tables scroll horizontally. On mobile, each match-table row puts component and points first, then stacks its full evidence below; column headers remain available to assistive technology. Above 1500px, main padding grows to 64px.

## Elevation & Depth

Surfaces are flat. White containers, borders and green navigation establish depth without card shadows. The only shadow is the transient toast (`0 5px 18px #17251e25`), which floats above the workspace.

## Shapes

Containers have softly rounded corners; controls use smaller radii and skill tags use the smallest radius. Role rows share one enclosing list border and internal dividers. Icons are unfilled strokes (1.6px) with rounded caps and joins. The brand dot and privacy indicator are circles.

## Components

### Buttons and links

Refresh and recovery actions use outlined, transparent quiet buttons. Save buttons are white at rest and pale green on hover or when `aria-pressed` is true. Selected save buttons also change their text to Saved. Detail actions are underlined text buttons; employer links retain explicit text and an external-link arrow. Disabled refresh controls reduce opacity and use the wait cursor.

### Navigation

Desktop navigation uses icon-and-text buttons with a distinct active fill. The active view has `aria-current="page"`. Mobile buttons retain text labels, icons and numeric counts in a fixed five-item bottom navigation.

### Fields

Search and native selects use white backgrounds, fine borders and control-radius corners. Search has an inline stroke icon and a programmatic label. Select labels are visually hidden but remain available to assistive technology.

### Role rows and evidence

A shared company heading and research disclosure precede its role rows. Location, published-pay wording, supported experience and a gap appear as bullets below each title. A numeric score is labelled evidence match. A stretched native button opens details from the summary; the separate Save action retains its own click and focus. Closing details returns to the role and restores focus to its open button.

### Feedback and accessibility

Empty states provide a recovery action. Load failures provide a refresh instruction. Status updates and save feedback use polite live regions. The keyboard skip link becomes visible on focus. Buttons, links and fields share a visible focus outline (3px, 4px offset).

Color transitions (140ms ease-out) and the clipped detail reveal (180ms ease-out) run only when `prefers-reduced-motion: no-preference` matches. Reduced-motion users receive immediate state changes.

The listing reader expands in the role row. Employer terms use a two-column definition list on desktop and one column on mobile; published description headings and lists follow in a readable measure. Match evidence remains below the employer text. Loading, retry and refresh preserve keyboard focus and show a specific status.

Global remote is a separate navigation item and result collection. The mobile navigation stays within thumb reach at the bottom. Its filters and count stay independent of Discover; Saved can include either collection with a scope label.

## Do's and Don'ts

- Do keep the anonymous identity mr.x in all interface examples.
- Do use typography, spacing, borders and explicit labels to organize evidence.
- Do preserve keyboard focus, accessible control names and text feedback for state changes.
- Do keep animation inside the existing motion-preference query.
- Don't add shadows to resting role rows or use color alone to communicate a saved state or problem.
- Don't present evidence-match scores as hiring probabilities.

Expanded descriptions use document scrolling, with a sticky title and Close details action. Company research is shown once per company, preserves its disclosure state and has its own close control. Sources distinguish automated employer feeds from dated manual checks of separate career systems.

At widths below 380px, location and score selects occupy separate full-width rows. Unreturned or missing employer evidence is visible on collapsed summaries and in reader errors, with no closure inferred. Initial research failures disable dependent controls while keeping Refresh available; failures after a successful load retain usable research. Removing a saved role restores visible focus to an adjacent remaining role across company groups.

Mobile navigation reserves the same 20px icon row and 28px label row for every destination. Labels align to the top of their shared row, including two-line names; count badges attach beside the icon without moving the label. Company-research disclosures use a separate marker column, with the title and explanatory line sharing one text edge.

### Company logos

Each company heading leads with a 40px logo tile (36px on mobile): white, 1px line border and 10px radius, with the employer's own site icon contained inside. Logos are fetched once by `scripts/logos.py`, stored in `site/logos/` and served from this site, so viewers never contact third parties. Companies without a confidently identified domain, or whose icon fails to load, show a lettered monogram on the soft tag green instead of a guessed mark.

### Triage

Each Discover and Global remote role has Pass beside Save. Saving and passing exclude each other and stay in this browser. Passing fades the row out (170ms, motion-preference only), moves focus to the next role and offers Undo in the toast for 6.5 seconds. A slim progress bar under the summary counts reviewed roles for the whole collection, independent of search filters, and Show passed reveals passed roles with Restore.

When the last role in a collection is decided during the session, a completion panel replaces the list: a drawn check on the pale accent, the saved and passed counts, and actions to review saved roles or show passed ones. This is the surface's one authored motion moment; it never replays on page load.

Keyboard: J/K move between roles, S saves, X passes or restores, O opens details, U undoes and ? toggles an inline shortcuts panel (Escape closes it and returns focus). S, X and O act only on the focused role; nothing happens when focus is outside a role. Save and Restore keep focus on the control just pressed. Shortcuts ignore form fields and modifier keys. A search that only matches passed roles says how many are hidden and offers Show passed roles. The Shortcuts button and panel are hidden on mobile widths.

