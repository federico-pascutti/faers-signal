# Decision log

This is my record of the decisions behind faers-signal. Each entry gives the
context, the options I considered, what I chose, the evidence, and the
questions that remain open. Some entries describe an earlier state that a
later decision replaced; when that happens, the entry says so and points to
the later one.

Unless stated otherwise, openFDA figures come from the snapshot of
**2026-12-04** (the fixtures in `tests/fixtures/openfda/`), counting the
drug in any role. Quarterly-file figures come from the FDA's ASCII extracts,
stored outside the repo.

Contents:

1. [Statistics](#1-statistics)
2. [openFDA data definitions](#2-openfda-data-definitions)
3. [Known-truth tests and the anti-TNF reference range](#3-known-truth-tests-and-the-anti-tnf-reference-range)
4. [Drug role in openFDA](#4-drug-role-in-openfda)
5. [Event-term grouping](#5-event-term-grouping)
6. [Class composition](#6-class-composition)
7. [Non-clinical terms in the top-N ranking](#7-non-clinical-terms-in-the-top-n-ranking)
8. [Quarterly ASCII files](#8-quarterly-ascii-files)
9. [Reconciling the quarterly files with openFDA](#9-reconciling-the-quarterly-files-with-openfda)
10. [Repository, tooling and documentation](#10-repository-tooling-and-documentation)
11. [Open questions](#11-open-questions)

---

## 1. Statistics

### 1.1 Chi-squared: Yates correction, no interval

- **Context.** The Evans criterion combines PRR, χ² and a minimum count.
- **Options.** χ² with or without Yates's correction; report an interval or
  a p-value.
- **Decision.** Yates's correction by default, because it is the version
  used by the Evans criterion (Evans et al. 2001). The uncorrected version
  is available (`yates=False`) and tested. If |ad − bc| < N/2 the correction
  is truncated at 0, as scipy does. χ² is not an effect estimator, so
  instead of a 95% CI I report its p-value (1 degree of freedom). With
  millions of reports the p-value underflows to 0; the report shows it as
  `< 1e-300`.

### 1.2 Confidence intervals of PRR and ROR

- **Decision.** PRR: log-normal, SE = √(1/a − 1/(a+b) + 1/c − 1/(c+d)).
  ROR: Woolf, SE = √(1/a + 1/b + 1/c + 1/d). Normal quantile 1.959964.

### 1.3 Information Component (BCPNN)

- **Options.** The original formulation of Bate et al. (1998), with Beta
  priors and a variance approximation, or the formulation of Norén et al.
  (2013).
- **Decision.** Norén et al. 2013: IC = log2((O + ½)/(E + ½)), with the
  credibility interval from the quantiles of Gamma(O + ½, E + ½). It is the
  more recent formulation by the same group and easier to explain.
- **Evidence.** A test checks that IC025 matches Norén's closed-form
  approximation (IC − 3.3(O+½)^−½ − 2(O+½)^−3/2) within 0.15.

### 1.4 Edge cases and input validation

- **a = 0** is accepted. PRR and ROR are 0 and their intervals are NaN
  (log 0 is undefined). The IC is still defined thanks to the shrinkage.
- **b = 0, c = 0 and d = 0** are rejected. I added d = 0 to the list: it
  leaves the ROR interval undefined, and in real FAERS data it indicates a
  query error.
- **"a > a+b"** is impossible within a table with non-negative cells, so
  the check lives in `Table2x2.from_marginals(a, n_drug, n_event, N)`, which
  is how data arrives from the API. It also rejects a > a+c and marginals
  that add up to more than N.

### 1.5 What a specificity test on `d` should assert

- **Context.** I considered a test asserting that "increasing `d` does not
  change the PRR but does change the ROR".
- **Evidence.** The first half is algebraically false: `d` is in the PRR
  denominator, `c/(c+d)`. If `d` grows, `c/(c+d)` falls and the PRR
  **rises**. Example: a=10, b=200, c=300, d=100,000 → d=110,000 raises the
  PRR by 9.97%.
- **Decision.** I did not write a test that asserts something false. What
  `test_ror.py` and `test_prr.py` test instead:
  - increasing `a` raises PRR and ROR;
  - increasing `d` by 10% changes the ROR by exactly 10% (ROR is linear in
    d) and the PRR by less (0 < ΔPRR < ΔROR), because with d ≫ c the ratio
    c/(c+d) barely moves;
  - multiplying `c` and `d` by the same factor does **not** change the PRR
    (this is the real invariance: the PRR depends on the proportion in the
    comparator row, not on its size).
- **Open question.** If the intended property is "d barely moves the PRR
  when d ≫ c", it can be tested with an explicit tolerance.

---

## 2. openFDA data definitions

### 2.1 Drug field and name search

- **Decision.** `patient.drug.openfda.generic_name`, phrase search (not
  `.exact`).
- **Consequence.** "naproxen" includes combinations such as *esomeprazole
  magnesium and naproxen*, and "ibuprofen" includes *ibuprofen and
  famotidine*. Both combine the NSAID with a gastroprotective drug, which
  could attenuate the GI signals.
- **Known cost.** The field only exists when openFDA could harmonize the
  product. For one pair I later measured how many cases this misses
  (section 9).

### 2.2 Event definition

- **Decision (initial).** A single MedDRA Preferred Term with exact match.
  For tuberculosis that leaves out PTs such as *pulmonary tuberculosis* or
  *latent tuberculosis*. Term groups were added later (section 5).
- **Term mapping.** GI haemorrhage → `GASTROINTESTINAL HAEMORRHAGE`, gastric
  ulcer → `GASTRIC ULCER`, melaena → `MELAENA` (MedDRA uses British
  spelling).
- openFDA writes the apostrophe as `^` (`CROHN^S DISEASE`). I left it as is
  and note it here for anyone who searches `CROHN'S DISEASE` and finds
  nothing.

### 2.3 Denominator N and deduplication

- **Decision.** N = all reports in the `drug/event` endpoint (21,054,159 on
  2026-12-04). Reports whose drugs openFDA could not normalize have no
  `openfda.generic_name` and fall into the "other drug" rows even if they
  mention the drug: a bias toward the null, small for common drugs.
- openFDA does not deduplicate cases: follow-ups and reports of the same
  case from several sources count separately.

### 2.4 Drug classes (`groups.py`)

- **Decision.**
  - anti-TNF: infliximab, adalimumab, etanercept, certolizumab pegol,
    golimumab;
  - NSAIDs: ibuprofen, naproxen, diclofenac, ketoprofen, indomethacin,
    piroxicam, meloxicam, celecoxib, ketorolac, etodolac, nabumetone,
    sulindac.
- **Options considered for NSAIDs.** Including aspirin, and excluding
  topical diclofenac. I **excluded aspirin**, because in FAERS its low-dose
  antiplatelet use dominates. Diclofenac includes the topical formulations.
- **Open question.** Whether to revisit aspirin and topical diclofenac.

### 2.5 Top-N mode

- **Decision.** The `count` endpoint is used only to rank the terms. The
  `a` of each pair is requested again with the same search as in single-pair
  mode, so both modes give identical numbers.

---

## 3. Known-truth tests and the anti-TNF reference range

### 3.1 The anti-TNF + tuberculosis range did not hold

- **Context.** The first known-truth test expected a PRR between 6.9 and
  7.5 for anti-TNF + tuberculosis.
- **Evidence.** Measured: **PRR = 8.10 (95% CI 7.82–8.39)**; a = 5,149,
  b = 1,599,188, c = 7,706, d = 19,442,116. Class: infliximab, adalimumab,
  etanercept, certolizumab pegol, golimumab. Event: PT `TUBERCULOSIS` only.
  Other definitions I explored (none of them changed the test):

  | Definition | a | PRR (95% CI) |
  |---|--:|---|
  | infliximab | 2,059 | 16.04 (15.30–16.81) |
  | adalimumab | 1,567 | 3.90 (3.69–4.11) |
  | etanercept | 1,062 | 3.08 (2.90–3.28) |
  | certolizumab pegol | 427 | 6.03 (5.48–6.64) |
  | golimumab | 495 | 9.70 (8.87–10.61) |
  | infliximab + adalimumab + etanercept | 4,328 | 6.83 (6.58–7.08) |
  | 5 anti-TNF, 5 TB PTs (pulmonary, latent…) | 8,684 | 8.25 (8.03–8.48) |

  The class PRR depends heavily on which drugs are included: with only the
  three classic anti-TNF drugs it is 6.83, just below the range. No
  reasonable definition I tried falls inside 6.9–7.5. The range turned out
  to come from another repository's README, not from a traceable
  publication.
- **Options.** (a) Change the range with a source that justifies it;
  (b) change the class definition; (c) mark the test
  `xfail(strict=True)`; (d) leave it failing. I did not adjust the test to
  pass, and I rejected `xfail` because in practice it would make it pass.
  For a while pytest gave 85 passed and 1 failed, and CI was red.
- **Decision.** Delete the range test and replace it with two tests in
  `tests/test_known_truth.py` that assert what can be defended.
  anti-TNF + tuberculosis stays in the signal-criteria test (Evans, ROR and
  IC) and passes all three.
  - **Test A:** the drug list is written in the test (`infliximab,
    adalimumab, etanercept`, not taken from `groups.py`), PT
    `TUBERCULOSIS`, role `any`. Expected value **6.828**, which is this
    pipeline's measurement on the 2026-12-04 fixtures, measured again (not
    copied from the 6.83 above). **Tolerance ±0.0005**, only the rounding of
    the written value. It is a regression test on a fixed snapshot: if the
    fixtures are regenerated it must fail, to signal that the numbers moved.
    I chose the tolerance on that principle, not to make the test pass.
  - **Test B:** PRR infliximab / PRR etanercept > 3 (measured 16.04 / 3.08
    = 5.2), plus a second assertion that the 95% CIs do not overlap
    (infliximab lower bound 15.30 > etanercept upper bound 3.28), so that
    the result does not depend on noisy point estimates.
- **Result.** pytest 123/123, with no existing tolerance changed.

### 3.2 NSAID reference values and the ±20% tolerance

- **Context.** The NSAID reference values are approximate (PRR ~2.5 for GI
  haemorrhage, ~6.3 for gastric ulcer, ~4.2 for melaena), with no verified
  literature source.
- **Decision.** Tolerance X ± 20% relative. It is my choice; no source
  justifies it. Besides the range, each known signal must meet all three
  criteria (Evans, ROR and IC): all four pass.
- **Evidence.** The observed values are within 5% of the centre (2.38 vs
  2.5; 6.33 vs 6.3; 4.13 vs 4.2), so ±10% would also pass. Later, with
  exact role counts (section 4.6), the reference values match the count in
  **any role**; counting only suspect reports (3.78; 10.73; 7.43) all three
  would fall outside ±20%. This suggests the reference values were computed
  without a role filter. Those tests keep `drug_role="any"` fixed.
- **Open question.** Replace them with regression tests like Test A
  (measured value, rounding tolerance).

### 3.3 Fixtures and offline mode

- **Decision.** Fixtures store only the total (and the terms, in `count`
  queries), never individual reports, together with the query and the
  download date. They are a snapshot of 2026-12-04: `pytest
  --refresh-fixtures` will change the values with the FAERS version and the
  known-truth tests may move.
- Offline mode **fails with a clear error** when a fixture is missing,
  instead of going to the network. CI therefore never depends on the API.

---

## 4. Drug role in openFDA

### 4.1 The role query does not filter by role

- **Context.** The usual alternative to counting a drug in any role is
  counting it only as suspect (`drugcharacterization:1`).
- **Evidence.** `patient.drug` behaves as a flattened array:
  `generic_name:"x" AND drugcharacterization:1` finds reports where x
  appears and *any* drug is suspect. It returns no error.

  | Drug | Reports | `AND drugcharacterization:1` | Exact suspect count |
  |---|--:|--:|--:|
  | levothyroxine | 304,536 | 304,048 (99.8%) | not measured |
  | omeprazole | 453,751 | 452,194 (99.7%) | not measured |
  | infliximab | 247,395 | 247,321 (99.97%) | not measured |
  | ketoprofen | 13,429 | 13,328 (99.2%) | 5,645 (42.0%) |
  | piroxicam | 6,402 | 6,369 (99.5%) | 1,695 (26.5%) |

  For piroxicam + melaena, the PRR with the "suspect" query is 3.30, against
  3.29 in any role; the exact suspect PRR is 10.16. The query gives the same
  number as not filtering.
- **What I claim and what I do not.**
  - That the index loses which role belongs to which drug is shown by the
    numbers.
  - That this is due to Elasticsearch indexing non-`nested` arrays of
    objects is documented Elasticsearch behaviour and consistent with the
    numbers, but I have not seen openFDA's index mapping.
  - I did not measure the exact levothyroxine count (304 thousand reports).
- **Decision.** Never use that query. `drug_role="suspect"` downloads the
  reports and reads the role drug by drug (`classify_report` in
  `openfda.py`).
- **Tests.** `tests/test_drugcharacterization.py` (13 tests) pins the
  behaviour with count fixtures (`limit=1` queries):
  - the naive query returns more than 99% for 5 drugs;
  - the exact counts for ketoprofen and piroxicam are below 43% and 27%;
  - the naive-query PRR matches the any-role PRR (±1%) and the exact PRR is
    more than 3 times larger;
  - in the `a` cell of 5 pairs, the naive query never counts fewer than the
    exact count.

  If openFDA changed its indexing to `nested`, these tests would fail on
  purpose.

### 4.2 Default role: `any`, not `suspect`

- **Context.** Counting the drug only as suspect is the usual choice in
  pharmacovigilance and removes the noise from concomitant drugs. In openFDA
  it can only be done exactly by traversing reports (~29 KB each).
- **Evidence (without an API key).** openFDA returns 100 reports per
  request (with `limit=1000` it answers `API_KEY_MISSING`) and allows about
  1,000 requests a day. The numerator `a` is feasible (thousands of
  reports); the class denominator `a+b` is not:

  | Needed for suspect | Reports | Approx. transfer |
  |---|--:|--:|
  | anti-TNF (class) | 1,604,337 | ~46 GB |
  | NSAIDs (class) | 775,835 | ~22 GB |
  | infliximab | 247,395 | ~7 GB |

  These are network traffic, not storage: reports were never written to
  disk.
- **Options.** (a) Keep `any` as the default; (b) get an API key and accept
  long traversals for the classes; (c) move to the quarterly ASCII files,
  which carry `role_cod` (PS/SS/C/I) for each drug and are the source of
  published studies.
- **Decision.** `any` is the default. `--drug-role {suspect,any}` exists and
  `suspect` is exact, with a cap (`--max-download`, first 20,000 reports;
  see §4.4 for the later value). If more would be needed, the CLI stops with
  `RoleNotFeasibleError` before downloading anything, explaining why. The
  role appears in every output (the `drug_role` column of the CSV and the
  header of each pair in the Markdown), so it is never implicit. I then did
  both (b) and (c): an API key for exact openFDA counts (§4.3–4.6) and the
  quarterly files (section 8).
- **Why `any` stayed the default after getting a key.** `suspect` needs a
  key and takes from minutes to over an hour; that cannot be what happens
  when the command runs with no options. Changing the default is one line
  in `cli.py`.
- **Tests.** No test moved, because the default did not change. I pinned
  `drug_role="any"` explicitly in `test_known_truth.py` so that a future
  change of default cannot move them silently.

### 4.3 What an API key changes, and what it does not

- **Evidence.** The key does **not** fix the `drugcharacterization` filter
  (it is a limitation of the query language) and does not avoid traversing
  the reports. What changes is the limit: without a key, 1,000 requests per
  day per IP and pages of up to 100 reports; with a key, 120,000 requests
  per day and pages of 1,000. The limit of 240 requests per minute is the
  same.
- **Measurement (with key, 2026-12-04).** A page of 1,000 infliximab
  reports: **2.3 s**, 28.0 MB decoded (served gzip-compressed). A page of
  100: 2.8 s. The cost is on the server, not in the page size. So 1.6 M
  reports are about 1,600 pages and **about one hour**.

### 4.4 Streaming traversal, rate limit, retries and progress

- **Definitions.**
  - Suspect = `drugcharacterization` 1. openFDA does not expose primary vs
    secondary suspect (raw FAERS does: PS/SS). I assumed that 1 covers
    both, but I have not verified how openFDA maps PS and SS, which is why
    the README only says the quarterly files "allow distinguishing" them.
    Interacting (3) and concomitant (2) drugs are excluded.
  - A report counts as "drug suspect" if *any* entry for our drugs is
    suspect. In a class, one member being suspect is enough.
  - Name matching happens in the client: a regex on the name tokens,
    imitating openFDA's phrase search. Validated: 0 unclassified reports in
    18,842.
- **Pagination.** `search_after` via the `Link` header, without the
  `skip=25000` cap. The number of downloaded reports is checked against the
  announced total; if they differ, it is an error.
- **openFDA's "next" link omits the `api_key`.** The previous code followed
  it as is: with a key, pages from the second onward would have gone out
  without it and `limit=1000` would have returned 403. `_with_key()` now
  adds the key to every request. A test with a fake server omits the key in
  the link, like the real one.
- **Streaming.** `_pages()` is a generator: it requests a page, yields its
  reports, and the page is discarded once counted. At most **one page is in
  memory** (about 28 MB of JSON). I did not use an incremental JSON parser
  (ijson): it would add a dependency to lower that peak, and it is not
  needed today.
- **Checkpoint.** After each page, `partial-<query>.json` stores the
  aggregated counts, how many reports were traversed, the expected total and
  the cursor of the next page **without the key**. If the run is interrupted
  (network, Ctrl-C), repeating the command resumes it. The file is deleted
  at the end. It only resumes if the API's live total is still the same; if
  the database was updated in the meantime, it starts over. I added it
  because an hour-long run lost to a network cut costs another hour.
- **Live total.** The total used to check completeness is requested from
  the API at that moment, not from the cache. A test found this: with the
  cached total, an old checkpoint would have been resumed on a different
  database.
- **Rate limit of 240 requests per minute.** `RateLimiter` uses a sliding
  60 s window. With 2.3 s pages the limit is never reached, but `limit=1`
  count queries could approach it.
- **Retries.** On 429, 5xx and network errors, exponential backoff (2, 4,
  8… s, capped at 120 s), honouring `Retry-After` when present. I removed the
  fixed 0.3 s pause between requests: the limiter replaces it. The default
  went from 6 to 8 retries (about 6 minutes of backoff in total) after the
  real runs below.
- **Progress.** On stderr: before starting, an estimate (reports, requests,
  GB, time); during the run, how many were traversed, the rate and the time
  remaining. It refreshes every 2 s in a terminal and every 30 s when output
  is redirected to a file.
- **`--max-download`.** The default went from 20,000 to 2,000,000
  (~1 h 25 min) so that both classes fit. The cap no longer protects the
  disk; it protects time. It is checked before any request, with the
  estimate in the message.
- **Adaptive page size (from the real runs).**
  - The anti-TNF traversal finished (1,604,337 reports). The rate started
    at about 530 reports/s and dropped overnight.
  - The NSAID traversal stopped twice with `504 Gateway Time-out`: first at
    70.1% (544,000 of 775,835) after exhausting the retries; then, on
    resuming, on the first page.
  - Diagnosis: not a server outage (a simple count answers in 1.2 s). It is
    *that* page: from there on the reports are huge (100 reports = 50 MB; a
    page of 1,000 piroxicam reports weighs 140 MB). openFDA's gateway cuts
    off at ~30 s, so `limit=1000` gives 504 and `limit=100` answers in
    3.5 s.
  - Fix: on a 504, the page size is divided by 4 without using up the
    retries (1000 → 250 → 62 → 15 → 10). After 5 good pages it doubles
    again. Since `search_after` is a cursor, changing `limit` neither skips
    nor repeats reports, and the final total check guarantees it anyway.
    3 new tests. Progress shows the page size when it is below 1,000.
  - The checkpoint worked as intended: each cut resumed from the 544,000
    reports already counted, without repeating work.

### 4.5 API key handling

- **Single source:** `OPENFDA_API_KEY`. The CLI has no `--api-key`, on
  purpose: an argument stays in the shell history and in `ps`. The client
  constructor accepts `api_key=` only so tests can use a fake key.
- **The key is not written anywhere:**
  - not in the cached URL, nor in the checkpoint cursor (`strip_api_key`);
  - not in error messages (`_redact`);
  - on a network error, the original `requests` exception, which carries the
    URL with the key, is not chained (`raise ... from None`).

  There is a test for each of these three paths.
- **Missing key.** Suspect mode stops with `ApiKeyMissingError` before
  requesting anything other than a count. The message explains where to get
  a key (free, only an email address) and how to export it. The CLI exits
  with code 2. If the role breakdown is already cached, no key is needed, so
  tests and CI run without one.
- **Tests never see the real key.** An `autouse` fixture removes it from
  each test's environment. Only `pytest --refresh-fixtures` uses it, reading
  it once when `conftest.py` loads.
- **`.gitignore`:** `.env`, `.env.*`, `*.env`, `.envrc`, `*.key`,
  `*.secret`, `secrets/`, `.openfda*` and `openfda_key*`. Also checkpoints
  (`partial-*.json`, `*.tmp`), which hold partial counts and must not be
  versioned.
- **Fixture test:** no fixture contains `api_key` or fields of a raw report,
  and no checkpoints are mixed in with them.
- **Check:** `git log -p | grep -c <key>` must give 0.

### 4.6 Measurements of the role axis

**(a) Role composition of the numerator in the four known pairs** (exact:
18,842 reports downloaded and classified; 0 unclassified):

| Pair | a (any) | drug suspect | only concomitant/interacting |
|---|--:|--:|--:|
| anti-TNF + TUBERCULOSIS | 5,149 | 5,082 (98.7%) | 67 (1.3%) |
| NSAIDs + GI HAEMORRHAGE | 6,975 | 4,950 (71.0%) | 2,025 (29.0%) |
| NSAIDs + GASTRIC ULCER | 3,709 | 2,882 (77.7%) | 827 (22.3%) |
| NSAIDs + MELAENA | 3,009 | 2,422 (80.5%) | 587 (19.5%) |

Before the API key, the suspect PRR of these pairs **could not be
computed**: the denominator was missing. I did not estimate anything to fill
it.

**(b) Full any-vs-suspect PRR for two NSAIDs whose denominator fit under the
first cap** (ketoprofen 13,429 reports; piroxicam 6,402):

| Drug + event | any: a / a+b | PRR any (95% CI) | suspect: a / a+b | PRR suspect (95% CI) | Ratio |
|---|--:|---|--:|---|--:|
| ketoprofen + GI HAEMORRHAGE | 125 / 13,429 | 2.34 (1.97–2.79) | 59 / 5,645 | 2.63 (2.04–3.39) | 1.12 |
| ketoprofen + GASTRIC ULCER | 92 / 13,429 | 7.61 (6.21–9.34) | 58 / 5,645 | 11.40 (8.82–14.73) | 1.50 |
| ketoprofen + MELAENA | 114 / 13,429 | 8.15 (6.79–9.79) | 72 / 5,645 | 12.23 (9.71–15.39) | 1.50 |
| piroxicam + GI HAEMORRHAGE | 72 / 6,402 | 2.83 (2.25–3.56) | 43 / 1,695 | 6.39 (4.75–8.58) | 2.26 |
| piroxicam + GASTRIC ULCER | 35 / 6,402 | 6.06 (4.35–8.43) | 22 / 1,695 | 14.38 (9.49–21.78) | 2.37 |
| piroxicam + MELAENA | 22 / 6,402 | 3.29 (2.16–4.99) | 18 / 1,695 | 10.16 (6.41–16.08) | 3.09 |

Only 42% of ketoprofen reports and 26% of piroxicam reports list the drug as
suspect. Counting concomitant use dilutes the signal by a factor of 1.1 to
3.1. `tests/test_role_axis.py` encodes this (suspect PRR > any PRR in all
six cases).

**(c) Exact role axis in the four known pairs (with key).** Both
denominators were traversed and their caches saved to the fixtures:
anti-TNF 1,604,337 reports; NSAIDs 775,835 reports, with two 504 cuts
resumed from the checkpoint. The numerators were already available. Before
starting I checked that the live totals (N, both classes, the four `a`
cells) were identical to the fixtures: same 2026-12-04 snapshot. In no
report of the two denominators was the drug left unclassified
(`unmatched = 0`). What went into the fixtures: 2 `roles-*.json` files of
about 400 bytes each, with counts only.

| Class + event | PRR any (95% CI) | PRR suspect (95% CI) | Ratio | a: % suspect | a+b: % suspect |
|---|---|---|--:|--:|--:|
| anti-TNF + TUBERCULOSIS | 8.10 (7.82–8.39) | 8.18 (7.89–8.47) | 1.01 | 98.7 | 97.2 |
| NSAIDs + GASTROINTESTINAL HAEMORRHAGE | 2.38 (2.32–2.44) | 3.78 (3.67–3.89) | 1.59 | 71.0 | 44.4 |
| NSAIDs + GASTRIC ULCER | 6.33 (6.11–6.56) | 10.73 (10.32–11.16) | 1.70 | 77.7 | 44.4 |
| NSAIDs + MELAENA | 4.13 (3.98–4.30) | 7.43 (7.12–7.75) | 1.80 | 80.5 | 44.4 |

- **Reading.** What moves the PRR is the **denominator**, not the
  numerator. For NSAIDs, moving to suspect only, the numerator loses 20% to
  29% of the cases, but the denominator loses 56%. More than half of NSAID
  reports mention them as concomitant.
- For NSAIDs, the 95% CIs of any and suspect do not overlap. For anti-TNF
  they overlap: role is irrelevant in that pair.
- **Tests (`tests/test_role_axis.py`).** Regression of the exact suspect PRR
  of the four pairs: 8.177; 3.781; 10.733; 7.427, tolerance 0.0005 (rounding
  only, same criterion as Test A). Breakdown of both denominators: it adds up
  to the total and `unmatched = 0`. NSAIDs: the suspect/any ratio is between
  1.5 and 1.9 and the CIs do not touch. anti-TNF: the change is below 2% and
  the CIs overlap. No existing test changed.
- **Open question.** Class sensitivity in suspect mode costs one traversal
  per member, on the order of hours for both classes. Is it worth it to
  cross the role and class axes? (The quarterly files make this cheaper; see
  the README's future work.)

---

## 5. Event-term grouping

### 5.1 Format and interface

- **Decision.** Groups are data: `src/faers_signal/data/event_groups.toml`.
  TOML because `tomllib` is in the standard library since 3.11, it is
  readable, it allows comments to justify inclusions, and adding a group
  does not touch code. Each group has `description`, `terms` and `excluded`
  (what was deliberately left out, with the reason). The CLI accepts a
  single PT or a group name in `--event`, and outputs list the group's PTs
  (`event_terms` column).
- **These are my own lists, not MedDRA SMQs** (SMQs are licensed).

### 5.2 Group contents

- **Tuberculosis (`tuberculosis_all`):** 15 PTs, latent tuberculosis
  included. Miliary tuberculosis does not exist as a PT in FAERS (it is an
  LLT under `DISSEMINATED TUBERCULOSIS`). **I excluded test results**
  (`TUBERCULIN TEST POSITIVE`, positive IGRA, positive M. tuberculosis
  complex test): they are screening, not disease, and patients about to
  start an anti-TNF are tested by protocol.
- **GI haemorrhage (`gi_haemorrhage`):** includes haematemesis, melaena and
  haematochezia (signs of digestive bleeding). **I excluded `RECTAL
  HAEMORRHAGE`** (43,004 reports, many of local cause) because it would
  dominate the group.
- **Gastric ulcer (`gastric_ulcer`):** includes `GASTRIC ULCER HELICOBACTER`
  (95 reports) because it is still a gastric ulcer. **I excluded `PEPTIC
  ULCER`** (location unspecified) and `DUODENAL ULCER`. A separate
  `peptic_ulcer` group is possible.
- All PTs were checked against openFDA (they exist in FAERS). Three I tried
  do not exist and are not included: `MILIARY TUBERCULOSIS`, `TUBERCULOUS
  PERICARDITIS`, `DUODENAL HAEMORRHAGE`.

### 5.3 Measurement (any role, 2026-12-04)

| Pair | Single PT: a / a+c | PRR (95% CI) | Group: a / a+c | PRR (95% CI) | Ratio |
|---|--:|---|--:|---|--:|
| anti-TNF + tuberculosis | 5,149 / 12,855 | 8.10 (7.82–8.39) | 9,576 / 23,682 | 8.23 (8.02–8.45) | 1.02 |
| NSAIDs + GI haemorrhage | 6,975 / 83,674 | 2.38 (2.32–2.44) | 20,513 / 215,888 | 2.74 (2.71–2.78) | 1.15 |
| NSAIDs + gastric ulcer | 3,709 / 19,028 | 6.33 (6.11–6.56) | 5,158 / 25,524 | 6.62 (6.42–6.82) | 1.05 |
| NSAIDs + melaena | — | — | — | — | n/a |

Grouping almost doubles the tuberculosis cases, but the PRR changes by 2%:
the added PTs have the same disproportion as the generic PT. In GI
haemorrhage the effect is larger (+15%), because the group adds terms such
as haematemesis and ulcer haemorrhage, more specific to the NSAID mechanism.
In these pairs grouping mainly narrows the interval. Melaena is a single PT
and has no group of its own (it is included in `gi_haemorrhage`).

### 5.4 Name collision between a group and a PT

- **Evidence.** With the group named `tuberculosis`, `--event TUBERCULOSIS`
  (the PT) resolved to the group, because the lookup ignores case.
- **Decision.** The group was renamed **`tuberculosis_all`** and the loader
  now rejects any group name equal to a known PT. Limitation: it can only
  compare against the PTs listed in the TOML, not against all of MedDRA.
- **Open question.** Review the exclusions (`RECTAL HAEMORRHAGE`, TB
  screening tests, `PEPTIC ULCER`) and decide on a `peptic_ulcer` group.

---

## 6. Class composition

### 6.1 Function and subcommand

`faers_signal.sensitivity.class_sensitivity(client, drugs, event_terms,
class_label=..., drug_role=...)` returns a `ClassSensitivity` with
`class_result` (the pair with the whole class), `members` (one result per
drug), the min/max PRR and their ratio, and `excluded` (members left out of
the range, with the reason). The summary logic (`summarize`) is pure, with
no network, and is tested with hand-computed tables. Subcommand:
`faers-signal class-sensitivity --drug <class> --event <PT|group>`. It
writes `class_<class>_<event>.csv` (one `class` row and one per `member`) and
the `.md`.

- Members with **a = 0** are reported but left out of the range (the ratio
  would be infinite), with the reason in `range_note`. Members with an
  **invalid table** are also listed with the reason. Nothing is dropped
  silently.
- **CLI with subcommands** (`pairs`, `class-sensitivity`). If the first
  argument is not a subcommand, `pairs` is assumed, so older examples keep
  working. Open question: whether to drop that compatibility to simplify.

### 6.2 First measurement, without a case floor

| Class + event | Class PRR | Min PRR (drug) | Max PRR (drug) | max/min |
|---|---|---|---|--:|
| anti-TNF + TUBERCULOSIS (PT) | 8.10 | 3.08 (etanercept) | 16.04 (infliximab) | 5.20 |
| anti-TNF + tuberculosis_all (group) | 8.23 | 2.65 (etanercept) | 17.80 (infliximab) | 6.72 |
| NSAIDs + GASTROINTESTINAL HAEMORRHAGE | 2.38 | 0.94 (nabumetone, a=24) | 3.85 (indomethacin) | 4.10 |
| NSAIDs + GASTRIC ULCER | 6.33 | 1.03 (nabumetone, a=6) | 7.61 (ketoprofen) | 7.37 |
| NSAIDs + MELAENA | 4.13 | 1.04 (nabumetone, a=7) | 8.15 (ketoprofen) | 7.83 |

Per drug (anti-TNF + TUBERCULOSIS, single PT):

| Drug | a | a+b | PRR (95% CI) |
|---|--:|--:|---|
| infliximab | 2,059 | 247,395 | 16.04 (15.30–16.81) |
| golimumab | 495 | 86,570 | 9.70 (8.87–10.61) |
| certolizumab pegol | 427 | 119,210 | 6.03 (5.48–6.64) |
| adalimumab | 1,567 | 724,555 | 3.90 (3.69–4.11) |
| etanercept | 1,062 | 597,169 | 3.08 (2.90–3.28) |

- **Reading.** The anti-TNF class PRR is an average weighted by report
  volume. Adalimumab and etanercept add up to 1.32 M mentions against 1.60 M
  class reports (one report can mention more than one anti-TNF), and they
  have the lowest PRRs, so the "class signal" (8.10) describes no member:
  infliximab doubles it and etanercept is below half. There is a plausible
  biological explanation (monoclonal antibodies vs a receptor fusion
  protein), but it is **outside the scope of this repo** (it belongs to the
  mechanistic layer, still undefined). Notoriety bias is also possible: the
  association with TB was first described with infliximab (Keane et al.,
  *N Engl J Med* 2001;345(15):1098–1104, doi:10.1056/NEJMoa011110), which
  may have stimulated its reporting.

### 6.3 Case floor for the max/min ratio

- **Context.** The max/min ratio uses point estimates and ignores
  precision. For NSAIDs the minimum was set by nabumetone with 6–24 cases,
  whose 95% CI includes 1. A small member with a noisy PRR can inflate the
  ratio. At first I did not add a size filter (it would be another analyst
  decision), but every row carried its `a` and CI. The early README
  headline said ×7.8, which came from NSAIDs + melaena with nabumetone
  (7 cases) setting the minimum, while the anti-TNF example gave 5.2: the
  headline and the example came from different pairs, and the headline was
  noise.
- **Options.** A minimum number of cases (for example a < 10), or a ratio
  that takes the CIs into account.
- **Decision.** A case floor; no CI-based ratio for now.
  `ClassSensitivity` reports two ratios:
  - `ratio` (the main one): only members with `a >= min_cases`;
  - `ratio_all`: all members with `a > 0`.

  If fewer than two members reach the floor, `ratio` is `None` and says so;
  it does not raise. **Default floor: 30**, changeable with `--min-cases`.
  Members below the floor appear in the console, in the Markdown (with
  their a and 95% CI) and in the CSV, with the reason in `range_note`.
  `prr_min` and `prr_max` now refer to the floor; the values over all
  members are `prr_min_all` and `prr_max_all`. This is an API change I did
  not hide behind aliases: the repo has no external users.
- **Evidence (any role, 2026-12-04): max/min ratio by floor.**

  | Class + event | no floor | ≥ 10 | **≥ 30** | ≥ 50 | ≥ 100 |
  |---|--:|--:|--:|--:|--:|
  | anti-TNF + TUBERCULOSIS | 5.20 | 5.20 | **5.20** | 5.20 | 5.20 |
  | anti-TNF + tuberculosis_all | 6.72 | 6.72 | **6.72** | 6.72 | 6.72 |
  | NSAIDs + GASTROINTESTINAL HAEMORRHAGE | 4.10 | 4.10 | **1.96** | 1.96 | 1.96 |
  | NSAIDs + GASTRIC ULCER | 7.37 | 1.90 | **1.90** | 1.90 | 1.64 |
  | NSAIDs + MELAENA | 7.83 | 5.45 | **5.45** | 5.45 | 4.64 |

  - **anti-TNF:** robust. Every member has hundreds of cases and the floor
    changes nothing.
  - **NSAIDs:** the floor matters. Between 10 and 50 the result is stable;
    at 100 it moves again, because real members such as etodolac,
    piroxicam or indomethacin drop out, not just noise. That 30 sits on a
    plateau makes it defensible, but the number still depends on a choice
    without literature support. The README says so.
  - Without the noise, NSAIDs are fairly homogeneous for GI haemorrhage and
    gastric ulcer (ratio ~2). The real spread in the class is in melaena and
    in the anti-TNF drugs.
- **Headline.** The README headline became "up to ×5.5" (NSAIDs + melaena,
  meloxicam 1.49 vs ketoprofen 8.15), the maximum of the README table,
  which uses single PTs. `anti-TNF + tuberculosis_all` gives 6.72, higher,
  but it mixes the grouping axis with the class axis. The README no longer
  ranks the axes at all (section 10.3).
- **Test.** A test in `tests/test_class_sensitivity.py` checks on the
  fixtures that, for NSAIDs + gastric ulcer, the ratio goes from more than 7
  without a floor to less than 2 with the floor.
- **Open question.** Keep the floor fixed, or report the ratio as a curve
  over floors?

---

## 7. Non-clinical terms in the top-N ranking

- **Context.** `--top N` returned terms that are not clinical events (with
  infliximab: `OFF LABEL USE`, `DRUG INEFFECTIVE`, `CONDITION AGGRAVATED`)
  and events that are really the indication (indication bias).
- **Decision.** An explicit list in `src/faers_signal/nonclinical.py`, in
  four categories: product use / medication error, lack of efficacy,
  product or device quality, and exposure without an event. 22 terms. I saw
  them in real rankings (infliximab, adalimumab, ibuprofen) or they are
  direct variants of those.
  - **By default** `--top N` returns N *clinical* events: it asks the API
    for N + 22 terms (at most 100, the cap without a key) and skips the
    non-clinical ones.
  - **Nothing is dropped silently.** Skipped terms are printed to stderr,
    appear in the "excluded from the ranking" section of the Markdown, and
    are saved to `faers_<drug>_ranking.csv`: the API's full ranking with the
    columns `non_clinical` and `included`. The results CSV has a
    `non_clinical` column.
  - `--include-non-clinical` analyses them and flags them as `True`.
  - A non-clinical term requested **explicitly** with `--event` is
    analysed (the user named it), flagged, and a warning goes to stderr.
  - If fewer than N clinical events remain after the exclusion, there is a
    warning.
- **Lack of efficacy** (`DRUG INEFFECTIVE`, `TREATMENT FAILURE`, …) is on
  the list. In regulatory pharmacovigilance lack of efficacy *is*
  reportable (it can point to a quality or biosimilarity problem); I
  exclude it here because it is not toxicity. Open question: in biologics
  and biosimilars it is a signal in itself.
- **I did not filter `CONDITION AGGRAVATED` or the indications**
  (`RHEUMATOID ARTHRITIS`, `CROHN^S DISEASE`, `PSORIASIS`), which rank high
  for anti-TNF drugs. They are clinical, but confounded by indication: the
  patient has the disease the drug is taken for. Filtering them requires
  knowing each drug's indication, which is another layer (see the README's
  future work).
- **`DRUG INTOLERANCE`** stays clinical (it describes a reaction, if
  vaguely).

---

## 8. Quarterly ASCII files

### 8.1 Starting constraints

- **Decisions made before building.** DuckDB for storage and queries;
  deleted cases applied up to the end of the range, configurable; a drug
  present only in an excluded role goes to "other drug", configurable; LAERS
  and FAERS numbers treated as the same case only if FDA documents it. I
  also added `date_field` and `drug_match = "contains"`.
- **Blinding.** I did not analyse any pair from the separate study protocol
  (semaglutide, GLP-1 agonists, finasteride, SGLT2 inhibitors). On real data
  I only ran: the ingestion of 2012Q3, 2012Q4, 2026Q3 and 2019Q1–Q4
  (structure and row counts), a comparison of LAERS/FAERS identifiers, and
  the slow infliximab + tuberculosis test (a pair already analysed in this
  repo).

### 8.2 Reading in Python, not directly in DuckDB

- **Evidence.** DuckDB 2.0.1 rejected `drug12q4.txt` ("File is not latin-1
  encoded", because of the BOM) and cannot report what it does with
  irregular rows.
- **Decision.** Python reads line by line and counts four things: an extra
  trailing `$`, split rows, rejected rows (with a sample) and lines read as
  latin-1. DuckDB only writes Parquet and queries.
- **Evidence from real zips.** In the zips tested, lines = rows + header in
  all seven tables, with no rejections. In LAERS, 100% of rows have the
  extra trailing `$`.
- **A short row followed by a complete one is not merged with it.** Only
  the short row is rejected. The first version merged them and lost the good
  row; a test caught it.

### 8.3 Deduplication and counting unit

- **Counting unit:** the case with `fda` and `latest_primaryid`; the report
  (each version in each quarter) with `none`.
- **FDA rule.** Highest CASEVERSION, then latest FDA_DT, then highest
  PRIMARYID (compared as a number) and, as the last tie-break, the most
  recent quarter. That last step covers FAQ 29: the same version published
  in 2012Q4 and 2013Q1, "the latest record will contain the most complete
  information".
- **LAERS.** It has no CASEVERSION (left NULL), so the same rule reduces to
  latest FDA_DT and, on ties, highest ISR. It rests on FAQ 1: each ISR is a
  version of the CASE, and "the latest ISR represented the most current
  information".
- **Demographic deduplication: not implemented.** Some papers deduplicate by
  matching demographics (event date, sex, age, country, drugs, PT). I
  decided not to implement it without a reference paper that fixes the
  fields and the matching criterion. `DEDUP_RULES` in `quarterly/dedup.py`
  allows adding the rule without changing the rest.

### 8.4 Deleted cases

- **Default.** `range_end`, except with `dedup_rule = "none"`, where it
  becomes `ignore`: an "undeduplicated" analysis in a paper almost never
  applies deletions. The resolved value goes into the run record.
- **LAERS.** Deletion lists are FAERS CASEIDs and are not applied to LAERS
  cases unless the numbering spaces are merged.
- **Bug found by the slow test: deletion lists with other names.**
  - The pattern expected `DELETE19Q1.txt`, as in 2026Q3. The 2019 zips have
    `deleted/ADR19Q1DeletedCases.txt`, and 2019Q1 also has
    `deleted/AllDeletedCases.txt`, cumulative, with 83,845 lines. They were
    ignored **without warning**.
  - Fix: any `.txt` inside `deleted/` or with "delete" in its name is
    recognized, several per zip are accepted, and the list each CASEID came
    from is stored. Any unrecognized `.txt` is reported as a warning.
  - `PARSER_VERSION` went to 2, which changes the data hash of old run
    records (on purpose).
  - Effect on 2019: from 0 deleted cases to 5,147.
  - Caveat on 2019Q1: with `range_end`, `AllDeletedCases.txt` enters any
    range ending in 2019Q1 or later. It is what was published; I note it
    because it is a cumulative historical list, not just that quarter's.

### 8.5 Period and dates

- `quarters` defines the files loaded. `date_field` and `period` filter
  after deduplication, by the date of the chosen version.
- Partial dates: YYYYMM is placed on day 1 and YYYY on 1 January, as LAERS
  did (FAQ 3). They are counted.
- `period` together with `date_field = "quarter"` is an error, not ignored.
- `date_field = "init_fda_dt"` was added later (section 9.4).
- **First FAERS extract.** 2012Q4 covers 2012-08-28 to 2012-12-31 and
  includes periodic reports from July and August 2012 (README.doc, 2012Q4).
  A 2012Q3–2012Q4 range with `date_field = "quarter"` may count versions
  from the same period in both databases. Open question.

### 8.6 Drug matching, combinations, comparator, roles

- **`drug_fields`.** The base rule is `prod_ai_then_drugname`. But since
  `drug_names` accepts both active ingredients and brand names, and a brand
  is almost never in PROD_AI, under that rule a brand would only match in
  rows without PROD_AI. So I added `drug_fields = "both"`. The result
  reports how many cases matched through each field.
- **Combinations.** PROD_AI is split on `\` and one matching component is
  enough (`include_combinations = true`). DRUGNAME is not split: it has no
  standard separator.
- **Comparator as a list.** It uses the same roles as the drug
  (`comparator_roles` configurable). A case with both the drug and a
  comparator goes to the drug row.
- **Role DN.** "Drug Not Administered" exists from 2024Q4 and is accepted in
  `roles`.

### 8.7 Filters and LAERS countries

- A missing value excludes the unit and is counted separately from "out of
  range". LAERS has no OCCR_COUNTRY.
- LAERS's REPORTER_COUNTRY has full names ("UNITED STATES"). FAERS uses ISO
  and, from 2021Q4, GENC (ASC_NTS). At first I did not map names to codes,
  so a `country = ["US"]` filter left out all of LAERS with
  `reporter_country`. I then added a mapping table:
  - **Table:** `src/faers_signal/data/laers_countries.toml`, version 1. 132
    names, taken from the 133 distinct `REPORTER_COUNTRY` values in
    `aers_ascii_2012q3.zip`. Before writing it I checked that the keys match
    those names exactly and that no code is repeated.
  - **No equivalent, on purpose:** "European Union" (1 report). EU is not an
    assigned ISO 3166-1 code. Doubtful cases I resolved:
    "CROATIA (local name: Hrvatska)" → HR; "SLOVAKIA (Slovak Republic)" →
    SK; "SWAZILAND" → SZ (now Eswatini, same code); "MACEDONIA, THE FORMER
    YUGOSLAV REPUBLIC OF" → MK; "PALESTINIAN TERRITORY, OCCUPIED" → PS;
    "TAIWAN, PROVINCE OF CHINA" → TW; "CURACAO" → CW.
  - **Where it is applied:** at computation time (step 1b of
    `compute_counts`), not at ingestion. The Parquet keeps the original
    value and nothing needs re-ingesting if the table changes. In the
    working table the original is kept in `reporter_country_original`. The
    table's sha256 goes into `code.laers_country_map_sha256` of each record.
  - **Names without an equivalent** keep the name, so a filter by code
    counts them as "out" and not as "missing". They are reported in
    `details.laers_country_map.unmapped` with their DEMO row count (before
    deduplication).
  - **Real 2012Q3 data:** 136,203 LAERS rows. 135,858 were converted, 344
    have no country and 1 has no equivalent.
  - **Limit:** I only saw the 2012Q3 names. Other LAERS quarters
    (2004–2012) may bring new names: they will appear in `unmapped` and
    will have to be added to the table, bumping its version.
  - **Fixtures:** the synthetic case L5001 went from "JAPAN" to "European
    Union", to cover a name without an equivalent. No count in existing
    tests changed. 2 tests added.

### 8.8 Synthetic fixtures

Synthetic zips are generated in each test session, with no versioned zips.
Intermediate quarters are empty because a range requires every quarter. The
test session takes about 16 s, against 3 s before.

### 8.9 Is the same LAERS/FAERS number the same case?

- **Context.** Whether a LAERS `CASE` keeps its number as a FAERS `CASEID`
  decides whether cases spanning the 2012 transition can be deduplicated.
- **Where I looked.** The FDA QDE page (nothing on case numbers);
  `README.doc`, `FAQs.doc` and `ASC_NTS.doc` from the 2012Q4 zip;
  `ASC_NTS.pdf` and `FAQs.pdf` from the 2026Q3 zip (revised January 2025 and
  October 2024); `README.doc` and `Asc_nts.doc` from the 2012Q3 zip.
- **Closest documentation.**
  - **ASC_NTS, table G** maps the LAERS `CASE` FIELD to the FAERS `CASEID`
    field. It is an equivalence of fields, not of values.
  - **FAQ 7:** "When we transferred LAERS data into the FAERS database...":
    the data was migrated.
  - **2012Q3 README**, about future FAERS cases: "When an event has a follow
    up report it will retain the same case number but have a new sequential
    version number".
  - **Against:** the LAERS documentation example is "ISR 3078140" and the
    FAERS one is "Case 3078140 version 1", which suggests that in the
    migration an ISR may have become a case number.
- **Empirical evidence (no documentary value), 2012Q3 and 2012Q4 zips.**
  - **13,021 LAERS `CASE` numbers reappear as `caseid` in 2012Q4.** In the
    samples reviewed, age, sex and event date match, and `init_fda_dt` is
    before 2012.
  - **4,732 LAERS ISRs also match some FAERS `caseid`.** The numberings
    overlap.

  This suggests that case numbers were preserved, but does not prove it.
- **Decision.** `merge_laers_faers` is configurable and **off by default**.
  The evidence is documented in the docstring of `quarterly/dedup.py`, in
  the README's options table and here.
- **Open question.** Is this evidence enough to turn it on for a study, or
  should the question go to FDA?

---

## 9. Reconciling the quarterly files with openFDA

`tests/test_quarterly_vs_openfda.py` is a slow test outside CI. It compares
infliximab + tuberculosis in 2019 between the ASCII files (2019Q1–Q4, FDA
rule, all roles) and openFDA, with a ±15% tolerance that is my choice. The
tolerance was never changed. The comparison went through three
configurations.

### 9.1 First configuration: generic name, most-recent-version date — fails

- **Configuration.** ASCII: `fda_dt` in 2019, `contains INFLIXIMAB`.
  openFDA: `generic_name`, `receiptdate` in 2019 ("Date that the most recent
  information in the report was received by FDA", according to
  open.fda.gov/fields/drugevent.yaml). Most recent version against most
  recent version.
- **Result.** ASCII: a = 150, a+b = 19,682. openFDA: a = 76, a+b = 13,156.
  The test failed; since it is outside CI, CI stayed green.
- **First diagnosis.** I looked up the 150 CASEIDs in openFDA by
  `safetyreportid`; all are there. 75 match the openFDA query (which gives
  76). About 47 have TUBERCULOSIS and a drug with `activesubstancename`
  INFLIXIMAB but **no `openfda` block**, so no `generic_name`. The names are
  `INFLIXIMAB, RECOMBINANT` (49 entries), `REVELLEX`, `REMSIMA`,
  `BIO-MANGUINHOS INFLIXIMABE` and `INFLIXIMAB HOSPIRA`, products and names
  not in the US SPL. About 28 have their latest version in 2020–2024. The
  biosimilars by PROD_AI are 2 cases (INFLIXIMAB-DYYB) and explain nothing.
  Conclusion at the time: not an ASCII pipeline error; openFDA's
  `generic_name` search misses about 31% of this pair's cases for lack of
  harmonization. The ~47 / ~28 split was later corrected (§9.5).

### 9.2 Second configuration: active substance on both sides — still fails

- **Configuration.** openFDA:
  `patient.drug.activesubstance.activesubstancename:"infliximab"`. ASCII:
  `drug_fields = "both"`, `contains INFLIXIMAB`. Unchanged: 2019,
  `receiptdate` vs `fda_dt`, all roles, FDA rule, ±15%.

  | Source | a | a+b |
  |---|--:|--:|
  | ASCII | 150 | 19,682 |
  | openFDA | 118 | 14,813 |
  | Ratio | 0.79 | 0.75 |

- Of the 150 ASCII cases, **117** have a 2019 `receiptdate` and tuberculosis
  in openFDA (75 with `generic_name` infliximab + 42 without an `openfda`
  block). The move to active substance recovered exactly the unharmonized
  cases. The remaining **33** have their latest version in 2020 (16), 2021
  (8), 2022 (5), 2023 (3) or 2024 (1): openFDA keeps only the latest version
  of each case, while the 2019 ASCII files carry the 2019 version.
- In `a+b` the same happens, and a larger effect is reasonable: a year of
  files accumulates versions that were later updated, and deletions
  published after 2019, which openFDA already applied, also weigh in. I did
  not break it down case by case (19,682 cases).
- **Options to close the gap.** (a) Load later quarters (2020–2026) in ASCII
  and apply all deletion lists, so the chosen version is the latest as of
  today, as in openFDA; (b) compare by first-version date (`receivedate` vs
  `init_fda_dt`). I chose (b) (§9.4).

### 9.3 Which date field each side was using

- **Evidence** (in `tests/test_quarterly_vs_openfda.py`). openFDA:
  `PERIOD = "receiptdate:[20190101 TO 20191231]"`; according to
  open.fda.gov/fields/drugevent.yaml, `receiptdate` is the date of the MOST
  RECENT information. ASCII: `date_field = "fda_dt"`, the FDA_DT of the
  version chosen by the FDA rule within 2019Q1–Q4. Both sides used the date
  of the most recent version, not `receivedate`.
- **Case by case.** For each of the 150 ASCII cases I downloaded from
  openFDA (by `safetyreportid`) the `receivedate`, the `receiptdate`, the
  version, whether any drug has `activesubstancename` with INFLIXIMAB and
  whether TUBERCULOSIS is present. On the ASCII side I took `init_fda_dt`
  and `fda_dt` of the chosen version.
  - openFDA counts **117** of those 150 (2019 receiptdate + infliximab +
    TB). Its total is 118: one more case that is not among the 150. So the
    missing cases are **33**, not 32 (the net difference 150 − 118).
  - **All 33 have a `receiptdate` after 2019:** 16 in 2020, 8 in 2021, 5 in
    2022, 3 in 2023 and 1 in 2024. One of them also no longer has
    TUBERCULOSIS in its latest version.
  - **First version:** 29 of the 33 were first received in 2019. The other
    4 earlier: 2010, 2017 (2) and 2018. They are in the 2019 files because
    of an update that year, and were updated again later.
  - **`init_fda_dt` = `receivedate`:** they match exactly (YYYYMMDD) in all
    150 cases, empirical confirmation that they are the same field.
- **Conclusion.** The explanation "updated after 2019; openFDA only has the
  latest version" is correct. Only the number changes: 33 cases, not 32 or
  ~28. The earlier ~28 came from the `generic_name` search.

### 9.4 `date_field = "init_fda_dt"`, and the test passes

- **New option.** `date_field = "init_fda_dt"`, the date FDA received the
  first version of the case. It is read from the version chosen by
  deduplication, like the other dates. LAERS does not have the field, so
  there it counts as a missing date (reported, not dropped silently).
- **Fixtures.** `init_fda_dt` used to copy each version's `fda_dt`. It is
  now the `fda_dt` of the case's first version, as in real data. No existing
  count changed.
- **New test.** Case 1001 (first version in 2012Q4, chosen version from
  2019Q1) enters with `init_fda_dt` in 2012Q4 and not with `fda_dt`. In the
  fixtures, period 2012Q4 gives N = 5 with `init_fda_dt` and N = 4 with
  `fda_dt`.
- **Configuration of the slow test.** As before except for the dates:
  openFDA filters by `receivedate:[20190101 TO 20191231]` and ASCII by
  `date_field = "init_fda_dt"`, period 2019. **It passes:**

  | | ASCII | openFDA | ASCII / openFDA |
  |---|--:|--:|--:|
  | a | 135 | 137 | 0.985 |
  | a+b | 15,724 | 16,617 | 0.946 |

- **Difference in `a`, case by case.** I crossed the openFDA
  `safetyreportid`s with the ASCII CASEIDs: 134 match.
  - Only in openFDA (3):
    - **15976328** is on a 2019 deletion list (ASCII removes it), but openFDA
      still publishes it, with version 2 from February 2019.
    - **16872340** (first version received 2019-10-01) and **16939086**
      (2019-10-20) do not appear in any 2019 file. Verified below (§9.6).
  - Only in ASCII (1): **16030466**. In 2019 the PT was TUBERCULOSIS; its
    version 4 (received January 2023) changed it to "Disseminated
    tuberculosis", so openFDA no longer counts it with the exact PT.
- **Difference in `a+b` (−5.4%).** Not broken down case by case (about
  16,000). Expected causes are the same: cases received at the end of 2019
  and published in 2020 extracts, later updates that add infliximab, and
  differences in the deletion lists.

### 9.5 Final breakdown of the 150 cases (most-recent-version date)

I recalculated the breakdown of the 150 cases (`receiptdate` vs `fda_dt`)
with mutually exclusive categories, in this order:

| Category | Cases |
|---|--:|
| 2019 `receiptdate` + TB + `generic_name` infliximab (counted by openFDA) | 75 |
| 2019 `receiptdate` + TB + `activesubstancename` infliximab, no `generic_name` | 42 |
| `receiptdate` after 2019 (5 of them also without `generic_name`) | 33 |
| **Total** | **150** |

- openFDA's total is 76. The case not among the 150 is **15976328**, which
  is on a 2019 deletion list.
- The earlier "~47" and "~28" came from a query that classified by
  harmonization first, did not separate the categories cleanly, and had 2
  results outside the 150. The README warning now states which date field
  each comparison uses and cites the equivalent comparison: 135 vs 137.

### 9.6 The two cases received in October 2019

- I downloaded 2020Q1–Q2. `faers_ascii_2020Q1.zip` and
  `faers_ascii_2020Q2.zip` were ingested with no rejected rows.

  | CASEID | First version received (`init_fda_dt`) | First extract where it appears | Versions in the extracts |
  |---|---|---|---|
  | 16872340 | 2019-10-01 | 2020Q1 | v3 (FDA_DT 2020-01-06) |
  | 16939086 | 2019-10-20 | 2020Q1 | v14 (2020-03-30), and v17 (2020-06-05) in 2020Q2 |

  - **No version of these cases is in a 2019 file.** Versions 1–2 of the
    first and 1–13 of the second never appeared in any extract.
  - **The 2020 versions already carry what openFDA counts:** infliximab as
    PS and SS (INFLIXIMAB and INFLIXIMAB-DYYB, respectively) and the PT
    Tuberculosis.
  - **They are on no deletion list** from 2019 or 2020Q1–Q2.
- **Correction to my earlier hypothesis.** It is not that "the first version
  entered a 2020 extract". The first version never entered. The case was
  first published in 2020Q1, with a later version.
- **What FDA says.** `FAQs.pdf` from the 2020Q1 zip (dated 2020-04-29),
  FAQ 2:
  - "It is possible that a case being updated during a specific quarter to
    add a subsequent version to the Case will not appear in the QDE output
    for that particular quarter if it is not yet completed when the QDE
    output files are prepared. This case will appear in a subsequent
    output, most likely the following quarter."
  - "Another scenario may occur where a version 2 of a case may result in
    not receiving a version 1 of the case. This would occur if version 1 is
    both received and updated within a quarter. In that case, only the
    latest, most current, version 2 will appear in the QDE extract."
  - "In exceptional circumstances, cases may not show up in the extract in
    which they are expected. [...] In this situation the cases will show up
    in the next QDE extract."

  Both cases fit: received in 2019Q4, being updated when that extract was
  prepared, and published in the next one (2020Q1), only with the most
  recent version.
- **The same FAQ confirms the date equivalence the test uses:** "users can
  search for when the initial version of a case was received by FDA by
  using the <receivedate> XML tag or the INIT_FDA_DATE ASCII field. The
  <receiptdate> XML tag or the FDA_RCVD_DATE field in ASCII contains the
  FDA received date of the individual Case."
- **Consequence for studies by first-receipt date.** A period ending in
  quarter T also needs extract T+1, or the cases received in T that FDA
  published late are lost. The slow test does not do this (it loads only
  2019Q1–Q4) and I left it that way: ±15% absorbs it, and the test compares
  the same year on both sides.
- 2020Q1–Q2 stay in the data directory, outside the repo, next to 2019.

### 9.7 Late-publication warning with `date_field = "init_fda_dt"`

- **Options.** Load the next quarter automatically, or warn.
- **Decision.** Warn, without loading the next quarter.
  - **When:** with `date_field = "init_fda_dt"` and the last loaded quarter
    equal to (or earlier than) the last quarter of the period. The warning
    goes to `details.warnings`, to the Markdown report and to the console.
    It cites FAQ 2 and says which quarter should be loaded.
  - **Estimate**, in `details.late_publication`, from the loaded quarters
    only: for each quarter Q before the last one, count the FAERS cases with
    INIT_FDA_DT in Q that first appear in Q (on time) and in Q+1 (late);
    estimate = on time in the last quarter × late / on time.
  - **Limits of the estimate:** it covers cases in all of FAERS, before
    filters, not per cell; it underestimates, because it does not count
    cases published two or more quarters later; with a single loaded quarter
    there is no estimate, only the warning.
- **Evidence for 2019** (infliximab + TB, slow-test configuration):
  - 6.06% of the cases received in 2019Q1–Q3 were published one quarter
    late. For 2019Q4 it estimates about **20,804** cases.
  - Check, also loading 2020Q1: N goes from 1,409,225 to 1,425,640
    (+16,415 net) and `a` from 135 to **137**, which are the two October
    2019 cases (16872340 and 16939086).
  - The real net change is smaller than the estimate because the 2020Q1
    version of some cases changes them or moves them out of the period. The
    order of magnitude matches.
- **Tests.** 6 new: warning yes and no, no warning with other dates, the
  next quarter is not loaded, the estimate with hand-built data, and the
  case with no possible estimate.

---

## 10. Repository, tooling and documentation

### 10.1 Environment and repository

- **Python.** My system Python is 3.14; I run the tests in a local 3.12
  environment (`.venv312/`, ignored by git) created with mamba.
  `requires-python = ">=3.12"`, and CI uses 3.12.
- **Default branch:** `main` (renamed from `master`).
- **License:** MIT.
- **No CI badge** in the README yet.
- **Clean-clone check.** I repeated the CI conditions: clean clone,
  **non-editable** install in a fresh 3.12 environment, and pytest with the
  network blocked. Result: 129/129. I checked this because the package
  includes a data file (`event_groups.toml`, declared in `package-data`)
  that would break CI if it were missing from the wheel.
- **Real data** lives in `~/.local/share/faers-signal/quarterly`, outside
  the repo: zips 2019Q1–Q4 (~250 MB) and 2020Q1–Q2, their Parquet files,
  and the openFDA cache of the slow test.
- **Mechanistic plausibility layer:** deliberately not written; it is out
  of scope until defined.

### 10.2 Test-count history

| Stage | pytest |
|---|---|
| First version, anti-TNF range test left failing | 85 passed, 1 failed |
| Range test replaced by Tests A and B | 123 passed |
| Non-clinical terms, clean-clone check | 129 passed |
| Exact role axis with API key | 170 passed |
| Quarterly files | 259 passed, 1 deselected (slow test, failing) |
| LAERS country table | 261 passed, 1 deselected |
| `init_fda_dt` | 262 passed, 1 deselected (slow test passing) |
| Late-publication warning | 268 passed, 1 deselected |

No tolerance was adjusted to make a test pass.

### 10.3 README choices

- The sensitivity results come right after the causality box. The fixtures
  are described as a 2026-12-04 snapshot that changes when regenerated, and
  Test A is described as failing on purpose when that happens.
- The ±20% tolerance is written as a **choice of this project without
  literature support**, and the NSAID reference values as "no verified
  source". The term groups are documented as **own lists, not SMQs**. The
  non-clinical list is documented by category, with a link to the code.
- I ran the README examples offline, including `--drug-role suspect` with
  piroxicam, and the error message when suspect mode is not feasible
  (infliximab, under the first cap).
- **Summary of the axes.** The first headline (class up to ×7.8) was noise
  (§6.3). The second said class composition (up to ×5.5) and role (×1.6–1.8
  for NSAIDs, up to ×3.1 for one drug, ×1.01 for anti-TNF) move the PRR much
  more than term grouping (up to ×1.15). I replaced it with a per-axis
  description without a ranking, because the class-composition metric is a
  spread across drugs while the other two compare two versions of one
  decision, and four pairs varied one factor at a time cannot support a
  ranking. A full grid of decision combinations (vibration of effects) is in
  the README's future work.

---

## 11. Open questions

Collected from the entries above:

1. Aspirin and topical diclofenac in the NSAID class (§2.4).
2. A tolerance-based test for "d barely moves the PRR when d ≫ c" (§1.5).
3. Replace the NSAID ±20% known-truth tests with regression tests (§3.2).
4. Class sensitivity in suspect mode to cross the role and class axes
   (§4.6).
5. Term-group exclusions and a possible `peptic_ulcer` group (§5.4).
6. Case floor fixed at 30, or reported as a curve (§6.3).
7. Whether to keep the no-subcommand compatibility of the CLI (§6.1).
8. Lack of efficacy: excluded from the ranking, though it is a signal in
   biologics and biosimilars (7).
9. An indication layer for confounding by indication (7).
10. Masking as a fourth axis: exclude from the comparator row the drugs with
    a strong signal for the same event.
11. Whether the LAERS/FAERS evidence is enough to merge numbering spaces, or
    whether to ask FDA (§8.9).
12. The overlap between LAERS 2012Q3 and the first FAERS extract (§8.5).
13. Measure openFDA's harmonization loss for the other drugs in the repo
    (anti-TNF, NSAIDs), as a fourth "data source" axis (§9.1).
14. Demographic deduplication, if a reference paper fixes the fields (§8.3).
