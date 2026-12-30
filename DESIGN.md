---
name: mr.x job search
description: A cobalt field of current roles around an anonymous candidate, with paper for anything read closely.
colors:
  cobalt: "#2431dd"
  cobalt-deep: "#1722b5"
  cobalt-surface: "#1b28c6"
  cobalt-raised: "#3441ea"
  line: "#5661ee"
  line-soft: "#3c49e6"
  ink: "#fff7e8"
  muted: "#d3d7ff"
  faint: "#bcc2ff"
  signal: "#ffe14a"
  signal-ink: "#14165a"
  hot: "#ff5a3c"
  hot-text: "#b8320f"
  paper: "#fff8ea"
  paper-raised: "#f4ead4"
  paper-ink: "#14165a"
  paper-muted: "#565a85"
  paper-line: "#e4d9c1"
typography:
  display:
    fontFamily: 'Archivo, ui-sans-serif, system-ui, sans-serif'
    fontStretch: "62%"
    fontSize: "clamp(56px, 8.6vw, 124px)"
    fontWeight: 800
    lineHeight: 0.88
    letterSpacing: "-0.012em"
  title:
    fontFamily: 'Archivo, ui-sans-serif, system-ui, sans-serif'
    fontSize: "19px"
    fontWeight: 600
    lineHeight: 1.3
  body:
    fontFamily: 'Archivo, ui-sans-serif, system-ui, sans-serif'
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: 'Archivo, ui-sans-serif, system-ui, sans-serif'
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.5
rounded:
  tag: "6px"
  control: "12px"
  logo: "13px"
  row: "14px"
  panel: "20px"
  sheet: "28px"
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
    rounded: "14px"
    padding: "12px 28px"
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
  sheet:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.paper-ink}"
    rounded: "{rounded.sheet}"
  role-file:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.paper-ink}"
---

# Design System: mr.x job search

## Overview

A printed poster, not a dashboard. Three inks: cobalt for the field, signal yellow for what the candidate has chosen and what to do next, vermilion for the candidate's own position and for anything new or strongest. Everything read closely sits on warm paper in navy ink: the role list, profile, sources, the review card and the role file.

Direction, in five lines:

- Product: finds current marketing-manager roles from employer feeds for an anonymous candidate and helps decide on each one.
- Character: discreet, direct, a little playful.
- World: a case board and a printed target; flat ink on paper.
- Moment: the field, where every employer logo sits at its distance from mr.x.
- Signature: the vermilion mr.x core, repeated as the dot that circles the x in the wordmark.

The candidate identity is always mr.x. Keep identifying candidate information out of interface examples and design assets.

## Colors

Cobalt owns the mast, hero, field and review deck. Text on cobalt is cream, with two lighter blue-tinted steps for secondary and small text. Yellow is reserved for the active view, the primary action, saved state and progress. Vermilion marks the centre of the field, the 90 percent ring, new roles and hovered marks; on paper a darker vermilion carries the "check" text. Paper surfaces use navy ink, a muted navy and warm hairlines, with cobalt for focus rings and score strips. No gradients, glows or coloured shadows.

Vermilion on cobalt is below text contrast and is used for graphic marks only, never for text.

## Wordmark and voice

The wordmark is "mr." in condensed type followed by an x drawn as two crossing strokes, cream and yellow, with a small vermilion dot that keeps circling it the way the beam circles the field. The strokes draw in on load and the x turns a quarter when the wordmark is hovered. The favicon is the same x and dot on cobalt.

Headlines are short and sideways, never naming jobs or roles: "X marks the spot", "Further afield", "Worth a second look", "The x factor", "Show your working". Supporting text is kept to labels: numbers carry a one- or two-word label, and no view has an explanatory paragraph under its headline. One line in the footer says that scores are research aids and that decisions stay on the device.

## Typography

One family, Archivo, in two widths. Display text (page headings, role titles on paper, scores, the wordmark) is set condensed at 62 percent width and weight 800, with tight leading. Everything else is the normal width at 400 to 600. The font is self-hosted in `site/fonts/` under the Open Font License (latin and latin-extended subsets, the second for the rupee sign), so no font request leaves the site. Numerals in counts, dates and scores are tabular. Headings carry no trailing full stop.

## Layout

A sticky mast holds the wordmark, five destinations and two utility actions. Discover and Global remote open with a two-column hero on cobalt. On the left: the headline, then three large numbers with one-line labels (roles, employers whose feed was read to the end, new since the last visit), then the primary action beside a small progress bar and count, then the check time in small type. There is no descriptive paragraph. On the right: the field. Below, a paper sheet holds the sticky filter bar, the role rows and the footer. Saved, Profile and Sources use a single-column hero: Saved shows a chip per status in use, the others only the headline and the check time. The check time is followed by how long ago that was; at 12 hours it adds that the next check is overdue, and at 48 that checks have stopped. The second figure is labelled "employers checked".

