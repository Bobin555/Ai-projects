# Golden Thread phase 1b — design

Status: draft for approval, 2026-12-02.
Builds on `2026-11-20-golden-thread-design.md` (approved 2026-11-21). The findings it answers are listed in
`docs/superpowers/plans/2026-11-21-golden-thread-phase1-rulings.md`, section "Findings from the real NRC documents".

## 1. Intent

The user writes safety cases for UK Generic Design Assessment (GDA). Phase 1 built the engine and proved it on public
NRC documents for X-energy. Running it on those documents showed where search and reading fall short on real
regulatory text.

Phase 1b has two aims. First, fix those shortfalls. Second, see the golden thread traced on a real UK GDA, the kind
of case the user works on. The first model run will use that GDA pack instead of the NRC pack. It will be done by
this Claude Code session rather than the API (the user's choice, 2026-12-02), so it needs no API key.

The case is Rolls-Royce SMR, topic electrical power (the user's choice, 2026-12-02). It is the topic with the whole
regulatory cycle published:
- ONR's Safety Assessment Principles (SAPs), e.g. EES.1 "Essential services should be provided to ensure the
  maintenance of a safe plant state in normal operation and in fault and accident conditions."
- Rolls-Royce SMR's E3S Case Chapter 8, Electrical Power (document SMR0004010), in two published issues: Issue 1
  (one high-level claim) and Revision 4 (E3S Case Version 3, a labelled claim tree: Claim 8.1, 8.1.1, 8.1.2,
  8.1.2.1–8.1.2.9).
- ONR's Step 2 assessment of Electrical Engineering (ONRW-2126615823-3090, 2024).
- Regulatory Observation RO-RRSMR-004, Site Autonomy Following Extended LOOP: raised with actions A1–A2, a
  Rolls-Royce SMR resolution plan (Issue 2), and an ONR closure letter.
- Regulatory Observation RO-RRSMR-010, power rating and performance capability of the Electrical Power System:
  raised with actions A1–A3 and a resolution plan (Issue 2). It is still open.

E3S Case Chapter 1 (SMR0004294 Revision 4) defines the golden thread as "the demonstration of traceability from the
overall E3S objective 'to protect people and the environment from harm' through to the detailed underpinning
evidence", through claims, arguments and evidence (CAE) and E3S requirements.

## 2. Goals

- **G1 — Named documents.** A question that names a document by number, alias or title finds that document's own
  passages. NRC pack: test question q05 (RG 1.233 on NEI 18-04) and q17 (the TRISO-X revision the NRC evaluated)
  retrieve their documents.
- **G2 — Filters before the cut-off.** Identifier, numbered-alias and document filters apply before candidates are cut
  to a fixed pool, so the passage that answers is never crowded out by passages that only cite it.
- **G3 — Regulation citations.** A regulation paragraph is found by its full citation. NRC pack: q07 retrieves the text
  of 10 CFR 50.34(a)(4).
- **G4 — Running headers and footers.** Lines repeated at the top or bottom of most pages are removed from passage text
  and never become headings. Examples: eCFR "10 CFR 50.33(i) (enhanced display) page 31 of 326" (307 of the 324
  "headings" found in 10 CFR 50); E3S "Public – Not Listed – Not Subject to Export Controls … SMR0004294 Revision 4
  Page 13 of 49 Retention Category A"; SAPs "UNCONTROLLED COPY WHEN PRINTED 2014 Edition, Revision 1 … Page 100 of 225".
- **G5 — Numbered table rows.** A table row whose first cell is a bare number can be reached by its label.
  RG 1.232 p111.2 holds "16 | Containment design." under the headers "Criterion" and "MHTGR-DC Title and Content";
  a search for "MHTGR-DC 16" (or "PDC 16") retrieves it.
- **G6 — Word documents.** .docx files are fetched, verified and read: headings from Word heading styles, ONR's
  numbered paragraphs addressed by the number Word shows, tables and form fields read, withheld markers applied.
- **G7 — The rrsmr-gda pack.** A pack for electrical power with a GDA record schema covering ONR's observation cycle,
  layouts, aliases, rules, answer format, `outside.md` and about 20 draft test questions.
- **G8 — One monthly budget.** All packs under one data root share one spend ledger, so the monthly limit covers
  all packs together, not each pack separately.
- **G9 — First model run** on rrsmr-gda, done by the session: extract, review sheet, trace, check, test. No API key
  is needed; the run counts against the user's Claude plan.
- **G10 — Session connector.** For each model call, the engine writes a request file. The Claude Code session writes
  the response. The engine then imports and verifies it, with the same parsing, quote checks, flags and audit as an
  API response.

## 3. Non-goals

- OCR; other ONR topics; Environment Agency documents; GDA Step 3 documents (not yet published).
- ONR Technical Assessment Guides and ONR's GDA technical guidance. They can be added once a trace needs them.
- CANTEACH, embeddings, the Batch API.
- Changes to the NRC pack beyond what the fixes need. It is re-ingested and keeps working. Removing headers shifts
  passage numbers, so after re-ingesting, its layout examples are re-verified against their passages, and moved to
  the new addresses where needed.

## 4. Anti-goals

- A citation the user cannot find in the source: a page number Word doesn't show, or a paragraph number Word
  numbers differently.
- A link the documents don't print. Example: presenting a claim → principle link that the model inferred, when
  Chapter 8 never cites the principles.
- Rolls-Royce SMR text in git. Every E3S chapter and resolution plan says "copying and onward distribution is
  prohibited other than for the purpose for which it was made available".
- An open observation shown as closed, or an action shown as answered without a response.
- Weakening offline or sensitive packs: no network and no hosted model for them, as now.

## 5. Constraints

- Python 3.13 and the current dependencies. Word files are read with the standard library (zip and XML): no
  LibreOffice, no python-docx.
- The 201 existing tests stay green. The NRC pack still loads, fetches, ingests and searches.
- The quote verifier stays deterministic and works on stored passage text, as now.
- Addresses stay `doc_id@revision#locator`. PDF locators stay `p<page>.<n>`.
- Budget guard rules and defaults are unchanged apart from G8.
- **Session runs and privacy.** The session runs in Anthropic's cloud, as the API does, so offline and sensitive
  packs refuse the session provider exactly as they refuse the API.
- **Session runs and cost.** Session calls have no per-token cost. They are logged in the ledger at zero cost, with
  token estimates for information, and the budget limits don't apply to them. They count against the user's Claude
  plan usage instead, so a whole pack may take more than one session.
- Documents and everything derived from them stay in the git-ignored data folder.
- ONR material may be quoted under the Open Government Licence v3.0 with the acknowledgement "Contains public sector
  information published by the Office for Nuclear Regulation and licensed under the Open Government Licence v3.0."
  Resolution plans hosted by ONR are Rolls-Royce SMR documents, so they are not covered by that licence.

## 6. Approaches

- **A — chosen: read Word natively, fix the engine, give the pack its own GDA schema.** Citations use ONR's own
  paragraph numbers. Headings come from Word's styles, not guesses. The pack's schema can tell an open observation from
  a closed one.
- **B — convert Word to PDF and keep the engine PDF-only.** Rejected. The converter's page numbers don't match what
  Word shows, headings would be guessed again, and the user's network would need LibreOffice for sensitive documents.
- **C — reuse the NRC pack's record types.** Rejected. Findings would be captured, but not whether an observation is
  open or closed, nor actions, responses and closures. That cycle is why electrical power was chosen.

The user chose the topic and handed over how to build it. Claude chose A.

Running the model steps without an API key (the user asked, 2026-12-02). Three options were considered:
- **This Claude Code session does the model's work.** Chosen by the user. No key and no per-token bill; it is
  slower, and it is only for public packs.
- **Claude Code's command line (`claude -p`) on the user's computer, under the user's login.** Runs unattended
  without a key, within the plan's usage limits. A later option.
- **A local model.** Free and private, but extracts less well. Kept as the plan for sensitive documents.

The API connector stays, for later unattended runs.

## 7. Design

### 7.1 Search (G1, G2)

- **Document scope.** The search knows each registered document's doc_id and title, and which alias groups name it
  (an alias group whose variants include the doc_id names that document). When a question names a document, that
  document's passages become candidates on keywords alone. Passages elsewhere still have to match a filter.
  - A named document widens the search; it never narrows it. "Does the NRC staff take exceptions to NEI 18-04 in
    RG 1.233?" searches RG 1.233's passages, plus passages anywhere that mention NEI 18-04 or RG 1.233.
- **Titles stop filtering.** Alias groups whose canonical name does not end in a number (report titles such as
  "Xe-100 Principal Design Criteria Topical Report") give document scope instead of acting as text filters. Numbered
  groups (PDC 16, RG 1.232, EES.1, RO-RRSMR-004) still filter.
- **No crowding out.** Filters and scope are applied in the full-text query itself, or the candidate pool is
  enlarged enough that filtering can't empty it. Builder's choice. Regression test: 60 passages that cite an
  identifier outrank the one passage that answers, and the answering passage is still returned.
- **Acceptance on the NRC pack:**
  - q05 returns ML20091L698 passages (p6.5 or p11.2).
  - q17 returns ML22327A201 passages.
  - q12 and q13 return their safety evaluation passages (p16.4, p15.10).
  - The existing search tests still pass, including test_light_water_gdc_is_not_taken_for_a_pdc.

### 7.2 Reader (G3, G4, G5)

- **Running headers and footers.**
  - Which lines count: lines in the top or bottom band of a page that repeat, once digits are masked, on at least
    half the pages of a document (and at least 3 pages).
  - What happens to them: dropped from passage text, and never treated as headings.
  - The builder sets the band height and thresholds, tested on synthetic PDFs whose page numbers change.
  - Acceptance on the real documents: re-ingesting 10 CFR 50 leaves no "(enhanced display) page n of 326" headings,
    and E3S and SAPs passages carry no classification or page lines.
- **CFR paragraph citations.** For documents whose layout declares CFR structure (a setting in the layout file), the
  reader tracks the section ("§ 50.34") and the paragraph designators ((a), (1), (i), (A)). Each paragraph passage's
  heading path ends with its full citation, e.g. "10 CFR 50.34(a)(4)". The existing filter checks heading plus text,
  so it then finds the paragraph.
  - Ambiguity: "(i)" is a letter when the previous letter at that level was "(h)", otherwise a roman numeral.
  - Tests use real eCFR text samples rebuilt as synthetic PDFs.
- **Numbered table rows.** A pack may declare table-label rules in `pack.yaml`, e.g. a first header cell
  "Criterion", with the label taken from the second header cell "MHTGR-DC Title and Content" → "MHTGR-DC <number>".
  - A labelled row becomes its own passage, and its heading path ends with the label ("… > MHTGR-DC 16").
  - The row text stays exactly as printed, so quotes remain verbatim.
  - Without a rule, tables are read as now.
  - The nrc-xenergy pack declares the rule for RG 1.232's three criteria tables (ARDC, SFR-DC, MHTGR-DC).
  - A row whose first cell is empty often continues the row above across a page break. Whether it joins that row's
    passage is the builder's choice, decided against RG 1.232's tables.

### 7.3 Word reader (G6)

- **File types.** A document file is PDF or Word.
  - Fetch identifies the type from the content: PDF starts with `%PDF-`; Word is a zip archive containing
    `word/document.xml`.
  - It saves the file as `<key>.pdf` or `<key>.docx` and refuses anything else, as phase 1's I5 fix does.
  - Ingest picks the reader by file type. An offline pack's `source_dir` may hold either type.
- **Content read.** The document body only: paragraphs and tables in order. Empty paragraphs are skipped. Running
  headers and footers are not read.
  - Footnotes are the builder's choice; if read, they sit under their paragraph.
- **Headings.** Paragraphs with Word heading styles (Heading 1–9) set the heading path. Numbered headings include the
  number Word shows.
- **Numbering.** Word list numbers are computed from `numbering.xml`: start values, level restarts and paragraph
  overrides. ONR's assessment reports number paragraphs through a paragraph style, "Numberedparagraph" (decimal,
  starting at 1, `%1.`).
  - A computed number is used in an address only when its list is a plain decimal sequence at level 0. Otherwise the
    passage gets a positional address. That avoids a paragraph number Word would show differently.
  - The builder checks the computed numbers once against a rendered copy of the ONR electrical report and records
    the result in the plan's ledger. LibreOffice may be installed in the build environment for that check only; it is
    never an engine dependency.
- **Addresses.**
  - Numbered paragraphs: `#para<N>`.
  - Sub-items and bullets that follow a numbered paragraph: `#para<N>.<i>`.
  - Table rows: `#t<table>.r<row>`.
  - Everything else (cover page, unnumbered paragraphs, bibliography): `#b<k>`, where k is the block's position in
    the body.
  - Passage.page is 0 and Passage.n follows document order, so stored order matches the document. Each address is
    unique within a revision.
- **Tables.** One passage per row, cells joined with " | ". The observation forms ("Related technical topic(s): |
  Probabilistic Safety Analysis") read naturally this way.
- **Withheld markers.** Applied across paragraphs, as for a PDF page.

### 7.4 One monthly budget (G8)

- The spend ledger moves from `data/<pack>/ledger.sqlite3` to `data/ledger.sqlite3`. Run and month totals then cover
  every pack under the same data root.
- The NRC pack's ledger has no spend recorded, so nothing needs migrating.
- `spend` still reports the last run, and the month across all packs.
- The running pack's own monthly limit is checked against the shared month total.

### 7.5 The rrsmr-gda pack (G7)

**pack.yaml**
- name `rrsmr-gda`, sensitivity public, offline false, `source_dir` null.
- Models: `session` for extract, answer and judge (G9). To move to the API later, set `claude` and claude-opus-5-5,
  with the same efforts as nrc-xenergy (extract low, answer high, judge low).
- Budget: $20 per run, $150 per month (shared across packs, see G8).
- Withheld patterns are set after inspecting the ingested documents. The E3S chapters print plant system codes in
  square brackets ("[BD_]", "[MK]"); those are not redactions and must not match.
- Table-label rules: none needed.

**register.csv** (revision tokens confirmed from each document by the builder)

| Key | Document | Layout | Status |
|---|---|---|---|
| ONR-SAPS-2014@rev1 | ONR Safety Assessment Principles for Nuclear Facilities, 2014 Edition, Revision 1 (January 2020) | onr_principles | issued |
| SMR0004294@rev4 | E3S Case Chapter 1: Introduction (Version 3) | e3s_chapter | issued |
| SMR0004010@issue1 | E3S Case Chapter 8: Electrical Power, Issue 1 | e3s_chapter | superseded |
| SMR0004010@rev4 | E3S Case Chapter 8: Electrical Power (Version 3) | e3s_chapter | issued; supersedes SMR0004010@issue1 |
| ONRW-2126615823-3090@1 | ONR Step 2 assessment of Electrical Engineering (2024) | onr_assessment_report | issued |
| RO-RRSMR-004@1 | Regulatory Observation RO-RRSMR-004, Site Autonomy Following Extended LOOP | onr_regulatory_observation | issued |
| RO-RRSMR-004-RP@issue2 | RO-RRSMR-004 resolution plan, Issue 2 (Rolls-Royce SMR) | rr_resolution_plan | issued |
| ONRW-2019369590-30351@1 | ONR letter closing RO-RRSMR-004 | onr_closure_letter | issued |
| RO-RRSMR-010@1 | Regulatory Observation RO-RRSMR-010, power rating and performance of the Electrical Power System | onr_regulatory_observation | issued |
| RO-RRSMR-010-RP@issue2 | RO-RRSMR-010 resolution plan, Issue 2 (Rolls-Royce SMR) | rr_resolution_plan | issued |

URLs are the ONR media links and the gda.rolls-royce-smr.com document links found on 2026-12-02. That site's index
refuses automated visitors, but its PDFs download directly.

**records.yaml: the GDA schema**

| Type | Prefix | Fields | Required | Identity |
|---|---|---|---|---|
| Principle | PRN | code, title, text | code, text | code |
| Claim | CLM | code, parent_code, text | code, text | code |
| Argument | ARG | key, claim_code, text | claim_code, text | claim_code |
| EvidenceRef | EVD | key, argument_key, reference, title, available | argument_key, reference | reference |
| Finding | FND | key, subject_codes, judgement | subject_codes, judgement | subject_codes |
| Observation | OBS | code, title, principle_codes, text | code, text | code |
| Action | ACT | code, observation_code, text | code, observation_code, text | code |
| Response | RSP | key, action_code, text | action_code, text | action_code |
| Closure | CLS | key, observation_code, text | observation_code, text | observation_code |

Link types:

| Link | From → to | Scope |
|---|---|---|
| refines | Claim.parent_code → Claim.code | code |
| supports | Argument.claim_code → Claim.code | code |
| cites | EvidenceRef.argument_key → Argument.key | chunk, stored reversed (argument → evidence) |
| judges | Finding.subject_codes → Principle.code, Claim.code, Observation.code | code |
| invokes | Observation.principle_codes → Principle.code | code |
| raises | Action.observation_code → Observation.code | code, stored reversed (observation → action) |
| responds | Response.action_code → Action.code | code |
| closes | Closure.observation_code → Observation.code | code |

Engine changes this schema needs:
- **Several codes in one field.** A link field may hold several codes separated by ";", e.g.
  `principle_codes: SC.4; EES.1`. The linker makes one link per code. Fields that hold a single code work as now.
- **Several link types in one coverage rule.** `missing_incoming` may list link types, e.g.
  `[supports, refines]`. A claim counts as covered when it has an argument or a sub-claim.

Coverage rules:
- Observations not closed: Observation, missing_incoming closes.
- Actions with no response: Action, missing_incoming responds.
- Claims with no argument or sub-claim: Claim, missing_incoming [supports, refines].
- Arguments citing evidence not loaded: Argument, has_outgoing cites.
- Principles judged by ONR: Principle, has_incoming judges.

Claims link to principles only through ONR's findings and observations, because only those print both. No layout
asks the model to map claims to principles (see the anti-goals).

**Layouts**

| Layout | Looks for |
|---|---|
| onr_principles | Principle (labels such as EES.1 are printed beside the text, with family and title) |
| e3s_chapter | Claim (labels such as "Claim 8.1.2.9"; parent_code = the label without its last number), Argument, EvidenceRef |
| onr_assessment_report | Finding |
| onr_regulatory_observation | Observation (principle_codes from "ONR SAP EES.1 …" lines), Action (RO-RRSMR-004.A1 …) |
| rr_resolution_plan | Response (one per action) |
| onr_closure_letter | Closure |

- Examples in the ONR layouts quote real ONR passages, verified against the store.
- Examples in the E3S and resolution plan layouts are structural: no Rolls-Royce SMR wording is committed.
- The ONR acknowledgement line goes in `outside.md` and in the pack's README note.

**aliases.csv**
- Principles: "SAP EES.1" and "ONR SAP EES.1" → EES.1, for every principle in the SAPs.
- Observations and actions: "RO-RRSMR-004" and "RO 004"; action ids.
- Claims: "Claim 8.1.2.9".
- Acronyms: LOOP, EPS, RP, RO, RQ, SAP, TAG, E3S, SSC, DRP, ALARP, BAT, NESO, LOE, CAE.
- Titles ↔ document numbers.
- "Criterion n" is not used, as in the NRC pack.

**rules.md and answer_format.md.** The NRC rules adapted to GDA:
- Answer only from the documents, and cite every statement.
- Say when text is withheld.
- Keep the requesting party's claims (Rolls-Royce SMR) separate from ONR's judgements.
- State an observation's status only from a closure letter.
- Never present a claim → principle link the documents don't print.

**outside.md**
- Tier 2 and Tier 3 evidence is not public.
- Step 3 documents are not yet published.
- Other topics and Environment Agency documents are not loaded.
- E3S Case Version 2 of Chapter 8 (the one ONR's Step 2 report assessed) is not in the pack.
- The Rolls-Royce SMR copyright notice, and the ONR licence acknowledgement.

**tests.csv.** About 20 draft questions, at least 5 that the documents don't answer. Each is written from ingested
passages and checked with `goldthread search`. All stay draft until the user approves them.

### 7.6 Session connector (G10)

- **Provider.** `session` is a provider in `pack.yaml`, set per job (extract, answer, judge), like `claude`.
- **Requests.** Each model call writes `data/<pack>/exchange/<run_id>/<call id>.request.json`. The file holds:
  - the job, the system prompt and the user text;
  - for answers, the passages, each with its address, title and text;
  - for structured jobs, the JSON schema;
  - the response format expected back.
- **Responses.** The session answers a request by writing `<call id>.response.json` beside it, holding:
  - for structured jobs, the JSON object the schema describes;
  - for answers, text blocks, each with its citations (address and exact quote), or the NOT_FOUND reply;
  - in both cases, a stop reason and `served_by`: the model running the session.
- **Waiting.** A call whose response doesn't exist yet is "waiting":
  - `extract` and `test` write requests for every pending item, then stop cleanly, list what is waiting and give the
    `--resume RUN_ID` command, as a budget stop does.
  - `ask` writes its request and stops. Running the same `ask` again imports the answer once its response exists.
  - Waiting gets an exit code of its own (4), separate from errors (1) and budget stops (3).
- **Importing.** Imported responses go through the same code paths as API responses. Records and audit lines name
  the session's model as `served_by`.
- **Grading.** `test` skips the judge in session runs: the same model would be grading its own answers. Results say
  "not judged". The pass thresholds (retrieval, not-found accuracy, quote integrity) never used the judge.
- **Where files live.** Requests and responses contain document text, so they stay in the git-ignored data folder.

### 7.7 First model run (G9)

- **Before starting,** the builder counts the requests the pack needs (one per extraction chunk) and tells the user
  roughly how many sessions it may take. The pack is about 500 pages, mostly the SAPs.
- Run order:
  1. `extract`.
  2. `review-export`: the user reviews a sample of records.
  3. `trace EES.1` and `trace RO-RRSMR-004`.
  4. `check`.
  5. `test`, where only approved questions count.
- No API key is needed. The API connector stays for later unattended runs; switching a job back to `claude` in
  `pack.yaml` brings the budget guard back into play.

### 7.8 Documentation

The README covers Word documents, layout settings for CFR structure, table-label rules in `pack.yaml`, the shared
ledger, the session provider (how to answer requests and resume) and the rrsmr-gda pack.

## 8. Decided

- Topic: electrical power (user, 2026-12-02).
- Order: fixes, then the Word reader, then the pack, then the first model run (user, 2026-12-02).
- The first model run uses rrsmr-gda, not nrc-xenergy (user, 2026-12-02).
- This Claude Code session does the model's work for that run, with no API key (user, 2026-12-02).
- Claude's calls (the user handed over the how):
  - approach A;
  - links only where the documents print them;
  - no Rolls-Royce SMR text in git;
  - ONR examples with the licence acknowledgement;
  - one shared monthly budget (G8);
  - no judge in session runs;
  - exit code 4 for waiting.

## 9. Left to the builder

- Header and footer bands and thresholds.
- How to disambiguate CFR designators.
- Edge cases in Word numbering, and whether to read footnotes.
- Locators for table rows in Word.
- How the full-text query applies filters and scope.
- Layout instructions, the full alias list, withheld patterns and test questions.
- Revision tokens and URLs in the register, confirmed from the documents.
- The exact request and response file formats, and how call ids are formed. They must be stable, so that re-running
  a command finds the responses already written.
