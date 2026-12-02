# Golden Thread

Traceable question-answering over a controlled set of documents. Every statement in an answer carries the document,
revision, page and an exact quote, and every quote is checked word for word against the stored text. Design:
`../docs/superpowers/specs/2026-11-20-golden-thread-design.md`.

## Install

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q
```

## Packs

A pack is a folder of plain files describing one document set: `pack.yaml` (models per job, budget, offline flag),
`register.csv` (documents, revisions, checksums), `records.yaml` (record types, link types, coverage rules),
`layouts/` (one extraction recipe per document layout), `aliases.csv`, `rules.md`, `answer_format.md`,
`outside.md` and `tests.csv`. A new document set needs a new pack, not code changes. See `packs/nrc-xenergy/`.

A layout can tell the reader to follow a document's own numbering. With `structure: cfr` and
`citation_prefix: 10 CFR`, every paragraph of a regulation carries its full citation as its heading (for example
"10 CFR 50.34(a)(4)"), so a question that cites a paragraph finds it. Lines repeated at the top or bottom of at least
three pages (running headers and footers) are dropped from every PDF.

`pack.yaml` can also label table rows that are numbered only by a bare number, as in RG 1.232's criteria tables:

```yaml
table_labels:
  - {first_header: Criterion, label_from: '^(\S+) Title and Content$'}
```

Under a header row "Criterion | MHTGR-DC Title and Content", the row "16 | Containment design." becomes its own passage
headed "MHTGR-DC 16", with its text unchanged, so a question about MHTGR-DC 16 finds it. A row with an empty first cell
continues the labelled row above it, also across a page break.

How search uses this:
- A passage whose heading ends with an identifier the question cites (a paragraph, a labelled row) comes first.
- Word forms match: "conclude" finds "concludes".
- In `aliases.csv`, a document is named by a row whose alias is its doc id.
- A question that names a document also searches the documents whose alias names contain that name. Naming an
  evaluation "Safety Evaluation of the TRISO-X Pebble Fuel Qualification Methodology Topical Report" makes a question
  about the topical report find the evaluation as well.

## The rrsmr-gda pack

`packs/rrsmr-gda/` holds the electrical power topic of ONR's Generic Design Assessment of the Rolls-Royce SMR:
- ONR's Safety Assessment Principles;
- E3S Case Chapter 1 (Introduction) and Chapter 8 (Electrical Power), Issue 1 (superseded) and Version 3;
- ONR's Step 2 assessment of electrical engineering;
- regulatory observations RO-RRSMR-004 (site autonomy after an extended loss of off-site power) and RO-RRSMR-010
  (power rating and performance of the electrical power system), Rolls-Royce SMR's resolution plans for both, and
  ONR's letter closing RO-RRSMR-004.

Its record types follow the safety case: principles, claims, arguments, evidence cited, ONR findings, observations,
actions, responses and closures. Every model job uses `provider: session`, so it runs without an API key.

`fetch` downloads every document from ONR's and Rolls-Royce SMR's websites into `data/rrsmr-gda/cache/`; none is
committed:
- ONR documents: "Contains public sector information published by the Office for Nuclear Regulation and licensed
  under the Open Government Licence v3.0." The ONR layouts quote ONR text in their examples.
- Rolls-Royce SMR documents (the E3S chapters and the resolution plans) carry Rolls-Royce SMR's notice that copying
  and onward distribution are prohibited other than for the purpose for which they were made available. The pack
  quotes none of their text: their layout examples are structural.
- The RO-RRSMR-010 resolution plan's footer reads "Private – Not Listed", although ONR publishes it on its website
  as the public issue.

Search is by keyword. The pack's draft test questions find the expected document for all 20 answerable questions, but
for 8 of them the passage that holds the answer is not among the 10 results the model sees, so expect some answerable
questions to come back "Not found". The causes:
- names, titles and identifiers outweigh the question's other words, so title pages, glossary rows and rows that only
  repeat an observation's number come first;
- a question that uses other words than the document ("send" where it prints "sent") misses;
- each regulatory observation's whole statement is one table cell of 9,000 to 13,000 characters, which ranks low.

## Word documents

A registered document may be a PDF or a Word (.docx) file. `fetch` recognises each by its content and saves it as
`<doc_id>@<revision>.pdf` or `.docx`; anything else is refused. Word files are read without converting them:
- headings come from Word's heading styles, with the numbers Word shows;
- paragraphs Word numbers with a plain list (as ONR numbers its reports) are cited by that number, e.g.
  `ONRW-2126615823-3090@issue2#para42`, and the bullets that follow one by `#para42.1`;
- table rows are cited as `#t<table>.r<row>`, and other text as `#b<k>`, its position in the document.

Word documents have no pages, so their passages have no page number.

## Commands

All commands take `--pack PATH` (and optionally `--data-root PATH`).

