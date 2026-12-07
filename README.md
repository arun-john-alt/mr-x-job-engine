# mr.x job engine

An anonymous search for manager-level and higher marketing roles for Chennai, Bengaluru and fully remote India. The profile uses CV-supported digital marketing, paid acquisition, SEO, demand generation, commercial strategy, measurement and leadership evidence. The user confirmed manager-equivalent responsibility in June 2026. Salary target remains unset.

## Run locally

```sh
python3 scripts/engine.py
python3 -m unittest discover -s tests
node --test tests/*.test.mjs
python3 scripts/build.py
python3 -m http.server 8731 --directory dist --bind 127.0.0.1
```

Open `http://127.0.0.1:8731/`. Python uses only the standard library; JavaScript has no external runtime dependencies. The browser stores saved role IDs only.

## Research rules

Public employer APIs provide full descriptions and exact application evidence. Supported connectors are adapted from the existing workspace's employer discovery implementation. The search covers 36 named employer boards in `config/sources.json`; ImagineArt's official careers page links to its Ashby board and is recorded as ownership evidence. A board's presence does not claim current eligible hiring.

Titles must establish manager level or above, including senior managers, heads, directors and marketing executives. Analyst, associate, specialist, assistant-manager and unqualified lead titles are excluded by search scope, without marking the vacancy closed. The 35/20/20/15/10 match compares responsibilities, tools, documented experience/scope, industry and location. It is a disclosed heuristic, not an ATS score or independent Career Ops rating. Required tools absent from the CV remain gaps. Salary and culture stay unknown when unsupported. The source CV and private identity are never loaded by cloud discovery or the browser.

Failed source reads and missing feed entries preserve previous timestamps. Confirmations expire after 48 hours and then disappear from active results; absence is never turned into a closed vacancy. Seven-day reliability uses real IST calendar dates. Initial low yield is reported as measured, not padded with weak or out-of-location roles.

## Cloud operation

The user approved public publication under the existing GitHub account. The site is configured at https://arun-john-alt.github.io/mr-x-job-engine/. GitHub workflows run broad employer discovery at 09:00 IST and hourly, using free public endpoints. There is no paid search integration, so the paid-search spend is zero.

The recovery workflow checks research and publication separately, refuses to dispatch while an engine run is active, sets `recovery=true`, caps recovery at three attempts in a rolling 24 hours and enforces a 25-minute recovery cooldown. Operator dispatches do not consume that recovery budget. `scan=false` republishes committed research. GitHub schedules are best effort, not an uptime guarantee.

The public repository uses GitHub Pages with GitHub Actions. No new hosting login is needed. The GitHub account owner remains visible; the candidate profile and site use only the alias `mr.x`. Verify the deployment and live dataset after publishing changes.

## Read listings here

Read role details loads the exact employer posting from its public recruiting API. The browser displays the complete description, headings, lists, published compensation and employment metadata. It sends no candidate profile, credentials, saved roles or CV. Content loads on demand and remains in memory; failure shows a retry action and preserves the last verified match. Employer HTML is restricted to safe reading elements with scripts, forms, media, styles and event handlers removed. Employer text and scan confirmations have separate timestamps.

Discover retains the Chennai, Bengaluru and India-specific remote search. Global remote is a separate collection for manager-and-above openings with explicit worldwide or APAC remote scope, excluding country-restricted roles. Global company descriptions alone do not establish eligibility. India engagement, work hours and location-specific pay remain questions to confirm. Counts and filters are independent; Saved can contain roles from either collection.

## Compensation and company context

Vacancy scans extract published numeric compensation and explicit ESOP, stock-option, RSU or equity-package wording. Tags appear only for that vacancy; company funding never creates a benefit tag. Currency and pay period remain as published, with location applicability and grant terms unconfirmed. Missing pay or equity wording remains unknown and never changes eligibility.

Company research opens inline beside each role. `site/data/companies.json` is a manually reviewed, dated source snapshot covering product, revenue, funding, business growth, employee sentiment, layoffs and news. Estimates, employer claims, historical events and uncorroborated reviews have separate labels. Review ratings retain their platform and sample size. No overall company-safety score is inferred. A notice marks research older than seven days; hourly vacancy scans do not update it. New employers show “not reviewed” until matching research is prepared.
