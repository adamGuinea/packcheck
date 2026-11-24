# How PackCheck works

A plain-English tour of the whole app: what each part does, why it's there, and the jargon you'll see in the code and issues. Start here if you're new to the project or to RAG.

For where the build is up to right now, see [STATUS.md](STATUS.md).

## The problem in one paragraph

A supplier (our fictional Isaac Valley Hydraulics) has to prove to a principal contractor (a mine operator) that it's compliant: safety plans, SWMS, licences, insurance, training. The principal publishes prequalification requirements. Someone at the supplier then digs through 40-odd scattered files to show each requirement is met. PackCheck does that digging. It reads the pack, checks it against the requirements, and says Met / Partial / Missing / Expired for each one, citing the document and page. A person still signs it off.

## What "RAG" means here

**RAG = retrieval-augmented generation.** A language model (like GPT or Claude) doesn't know what's in our documents. You also can't paste all 40 documents into every question: it's slow, costly, and models get worse at finding things in very long inputs. So instead:

1. **Retrieve.** Search the pack for the handful of passages most likely to hold the answer.
2. **Augment.** Put only those passages into the prompt.
3. **Generate.** Ask the model to answer *only* from those passages and cite which one it used.

If retrieval doesn't find the right passage, the model can't answer correctly, however good it is. That's why so much of the work so far is about retrieval, and why it's measured on its own (recall@5, below).

## The pipeline

```mermaid
flowchart LR
    A[Supplier pack<br/>PDF, Word, Excel,<br/>scans, photos] -->|upload| B[Blob storage]
    B -->|parse| C[Document Intelligence<br/>text, headings, tables, OCR]
    C -->|chunk| D[Chunks with metadata<br/>file, page, section, dates]
    D -->|index| E[AI Search index]
    Q[Question] --> F[API: /ask]
    E -->|top 5 chunks| F
    F -->|chunks + question| G[Language model]
    G -->|answer + citations| F
```

