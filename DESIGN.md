---
name: mr.x job search
description: A night field of current roles around an anonymous candidate, with paper files for close reading.
colors:
  night: "#0b130f"
  surface: "#121c16"
  raised: "#18251d"
  line: "#27372d"
  line-soft: "#1d2a22"
  ink: "#eef2e6"
  muted: "#a3b3a6"
  faint: "#6f8275"
  signal: "#d4f06a"
  signal-ink: "#111a0c"
  signal-dim: "#8fa64a"
  amber: "#f0b860"
  paper: "#f4f1e6"
  paper-ink: "#1b2a21"
  paper-muted: "#55655a"
  paper-line: "#d9d6c6"
typography:
  display:
    fontFamily: '"Instrument Serif", "Iowan Old Style", Georgia, serif'
    fontSize: "clamp(46px, 7vw, 92px)"
    fontWeight: 400
    lineHeight: 0.98
    letterSpacing: "-0.025em"
  title:
    fontFamily: 'Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif'
    fontSize: "19px"
    fontWeight: 600
    lineHeight: 1.3
    letterSpacing: "-0.012em"
  body:
    fontFamily: 'Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif'
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: 'Inter, ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif'
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.5
rounded:
  control: "999px"
  logo: "13px"
  row: "14px"
  panel: "20px"
  card: "28px"
spacing:
  compact: "8px"
  control: "14px"
  row: "22px"
  section: "34px"
  page: "clamp(20px, 4vw, 56px)"
components:
  button-primary:
    backgroundColor: "{colors.signal}"
    textColor: "{colors.signal-ink}"
    rounded: "{rounded.control}"
    padding: "12px 26px"
  button-quiet:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "8px 14px"
  button-save-selected:
    backgroundColor: "{colors.signal}"
    textColor: "{colors.signal-ink}"
    rounded: "{rounded.control}"
    padding: "9px 16px"
  role-file:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.paper-ink}"
  review-card:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.paper-ink}"
    rounded: "{rounded.card}"
---

# Design System: mr.x job search

## Overview

Two materials. The workspace is a night field: a deep green-black canvas where every current role is a mark placed around mr.x. Anything meant to be read closely is paper: the review card and the role file are warm off-white sheets laid over the field. One signal colour, a sharp lime, marks what the candidate has chosen and what to do next.

The use scene is a private search, often after hours, on a laptop or phone. The dark field keeps it discreet; paper keeps long employer text comfortable.

The candidate identity is always mr.x. Keep identifying candidate information out of interface examples and design assets.

## Colors

Night, surface and raised are three steps of the same green-black. Ink and muted text are tinted from that hue. Signal lime is reserved for the active view, the primary action, saved state, progress and the centre of the field. Amber marks things to confirm and source problems, always with text. Paper surfaces carry their own ink, muted and line colours and never use lime for text.

## Typography

Instrument Serif sets display headings, role titles on paper and score numerals; page headings stay roman, with their second half in lime; the italic is used only for the small mr.x label at the centre of the field. Inter sets everything else. Both are self-hosted in `site/fonts/` under the Open Font License, so no font request leaves the site. Numerals in counts, dates and scores are tabular. Keyboard keys use Inter, not a monospace face.

## Layout

A sticky mast holds the brand, five destinations as pills and two utility actions. Discover and Global remote open with a two-column hero: heading, a one-sentence summary of the collection, review progress and the primary action on the left; the field on the right. Filters follow in a sticky bar, then a flat list of role rows. Saved, Profile and Sources use a single-column hero.

Below 1080px the hero stacks. Below 860px the destinations move to a fixed bottom bar with labelled icons and counts, the mast becomes opaque (a filtered ancestor would trap the fixed bar), filters stop sticking and sort takes its own row, role rows stack their actions full width, and field labels grow so they stay legible at the smaller scale.

## The field

`site/map.js` places each fresh role: distance from the centre follows the evidence match (rings at 90, 70 and 50 percent) and the wedge follows the specialism named in the title. Wedges widen with the number of roles they hold, then a relaxation pass keeps marks from overlapping. A mark is the employer's logo in a white disc, or a monogram. A lime ring means saved, a faded mark means passed, a lime dot means new since the last visit. Hover shows the title, company and score; a click opens the role file. The field is a pointer convenience and is hidden from assistive technology; the list below carries the same roles.

Positions are applied through the CSSOM because the content security policy blocks inline style attributes.

## Components

### Role rows

Logo, title, a meta line (company, location, posting age), a quiet line of overlap, published pay and the first thing to check in amber, then the score with a six-segment strip (one segment per match component, as wide as its weight, filled by its points), then Pass and Save. The whole row opens the role file; Pass and Save keep their own targets.

### Review deck

A full-screen dialog showing one undecided role at a time on a paper card: logo, title, location, a large score with the strip, overlap, pay and the first check. Pass, Read the full file and Save sit below. X or the left arrow passes, S or the right arrow saves, O opens the file, U undoes. Cards leave to the side they were decided. When the collection is finished the card is replaced by the completion panel.

### Role file

A paper sheet from the right edge (full screen on phones), opened as a modal dialog. Top: employer link and collection. Body: logo, company, title, location; the score beside the per-component breakdown with evidence; what to confirm; compensation and equity; the complete employer listing; company research in a disclosure. Bottom bar: Close, Pass, Save. S and X act on the open file.

### Feedback

Decisions raise a paper toast with Undo for 6.5 seconds; the toast moves into whichever dialog is open. Hero progress counts the whole collection regardless of filters. Show passed reveals passed roles with Restore. Empty and failed states name the problem and offer the recovery.

## Motion

Everything is gated on `prefers-reduced-motion: no-preference`. The authored moment is the field's first arrival: marks travel out from mr.x to their places, staggered. Supporting motion is short and functional: rows leave when passed, the deck card exits toward its decision, the file slides in, the completion check draws once when the last decision is made (never on load), and the centre pulses slowly.

## Do's and Don'ts

- Do keep the anonymous identity mr.x in all interface examples.
- Do keep lime for choices, progress and the next action only.
- Do put long reading on paper and keep the field for orientation.
- Do preserve keyboard focus, accessible names and text feedback for every state change.
- Don't present evidence-match scores as hiring probabilities.
- Don't load fonts, logos or scripts from another origin.
- Don't use colour alone for saved, passed, new or problem states.
