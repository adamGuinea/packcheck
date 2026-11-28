# Web app decisions

Why the web app works the way it does. Each entry says what was decided, why, what else was considered, and when to revisit it. Add a new entry rather than rewriting an old one. If a decision is reversed, mark the old one **Replaced by WEB-n**.

## WEB-1 Vite, React and TypeScript; React Router; plain CSS (#20)

**Decision.**
- **Build and test:** Vite builds and serves the app, and Vitest with jsdom runs the tests.
- **Routing:** React Router gives each screen its own address (`/pack`, `/ask`, `/gaps`, `/expiries`, `/results`).
- **Styling:** one plain CSS file with a handful of variables.

**Why.**
- **The stack:** it's the one #20 names, and the usual choice for a single-page app today.
- **Routing:** each screen having an address means a link to the gap matrix can be shared.
- **No UI framework:** the screens are a few tables and forms, so a component library would add more than it saves, and plain CSS keeps the bundle small.

**Revisit if** the gap matrix (#23) needs a data grid (sorting, filtering many rows) that's worth a library.

## WEB-2 One `.env` for the whole repo; only `VITE_` settings reach the browser (#20)

**Decision.** Vite reads the repo's root `.env` (`envDir: "../.."`). Only settings that start with `VITE_` are built into the browser code: the tenant and the two client IDs. Missing or placeholder values turn sign-in off.

**Why.**
- **One place:** the API and the Python steps already read the root `.env` (API-7), so all settings are in one place.
- **Safety:** Vite only exposes `VITE_` settings, so nothing else in `.env` can leak into the browser bundle.
- **The browser settings aren't secrets:** they're IDs that appear in every sign-in request.

## WEB-3 The dev server forwards `/api` to the API; the API has no CORS (#20)

**Decision.** In development, the web app calls `/api/...` on its own address, and Vite's dev server forwards those calls to `http://localhost:5080`, dropping the `/api` prefix. `VITE_API_BASE` can point somewhere else when the API is served separately.

**Why.**
- **One origin:** the browser only ever talks to `localhost:5173`, so the API needs no CORS rules. Those are easy to get too loose, and they'd have to be kept in step with each place the app runs.
- **Deployment:** in Azure (#30), the plan is the same pattern: the web app and API behind one origin.

**Considered.** CORS on the API allowing `http://localhost:5173`: simple, but it's one more thing that must be right in every environment.

## WEB-4 Exact package versions, at least two weeks old (#20)

**Decision.** Every package in `package.json` is pinned to an exact version: the newest stable release that had been out at least two weeks when it was added. `package-lock.json` is committed.

**Why.**
- **Safety:** a package release that's days old hasn't had time for a bad or malicious version to be noticed and pulled, so waiting two weeks avoids most supply-chain incidents.
- **Reproducibility:** exact pins and the lock file mean every install gets the same code.

**Note.** npm 10's peer resolver crashes on this set of packages, so `.npmrc` sets `legacy-peer-deps`. The peer requirements were checked by hand against the pins: all are met.

## WEB-5 pdf.js for PDFs, loaded only when one is opened; highlight the cited words through its text layer (#22)

**Decision.** The document viewer draws a PDF page with pdf.js (`pdfjs-dist`) at the cited page, with pdf.js's text layer over it. The cited quotes are found among that page's text items and highlighted. pdf.js and its worker are imported only when a PDF is opened, so they're a separate download (about 450 kB, plus the worker), not part of the first page load. Photos are shown as images. Word and Excel can't be drawn in a browser, so the viewer names the cited section or sheet, shows the quotes, and offers the file as a download.

**Why.**
- **Why pdf.js:** the browser's own PDF viewer can open at a page, but it can't highlight words, and it can't be given a file fetched with a token, other than as an object URL whose page fragment browsers handle inconsistently. pdf.js gives control of both.
- **Matching the quote:** it comes from Document Intelligence's text, and the PDF's text layer differs from that in spacing, case, dashes and table markup (" | " between cells). So both are flattened the same way, and a quote stitched from several table cells falls back to its longest cell of 12 characters or more (`quoteMatch.ts`).
- **What a scan gets:** a scanned PDF has no text layer, so nothing can be highlighted. The viewer says so, and the quotes are always listed under the page.
- **Only the trimmed CSS:** the text layer's CSS is a short copy of pdf.js's rules, not its whole 6,000-line viewer stylesheet.

**Checked in the browser.** The public liability certificate opened at page 1 with the four cited rows highlighted, and the phone photo of it opened as an image.

**Revisit if** Word and Excel citations need showing in place: they'd have to be converted to PDF at ingestion, or their cited passage shown as text.

## WEB-6 The gap matrix opens on the saved check, sorts gaps first, and becomes cards on narrow screens (#23)

**Decision.**
- **Which principal:** the screen lists the extracted principals by title, so Queensland Hydro, the main one, comes first. The chosen principal goes in the address (`/gaps?principal=...`), so it can be linked.
- **Opening and running:** it opens on that principal's latest saved check (GAP-12). "Run a new check" says roughly what it costs and how long it takes before starting, then shows progress from the API every 3 seconds (GAP-11).
- **The rows:** Missing, then Expired, Partial and Met, keeping the principal's order within each. A status filter narrows them. Each row has the requirement and any condition, the status (with "may not apply" when applicability is unclear), the reason, the pack problems it used (each opening its document), and the evidence chips, shared with the Ask screen.
- **The rest:** problems no requirement used are listed under "Outside the principal's requirements".
- **Narrow screens:** below 720 px, each row becomes a card.

**Why.**
- **Gaps first:** a reviewer is looking for what needs fixing.
- **The conditions:** "may not apply" keeps the heavy vehicle items honest without hiding them (GAP-3).
- **Cards:** a four-column table of long sentences isn't readable on a phone or in a narrow window.

## WEB-7 The expiries screen filters by days left in the browser; the check date is in the address (#37)

**Decision.**
- **Loading:** the screen loads the whole register once for a check date (100 items).
- **Filtering:** in the browser, by each item's `daysLeft`: Expired (below 0), and within 30, 60 or 90 days (0 to N, so today counts and expired items don't). Each filter shows its count.
- **The check date:** a date picker asks the API for the register at another date (EXP-6). The chosen date goes in the address (`?date=`), and "Back to the pack's check date" clears it.
- **The badge:** each row's badge is the API's status (Expired, Due soon within 60 days, Current), and the days left are written out ("19 days", "81 days ago").
- **Sources:** the source is the same evidence chip as on the other screens, with the quote the date was read from. Word and Excel are placed by sheet or section, not by a page number they don't have. Other documents recording the same date (EXP-5), such as a photo of the crane certificate, are listed as "Also in" links that open the document without a quote, because the quote was read from the main source.

**Why.**
- **Filtering locally:** switching filters is instant, and the counts come from the same list.
- **The date in the address:** a view such as "what lapses by 1 June 2027" can be shared.
- **No quote on the other sources:** putting the main source's quote under a photo would claim it was read there.

**Checked in the browser.** Signed in, with the real register: 6 expired and 3, 11 and 20 within 30, 60 and 90 days at 1 February 2027, and 31 expired at 1 June 2027. The crane certificate opened at page 1 with the due date highlighted, and a training matrix row opened at its sheet.

**Revisit if** a pack's register grows into thousands of items: filter in the API with `status` and `days` instead.