| Step | What it does | Code | Status |
| --- | --- | --- | --- |
| **Upload** | Copies the pack files to Azure blob storage. | `ingestion/upload.py` | Done (#10) |
| **Parse** | Azure AI Document Intelligence reads each file and returns its text as Markdown, keeping headings, tables and page numbers. It OCRs scans and phone photos. | `ingestion/parse.py` | Done (#10) |
| **Chunk** | Splits each document into passages of up to 2,000 characters (about 300 words), never across a page, so every chunk can cite one page. Each chunk carries its file, document number, revision, page, section and dates. | `ingestion/chunk.py` | Done (#11) |
| **Index** | Loads the chunks into Azure AI Search so they can be searched. | `ingestion/index.py` | Keyword half done (#12) |
| **Search** | Finds the top 5 chunks for a question. | `ingestion/search.py` | Keyword half done (#12) |
| **Model client** | One interface for calling any chat or embedding model, so models can be swapped by config. | not yet | #13 |
| **Ask** | The API endpoint: search, prompt the model, return the answer with citations. | not yet | #14 |
| **Evaluate** | Scores every change against a fixed test set of 79 questions and 19 planted defects. | `eval/` | Retrieval scoring done; answer scoring is #36 |

Phase 2 builds the gap checker on top of the same search: extract the principal's requirements (#16), then for each requirement retrieve the evidence and judge Met / Partial / Missing / Expired (#18).

## Three ways to search, and why we'll probably use two

This is where "semantic ranker" comes in. Azure AI Search can find passages in three ways, which can be stacked.

### 1. Keyword search (BM25) — working now

Matches the words in the question against the words in each chunk. Rare words count for more than common ones, and short chunks that mention a word get a boost. "BM25" is the name of the scoring formula.

- **Good at:** exact things. Document numbers, names, licence classes, "dogging".
- **Bad at:** different wording. Ask about a "forklift" and it won't find a training matrix that only says "LF" (the licence class). Ask for a "mobile number" and it misses a chunk that says "phone".

Today: **recall@5 0.74.** On average, 74% of the evidence each question needs is in the top 5 results.

### 2. Vector search (embeddings) — waiting on #39

An **embedding model** turns a piece of text into a list of numbers (a **vector**; 1,536 numbers for `text-embedding-3-small`) that represents its *meaning*. Texts that mean similar things get similar vectors, even with no words in common. We embed every chunk once, when indexing, and embed each question when it's asked. Search then finds the chunks whose vectors are closest to the question's.

- **Good at:** meaning. "forklift" lands near "LF licence", "mobile number" near "phone".
- **Bad at:** exact codes and numbers, which is what keyword search is good at.

**Hybrid search** runs both and merges the two ranked lists (Azure uses a method called reciprocal rank fusion: a chunk that ranks well in either list ends up high). This is the standard setup, it runs on the free Search tier, and it's what #12 is building towards. It needs an embedding model deployed, which Azure is currently blocking (#39).

### 3. Semantic ranker — optional, maybe never

A **re-ranker**. After keyword or hybrid search returns its top 50, Microsoft's own language model reads each of those 50 passages *together with the question* and reorders them by how well each one actually answers it. It can't find anything the first search missed; it only reshuffles the 50 so the best land in the top 5.

- **Why you might want it:** it's the most accurate ordering of the three, and it fixes cases where the right chunk came 8th instead of 3rd.
- **Why you might not:** it's an extra Azure feature with its own billing switch (the "semantic plan"). The free plan gives 1,000 queries a month, which covers about 14 full evaluation runs. Microsoft's docs say the free Search tier supports it, but the pricing page disagrees, and we haven't tested it.

**You don't need it to build PackCheck.** Hybrid search alone may be good enough. The plan is to measure: run the evaluation with hybrid, and only switch the semantic ranker on if it clearly improves the score. The same goes for every optional piece.

## How we know it's working: evaluation

Everything is scored against fixed test data in `eval/`, so a change either moves the numbers or it doesn't. Details in [eval/README.md](../eval/README.md).

- **The pack has planted defects.** 19 seeded items. Fifteen are real gaps (expired licences, contradictions between documents, a missing certificate). One is a certificate about to expire, and one is only readable through OCR. The last two are decoys that look wrong but aren't. The gap checker must flag the real gaps and leave the decoys alone.
- **The golden Q&A set.** 79 questions with expected answers and the exact text ("evidence") that proves each one. Ten have no answer in the pack: the right response is "Not found in this pack."
- **A fixed check date: 1 February 2027.** "Expired" depends on the day you ask, so every expected answer is as of that date.

The numbers you'll see:

| Term | Meaning |
| --- | --- |
| **recall@5** | Of the evidence a question needs, the share found in the top 5 chunks, averaged over questions. Measures retrieval alone. |
| **hit@5** | The share of questions where at least one piece of evidence made the top 5. |
| **Gate** | A milestone pass/fail check. Gate 1 (#15): 20 fixed questions answered correctly with the right page, and the 3 unanswerable ones declined. |

## Glossary

| Term | Meaning |
| --- | --- |
| **Pack** | The supplier's set of compliance documents. Ours is in `data/synthetic/`, fictional and generated. |
| **Principal (contractor)** | The mine operator or head contractor setting the requirements. |
| **Chunk** | One passage of a document, the unit search returns and the model reads. |
| **Metadata** | Facts stored with each chunk (file, page, revision, dates) so results can be filtered and cited. |
| **Superseded** | An older revision of a document that's also in the pack at a later revision. The 2024 Safety Management Plan (Rev A) is superseded by Rev B. |
| **OCR** | Optical character recognition: reading text from an image. Seven PDFs in the pack are scans with no text layer, and three certificates appear as phone photos. |
| **Index** | Azure AI Search's store of chunks, set up for fast search. |
| **Analyser** | How Search breaks text into searchable words. We use Microsoft's English one, which also matches word forms ("isolate" finds "isolation"). |
| **Scoring profile** | A Search setting that boosts matches in some fields. We tried boosting title and section matches and it made results worse, so there isn't one. |
| **Deployment** | In Azure, a model you've switched on under a name, e.g. `embed-3-small`. You call the deployment, not the model. |
| **Foundry / AI Services** | The Azure resource that hosts model deployments (OpenAI models, and Claude for comparison later). |
| **Entra ID** | Microsoft's sign-in system. Every service here uses it instead of keys or passwords: locally through your `az login`, in Azure through managed identities. |
| **Bicep** | Azure's language for describing resources as code. `infra/` holds ours. |
| **Citation** | File + page (or section, for Word files) + a quote, attached to every answer and finding. |