The hero keeps its two columns down to 900px, with the field in a narrower column (42 percent, never under 300px); below 900px it stacks. Below 860px the destinations move to a floating dock at the bottom: five equal cells, each an icon over a one-line label ("Global remote" shortens to "Global"), with counts as small badges on the icon. Only the icon carries the yellow marker, so every label sits on the same line and nothing looks offset. The mast becomes opaque (a filtered ancestor would trap the fixed dock), the sheet runs edge to edge, filters stop sticking and sort takes its own row, role rows stack their actions full width, and field labels grow so they stay legible at the smaller scale.

## The field

A radar in three dimensions, drawn by `site/field3d.js` on a canvas with its own perspective projection (no library). `site/map.js` still decides where each role belongs: distance from the centre follows the evidence match (rings at 90, 70 and 50 percent; the 90 ring is vermilion) and the wedge follows the specialism named in the title. The field then stands those positions on a tilted disc: each employer logo sits on a stem, taller for a stronger match, with the vermilion mr.x core at the centre.

Each employer has one mark, placed at its strongest role; a small yellow badge counts its roles when there are several, and a tap opens the strongest one not yet passed. A mark starts as a white disc with the employer's initials and its logo fades in when it arrives. Marks shrink as the field fills, so no two touch where they stand; past 90 employers they are drawn smaller again. The loop pauses while a role file or the review deck covers it, and while the tab is hidden.

It is always moving. The disc turns slowly, a vermilion beam keeps sweeping with a fading wake, and each mark lifts for a moment as the beam passes. The disc leans toward the pointer and can be dragged to spin; on first arrival the disc grows and the marks rise in order. A yellow ring means saved, a faded mark means passed, a vermilion dot means new. Hover shows the title, company and score; a click opens the role file; pointing at a row in the list lights its mark.

On phones (560px and below) the field takes the screen: the canvas runs edge to edge on a taller stage, the disc is seen from higher up so it fills the width, and logos and labels are drawn larger. A sector name that would run off the side fades out until the turn brings it back.

The loop pauses when the field is off screen or the tab is hidden, and with reduced motion the field is drawn once and holds still. It is a pointer convenience hidden from assistive technology; the list carries the same roles.

## Logos

Every configured employer has a logo in `site/logos/`, enforced by a test. `scripts/logos.py` (run manually) tries the employer's site icon, the icons its homepage declares, the logo uploaded to its own careers board, then public favicon services. The lettered monogram remains only as a runtime fallback.

## Components

### Role rows

Modelled on the stack job boards share (title, employer, location, one insight, age). Logo; title with a New tag; employer; one line of icon facts (first city with "+1" and "Remote", posting age as "23d ago", the years the employer asks for, published pay); then at most two short signals: a tick with the top three matches ("Matches paid, demand, strategy +5") and a warning icon with the first caution in a few words ("HubSpot not on CV +1"). The score is a bare number labelled "match". Pass and Save follow. The per-component strip, equity, full location and the full wording of every check live in the review card and the role file. The whole row opens the role file; Pass and Save keep their own targets.

### Review deck

A full-screen dialog on deep cobalt showing one undecided role at a time on a paper card: logo, title, location, a large score with the strip, overlap, pay and the first check. Pass, Read the full file and Save sit below. X or the left arrow passes, S or the right arrow saves, O opens the file, U undoes. Cards leave to the side they were decided. When the collection is finished the card is replaced by the completion panel.

### Role file

A paper sheet from the right edge (full screen at 860px and below), opened as a modal dialog by clicking anywhere on a row. Top bar: Previous and Next with a position ("3 of 65"), then Close. Previous and Next walk the roles in the order of the list the file was opened from (the filtered list, Saved, or the review queue); J and K do the same, and the tab in view is kept. With a single role in the list the pair is left out. Header: logo, company, title and the same icon facts as the row; when the role is saved, its status and note sit under the facts. Then four tabs, one short panel at a time, switched by click, the 1 to 4 keys or the arrow keys:

- Overview: the score with its strip, what matches as chips, what to check first, and two tiles for pay and equity. When neither is published the tiles give way to one quiet line, "Pay and equity not published".
- Match: the six components with points and evidence.
- Listing: the employer's own text.
- Company: research facts, recent news and what to ask the recruiter.

One line at the foot gives the time the role was last confirmed open. Bottom bar: Pass, Save, then Employer page as the filled cobalt action, because it is the one that leaves the site. Save is outlined in ink and turns yellow when saved. S and X act on the open file.

### Saved

A saved role keeps its own record on the device (`mr.x.tracker`: when it was saved, a status, a note, and what was last known of it), so it never disappears from the shortlist. Rows are the same as Discover with one more line: a compact status menu (Saved, Applied, Interviewing, Offer, Closed) and a one-line note that is kept as it is typed. The hero shows one chip per status in use, a number and a word. The summary line carries "Copy list", which puts a plain-text list (title, company, status, link) on the clipboard.

