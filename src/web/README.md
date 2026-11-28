# Web app

The React front end (#20): sign in with Entra ID, then the screens for the pack, questions, the gap matrix, expiries and results. Built so far:
- **The frame and sign-in** (#20).
- **Pack:** the expiry summary from the API.
- **Ask (#21):** a question box; the answer; one citation chip per document and page (or sheet or section), which opens to show the quotes and flags any not found word for word; and a plain "Not found in this pack." state.

- **Document viewer (#22):** an open citation chip has "Open the document at page N", which slides in the viewer. PDFs open at the cited page with the cited words highlighted (pdf.js); photos show as images; Word and Excel name the cited section or sheet and offer a download (WEB-5). Escape, Close or a click outside closes it.

- **Gap matrix (#23):** choose a principal (Queensland Hydro or MinRes); the screen opens on its latest saved check. A status filter narrows the rows, gaps come first, and each row shows the requirement, status, reason, the pack problems it used, and the evidence chips. Problems no requirement covers are listed separately. "Run a new check" runs one in the background with live progress (WEB-6). **Download CSV** and **Download PDF** export the shown report (#24): the app fetches the file with the token and hands it to the browser as a download.

- **Expiries (#37):** the expiry register (#19) as a table: item, holder (the company, a worker or a piece of plant), expiry or due date, days left, and the source as an evidence chip that opens the document at the page or sheet. Filters show what has expired and what falls due within 30, 60 or 90 days. A date picker changes the check date, and the date goes in the address (`/expiries?date=2027-06-01`) so the view can be linked (WEB-7).

The other screen arrives with its issue: Results (#29).

Why it's built this way: [DECISIONS.md](DECISIONS.md). Sign-in on the API side: [src/api/DECISIONS.md](../api/DECISIONS.md) (AUTH-1 to AUTH-3).

## Running it

Start the API first (it listens on 5080):

```bash
dotnet run --project src/api/PackCheck.Api
```

Then the web app (on http://localhost:5173):

```bash
cd src/web
```

```bash
npm install
```

```bash
npm run dev
```

The dev server sends `/api/*` to the API, so the browser only ever talks to one address (WEB-3).

Other commands, from `src/web`:

```bash
npm test
```

```bash
npm run build
```

`npm test` runs the tests (Vitest, with jsdom as the browser). `npm run build` type-checks and builds to `dist/`.

## Sign-in

It needs two Entra app registrations in your tenant, created for #20:

| Registration | What it is | Settings in `.env` |
| --- | --- | --- |
| **PackCheck API** | The API. It exposes one scope, `api://<its client id>/access_as_user`, and asks for v2 tokens. It pre-authorises PackCheck Web and the Azure CLI, so there's no consent prompt and the eval scripts can get tokens. | `ENTRA_TENANT_ID`, `ENTRA_API_CLIENT_ID` (read by the API), and `VITE_ENTRA_TENANT_ID`, `VITE_ENTRA_API_CLIENT_ID` (read by the web app) |
| **PackCheck Web** | A single-page app. Its only redirect is `http://localhost:5173`, and it has no secret. | `VITE_ENTRA_WEB_CLIENT_ID` |

Only accounts in your tenant can sign in. The IDs aren't secrets: they're visible in every sign-in request.

The web app uses MSAL (Microsoft's sign-in library). It sends you to Microsoft's sign-in page, which uses the authorisation code flow with PKCE. It then gets an access token for the API's scope, and sends it as a bearer token on every API call (`src/api.ts`). Tokens are kept in session storage, so closing the tab signs you out.

**Checked end to end (2026-11-27):** signed in with an account in the tenant, and the Pack screen loaded the expiry summary from the API, which accepted the token (and returns 401 without one).

**Without the settings,** the app runs with sign-in off and says so in the header ("Sign-in off (local)"). That only works against an API that also has sign-in off, which it allows only in Development (AUTH-2).

## Layout

| Path | Contents |
| --- | --- |
| `src/main.tsx` | Starts MSAL (finishing a sign-in redirect if this page load is one), then renders the app |
| `src/config.ts` | Reads the sign-in settings and the API address from `.env` (WEB-2) |
| `src/auth.ts` | MSAL setup, and getting an API token |
| `src/api.ts` | `apiFetch`: calls the API with the token and turns error replies into `ApiError` |
| `src/App.tsx`, `src/Layout.tsx` | Routes, navigation, and the sign-in gate |
| `src/viewer/` | The document viewer (#22): `DocumentViewer.tsx`, `PdfPage.tsx` (pdf.js, loaded only when a PDF opens) and `quoteMatch.ts` (finding the cited words in a page's text) |
| `src/citations.tsx` | Citation types, grouping and the chip, shared by Ask, the gap matrix and Expiries |
| `src/pages/` | One file per screen. |

## Packages

Versions are pinned exactly (WEB-4). `.npmrc` sets `legacy-peer-deps`, because npm 10's peer resolver crashes on this set of packages ("Cannot read properties of null (reading 'edgesOut')"). The peers were checked by hand instead: every package's peer requirements are met by the pinned versions.

jsdom 31 asks for Node 22.22.2 or later. Node 22.22.0 works for the tests but prints a warning on install.
