# Document Upload and Review Guide

This guide explains how to upload synthetic PDF, Word, or Excel survey
instructions and follow their extracted scenarios through review in the Premium
Survey AI Validator prototype.

> **Synthetic data only.** This is a local demonstration, not a DOI filing
> system. It does not submit surveys, connect to a real rating engine, change a
> rating plan, or alter a customer premium.

## Before you begin

1. Start the Flask backend and React frontend using the setup steps in
   [README.md](./README.md).
2. Sign in with an Analyst or Administrator account. Demo passwords are set
   locally when the seed script creates accounts; there is no shared default
   password.
3. Use the formatted PDF sample at
   `uploads/miranova_synthetic_survey_2027_formatted.pdf`.
4. Six individual PDF samples are also generated in `uploads/`, one per
   scenario: `miranova_synthetic_survey_2027_S01.pdf` through
   `miranova_synthetic_survey_2027_S06.pdf`. S06 includes a second page with
   both conflicting limit statements. These are plain report-style documents
   headed “Synthetic Survey Instructions,” with the survey details and scenario
   values in standard text layout.
5. Four three-page premium-summary report PDFs are also generated. Each uses a
   fictional insurer name, a plain table layout, six scenario rows, and a
   prominent synthetic/no-bill notice:

   | Fictional insurer | Sample file |
   |---|---|
   | Miranova Mutual Assurance (MMA) | `miranova_synthetic_report_mma.pdf` |
   | Greenhaven Assurance & Risk (GAR) | `miranova_synthetic_report_gar.pdf` |
   | Cedarvale Indemnity Company (CIC) | `miranova_synthetic_report_cic.pdf` |
   | Granite Isle Coverage (GIC) | `miranova_synthetic_report_gic.pdf` |

   These are fictional demo reports, not documents from or affiliated with any
   real insurer. They include no logos, payment instructions, or real account
   details.
6. Word and Excel samples are generated in the same folder:

   | Format | Sample file |
   |---|---|
   | Word | `miranova_synthetic_survey_2027_scenarios.docx` |
   | Excel | `miranova_synthetic_survey_2027_scenarios.xlsx` |

The PDF sample is one eight-page packet: a cover, six scenario pages, and a
page with conflicting limit statements. The Word and Excel samples contain the
same six synthetic scenarios and review cases. Upload one of them to demonstrate
that format; you do not need to upload both unless comparing the formats.

Use the formatted PDF, a company-style synthetic report, DOCX, or XLSX when you
want all six scenarios in one survey packet. Each individual scenario PDF is
for testing one scenario at a time. The current upload flow creates a separate
survey packet for each file; it does not combine multiple uploaded files into
one packet.

## Upload a document

1. Open the **Upload** section from the sidebar.
2. Choose a PDF, Word `.docx`, or Excel `.xlsx` instruction file.
3. Select **Upload & extract** and wait for the success message.
4. Open the uploaded packet from the **Recent surveys** table if it is not
   already selected.

If a survey is already selected, use **Add another**, choose the file, then
select **Upload**. Each upload creates a new survey packet; it does not replace
an existing one. The local demo database already contains a seeded Miranova
survey, so upload the sample again only when demonstrating the upload flow.

The upload process creates a packet, extracts its document text, and attaches
source evidence to the extracted requirements and scenario fields. PDF citations
use page numbers. Word citations use paragraph or table-row references because
the `.docx` file does not store stable rendered page numbers. Excel citations
include the worksheet and row.

## Word and Excel layouts

The deterministic extractor supports Word paragraphs that use the labeled format
below, and Word tables with a header row followed by one scenario per row.
Recognized table columns include Scenario/Scenario Code, Driver Profile, Vehicle
Year, Vehicle Type, Limits/Coverage Limits, Deductible, Discounts, and Tier.

For Excel, put those field names in a header row and use one scenario per row.
For example:

| Scenario Code | Driver Profile | Vehicle Year | Vehicle Type | Limits | Deductible | Discounts | Tier |
|---|---|---:|---|---|---:|---|---|
| S01: clean driver | clean | 2025 | sedan | standard | 500 | none | T1 |

