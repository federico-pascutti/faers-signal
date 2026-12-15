> [!CAUTION]
> **Disproportionality is NOT causality.** A high PRR means the event was
> reported more often than expected, not that the drug causes it. FAERS has
> reporting bias, notoriety bias and duplicates, and it has no exposure
> denominator.

# faers-signal

[![tests](https://github.com/federico-pascutti/faers-signal/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/federico-pascutti/faers-signal/actions/workflows/tests.yml)

**What this is.** A learning and replication project. It reimplements the
standard processing of FAERS (the FDA Adverse Event Reporting System), from
both the public openFDA API and the FDA's quarterly ASCII files. The focus
is on making each analyst decision explicit, configurable and traceable. It
is not a new tool and it does not claim new results. For real analyses, use
the established tools listed under [Related work](#related-work).

*Language note: this README and [docs/DECISIONS.md](docs/DECISIONS.md) are
in English. Code comments, docstrings and CLI messages are in Spanish. The
original Spanish README is kept in [docs/README.es.md](docs/README.es.md).*

The project computes disproportionality statistics on FAERS. It has two
data sources: the public [openFDA](https://open.fda.gov/apis/drug/event/)
API and the FDA's **quarterly ASCII files**, which most published studies
use (see [FAERS quarterly files](#faers-quarterly-files-ascii)).

**The question it explores:** how much does the PRR of the same drug-event
pair change with three analyst decisions: the drug's role, the composition
of the drug class, and the grouping of event terms? The repo measures this
in four known drug-event pairs.

## How sensitivity is measured

This is a **one-factor-at-a-time** sensitivity analysis. One decision is
changed, everything else stays fixed, the PRR is recalculated, and the
ratio between the two PRRs is reported.

- **Drug role:** PRR counting the drug only as suspect / PRR counting it in
  any role, for each pair.
- **Event-term grouping:** PRR of the term group / PRR of the single
  Preferred Term (PT).
- **Class composition:** this is a different metric. It does not compare
  two versions of one decision. It is the max/min ratio of the PRR across
  the drugs of the class that have at least 30 cases.

No weight is assigned to any decision.

**Choices made by this project, without literature support:**

- the four pairs (anti-TNF + tuberculosis; NSAIDs + GI haemorrhage, gastric
  ulcer and melaena), chosen because they are known signals;
- the floor of 30 cases for the class-composition ratio;
- the event-term groups, which are this project's own lists, **not MedDRA
  SMQs**;
- the ±20% tolerance of the known-truth tests;
- the ±15% tolerance of the openFDA vs ASCII test.

**Limitations of the method:**

- four pairs do not support generalization;
- changing one factor at a time does not detect interactions between
  decisions;
- the three axes use different metrics and are **not directly comparable**.

## Sensitivity results

All figures are from the openFDA snapshot of **2026-12-04** (the fixtures
in `tests/fixtures/openfda/`). If the fixtures are regenerated, they change.

### 1. Drug role: suspect only, or any role?

In FAERS each drug in a report has a role: suspect, concomitant or
interacting. Counting concomitant drugs as well adds reports to the drug's
row in which nobody named the drug as responsible.

**The four known pairs, counted exactly** (numerator and denominator;
1,604,337 anti-TNF reports and 775,835 NSAID reports were traversed):

| Class + event | PRR, any role (95% CI) | PRR, suspect only (95% CI) | Ratio |
|---|---|---|---:|
| anti-TNF + tuberculosis | 8.10 (7.82–8.39) | 8.18 (7.89–8.47) | 1.01 |
| NSAIDs + GI haemorrhage | 2.38 (2.32–2.44) | 3.78 (3.67–3.89) | 1.59 |
| NSAIDs + gastric ulcer  | 6.33 (6.11–6.56) | 10.73 (10.32–11.16) | 1.70 |
| NSAIDs + melaena        | 4.13 (3.98–4.30) | 7.43 (7.12–7.75) | 1.80 |

| Class | Reports | With the drug as suspect |
|---|--:|--:|
| anti-TNF | 1,604,337 | 1,558,792 (97.2%) |
| NSAIDs   | 775,835   | 344,426 (44.4%) |

How much role matters depends on how the drug is used. Anti-TNF drugs are
almost always reported as suspect, and the PRR changes by 1%. NSAIDs appear
as concomitant medication in more than half of their reports: counting them
makes the denominator `a+b` grow much more than the cases, and the signal is
diluted. Counting only suspect reports, the NSAID PRR rises by a factor of
1.6 to 1.8, and the 95% CIs of the two modes do not overlap.

For individual drugs the effect can be larger:

| Drug + event | PRR, any role (95% CI) | PRR, suspect only (95% CI) | Ratio |
|---|---|---|---:|
| ketoprofen + GI haemorrhage | 2.34 (1.97–2.79) | 2.63 (2.04–3.39)   | 1.12 |
| ketoprofen + gastric ulcer  | 7.61 (6.21–9.34) | 11.40 (8.82–14.73) | 1.50 |
| ketoprofen + melaena        | 8.15 (6.79–9.79) | 12.23 (9.71–15.39) | 1.50 |
| piroxicam + GI haemorrhage  | 2.83 (2.25–3.56) | 6.39 (4.75–8.58)   | 2.26 |
| piroxicam + gastric ulcer   | 6.06 (4.35–8.43) | 14.38 (9.49–21.78) | 2.37 |
| piroxicam + melaena         | 3.29 (2.16–4.99) | 10.16 (6.41–16.08) | 3.09 |

Only 42% of ketoprofen reports and 26% of piroxicam reports list the drug as
suspect.

The **default is still `--drug-role any`**: it needs no API key and runs in
seconds. `--drug-role suspect` is exact, but it traverses every report of
the drug: a few minutes for a small drug, about an hour for the anti-TNF
class.

**Note:** openFDA cannot express "suspect only" as a query, and the obvious
query returns a wrong count without any error. See
[openFDA's role filter does not filter by role](#openfdas-role-filter-does-not-filter-by-role-known-limitation-measured-here).

### 2. Class composition: is the signal the class's or one member's?

`faers-signal class-sensitivity` computes the PRR of the whole class and of
each drug separately. The max/min ratio is reported in two ways: only with
members that have **at least 30 cases** (the main number) and with all
members. A member with 6 cases has a PRR with a huge 95% CI; if that member
sets the minimum, the ratio measures noise rather than composition.

| Class + event | Class PRR | Range with ≥ 30 cases | max/min (≥ 30) | max/min (all) | Below the floor (cases) |
|---|---|---|---:|---:|---|
| anti-TNF + TUBERCULOSIS | 8.10 | 3.08 (etanercept) – 16.04 (infliximab) | **5.2** | 5.2 | — |
| NSAIDs + GASTROINTESTINAL HAEMORRHAGE | 2.38 | 1.96 (meloxicam) – 3.85 (indomethacin) | **2.0** | 4.1 | nabumetone (24), sulindac (27) |
| NSAIDs + GASTRIC ULCER | 6.33 | 4.02 (meloxicam) – 7.61 (ketoprofen) | **1.9** | 7.4 | nabumetone (6), sulindac (6), ketorolac (21) |
| NSAIDs + MELAENA | 4.13 | 1.49 (meloxicam) – 8.15 (ketoprofen) | **5.5** | 7.8 | nabumetone (7), sulindac (6), ketorolac (17), piroxicam (22), etodolac (23) |

The anti-TNF class PRR (8.10) describes none of its members: infliximab is
double that value, and etanercept and adalimumab (the drugs with the most
reports) are below half of it. The 95% CIs of infliximab and etanercept do
not touch. Here the floor changes nothing: all five anti-TNF drugs have
hundreds of cases.

For NSAIDs the floor changes the reading. Without it, nabumetone sets the
minimum (6 to 24 cases, a 95% CI that includes 1) and the ratios reach 7.8.
With it, GI haemorrhage and gastric ulcer look fairly homogeneous across the
class (ratio ~2), and only melaena remains dispersed (ketoprofen vs
meloxicam). **The floor of 30 is a choice of this project, without
literature support**, and the number depends on it: with a floor of 100,
the melaena ratio drops to 4.6 and the gastric ulcer ratio to 1.6. It can be
changed with `--min-cases`.

### 3. Event-term grouping: one Preferred Term or a group?

| Class + event | Single PT: a | PRR (95% CI) | Group: a | PRR (95% CI) | Ratio |
|---|--:|---|--:|---|---:|
| anti-TNF + tuberculosis | 5,149 | 8.10 (7.82–8.39) | 9,576 (`tuberculosis_all`, 15 PTs) | 8.23 (8.02–8.45) | 1.02 |
| NSAIDs + GI haemorrhage | 6,975 | 2.38 (2.32–2.44) | 20,513 (`gi_haemorrhage`, 13 PTs) | 2.74 (2.71–2.78) | 1.15 |
| NSAIDs + gastric ulcer  | 3,709 | 6.33 (6.11–6.56) | 5,158 (`gastric_ulcer`, 5 PTs) | 6.62 (6.42–6.82) | 1.05 |

Grouping almost doubles the tuberculosis cases, but the PRR changes by 2%.
In these three pairs, grouping mainly gains precision (narrower CIs).

### What was measured in these four pairs

- **Class composition** (max/min across members with ≥ 30 cases): 5.2 for
  anti-TNF + tuberculosis; between 1.9 and 5.5 for the three NSAID pairs.
- **Drug role** (suspect only / any role): 1.01 for anti-TNF + tuberculosis;
  1.59 to 1.80 for the NSAID class; up to 3.09 for an individual drug
  (piroxicam + melaena).
- **Event-term grouping** (group / single PT): 1.02 to 1.15.

These numbers describe four pairs and one snapshot. The class-composition
figure is a spread across drugs, while the other two are ratios between two
versions of one decision, so the three axes should not be ranked against
each other on this basis. A full grid of decision combinations would be
needed for that (see [Future work](#future-work)).

## openFDA's role filter does not filter by role (known limitation, measured here)

To count a drug only when it was reported as **suspect**, the natural
openFDA query is:

```
patient.drug.openfda.generic_name:"piroxicam" AND patient.drug.drugcharacterization:1
```

`drugcharacterization` is the role of each drug in the report: 1 suspect,
2 concomitant, 3 interacting. The query reads as "reports where piroxicam is
suspect", but **that is not what it does**. It returns reports where
piroxicam appears **and any drug at all is suspect**. Since almost every
report has some suspect drug, the "filter" does not filter:

| Drug | Reports | With the "suspect" query | Actually suspect (exact count) |
|---|--:|--:|--:|
| levothyroxine | 304,536 | 304,048 (99.8%) | — |
| omeprazole | 453,751 | 452,194 (99.7%) | — |
| infliximab | 247,395 | 247,321 (99.97%) | — |
| ketoprofen | 13,429 | 13,328 (99.2%) | 5,645 (42.0%) |
| piroxicam | 6,402 | 6,369 (99.5%) | 1,695 (26.5%) |

Levothyroxine is the easy example to remember: it is a chronic medication,
and the query says it was suspect in 99.8% of its reports. Its exact count
is not measured here; ketoprofen and piroxicam, which are, show the size of
the error.

**Why it gives no error.** The query is valid, openFDA answers `200 OK` and
the number is plausible. The cause is how `patient.drug` is indexed. It is
an array with one object per drug, but the index does not keep which role
belongs to which drug within a report: it stores the list of all names and
the list of all roles separately. So `generic_name:"x" AND
drugcharacterization:1` matches if "x" is in the first list and "1" is in
the second, even when they belong to different drugs.

**The mechanism is known.** openFDA is built on Elasticsearch, and this is
how Elasticsearch indexes arrays of objects that are not mapped as
[`nested`](https://www.elastic.co/guide/en/elasticsearch/reference/current/nested.html):
the association between fields of the same object is lost. Tools that work
from the quarterly files avoid the problem because each DRUG row carries its
own role. I have not seen openFDA's index mapping; the numbers above are
consistent with this mechanism. What this repo adds is only the
**measurement** of the effect on concrete drugs and pairs.

**How much it matters.** For piroxicam + melaena:

| How it is counted | PRR (95% CI) |
|---|---|
| any role | 3.29 (2.16–4.99) |
| openFDA "suspect" query | 3.30 (2.18–5.01) |
| suspect, exact count | **10.16** (6.41–16.08) |

Someone using that query believes they restricted to suspect reports and
gets the same number as without restricting. They miss a threefold
difference, with no warning.

**How this repo handles it.** `--drug-role suspect` does not use that query.
It traverses the reports and, for each one, finds the entry for *our* drug
and reads *its* role (`classify_report` in
[`openfda.py`](src/faers_signal/openfda.py)). It is exact, but it has to
traverse every report of the drug (~29 KB each): for the anti-TNF class that
is 1.6 million reports, about an hour with an API key. The tests in
[`tests/test_drugcharacterization.py`](tests/test_drugcharacterization.py)
pin this behaviour. If openFDA changed its indexing, they would fail, and
someone would need to look.

> [!WARNING]
> **openFDA's generic-name search can also miss cases (a case-by-case
> measurement for one pair).**
> This repo searches the drug in `patient.drug.openfda.generic_name`, a
> field that only exists if openFDA could harmonize the product against the
> US SPL.
>
> Measured example: infliximab + tuberculosis in 2019, any role, by the
> **date of the most recent version** of each case (`receiptdate` in
> openFDA, `fda_dt` in the quarterly files). openFDA counts **76** cases;
> the FDA quarterly files, **150**. The 150 were looked up one by one in
> openFDA:
>
> - **75** match the `generic_name` search;
> - **42** have tuberculosis, a 2019 `receiptdate` and infliximab as active
>   substance (`activesubstancename`), but no `generic_name`. The product is
>   reported under a name that is not in the US SPL (`INFLIXIMAB,
>   RECOMBINANT`, `REVELLEX`, `REMSIMA`, `BIO-MANGUINHOS INFLIXIMABE`);
> - **33** were updated after 2019 (`receiptdate` from 2020 to 2024).
>   openFDA keeps only the latest version of each case, so they fall
>   outside the year. That is why they do not count, with or without
>   `generic_name`.
>
> openFDA's 76th case is on a 2019 deleted-cases list; that is why the
> quarterly files do not count it.
>
> When the same thing is compared on both sides, the sources agree: active
> substance and **date of the first version** (`receivedate` in openFDA,
> `init_fda_dt` in the quarterly files) give **137** cases in openFDA and
> **135** in the quarterly files. See
> [Comparison with openFDA](#comparison-with-openfda).
>
> This is one pair, not a general estimate. The openFDA figures in this
> README were not recalculated: they may undercount products that openFDA
> does not harmonize. Details in [docs/DECISIONS.md](docs/DECISIONS.md).

## What it does

Given a drug-event pair (or a drug and its N most reported events):

1. Queries openFDA and builds the 2x2 table of reports:

   |                | event | other event |
   |----------------|:-----:|:-----------:|
   | **drug**       |   a   |      b      |
   | **other drug** |   c   |      d      |

2. Computes four statistics, each with its 95% interval:
   PRR, ROR, chi-squared (with its p-value) and IC (Information Component).
3. Evaluates three signal criteria separately:

   | Criterion | Condition |
   |---|---|
   | Evans | PRR ≥ 2 **and** χ² ≥ 4 **and** a ≥ 3 |
   | ROR   | a ≥ 3 **and** lower bound of the ROR 95% CI > 1 |
   | IC    | IC025 > 0 |

4. Writes a **CSV** (one row per pair) and a readable **Markdown report**.

5. Measures the sensitivity of the PRR to the composition of a class
   (`class-sensitivity`).

The drug can be a generic name (`ibuprofen`), several separated by commas
(`ibuprofen,naproxen`) or a predefined class (`nsaids`, `tnf_inhibitors`;
see [`groups.py`](src/faers_signal/groups.py)). The event is a MedDRA
*Preferred Term* in English (`MELAENA`, `GASTRIC ULCER`) or the name of a
term group.

### Event-term groups

The groups are in
[`src/faers_signal/data/event_groups.toml`](src/faers_signal/data/event_groups.toml):
`tuberculosis_all` (15 PTs), `gi_haemorrhage` (13 PTs) and `gastric_ulcer`
(5 PTs). **They are this project's own lists, not MedDRA SMQs** (SMQs are
licensed). Each one states explicitly which terms it includes and which were
deliberately excluded and why (for example, tuberculosis screening tests or
`RECTAL HAEMORRHAGE`). Adding a group only requires editing the TOML.

### Non-clinical terms

By default `--top N` returns the N most reported **clinical** events. Terms
that do not describe an adverse event are excluded from the ranking. There
are 22 of them, listed explicitly in
[`src/faers_signal/nonclinical.py`](src/faers_signal/nonclinical.py), in
four categories:

- **product use:** `OFF LABEL USE`, `PRODUCT USE ISSUE`,
  `INCORRECT DOSE ADMINISTERED`, …
- **lack of efficacy:** `DRUG INEFFECTIVE`, `TREATMENT FAILURE`, …
- **product or device quality:** `PRODUCT QUALITY ISSUE`, `DEVICE ISSUE`
- **exposure without an event:** `NO ADVERSE EVENT`,
  `EXPOSURE DURING PREGNANCY`, …

They are never dropped silently. They are listed in the report and on
stderr, and the full ranking is saved to `<output>_ranking.csv` with the
columns `non_clinical` and `included`. With `--include-non-clinical` they
are analysed and flagged.

## Installation

Requires Python 3.12 or later.

```bash
git clone <repo-url>
cd faers-signal
pip install .            # package only
pip install ".[dev]"     # with pytest, to run the tests
```

**openFDA API key:** not needed for the default mode, but needed for
`--drug-role suspect`, which traverses reports. It is free: request it at
<https://open.fda.gov/apis/authentication/> with an email address. It is
read **only** from the environment variable:

```bash
export OPENFDA_API_KEY=...   # in the terminal; never in a repo file
```

It is not written to the cache, to the checkpoints or to error messages.
Files such as `.env` or `*.key` are in `.gitignore` just in case.

## Usage

```bash
# One pair, or several events (PT or group) for the same drug
faers-signal pairs --drug nsaids --event MELAENA --event gastric_ulcer

# The 10 most reported clinical events with infliximab
faers-signal pairs --drug infliximab --top 10

# PRR of the whole class vs each drug separately
# (--min-cases: case floor for the main ratio, default 30)
faers-signal class-sensitivity --drug tnf_inhibitors --event TUBERCULOSIS

# Count the drug only as suspect (requires OPENFDA_API_KEY; traverses the
# drug's reports: seconds for piroxicam, ~1 h for the anti-TNF class)
faers-signal pairs --drug piroxicam --event MELAENA --drug-role suspect
```

Without a subcommand, `pairs` is assumed.

Screen output (excerpt, openFDA data of 2026-12-04; the CLI prints in
Spanish):

```
## nsaids — MELAENA

|               | evento | otro evento |
|---------------|-------:|------------:|
| **droga**     | a = 3,009 | b = 772,826 |
| **otra droga**| c = 19,022 | d = 20,259,302 |

N = 21,054,159 · esperado(a) = 811.8 · rol de la droga: any

| Estadística | Valor (IC 95 %) |
|---|---|
| PRR | 4.13 (3.98–4.30) |
| ROR | 4.15 (3.99–4.31) |
| χ² (Yates) | 6177.66 (p < 1e-300) |
| IC | 1.89 (1.84–1.94) |

| Criterio | ¿Señal? |
|---|---|
| Evans (PRR ≥ 2, χ² ≥ 4, a ≥ 3) | **sí** |
| ROR (a ≥ 3, IC95 inferior > 1) | **sí** |
| IC (IC025 > 0) | **sí** |
```

It also writes `salida/faers_nsaids.csv` and `salida/faers_nsaids.md`.

Useful options: `--out-dir` (output folder), `--cache-dir` (where API
responses are stored; default `~/.cache/faers-signal`), `--offline` (cache
only, no network), `--refresh` (ignore the cache), `--drug-role
{any,suspect}` and `--max-download` (maximum number of reports to traverse
in `suspect` mode, default 2,000,000).

In `suspect` mode, progress goes to stderr (reports traversed, rate and time
remaining). openFDA's limit of 240 requests per minute is respected, with
retries on 429, 5xx and network errors. If the run is interrupted, the
counts so far are kept in a checkpoint and **repeating the same command
resumes it**. Reports are never stored: the roles on each page are counted
and the page is discarded.

## Tests

```bash
pytest                      # no network: uses the fixtures in tests/fixtures/openfda/
pytest --refresh-fixtures   # queries the real API again and overwrites the fixtures
pytest -m slow --run-slow   # slow tests with network and real data (outside CI)
```

The quarterly-file tests run against **synthetic** zips generated in each
session ([`tests/quarterly_fixtures.py`](tests/quarterly_fixtures.py)): real
data is never downloaded in CI. These zips imitate the quirks of the real
files and cover:

- column names that vary;
- a case with three versions in different quarters;
- deleted cases;
- the LAERS/FAERS transition;
- the role filter;
- a specificity test: changing the role only moves cases between the drug
  row and the other-drug row, and leaves N, `a+c` and the unit flow
  unchanged.

**The fixtures are a snapshot of openFDA from 2026-12-04.** FAERS is updated
every quarter. If they are regenerated, the numbers change, and some
regression tests (for example, the exact PRR of the three classic anti-TNF
drugs) will fail on purpose to signal that the data moved. A full refresh
requires `OPENFDA_API_KEY` and takes about **two hours**, because of the
role traversals of the anti-TNF and NSAID classes. The normal tests run
without network and without a key: the real key never reaches a test.

The tests cover seven kinds of check: recovery of known signals,
cross-checks (PRR in exact rational arithmetic; reciprocal symmetry of the
ROR), input validation, specificity, comparison of the IC shrinkage,
hand-computed reference values for χ², and output writing. On top of that
there are tests for the three sensitivity axes. GitHub Actions CI installs
the package from scratch and runs `pytest` on every push and pull request.

**About the "known truth" tolerances:** the NSAID reference values (PRR
~2.5; ~6.3; ~4.2) have no verified literature source, and **the ±20%
tolerance is a choice of this project, without literature support**. For
anti-TNF + tuberculosis, instead of a literature range, the tests assert
what this pipeline measures with an explicit definition, and that the
infliximab PRR is more than 3 times the etanercept PRR. The NSAID reference
values match the count in **any role**. Counting only suspect reports
(3.78; 10.73; 7.43), all three would fall outside ±20%. That is why those
tests set `drug_role="any"` explicitly.

## FAERS quarterly files (ASCII)

The FDA publishes FAERS every quarter as `$`-delimited ASCII files (*FAERS
Quarterly Data Extract*). This repo downloads them, normalizes them and
computes the 2x2 table with every analyst decision declared in a
configuration file. The goal is to be able to reproduce published studies,
which almost always start from these files rather than from openFDA.

```bash
export FAERS_DATA_DIR=~/data/faers         # OUTSIDE the repo (default ~/.local/share/faers-signal/quarterly)
faers-signal quarterly-download --from 2014Q3 --to 2023Q4   # idempotent
faers-signal quarterly-ingest   --from 2014Q3 --to 2023Q4   # zip -> Parquet
faers-signal quarterly-verify                               # sizes and sha256 from the manifest
faers-signal quarterly-study --config estudio.toml          # 2x2 table + metrics + run record
faers-signal quarterly-study --replay salida/estudio.run.json
```

They are several GB. The data directory cannot be inside the repo (the
command refuses it), and the zip and Parquet files are in `.gitignore`
anyway.

### Download and ingestion

- **Download.** The links are taken from the
  [official page](https://fis.fda.gov/extensions/FPD-QDE-FAERS/FPD-QDE-FAERS.html),
  because the case of the Q changes between quarters
  (`faers_ascii_2026q3.zip`, `faers_ascii_2024Q4.zip`, `aers_ascii_2004q1.zip`).
  `manifest.json` stores, per zip, the quarter, the URL, the size and the
  sha256. A zip that is already present and matches the manifest is not
  downloaded again.
- **Ingestion.** Each table (DEMO, DRUG, REAC required; OUTC, RPSR, THER,
  INDI if present) becomes Parquet with canonical column names. The
  differences between quarters that are normalized:
  - LAERS (up to 2012Q3) uses `ISR`/`CASE`; FAERS uses `PRIMARYID`/`CASEID`/`CASEVERSION`;
  - letter case changes between quarters;
  - `GNDR_COD` was renamed `SEX`;
  - 2012Q4 has `outc_code`, `lot_nbr`, ` rept_dt` with a leading space, and a BOM;
  - `PROD_AI` exists from 2014Q3.
- **Irregular rows.** None is dropped silently. LAERS rows end with an
  extra `$`, and some text fields are split across two lines: both are
  repaired and counted. A row that does not end with the expected number of
  columns is rejected, counted and saved as a sample in `ingest.json`. The
  same happens with any unrecognized `.txt` in the zip.
- **Deleted-case lists.** They exist from 2019Q1. The real file names vary:
  `deleted/ADR19Q1DeletedCases.txt`, `deleted/AllDeletedCases.txt`
  (cumulative, only in 2019Q1) and `Deleted/DELETE26Q3.txt`. All are read.

### Study configuration

Commented template: [`ejemplos/estudio_trimestral.toml`](ejemplos/estudio_trimestral.toml).

| Key | Values | Default |
|---|---|---|
| `quarters` | `["2014Q3", "2023Q4"]`: the files that are loaded | required |
| `dedup_rule` | `none`, `fda`, `latest_primaryid` | `fda` |
| `deleted_cases` | `range_end`, `all_downloaded`, `ignore` | `range_end` (`ignore` with `none`) |
| `merge_laers_faers` | are the LAERS `CASE` and the FAERS `CASEID` the same case? | `false` |
| `date_field` | `quarter`, `fda_dt`, `init_fda_dt`, `event_dt` | `quarter` |
| `period` | `["2019-01-01", "2019-12-31"]`, only with `fda_dt`/`init_fda_dt`/`event_dt` | the bounds of `quarters` |
| `roles` | `PS`, `SS`, `C`, `I` (and `DN` from 2024Q4) | required |
| `event_pts` | list of MedDRA Preferred Terms | required |
| `drug_names` | active ingredients and/or brand names | required |
| `drug_match` | `exact`, `contains` (substring of the normalized name) | `exact` |
| `drug_fields` | `prod_ai_then_drugname`, `both` | `prod_ai_then_drugname` |
| `include_combinations` | does `NAPROXEN\ESOMEPRAZOLE` count as naproxen? | `true` |
| `comparator` | `"all"` or a list of active ingredients | `"all"` |
| `comparator_roles` | roles of the comparator | the same `roles` |
| `excluded_role_cases` | drug only in an excluded role: `comparator` (goes to "other drug") or `exclude` | `comparator` |
| `[filters]` | `country` (+ `country_field`), `reporter`, `sex`, `age_years` | no filters |

What to know about each decision:

- **`fda` deduplication.** For each `CASEID`, the version with the highest
  `CASEVERSION`. On ties, the one with the latest `FDA_DT`; then the highest
  `PRIMARYID`; finally, the one from the most recent quarter, which covers
  the same version published in two extracts (FDA FAQ 29). **LAERS has no
  `CASEVERSION`**: there the rule reduces to latest `FDA_DT` and then
  highest `ISR`. With `none`, the counting unit is the report (each version
  in each quarter); with the other rules, it is the case.
- **`range_end` deletions.** The lists published up to the last quarter of
  the range are applied: the ones available to whoever analysed that
  period. A 2020Q1–2020Q4 range also needs the 2019 lists, and if they are
  not downloaded the computation says so. They are FAERS `CASEID`s: they are
  not applied to LAERS cases, except with `merge_laers_faers`.
- **LAERS and FAERS.** FDA documentation does not say that a LAERS case
  keeps its number in FAERS: that is why `merge_laers_faers` is optional and
  off. There is empirical evidence in favour, but it is not documentation:
  13,021 LAERS `CASE` numbers from 2012Q3 reappear as `CASEID` in FAERS
  2012Q4, with the same age, sex and event date in the samples reviewed. The
  numberings overlap anyway: 4,732 ISRs from 2012Q3 also match some 2012Q4
  `CASEID`. Details in [docs/DECISIONS.md](docs/DECISIONS.md).
- **Drug.** The normalized name is compared (upper case, collapsed spaces,
  no trailing period). `PROD_AI` is used when present and `DRUGNAME`
  otherwise. **`PROD_AI` does not exist before 2014Q3**, so in those quarters
  everything depends on `DRUGNAME`. The result reports how many cases
  matched through each field. A brand name is almost never in `PROD_AI`: if
  `drug_names` includes brands, use `drug_fields = "both"`.
- **Exact role.** It counts the DRUG row that matches by name, with *its*
  `ROLE_COD`: exactly what openFDA does not allow (see
  [openFDA's role filter does not filter by role](#openfdas-role-filter-does-not-filter-by-role-known-limitation-measured-here)).
- **Which date defines the period.** It is always read from the version
  chosen by deduplication:
  - `fda_dt`: when FDA received that version. Equivalent to openFDA's
    `receiptdate` when the chosen version is the latest that exists;
  - `init_fda_dt`: when FDA received the first version of the case.
    Equivalent to openFDA's `receivedate`: in 150 cases from 2019 they
    matched to the day. LAERS does not have it and there it counts as a
    missing date;
    **Note:** FDA may publish a case in the extract after the one in which
    it was received (FAQ 2). If the last loaded quarter is the last quarter
    of the period, the computation warns and estimates how many cases might
    be missing, from the share of cases published one quarter late in the
    loaded quarters. It does not load the next quarter: to include them,
    add it to `quarters`;
  - `event_dt`: date of the adverse event.
- **Dates.** With `date_field = "event_dt"`, `"fda_dt"` or `"init_fda_dt"`,
  partial dates (`YYYYMM`, `YYYY`) are placed on their first day. Cases with
  no date or an invalid date are counted and reported.
- **Filters.** A missing value in a filtered field excludes the unit, and
  the number excluded is reported. With `country`, two things about LAERS:
  - it has no `OCCR_COUNTRY`: with that field, all its cases count as
    missing;
  - its `REPORTER_COUNTRY` has full names (`UNITED STATES`). At computation
    time they are converted to ISO 3166-1 codes (`US`) with a table
    versioned in the repo,
    [`src/faers_signal/data/laers_countries.toml`](src/faers_signal/data/laers_countries.toml).
    The Parquet is not modified and the original value is kept in
    `reporter_country_original`. Names with no equivalent (in 2012Q3, only
    `European Union`) keep the name and are reported in
    `details.laers_country_map.unmapped`. The table's sha256 is stored in the
    record of each computation.

### Traceability

Each computation writes `<name>.csv`, `<name>.md` and `<name>.run.json`.
The record stores:

- the resolved configuration, with all defaults applied, and its sha256;
- for each quarter used, the zip, its sha256 and the reader version,
  summarized in a `data_sha256`;
- the git commit;
- the unit flow: how many units entered and left at each step, with the
  reason (deduplication, deletions, period, each filter, excluded role, no
  comparator).

`--replay` runs the computation again. It fails if a zip, the reader
version or the counts changed.

### Comparison with openFDA

`tests/test_quarterly_vs_openfda.py` is a slow, optional test, outside CI
(`pytest -m slow --run-slow`). It compares infliximab + tuberculosis in
2019:

- **Drug:** by active substance on both sides (`activesubstancename` in
  openFDA, `drug_fields = "both"` in ASCII).
- **Period:** the date on which FDA received the **first** version of the
  case: `receivedate` in openFDA, `init_fda_dt` in ASCII. The two dates
  matched to the day in the 150 cases reviewed by hand.
- **Tolerance:** ±15%, **chosen by this project, without literature
  support**.

**It passes:**

| | ASCII | openFDA | Difference |
|---|--:|--:|--:|
| a | 135 | 137 | −1.5% |
| a+b | 15,724 | 16,617 | −5.4% |

The difference in `a` is explained case by case: 3 cases only in openFDA and
1 only in ASCII (details in [docs/DECISIONS.md](docs/DECISIONS.md)). It
comes from openFDA looking at each case's version as of today, and the 2019
ASCII files at the 2019 version.

Earlier, the test compared the date of the most recent version
(`receiptdate` vs `fda_dt`) and failed, 150 vs 118: 33 cases had been
updated after 2019.

## The statistics in plain language

They all compare **how often the event appears in the drug's reports**
with **how often it appears in the rest of the database**. None measures
risk: FAERS does not know how many people took the drug, only how many times
someone mentioned it in a report.

**PRR (Proportional Reporting Ratio).**
`(a/(a+b)) / (c/(c+d))`. Of all the drug's reports, what fraction mentions
the event? And in the reports of the other drugs? The PRR is the ratio.
PRR = 3 means that, among the reports of this drug, the event appears in a
proportion three times higher than in the rest. The 95% interval is computed
on the log of the PRR.

**ROR (Reporting Odds Ratio).**
`(a·d)/(b·c)`. The same idea as the PRR, but with *odds* (event vs no event)
instead of proportions. When the event is rare, PRR and ROR are almost the
same. It has a useful property: if the comparison is reversed, the ROR is
inverted exactly (1/ROR). Its interval is Woolf's, on the log scale.

**Chi-squared (χ²).**
Measures how far the observed table is from the one expected if drug and
event were reported independently. It does not measure effect size: with
millions of reports, tiny differences give huge χ² values. That is why the
Evans criterion combines it with the PRR and a minimum of 3 cases. Yates's
correction is used, as in the original definition of the criterion. It has
no confidence interval (it does not estimate an effect); its p-value is
reported.

**IC (Information Component).**
`log2(observed / expected)`, where *expected* is how many reports with both
the drug and the event there would be if they were independent:
`(a+b)(a+c)/N`. IC = 1 means twice the expected; IC = 0, the expected. The
version used applies **shrinkage**: it adds 0.5 to the observed and the
expected, which "shrinks" the IC toward 0 when there are few reports. So 2
cases where 0.5 were expected (×4) give a lower IC than 200 cases where 50
were expected (also ×4): the first may be chance, the second hardly. The
signal criterion uses **IC025**, the lower bound of the 95% credibility
interval: there is a signal if even in the pessimistic scenario the event is
reported more than expected.

## Limitations

Beyond the box at the top: with openFDA, reports are counted, not patients,
and openFDA does not deduplicate cases (the quarterly files do, with the
declared rule); by default a drug counts in any role (see "Sensitivity
results"); only drugs that openFDA could normalize to a generic name are
recognized; the name search includes combinations (for example, "naproxen"
includes naproxen + esomeprazole); and results change with every quarterly
FAERS update. See [docs/DECISIONS.md](docs/DECISIONS.md) for the details of
each decision.

## Related work

Existing tools and resources, and what each one does:

- **[`faers`](https://bioconductor.org/packages/faers/)** (Bioconductor,
  R): downloads and parses the quarterly files, standardizes with MedDRA,
  deduplicates, and computes ROR, PRR, chi-squared, BCPNN, shrinkage O/E,
  Fisher's test and EBGM.
- **[DiAna](https://github.com/fusarolimichele/DiAna_package)** (R) and the
  **DiAna dictionary** (Fusaroli et al., *Drug Saf.* 2024): cleaned FAERS
  quarters, and a mapping of free-text drug names to active ingredients and
  ATC classes.
- **[hypokrates](https://github.com/brunoescalhao/hypokrates)** (Python):
  reads openFDA and the quarterly ASCII files, has a primary-suspect (PS)
  filter, and compares the base PRR with the PS-only PRR. It also
  cross-references other pharmacovigilance databases.
- **OpenVigil FDA** (Böhm et al., *PLoS One* 2016): pharmacovigilance
  analyses on openFDA data.
- **Khaleel et al. (2022)**, "A Standardized Dataset of a Spontaneous
  Adverse Event Reporting System": a deduplicated FAERS dataset (up to
  September 2021) with drug names standardized to RxNorm.
- **READUS-PV** (Fusaroli et al., *Drug Saf.* 2024;
  doi:10.1007/s40264-024-01421-9): a guideline for reporting
  disproportionality analyses.
- **Vibration of effects** (Patel, Burford and Ioannidis, *J Clin
  Epidemiol* 2015) and **masking** (Maignen et al., *Pharmacoepidemiol Drug
  Saf* 2014): the phenomena this repo measures on concrete pairs, namely
  how much an estimate moves with analytic choices, and how strong signals
  of other drugs can hide a signal.

**What this repo adds, and what it lacks.** Compared with those tools, the
additions here are small and specific: the measurements on four concrete
pairs, the case-by-case reconciliation of openFDA against the ASCII files,
the run record with `--replay`, and the tests. It has no drug dictionary
(names are matched as normalized text), no EBGM, and no MedDRA hierarchy
(term groups are hand-made lists). **For real analyses, use the tools above.**

## Future work

The quarterly files are already implemented (see above). Pending:

- **Full grid of decision combinations.** Instead of one factor at a time,
  run every combination of decisions ("vibration of effects", Patel,
  Burford and Ioannidis, *J Clin Epidemiol* 2015) and decompose the
  variation of log(PRR) by decision. That would give a grounded answer to
  which decision weighs most.
- **Cross the sensitivity axes with the quarterly files.** Exact role is
  already a row filter; the role axis still has to be measured for any drug
  and class, and crossed with the class and term axes.
- **Indication layer.** The `INDI` table is already ingested. It remains to
  use it to handle confounding by indication (for example, `CROHN^S DISEASE`
  in infliximab's top-N).
- **Drug-name normalization.** Today the normalized text of
  `PROD_AI`/`DRUGNAME` is compared. A dictionary (RxNorm) would make the name
  lists depend less on the analyst.
- Other pending items (details in [docs/DECISIONS.md](docs/DECISIONS.md)):
  masking as a fourth axis, and a mechanistic-plausibility layer still to be
  defined.

## References

- Evans SJW, Waller PC, Davis S. Use of proportional reporting ratios (PRRs)
  for signal generation from spontaneous adverse drug reaction reports.
  *Pharmacoepidemiol Drug Saf.* 2001;10(6):483–486. doi:10.1002/pds.677
- Norén GN, Hopstadius J, Bate A. Shrinkage observed-to-expected ratios for
  robust and transparent large-scale pattern discovery. *Stat Methods Med
  Res.* 2013;22(1):57–69. doi:10.1177/0962280211403604
- Bate A, Lindquist M, Edwards IR, et al. A Bayesian neural network method
  for adverse drug reaction signal generation. *Eur J Clin Pharmacol.*
  1998;54(4):315–321. doi:10.1007/s002280050466
- Patel CJ, Burford B, Ioannidis JPA. Assessment of vibration of effects due
  to model specification can demonstrate the instability of observational
  associations. *J Clin Epidemiol.* 2015;68(9):1046–1058.
  doi:10.1016/j.jclinepi.2015.05.029
- Maignen F, Hauben M, Hung E, Van Holle L, Dogné JM. Assessing the extent
  and impact of the masking effect of disproportionality analyses on two
  spontaneous reporting systems databases. *Pharmacoepidemiol Drug Saf.*
  2014;23(2):195–207. doi:10.1002/pds.3529
- Fusaroli M, Salvo F, Begaud B, et al. The Reporting of a
  Disproportionality Analysis for Drug Safety Signal Detection Using
  Individual Case Safety Reports in PharmacoVigilance (READUS-PV):
  Development and Statement. *Drug Saf.* 2024;47(6):575–584.
  doi:10.1007/s40264-024-01421-9
- Fusaroli M, Giunchi V, Battini V, et al. Enhancing Transparency in Defining
  Studied Drugs: The Open-Source Living DiAna Dictionary for Standardizing
  Drug Names in the FAERS. *Drug Saf.* 2024;47(3):271–284.
  doi:10.1007/s40264-023-01391-4
- Böhm R, von Hehn L, Herdegen T, et al. OpenVigil FDA – Inspection of U.S.
  American Adverse Drug Events Pharmacovigilance Data and Novel Clinical
  Applications. *PLoS One.* 2016;11(6):e0157753.
  doi:10.1371/journal.pone.0157753
- Khaleel MA, Khan AH, Ghadzi SMS, Adnan AS, Abdallah QM. A Standardized
  Dataset of a Spontaneous Adverse Event Reporting System. *Healthcare
  (Basel).* 2022;10(3):420. doi:10.3390/healthcare10030420
