# API decisions

Why the .NET API is built the way it is. Add a new entry rather than rewriting an old one; mark reversed ones **Replaced by …**. Model client choices are in [llm/DECISIONS.md](../../llm/DECISIONS.md).

## API-1 .NET for the API, Python for ingestion and evaluation (project plan)

Python has the best tooling for document parsing and evaluation. ASP.NET Core is a strong, typed choice for the service real users hit, and it shows both stacks.

## API-2 Minimal API, no controllers

A handful of endpoints doesn't need the ceremony. Revisit if it grows past a dozen.

## API-3 No HTTPS redirection in the app

In Azure, TLS ends at the platform's ingress (#30), so the app itself only ever sees plain HTTP.

## API-4 Tests start the real app in memory

`public partial class Program` lets `WebApplicationFactory` host it. Endpoint tests then go through real routing and middleware without a network, with search and the model swapped for fakes.

## API-5 Same search, same settings as Python

/ask runs the same hybrid query on the same index as `ingestion/search.py` (ING-18): BM25 plus the question's vector, 50 candidates a side, reciprocal rank fusion. Retrieval scores measured in Python then hold for the API.

## API-6 Models and search are registered lazily

Clients are created the first time an endpoint asks for one. /health and the tests don't need Azure, and a missing setting gives a clear error at the point of use instead of stopping the app.

## API-7 `.env` in Development only

Shared settings with Python locally (LLM-2). It isn't standard .NET practice (`appsettings.Development.json` is), but one file means the API can't quietly embed questions with a different model than the one that embedded the chunks: same vector size, wrong model, rubbish results. Values already set in the environment win. In Azure, settings come from the app's configuration, and no file is read.

## ASK-1 Search all revisions, and mark superseded passages (#14)

**Decision.** /ask searches every revision. Passages from a superseded revision are marked SUPERSEDED in the prompt, and the model is told to answer from the current revision unless the question asks about the older one. This settles ING-9.

**Why.** Filtering to current revisions never improved retrieval, at any depth (recall@k, hybrid, all 69 answerable questions):

| k | All revisions | Current only |
| --- | --- | --- |
| 5 | 0.90 | 0.87 |
| 8 | 0.94 | 0.94 |
| 10 | 0.96 | 0.96 |

It would also make questions about the old plan unanswerable (Q069), and a gap checker needs to see an old revision to report "you sent us a superseded plan". Marking it lets the model weigh it instead.

## ASK-2 The model reads 8 passages, not 5 (#14)

**Decision.** `AskOptions.DefaultPassages = 8`.

**Why.** Recall goes from 0.90 at 5 to 0.94 at 8 and 0.96 at 10. On the Gate 1 questions, 0.89 to 0.95, with every question getting at least some evidence. Eight passages is about 1,500 more input tokens than five, a fraction of a cent. Ten adds less, and every extra passage is something else that could distract the model.

**Revisit in** #28, once #36 scores answers: try 10, and check that more passages don't hurt answer quality.

## ASK-3 The model cites passage numbers and exact quotes; the server does the rest (#14)

**Decision.** The schema asks only for `{passage, quote}` per citation. The server maps the number to file, document number, revision, page, sheet and section, and checks the quote word for word (ignoring whitespace, case and dash style) against that passage. A quote that doesn't match is kept but marked `quoteVerified: false`.

**Why.** A model copying file names and page numbers can get them wrong. A passage number can't be invented, because it's checked against the list. Quote checking catches paraphrases and made-up evidence, which is the failure that matters most in a compliance tool. Keeping unverified quotes, flagged, lets the evaluation count them instead of hiding them. First Gate 1 run: no unverified quotes.

## ASK-4 "Not found in this pack." is decided by the model, stated by the server (#14)

**Decision.** The schema has `found`. When it's false, the server replaces the answer with exactly "Not found in this pack." and drops any citations. If search returns nothing, the model isn't called at all.

**Why.** The evaluation and the UI can rely on one exact phrase and a boolean. A model saying "I couldn't find that" in its own words would be hard to score. First Gate 1 run: all 3 unanswerable questions declined.

## ASK-5 Cite pages for PDFs and images, sections for Word, sheets for Excel (#14)