Saved roles the fresh data does not list (missing from the feed, or not confirmed for 48 hours, including ones saved before records were kept) follow under the heading "No longer listed": a faded logo and title, the company, the date last seen, the status and note, a link to the employer page and Remove. Nothing there says closed. Remove and unsave raise the usual toast, and Undo puts the record back exactly as it was.

### Sources

Up to five numbers (feeds read, queued when any, failed, postings read, listed employers researched), then a table of employers: Employer, Last read, Postings, Listed. Last read is a tick with a short age ("2h ago") for a feed read to the end, a clock with "Queued" for a feed that has not been attempted yet, and a warning in the darker vermilion with the reason ("Deferred", "Rate limited", "Partial career search") for one that was not read to the end. Only a feed read to the end counts as read, here and in the hero's employers figure; a queued feed counts as neither read nor failed, and nothing is ever shown as closed. Employers with a role listed, or a failed check, are shown; the rest sit behind one "Show N more with nothing listed" button so the page stays short with hundreds of employers.

### Links

Every view has an address: `#/` Discover, `#/global`, `#/saved`, `#/profile`, `#/sources`, and `#/role/<id>` for a role file, which opens over the list the role belongs to. A link to a role that is unknown or no longer fresh shows the toast "No longer listed" over the normal page. Switching views, opening a role file and opening the review each add one history entry, so the browser's Back closes what was opened last and returns focus to the row; Previous and Next rewrite the entry instead of adding to it. A file reached by a direct link has nothing beneath it, so closing it rewrites the address to its list. The page title follows: "mr.x · Saved", "mr.x · Growth Marketing Manager at Employer". Other fragments (the skip link) are left alone. A role address typed over an open file or the review closes onto the list, and Back still returns to what was open before. An unknown address becomes the current view's own.

### Loading

The page opens on a full cobalt screen with a flat radar: three rings (the inner one vermilion), a beam that keeps sweeping, three yellow blips and the line "Sweeping the field". It is plain markup and CSS, so it shows before any script runs. It goes as soon as the roles are drawn; logos and company research fill in afterwards. If scripts fail it releases by itself after twelve seconds. With reduced motion the radar holds still.

The five modules are preloaded at the same content-hashed addresses the imports use, and the data is preloaded and requested once, revalidated rather than cache-busted: the published page reads `data/roles.json`, which the build derives from `data/jobs.json` with only the fields the page uses. Company research is fetched when a role file or Sources first needs it, or once the page is idle; until it lands the Company tab reads "Loading company research…" and the Sources figure shows an ellipsis.

After each successful load the payload is kept on the device (`mr.x.snapshot`, skipped above about 1.5 MB). A repeat visit draws that copy at once, then checks for a newer one and redraws only if the check time changed: no arrival motion, the same row under the eye, the same focus, and any open dialog left open. The check time under the headline is always that of the data on screen. If the newer copy cannot be fetched, a notice says which copy is showing. A tab shown again after ten minutes looks for newer data.

### Feedback

Keyboard focus is always drawn: a cobalt ring around the search field and around the whole row whose title has focus. Decisions raise a paper toast with Undo (a 44px target) for 6.5 seconds; the toast moves into whichever dialog is open. Hero progress counts the whole collection regardless of filters. Show passed reveals passed roles with Restore. Empty and failed states name the problem and offer the recovery: a failed Refresh raises a toast, and a collection with nothing confirmed says so instead of pointing at filters. Inside a dialog the toast never covers the action buttons.

## Motion

All motion lives in `site/motion.js`, uses the Web Animations API (no library, nothing inline), and is skipped when the visitor prefers reduced motion or the tab is hidden. Content is complete without it.

- Focal moment: the field itself, a 3D radar that keeps turning and sweeping (see The field).
- Entering a view: the headline rises word by word, the counts run up, and the rows in view arrive in order. Later re-renders stay still.
- Continuity: the navigation marker slides to the current destination; view changes cross-fade through the browser's view transition; a row's logo travels into its role file; score bars fill from the left.
- Feedback: saving sends a mark from the row to the Saved destination, which takes it with a bump; a passed row folds away so the list closes over it; buttons compress slightly when pressed; the toast rises in.
- Review deck: the card follows the hand. Drag right to save, left to pass; a Save or Pass stamp appears as it leans, and an early release returns it. Buttons and keys do the same thing.
- Finishing a collection draws the check and releases a short burst, once.
- Pointing at a row lights its mark on the field. On wide screens the field drifts back as the list scrolls up, where scroll-driven animation is supported.

The field is the only thing that moves continuously; everything else plays once and stops.

## Do's and Don'ts

- Do keep the anonymous identity mr.x in all interface examples.
- Do keep yellow for choices, progress and the next action, and vermilion for mr.x, new and strongest.
- Do put long reading on paper and keep cobalt for orientation.
- Do preserve keyboard focus, accessible names and text feedback for every state change.
- Don't present evidence-match scores as hiring probabilities.
- Don't load fonts, logos or scripts from another origin.
- Don't use colour alone for saved, passed, new or problem states.
- Don't set vermilion text on cobalt.