| Command | Example | What it does |
|---|---|---|
| `fetch` | `goldthread --pack packs/nrc-xenergy fetch` | Downloads registered documents into the cache and records their checksums. A changed document is quarantined, never used. |
| `ingest` | `goldthread --pack packs/nrc-xenergy ingest` | Reads the documents into the store. Pages with no text layer and withheld text are flagged. |
| `search` | `goldthread --pack packs/nrc-xenergy search "functional containment"` | Shows matching passages. No model call, no cost. |
| `extract` | `goldthread --pack packs/nrc-xenergy extract --docs ML24284A012` | Extracts draft records with the model, then links them. |
| `review-export` | `goldthread --pack packs/nrc-xenergy review-export` | Writes draft records to a spreadsheet for review. |
| `review-import` | `goldthread --pack packs/nrc-xenergy review-import data/nrc-xenergy/review/review-….csv --reviewer "J. Smith"` | Applies the reviewer's decisions (verified, corrected, rejected); quotes are re-checked. |
| `ask` | `goldthread --pack packs/nrc-xenergy ask "How does Long Mott meet design criterion 16?"` | Answers with verified quotes, or "Not found" with the list of documents searched. An answer the model cut short is marked "Incomplete answer", never "Not found". `--html` for HTML. |
| `trace` | `goldthread --pack packs/nrc-xenergy trace "PDC 16"` | Requirement → claim → argument → evidence cited → NRC finding and conditions. |
| `check` | `goldthread --pack packs/nrc-xenergy check` | Coverage rules from the pack, and records citing superseded revisions. |
| `test` | `goldthread --pack packs/nrc-xenergy test` | Runs the pack's approved test questions and writes a report. |
| `spend` | `goldthread --pack packs/nrc-xenergy spend` | Spend for the last run and this month. |

Exit codes: `0` success; `1` error (bad pack, offline violation, file problem, refusal, incomplete answer,
failed evaluation); `3` stopped by the budget (for `extract` and `test` the message gives the `--resume RUN_ID`
command; `ask` makes no model call).

## Where data lives

Everything a pack produces lives under `data/<pack name>/`: downloaded documents (`cache/`), the SQLite store, the
spend ledger, the audit log, review sheets and reports. `data/` sits next to the `packs/` folder (here
`golden-thread/data/`), whatever folder you run the command from; `$GT_DATA_DIR` or `--data-root` puts it elsewhere.
The folder is git-ignored on purpose: it holds copies of document text and must never be committed, and for a
sensitive pack it is as sensitive as the most sensitive document in it. An offline pack's documents go in
`packs/<name>/source/`, which is git-ignored too. Every command warns if its data or source folder is inside a git
repository and not ignored.

`fetch` saves only files that start like a PDF (`%PDF-`) and never records the checksum of anything else. A cached
file that does not match its register checksum is replaced only by a download that does, and is then kept in
`cache/quarantine/` under a name that includes its checksum; it is never deleted or overwritten.

## Review sheets

`review-export` writes one row per draft record. Columns:

| Column | Meaning |
|---|---|
| `id`, `type`, `status`, `address` | The record. Do not edit. |
| `quote`, `fields_json` | What the model extracted. Edits here count as corrections. |
| `quote_check` | Whether the quote is found word for word at the address now. |
| `decision` | `verified`, `corrected` or `rejected`. Rows left blank are not changed. |
| `corrected_fields_json` | Field values to change, as JSON, e.g. `{"requirement_code": "PDC 11"}`. Applied on top of `fields_json`. |
| `corrected_quote` | A replacement quote. |
| `note` | For the reviewer; not imported. |

`review-import` re-checks every quote, refuses a row marked `verified` whose `quote` or `fields_json` was edited (use
`corrected`), refuses unknown field names and invalid JSON, and leaves a record as draft if a required field is empty.
The sheet must be saved as UTF-8 ("CSV UTF-8" in Excel); otherwise nothing is applied. After an import the links
between records are recomputed, so `trace` and `check` reflect the decisions at once.

## Budgets

`pack.yaml` sets `budget: {per_run_usd, per_month_usd}`. Before every paid model call the engine works out the worst
case (input tokens plus the maximum output, at the model's price in `src/goldthread/prices.yaml`) and stops cleanly
if the run or month limit would be exceeded. Actual costs are recorded in the ledger. A stopped run lists what it did
not process and resumes with `--resume RUN_ID`. All packs under one data root share `ledger.sqlite3`; the running
pack's monthly limit is checked against the month's total across packs. Keep a spending limit on the Anthropic
account as the outer safety
net, and update `prices.yaml` when prices change. Run one paid command at a time per pack: two at once share the
budget but each checks it on its own. An extraction chunk the model cut short is not counted as extracted;
`extract --resume RUN_ID` retries just those chunks.

## Running model steps in a Claude Code session

A job in `pack.yaml` can use `provider: session` instead of `claude`. Then no API key is needed: for each model call
the engine writes `<call id>.request.json` into `data/<pack>/exchange/` and stops with exit code 4, saying how many
requests are waiting and how to resume. A Claude Code session answers each request by writing
`<call id>.response.json` beside it. The request says what to write: for answers, text blocks with citations (a
passage address and words copied exactly from it); for extraction, the records object the request's schema
describes.

Then resume:
- `extract --resume RUN_ID` imports the answers and carries on;
- `test --resume RUN_ID` does the same for test questions;
- for `ask`, run the same question again.

Answers go through exactly the same quote checks, flags and audit as API answers. Session calls cost nothing per token
and the budget guard ignores them; they count against your Claude plan instead. `test` doesn't grade answers in
session runs, because the session would be grading its own answers. Offline (sensitive) packs refuse the session
provider, because the session runs in Anthropic's cloud.

## Offline packs

`offline: true` in `pack.yaml` means: hosted providers are refused, `fetch` is disabled, documents are read from
`source_dir`, and every command runs with outbound network blocked. A `sensitive` pack must be offline.
