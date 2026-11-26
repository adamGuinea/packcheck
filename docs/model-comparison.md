# Model comparison: first pass (Grok models, 2026-11-26)

OpenAI models are still blocked (#39), and grok-4.7 reasons a lot, which makes it slow and the biggest cost. So three cheaper Grok models available on the same Foundry resource were tried against grok-4.7, on the same test set and the same prompts. This is a first pass for #27, not the full comparison: one run each, and all from one provider.

## The short answer

- **/ask: keep grok-4.7.** Every cheaper model got far fewer answers right: 44 to 53 of 79, against 68. That gap is much bigger than the ±2 between runs. At about 1 US cent a question, grok-4.7 is cheap enough for a demo.
- **Extraction: keep grok-4.7.** On the Queensland Hydro guide grok-4-1-fast-reasoning was close (94% recall against 98%, for about 2 cents instead of 40). On the 35-page MinRes procedure it found 66% against 85% (#17), so the saving isn't worth it.
- **The non-reasoning models aren't good enough for either job.** They're very fast, but they get facts wrong, and one answered a question the pack can't answer.

## Prices (Azure retail price list, global deployments)

| Deployment | In / out, USD per million tokens | Reasoning | Retires |
| --- | --- | --- | --- |
| `grok-4.7` (in use) | 2.00 / 6.00 | yes, billed as output | 2027-10-05 |
| `grok-4-1-fast-reasoning` | 0.20 / 0.50 | yes | no date (generally available) |
| `grok-4-1-fast-non-reasoning` | 0.20 / 0.50 | no | no date (generally available) |
| `grok-4-20-non-reasoning` | 1.25 / 2.50 | no | 2027-04-06 (preview) |

Prices are from `prices.azure.com` (meters "Grok 4.7", "Grok 4.1", "Grok 4.2"), not third-party trackers, which disagreed with each other.

## /ask on all 79 questions

Same prompt (tuned on grok-4.7, ASK-9), hybrid search, 8 passages, check date 1 February 2027. **grok-4.7 judged every run**, so for the new models the judge isn't marking its own answers (EV-12).

| Answering model | Passed (79) | Gate 1 (20) | Incorrect | Unanswerable answered | Unverified quotes | Median time | Cost per 79 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `grok-4.7` | **68** | **20** | n/a | 0 | 1 | 10.7 s | about USD 0.95 |
| `grok-4-1-fast-reasoning` | 53 | 14 | 4 | 0 | 23 | 6.3 s | about USD 0.08 |
| `grok-4-20-non-reasoning` | 49 | 14 | 12 | **1** | 29 | 2.4 s | about USD 0.28 |
| `grok-4-1-fast-non-reasoning` | 44 | 12 | 9 | 0 | 33 | 3.5 s | about USD 0.05 |

The grok-4.7 row is run 4 in [gate1.md](gate1.md) (unsaved); the others are saved in `eval/results/` (`2026-11-26-fc85604-*all*.json`). The fast non-reasoning run hit the rate limit on 6 questions, which were rerun with `--workers 2` and are included above.

**What goes wrong with the cheaper models:**
- **More partial answers.** They give the headline fact and drop the conditions, which was grok-4.7's problem before ASK-9.
- **More wrong facts** for the non-reasoning ones.
- **Many more quotes that aren't word for word** (23 to 33, against 1). Their citations point to the right file nearly as often, but they paraphrase the quote.

**Caveat.** The prompt was tuned on grok-4.7, so a cheaper model might close some of the gap with its own tuning. A gap of 15 to 24 questions is unlikely to close completely.

## Extraction on the Queensland Hydro guide (13 pages)

Same prompt (v4). Compared with grok-4.7's 52 items by text similarity, which is rough: #17's hand-made list is the real measure.

| Model | Items | Like grok-4.7's | Missing vs grok-4.7 | Not in grok-4.7's | Taken from the page before (dropped by the code) | Output tokens | Cost | Time |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `grok-4.7` | 52 | n/a | n/a | n/a | 0 | 61,000 | about USD 0.40 | about 5 min |
| `grok-4-1-fast-reasoning` | 48 | 48 | 4 | 0 | 0 | 30,000 | about USD 0.02 | about 1.5 min |
| `grok-4-20-non-reasoning` | 64 | about 56 | 7 | 8 | 13 | 6,700 | about USD 0.04 | under 1 min |
| `grok-4-1-fast-non-reasoning` | 54 | about 49 | 9 | 5 | 13 | 5,700 | under 1 cent | under 1 min |

- **grok-4-1-fast-reasoning** followed every rule. It left out QH-003 (Category 1 contractors only, which isn't our supplier), and folded three "train drivers in ..." items into the heavy vehicle system items they belong to.
- **The non-reasoning models** both ignored the page-ownership rule (the code's check caught all 13 repeats each, which is what REQ-5's check is for). They also produced items that aren't requirements: "Complete Section 1 only", or a questionnaire question copied as is. And they repeated heavy vehicle items in different words.

**Recall against the hand-made lists (#17).** On Queensland Hydro: grok-4.7 98%, both 4.1 Fast models 94%, 4.20 86%. On MinRes, grok-4-1-fast-reasoning found 66% against grok-4.7's 85% (27 against 35 of 41), for about USD 0.05 instead of 1.50. So the cheap model holds up on a questionnaire but not on a long procedure, and **extraction stays on grok-4.7**.

The section below was written before that test: MinRes wasn't rerun with the cheaper models. It costs about USD 1.50 with grok-4.7, so a cheaper model would matter most there. It's the next thing to try if extraction moves.

## Rate limits

Each new deployment is capped at 50,000 tokens a minute (the quota per model on this subscription). With four questions at a time, the fast models answered quickly enough to hit it. `eval/run_qa.py --workers 2` keeps under it. grok-4.7 is slow enough that four at a time is fine.

## What's deployed

The three new deployments cost nothing while idle (pay per token). They're recorded in `infra/demo.bicepparam` alongside grok-4.7 and the Cohere embeddings.

## Still to do for #27

- Different providers, not just Grok: Claude through Foundry, and GPT once #39 is fixed.
- Several runs per model (#26), so the spread is known.
- A judge that's neither of the models being compared.
- Gap-checker accuracy (#18, #25) as well as /ask.
