# Requirement extraction decisions

Why requirement extraction works the way it does. Each entry says what was decided, why, what else was considered, and when to revisit it. Add a new entry rather than rewriting an old one. If a decision is reversed, mark the old one **Replaced by REQ-n**.

## REQ-1 A Python step run once per principal document, not part of the API yet (#16)

**Decision.** Extraction is a command (`uv run python -m requirements`) that writes a JSON file. The gap checker (#18) reads that file. The README's planned architecture had extraction in the .NET API.

**Why.** A principal's requirements change rarely: Queensland Hydro's guide is valid for a year. So extraction is closer to ingestion (done once, then reused) than to /ask (done on every request). Doing it in Python reuses the Document Intelligence parsing and cache from ingestion, and the hand-check (#17) is scored in Python. The API would need its own Document Intelligence client and cache to do the same.

**Considered.** An API endpoint that accepts a principal's PDF. That's what a product needs, so a supplier can check against any principal, but the demo checks against two fixed documents.

**Revisit when** the web app needs to let someone upload a new principal document. The prompt, schema and checks here would move to .NET mostly unchanged.

## REQ-2 The two principal documents: Queensland Hydro's prequal guide and one MinRes procedure (#16)

**Decision.** `PRINCIPALS` in `extract.py` names two sources from `data/public/sources.yaml`:

- `qh-hs-gui-001`, Queensland Hydro's Contractor Health and Safety Prequalification guide (13 pages). The main one: it's what the supplier is applying under (docs/supplier-profile.md).
- `minres-isolation`, the MinRes Isolation and Tagging Procedure (35 pages).

**Why.** MinRes's "health and safety requirements" page is only a list of links to its procedures, with no requirements of its own. The user chose one procedure over all six that were downloaded. Isolation ties to a planted defect (D07, the hydraulic isolation SWMS), it's a long procedure rather than a questionnaire (a different test for the extractor), and the hand-check (#17) stays a manageable size.

**Considered.** The index page itself (about 16 items like "follow the Isolation and Tagging Procedure": too thin to test anything). All six MinRes procedures (about 110 pages, mostly written for MinRes's own workers, and likely 150-plus items to hand-check).

**Revisit if** Gate 2 (#25) needs more MinRes coverage. Any other source in `sources.yaml` can already be extracted by id.

## REQ-3 Read three pages at a time, with the page either side as context (#16)

**Decision.** Each model call reads three TARGET pages, plus the page before and the page after marked CONTEXT. Calls run four at a time.

**Why.** The whole Queensland Hydro guide would fit in one call. But a long list of items in one reply is where models start skipping items, and the MinRes procedure is nearly three times as long. Questionnaire rows and procedure steps often run across a page break, so each call also sees the neighbouring pages.

**Cost.** Grok reasons a lot on this task: output tokens are about four times the input. About 60,000 to 70,000 output tokens for the 13-page guide (about USD 0.40), and 231,000 for the 35-page MinRes procedure (about USD 1.50), at about USD 2 / 6 per million in / out. A MinRes window takes 4 to 6 minutes. A result is kept and not redone unless you pass `--force`.

**Revisit if** recall (#17) shows items lost at page breaks, or a different model (#27) handles a whole document well in one call.

## REQ-4 The output isn't committed (#16)

**Decision.** Results go to `data/cache/requirements/<id>.json`, which is gitignored.

**Why.** Each requirement carries a verbatim quote from a copyrighted document, and 50-odd quotes is a substantial extract. The rule is that third-party copyrighted documents are never committed (CLAUDE.md). Anyone with the repo can rebuild the file with two commands (fetch, then extract).

**Follow-on for #17.** The hand-checked list in `eval/requirements/` should be in our own words, with page references and no long quotes, so it can be committed.

## REQ-5 An item belongs to the page where it starts (#16)

**Decision.** The prompt tells the model to take only items that start on a target page: leave out one that starts on the context page before, and finish one that runs onto the context page after. The code backs this up. If an item's quote is found on the page before the targets, it's dropped as the previous call's.

**Why.** The first run, with only a page-before context, took two questionnaire rows twice: once from the call where they started and once from the call where they ended (QH 55 items, two of them duplicates). With this rule, the next runs had no duplicates, and the code had none to drop.

**Considered.** Fuzzy de-duplication by text similarity after the fact. The duplicates were worded differently enough (one had the e.g. text, one didn't) that a threshold would either miss them or merge real neighbours.

## REQ-6 Check every quote; take the page from where the quote is found (#16)

**Decision.** Every item must carry a short verbatim quote. The code looks for it in the window's pages, ignoring case, whitespace and dash style (the same check as the pack's OCR check), and across a page break if needed. The item's page is where the quote was found, not what the model said. An item whose quote can't be found is kept, marked `quote_verified: false`, and counted in the summary.

**Why.** The gap matrix cites the principal's page for each requirement, so the page must be right. Models misnumber pages; a quote can be checked. The item is kept, not dropped, because an unverified quote usually means the model tidied the wording or the table's text order differs, not that the requirement is invented. A person can check the few flagged ones.

**Seen.** Prompt v4: 3 of 52 unverified for Queensland Hydro (including QH-031, a question split across the page 6/7 break inside a table) and 1 of 91 for MinRes.

## REQ-7 Categories are the defect areas, plus the areas a principal asks about (#16)

**Decision.** `category` is one of a fixed list (`CATEGORIES`): every `area` in `eval/defects.csv`, plus Permits to work, Consultation, Fitness for work, Environment, Heavy vehicles and transport, Past performance, and Other. A test checks every defect area is in the list.

**Why.** The gap checker and Gate 2 (#25) need to line up a requirement with the planted defects for the same area. A fixed list (an enum in the strict schema) also stops the model inventing near-duplicates ("Training", "Training & competency").

## REQ-8 One item per question; examples are evidence; conditions only from the item itself (#16)

**Decision.** Three rules the first runs showed were needed:

- A questionnaire question is one requirement. Its "E.g." examples go in the item's `evidence` list, not into items of their own. Split a question only when it asks for separate things (have a system, and train drivers in it).
- `condition` holds only what the item itself says ("where applicable", "if you provide mobile plant operators", a category named in the same row). Conditions stated elsewhere, such as which contractor category answers which section, are not copied onto each item.
- `section` records the heading each item is under, so document-wide scope can be applied once, by section.

**Why.**

- **Run 2** split "procedure" and "examples of completed forms" into separate items, because my first prompt told it to. That gave 58 items, including six that were only evidence examples.
- **Run 1** applied Queensland Hydro's contractor categories to some items and not others: "Category 2 contractors" on one question, nothing on the next.
- **Run 3**, with these rules: 52 items, one per question, and conditions only where the question states one.

**Note for #18.** In Queensland Hydro's guide, Category 2 contractors (field work, which is our supplier) answer every section, and Category 3 answer Section 1 only. So every QH item applies to the pack, with any `condition` still to be judged.

## REQ-9 A procedure gives what the supplier must have, not each step of the work (#16)

**Decision.** The prompt says an item is something the supplier's documents could show: its procedures, records, training, equipment and commitments. A procedure's step-by-step method becomes one item (the supplier's own procedure, or its commitment to follow the principal's, with the main things the steps require named in the text). Training or authorisation, equipment, and records the steps call for are items of their own.

**Why.** Prompt v3 worked well on the Queensland Hydro questionnaire, but gave 315 items for the 35-page MinRes isolation procedure (about USD 1.80, 296,000 output tokens). Almost all were steps done on the day, like "complete all fields on the tag" or "retain the key to the lockbox". No supplier pack can show those, and 315 items can't be hand-checked (#17). The gap checker needs items it can tick from documents.

**Result (prompt v4).** MinRes went from 315 items to 91 (about USD 1.50, 231,000 output tokens); Queensland Hydro stayed at 52. About two thirds of the MinRes items are now the kind wanted: the supplier's isolation procedure and what it must cover, training and assessments by role (Lock Holder, Group Isolation Officer, Electrical Isolator), the locks and tags it must supply, and records to keep. The rest are still rules for the day ("destroy used tags by tearing them in half", "never use a Commissioning Tag as an Isolation Tag"). The gap checker can only treat those as covered by a commitment to follow MinRes's procedure.

**Considered.** Keeping the steps and grouping them under parent items: more faithful, but twice the schema and the same hand-check problem. Leaving MinRes out: #16 asks for both documents. Another prompt round to fold the remaining day rules in: about USD 1.50 and 20 minutes a try. The hand-made list in #17 is the better guide to how fine-grained the items should be, so that's left until then.

**Revisit in #17.** Settle the right level of detail for a procedure against the hand-made list, then measure recall at that level.