Leave a cell blank to demonstrate a missing input. The original worksheet row
remains attached as source evidence. For best results, keep scenario codes in
`S01`–`S06` format and use the field labels listed above. Legacy binary `.doc`
and `.xls` files are not supported; save them as `.docx` and `.xlsx` first.

The prototype uses deterministic text extraction by default. It does not perform
OCR on scanned PDF page images or claim to interpret arbitrary document formats.

## PDF format that works best

Use a PDF with selectable/searchable text, with scenario records clearly marked.
For each scenario, start a section or page with a code such as `S01:` through
`S06:`. Keep field names and values together on a line, for example:

```text
S01: Clean driver, 2025 sedan, standard limits
Driver profile: clean
Vehicle year: 2025
Vehicle type: sedan
Limits: standard
Deductible: 500
Discounts: none
Tier: T1
```

The current deterministic extractor looks for those scenario codes and field
labels. For a missing-input demo, omit the field line entirely. Do not write
`Deductible: N/A` or `Deductible: Not provided`: the extractor treats text after
the label as a supplied value.

To demonstrate conflicting instructions, include separate lines such as:

```text
Survey limit instruction: use 100/300.
Survey limit instruction: use 250/500.
```

The sample PDF follows this format and labels its contents as synthetic.

## Review extracted scenarios

1. In **Surveys**, open the packet and confirm the scenario count. The sample
   should show **6/6**.
2. Open **Data extraction** and select a scenario row.
3. Review each mapped value beside its source excerpt and page number.
4. Use **Confirm** or **Confirm sourced fields** only after checking the source.
   If a value needs correction, edit it and select **Save value**; then review
   and confirm the mapping again.
5. Select **Run checks** to validate the selected scenario. Findings appear in
   the validation and exception sections.

For the sample, expect these review cases:

| Scenario | What it demonstrates |
|---|---|
| S01 | Baseline scenario |
| S02 | Premium movement review after a simulated rating |
| S03 | Expected home discount is missing |
| S04 | Tier does not match the clean-driver profile |
| S05 | Deductible input is missing |
| S06 | Ambiguous limits and conflicting limit statements |

Blocking missing-input, tier, or ambiguity findings can prevent simulated
rating. Non-blocking findings, such as the missing discount signal, still need
review and should not be mistaken for an approved interpretation.

## Run a simulated rating

Select a scenario and choose **Run rating**. The app runs
deterministic validation first and blocks rating while blocking findings remain
open. The default results are labeled **SIMULATED** and include a calculation
trace. They are not actual insurer rates or rating-engine output.

For a local mock-adapter demonstration, set
`RATING_ENGINE_MODE=MOCKED_RATING_ENGINE` in `.env` and restart Flask. The
template preview then labels the result **MOCKED**. This mode is a local
synthetic stand-in; it does not call BRM, Earnix, or another external system.
Neither mode is an actual rating-engine result.

After a scenario has a simulated result, use **History** to review comparisons
with the synthetic historical records, where available.

## Generate and review the template

1. In **Templates**, select **Generate preview**. This creates a draft preview
   from the extracted scenarios; unrated scenarios may have no premium value.
2. Check the mapped fields, source evidence, open exceptions, and rating mode.
3. An Analyst or Administrator can select **Submit for review**.
4. A Reviewer or Administrator can review the template, resolve open exceptions
   with a comment, and approve or reject with a comment.

Approval is blocked while required rating inputs are missing, mappings lack
source evidence or are unverified, or blocking exceptions remain open. A
generated preview is not a filing-ready regulatory form.

## Audit history and troubleshooting

- Select **Load audit** in **Activity** to review recorded upload, extraction,
  mapping, validation, rating, and review actions. Expand **Consolidated
  evidence replay** to inspect source pages, mappings, rating inputs/outputs and
  traces, historical records, exceptions, template versions, and decisions.
- If no scenarios are found, check that the PDF has selectable text and that
  scenario sections start with codes such as `S01:`. Image-only scans are not
  OCR-processed.
- If a field is missing, check that its label matches the expected format, for
  example `Deductible: 500`. For an intentional missing-input case, leave the
  entire field line out.
- If a scenario or exception looks unexpected, open its source excerpt and page
  before changing or confirming the mapping.

No action in this workflow files a survey with a DOI or changes a real premium
or rating plan.
