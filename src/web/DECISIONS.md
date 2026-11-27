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
