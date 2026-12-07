# mr.x job engine

An anonymous marketing-role search for Chennai, Bengaluru and fully remote India. The profile uses CV-supported digital marketing, paid acquisition, SEO, demand generation, commercial strategy, measurement and leadership evidence. The user confirmed manager-equivalent responsibility in June 2026. Salary target remains unset.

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

Public employer APIs provide full descriptions and exact application evidence. Supported connectors are adapted from the existing workspace's employer discovery implementation. Known boards are in `config/sources.json`; ImagineArt's official careers page links to its Ashby board and is recorded as ownership evidence. A board's presence does not claim current eligible hiring.

The 35/20/20/15/10 match compares responsibilities, tools, documented experience/scope, industry and location. It is a disclosed heuristic, not an ATS score or independent Career Ops rating. Required tools absent from the CV remain gaps. Salary and culture stay unknown when unsupported. The source CV and private identity are never loaded by cloud discovery or the browser.

Failed source reads and missing feed entries preserve previous timestamps. Confirmations expire after 48 hours and then disappear from active results; absence is never turned into a closed vacancy. Seven-day reliability uses real IST calendar dates. Initial low yield is reported as measured, not padded with weak or out-of-location roles.

## Prepared cloud operation

The new repository and public hosting have not been created. Publishing requires approval after local review. The prepared GitHub workflows run broad employer discovery at 09:00 IST and hourly, using free public endpoints. There is no paid search integration, so the paid-search spend is zero.

The recovery workflow checks research and publication separately, refuses to dispatch while an engine run is active, sets `recovery=true`, caps recovery at three attempts in a rolling 24 hours and enforces a 25-minute recovery cooldown. Operator dispatches do not consume that recovery budget. `scan=false` republishes committed research. GitHub schedules are best effort, not an uptime guarantee.

After approval, create the `mr-x-job-engine` repository using the existing GitHub account, enable Pages with GitHub Actions, push the reviewed public files and verify the resulting deployment and live datasets. No new hosting login is needed. A GitHub account's owner is visible on public repositories even when the app uses an alias; approve that separately from the local anonymous workspace.