**Decision.** `page` is null for `.docx` and `.xlsx` citations. Those are cited by `section` and `sheet`.

**Why.** Document Intelligence returns a Word file as one page, so "page 1" would be true but useless. The section heading is what a reader would search for (eval/README.md). Excel's "page" is just the sheet's position.

## ASK-6 Check date in the prompt; "concise but complete" (#14)

**Decision.** The system prompt gives the check date (`PACKCHECK_CHECK_DATE`) and says to state whether each date that matters is current, expired or overdue at that date. Answers should include every fact the question needs, usually in one to four sentences.

**Why.** "Expired" depends on the day you ask (EV-2), and a model's own idea of "today" is wrong. The first prompt said "be brief: one to three sentences". On the Gate 1 run it gave a calibration due date without saying it was overdue (Q052), and named two open incidents without owners or due dates (Q062). With "concise but complete" and the date-status rule, both came back complete. Answers are a little wordier, which #36's scoring will weigh.

## ASK-7 The response includes what was retrieved and what it cost (#14, #36)

**Decision.** Alongside the answer and citations, /ask returns the retrieved passages (file, page, section, score) and usage (model, input, output and reasoning tokens, search and model time).

**Why.** The evaluation runner (#36) can then tell retrieval misses from answer mistakes, and report cost and speed per model (#27) from the same call. The UI can ignore them.

## ASK-8 400 for a bad question, 502 for an unusable model reply (#14)

**Decision.** An empty question, or one over 1,000 characters, is a 400 validation problem. A reply that isn't the JSON asked for is a 502 problem, not a made-up answer.

**Why.** A caller can tell its own mistake from the model's. With a strict schema, a 502 should be rare, and when it happens it should be visible.

## ASK-9 Prompt rules for complete answers, checked on questions they weren't tuned on (#15)

**Decision.** Four general rules were added to the system prompt:
- give a rule with its conditions (scope, timing, extra requirements, exceptions)
- give every value a passage lists for what's asked
- give each register entry with its details
- when something is expired or missing, say whether a renewal appears and whether it's still assigned

A rule against adding "extra details" was tried and dropped.

**Why.** Every Gate 1 failure after #14 was a correct answer missing a fact (docs/gate1.md). With the rules, Gate 1 went from 13 to 20 of 20, and the other 59 questions from 46 to 48. Those 59 are the honest check, because the rules were written while looking at Gate 1 failures (EV-15). The "extra details" rule made those 59 worse (44), by cutting a document date one question needed, so it went.

**Cost.** Answers are longer and Grok thinks a little more: about 25% more output tokens on the full set (86,559 against 69,713), and the median answer takes 10.7 s against 8.4 s.

## GAP-1 The gap checker is an API endpoint that reads the extracted requirements (#18)

**Decision.** `POST /gaps {document, ids?}` loads `data/cache/requirements/<document>.json` (written by the Python extractor, REQ-1) and checks each requirement against the pack. It returns the whole gap matrix in one response.

**Why.** The web app's gap matrix screen (#23) will call it, and it reuses /ask's search, passage headers, citation mapping and quote check. One synchronous request is the simplest thing that works locally: a whole document takes minutes, not hours.

**Considered.** A background job with progress polling: what the web app will want for a document that takes 8 minutes. That's left for #23, which knows what the screen needs.

**Revisit when** the app is deployed (#30). The requirements file isn't committed (REQ-4), so the deployed API will need it from blob storage or similar.

## GAP-2 Search with the requirement and its expected evidence, 10 passages (#18)

**Decision.** The search query is the requirement's text followed by the evidence it expects ("Supply a WorkCover certificate of currency. WorkCover workers compensation insurance certificate of currency"). The model reads the top 10 passages, against /ask's 8.

**Why.** A requirement is worded as an obligation, and the evidence list names the kinds of document that would show it. Both help search find the right file. Requirements are broader than most questions ("records of all training"), so a couple of extra passages give the model more of the pack to judge from, for about 600 more input tokens.

**Revisit** with Gate 2 (#25): requirements that need *every* document of a type (every SWMS signed, every certificate current) can't be judged from any top 10. Q065 showed the same for /ask.

## GAP-3 Whether a requirement applies is separate from its status (#18)

**Decision.** Each finding has `applies` ("yes", "no" or "unclear") as well as `status`. The status is still one of the four the issue names. "no" needs the passages to show the condition doesn't hold; when they don't settle it, it's "unclear".

**Why.** Many requirements are conditional: all 16 of Queensland Hydro's heavy vehicle items, for example. A fifth status, "Not applicable", would let the model hide a gap by guessing the supplier doesn't do something. Keeping applicability separate keeps the evidence finding honest, and the gap matrix can show "Missing, may not apply" for a person to decide. In the first runs the model said "unclear" for 8 or 9 Queensland Hydro items, all heavy vehicle ones, and never "no".

## GAP-4 Strict rules for a finding: whose name, signed, current, superseded (#18)

**Decision.** The prompt tells the model to:
- check the evidence itself, not just its title: whose name it's in, whether it's signed and dated, whether records are current, whether assigned people hold what's needed, and whether documents agree
- use "Expired" rather than "Partial" when an expiry is what fails the requirement
- not count a SUPERSEDED passage as evidence
- judge dates against the check date

The supplier's legal name comes from `PACKCHECK_SUPPLIER`.

**Why.** These are the planted defects (`eval/defects.csv`): a certificate in another company's name (D02), an unsigned policy (D13), expired certificates (D01), an old plan revision (the D18 decoy). In the first Queensland Hydro run, all three that apply to it were caught: D01 Expired, D02 Partial, D13 Partial.

## GAP-5 The principal's evidence list is examples, not a checklist (#18)

**Decision.** The prompt says any one kind of the expected evidence that shows the requirement is met is enough. "Partial" is for when the requirement itself asks for something the pack doesn't show.

**Why.** The first Queensland Hydro run marked only 8 of 52 Met. It wanted every "E.g." on the list: a consultancy contract as well as an in-house HSE coordinator, personnel files as well as a training register. With this rule, the second run had 14 Met. Each of the six changes from Partial to Met was one where the pack holds one of the listed examples. The planted defects were caught in both runs.

## GAP-6 Four requirements at a time, and one failure doesn't stop the run (#18)

**Decision.** Requirements are checked with `Parallel.ForEachAsync`, at most `PACKCHECK_GAP_CONCURRENCY` (default 4) at once, and results keep the requirements' order. A requirement whose check throws (a rate limit, an unusable reply) is returned with status `Error`, `applies` "unclear" and the error message, and the run carries on.

**Why.** grok-4.7's deployment allows 50,000 tokens a minute. Each check uses about 5,000 (3,000 in, 2,000 out, mostly reasoning), so four at a time runs at about 33,000 a minute (Queensland Hydro: 52 requirements in about 8 minutes). More would hit the limit. A whole matrix shouldn't be lost because one requirement out of 91 hit a rate limit.

**Cost.** About 2 US cents a requirement: about USD 1 for Queensland Hydro, and about USD 2.40 for MinRes's 91 (19 minutes). MinRes costs more per requirement because the model reasons longer over procedure detail: about 3,400 output tokens each, against 2,100.

## GAP-7 Superseded revisions are left out of the gap check's search (#25)

**Decision.** The gap checker asks search for 15 passages, drops any marked superseded, and gives the model the first 10 that are left. /ask still sees superseded passages, marked as such (ASK-1).

**Why.** In Gate 2's first run, a finding cited the superseded 2024 Safety Management Plan (the D18 decoy), despite the prompt saying superseded passages aren't evidence. An old revision can never show a requirement is met today, so the model shouldn't see it at all. /ask is different, because a question can be about the old revision. After the change, D18 was left alone.

## GAP-8 Judge what records show, not just that they exist (#25)

**Decision.** The prompt says a requirement isn't met in full when the passages show:
- entries expired for people or plant still in use
- actions open past their due date
- records that stop well before the check date
- a review date that has passed
- a missing sign-off
- a document the pack refers to that isn't in it

**Why.** In Gate 2's first run, "keep records of training" was Met because the training matrix exists, although it shows two assigned workers with expired competencies. With this rule, the next run caught three more defects: D06 and D16 (the expired competencies) and D10 (pre-starts stopping three months early). The number of findings that aren't Met stayed at 38.

**Caution.** The rule was written knowing the planted defects. It's ordinary compliance practice, but the clean-pack run (docs/gate2.md, Phase 3 point 4) is the honest check that it doesn't invent problems.

## GAP-9 Problems found in the pack are offered to every requirement; the rest are "outside the requirements" (#40)

**Decision.** `POST /gaps` loads the audit's findings (`data/cache/audit/findings.json`: the document audit, missing references, SWMS-to-procedure contradictions, and expired items from the expiry register) and lists them all under "Known problems in the pack" in every requirement's prompt. The model takes any that bear on the requirement into account and lists their ids in `pack_findings`. The report lists each pack finding with the requirements that used it. A finding no requirement used is marked `outsideRequirements`. Without an audit file the gap check runs as before.

**Why.** The audit finds problems once per pack (AUD-1), but the gap matrix is organised by the principal's requirements. Letting the model decide which problems bear on which requirement is more precise than matching categories: "Training and competency" covers six Queensland Hydro requirements, and an expired isolation ticket bears on only some. All the findings fit in every prompt (about 20 short lines, about 1,500 tokens). Listing the unused ones separately is what #40 asks for: a reviewer sees what no requirement covers, such as the emergency procedure past its review date (D14).

**Cost.** About 70,000 more input tokens for Queensland Hydro: about USD 0.15 a run.

## GAP-10 Search once for the requirement and once for each kind of evidence it expects (#40)

**Decision.** Each requirement gets one search for its text and evidence together, as before (GAP-2), plus one for each of up to three expected kinds of evidence on its own. The results are taken in turn (the first of each search, then the second of each, and so on) without repeats, superseded revisions are dropped, and the model reads the first 10.

**Why.** A single query is pulled towards the requirement's wording. In Gate 2, "show mobile plant operators are competent" never retrieved Dan Esposito's scanned licence, so the checker said no licence was in the pack (the D08 false positive). A search for one kind of evidence ("High risk work licence") finds that document directly. Taking results in turn keeps each search's best passages, so no one search crowds out the others.

**Cost.** Up to four searches a requirement instead of one: a little embedding cost, and a second or two of latency. The model still reads 10 passages.

## AUTH-1 Entra ID bearer tokens with the access_as_user scope, checked by ASP.NET's JWT handler (#20)

**Decision.**
- **What's required:** with `ENTRA_TENANT_ID` and `ENTRA_API_CLIENT_ID` set, `/ask`, `/gaps` and `/expiries` require a bearer token that is from that tenant (v2 issuer), for this API (audience the client ID or `api://<client id>`), and carries the `access_as_user` scope (`scp`). `/health` stays open.
- **Signing keys:** they come from Entra's published metadata.
- **The registrations:** "PackCheck API" exposes the scope and asks for v2 tokens. "PackCheck Web", a single-page app with no secret, signs users in.

**Why.**
- **The handler:** the built-in JWT bearer handler is all that's needed to check a token, and Microsoft.Identity.Web adds more than a few lines save.
- **The scope check:** it means a token Entra issued to the same user for some other API is refused.
- **Tenant only:** single-tenant registrations mean only accounts in this tenant can sign in.

**Tested.** `AuthTests` sign tokens with a test key:
- no token: 401
- the right scope: 200
- a wrong or missing scope: 403
- another API's audience, or expired: 401
- `/health`: open

Against the real registration: the Azure CLI's token is accepted, and a token for Azure Resource Manager is refused.

## AUTH-2 No registration means an open API, in Development only (#20)

**Decision.** Without the Entra settings, the API runs with every endpoint open, but only when `ASPNETCORE_ENVIRONMENT` is Development. In any other environment it refuses to start, naming the missing settings.

**Why.** Tests and a fresh clone shouldn't need an Entra tenant to run. A deployed API, though, must never end up open because a setting was missed. Failing at startup makes that impossible rather than unlikely.

## AUTH-3 Scripts get tokens from the Azure CLI, which the API pre-authorises (#20)

**Decision.** The API's registration pre-authorises the Azure CLI's well-known client (04b07795-8ddb-461a-bbee-02f9e1bf7b46) for `access_as_user`. `eval/run_qa.py` and `eval/gate2.py` get a token with `az account get-access-token --scope api://<client id>/access_as_user`, using whoever is signed in with `az login`, and send it as a bearer token. A curl call can do the same.

**Why.** The evaluation scripts call the API, and they must keep working once it requires sign-in. Everything else local already runs on `az login` (INF-2), so no new secret or service account is needed. The scripts call the `az` command directly, because azure-identity's `AzureCliCredential` turns a named scope into `.../.default`, which this API doesn't expose.

## AUTH-4 Microsoft.Bcl.Cryptography pinned to a patched version

**Decision.** The API references `Microsoft.Bcl.Cryptography` 11.0.1 directly, although no code here uses it.

**Why.** `JwtBearer` 11.0.0 brings in 10.0.2 through `Microsoft.IdentityModel.Tokens`, and that version has a high-severity advisory (GHSA-jhxf-6qff-p2jg). NuGet's audit reports it as a warning and the build treats warnings as errors, so every restore failed once the advisory was published. The pin fixes the package and keeps the audit on. The test project gets the pin through its reference to the API. `dotnet list package --vulnerable --include-transitive` reports nothing in either project.

**When to revisit.** Remove the pin once `JwtBearer` brings in a patched version itself.

## DOC-1 The API serves the pack's own files, from data/synthetic locally (#22)

**Decision.** `GET /documents` lists the pack's document names, and `GET /documents/{name}` returns one file, for the web app's document viewer. Locally the files come from `data/synthetic/` (`PACKCHECK_PACK_DIR` to change it). Both need sign-in.

**Why.** A citation names a file and a page, so the viewer needs the file. Serving it through the API keeps it behind the same sign-in as everything else. The pack is committed and fictional, so reading it straight from the repo is the simplest source locally.

**Revisit when** the app is deployed (#30): the pack is already in blob storage (ING-6), so the deployed API should read it from there with its managed identity.

## DOC-2 A document is found by looking its name up in the folder's listing, never by joining it onto a path (#22)

**Decision.** The requested name must exactly match (same case) one of the file names in the pack folder, leaving out hidden files and the folder's README. Only then is the file read.

**Why.** A name from the URL joined onto a folder path is the classic way to read files outside it ("../.env"). Matching against the listing makes that impossible, not just unlikely: anything not in the list is a 404. Tests cover `..%2F` to a file next to the pack folder, the README, a hidden file, and a wrong-case name.

## DOC-3 Files are sent as attachments; the web app fetches them with the token and shows them itself (#22)

**Decision.** The file is returned with its content type, its name as an attachment, and range support. The web app fetches it with the bearer token, turns it into a local object URL, and draws it: PDFs with pdf.js, photos as images, Word and Excel offered as a download (WEB-5).

**Why.** A plain link or `<iframe src>` can't carry the bearer token, so the browser couldn't open the file directly from the API. Fetching it first keeps sign-in on everything. Drawing PDFs with pdf.js, rather than the browser's own PDF viewer, is what makes opening at a page and highlighting the cited words possible.

## GAP-11 Gap checks run in the background; the screen polls for progress (#23)

**Decision.**
- **Starting and following a run:** `POST /gaps/runs {document}` starts a check and returns 202 straight away with a run (id, status, done, total). `GET /gaps/runs/{id}` reports how far it has got: done and total requirements, then finished or failed with the error.
- **One at a time:** only one run per document, and starting another joins the running one.
- **On finishing:** the report is saved as that document's latest (GAP-12).
- **Kept as before:** `POST /gaps`, which waits for the whole report, stays for the eval scripts.

**Why.** A whole document takes 8 to 20 minutes, longer than a web request should wait. GAP-1 left this for #23, which knows what the screen needs: progress, and freedom to leave the page and come back. Joining a running check stops two clicks paying twice.

**Trade-off.** Runs are held in memory, so restarting the API forgets one in flight, though finished reports stay on disk. A queue or durable job store is for when the API runs in Azure (#30).

## GAP-12 The latest report per principal is saved; the screen opens on it (#23)

**Decision.**
- **Saving:** a finished background check is written to `data/cache/gaps/<document>.json` (`PACKCHECK_GAP_REPORTS_DIR`), first to a temporary file and then moved into place, so there's never a half-written report.
- **Reading:** `GET /gaps/reports/{document}` returns it.
- **The list of principals:** `GET /principals` lists the extracted principal documents, each with its requirement count and its latest check's time and summary.
- **Timestamp:** reports now record `checkedAt`. Ones saved before this have none, and ones saved before the audit have no pack findings; both still load.

**Why.** A check costs USD 1 to 2.50, so opening the screen mustn't run one. Showing the last saved check is free, and running a new one is a deliberate click, which asks first. Listing the extracted principals is how the screen offers a choice: the user chose picking an extracted principal over uploading one for #23. Uploading a new principal's PDF would need extraction in the API (REQ-1's "revisit").

## PDF-1 PDFsharp and MigraDoc 6.2.4, the last MIT release; the crypto dependency pinned to a patched version (#24)

**Decision.** The PDF export uses PDFsharp with its MigraDoc layout layer, pinned at exactly 6.2.4. The test project pins `System.Security.Cryptography.Pkcs` 11.0.0.

**Why.**
- **Licence.** The user chose an MIT library over QuestPDF, whose Community licence is free only below USD 1M a year in revenue.
- **The version.** PDFsharp changed to AGPL-3.0 from 6.5.0 (October 2026), and the AGPL would require PackCheck's own source to be published under the AGPL when it's offered as a service. 6.2.4 (January 2026) is the last MIT version, so **don't upgrade it**: the project file says so beside the reference.
- **The crypto pin.** 6.2.4 brings in `System.Security.Cryptography.Pkcs` 8.0.1, which has two denial-of-service advisories (CVE-2026-84008, CVE-2026-70162). The API's web framework supplies a patched copy, but the test project doesn't, so that's where the pin goes. `dotnet list package --vulnerable` reports nothing in either project.

**Revisit if** a fix PackCheck needs only exists in PDFsharp 6.5 or later. Then it's AGPL, another MIT library, or QuestPDF.

## PDF-2 Liberation Sans is embedded in the API for the PDF (#24)

**Decision.** `Fonts/` holds Liberation Sans regular and bold (from the official 2.1.5 release, SIL Open Font License 1.1, licence included) as embedded resources. A font resolver gives them to PDFsharp, which embeds a subset of each in every PDF.

**Why.** PDFsharp needs the font files themselves to measure and draw text, and doesn't find system fonts on every platform (Linux in Azure, for one). Embedding a known font makes the PDF look the same wherever it's made and opened. Liberation Sans is openly licensed and metric-compatible with Arial.

## PDF-3 Exports are made by the API from the saved report; the CSV is safe to open in a spreadsheet (#24)

**Decision.** `GET /gaps/reports/{document}/export.csv` and `/export.pdf` build the file from the latest saved report (GAP-12).

The **CSV** has:
- one row per requirement (gaps first, as on screen), then one per pack problem outside the principal's requirements
- standard (RFC 4180) quoting, and a UTF-8 byte order mark so Excel reads it as UTF-8
- any cell starting with `=`, `+`, `-`, `@` or a tab prefixed with `'`

The **PDF** is A4 landscape, with:
- the supplier, the principal, the check date and when it was checked
- coloured summary counts
- the matrix, its header repeated on each page
- the problems outside the requirements
- page numbers, and "A person still signs it off" on every page

**Why.**
- **Made from the saved report:** the export always matches what the screen showed, costs nothing, and can be downloaded again later.
- **Formula defusing:** a reason or requirement that begins with "=" would be run as a formula when the CSV is opened in a spreadsheet, a known injection route.
- **Landscape:** the five-column table needs it to fit. The size is set directly, because setting the orientation after choosing A4 still drew portrait pages.
- **Word and Excel locations:** Word and Excel findings are placed by section or sheet, not a page number they don't really have (ASK-5).

**Checked.** The saved Queensland Hydro report exported as a 7-page landscape PDF and a CSV through the signed-in API, and both download from the gap matrix screen.
