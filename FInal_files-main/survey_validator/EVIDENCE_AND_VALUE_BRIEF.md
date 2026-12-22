# Evidence, Controls, and Value Brief

## Demonstrated evidence

The local prototype uses the fictional Miranova survey and synthetic data only.
Its focused test suite checks:

- six scenario records and source-page links from the generated PDF;
- missing deductible, missing discount, ambiguous limits, tier mismatch, and
  contradictory limit detection;
- deterministic and mocked rating provenance as separate labels;
- historical premium comparisons and reviewer approval gates;
- a consolidated evidence replay containing source pages, requirements,
  mappings, rating inputs and outputs, configuration factors, calculation
  traces, historical records, exceptions, resolutions, template versions, and
  approval decisions.

The Activity section loads this replay together with the event timeline. These
checks demonstrate the synthetic prototype workflow; they do not establish
production accuracy or regulatory compliance.

## Rating and AI provenance

| Mode | What it means in this prototype |
|---|---|
| `SIMULATED_RATING_ENGINE` | Local deterministic calculation using fictional factors. This is the default. |
| `MOCKED_RATING_ENGINE` | Local mock adapter using the same synthetic calculation, clearly labelled `MOCKED`. It does not call BRM, Earnix, or another external system. |
| Actual engine | Not connected or available in this prototype. No output should be presented as an actual insurer rating. |

Instruction extraction is deterministic by default. If a local Ollama provider
is configured, its suggestions are accepted only when the cited excerpt and
proposed field values are present in the cited page text. Existing deterministic
values are not overwritten. Human confirmation is still required. This is not a
claim that arbitrary regulatory instructions can be interpreted accurately.

## Controls and limitations

- Every scenario field is reviewable beside its source excerpt and page.
- Blocking exceptions prevent rating or template approval until required
  reviewer actions are complete.
- The output template is a representative review preview, not a certified
  jurisdiction-specific DOI form.
- No DOI submission, live rating-plan mutation, or customer-premium change
  endpoint is provided.
- Scanned PDFs are not OCR-processed.

An authorized BRM/Earnix integration would require the insurer's approved
interface specification, credentials managed outside source control, test
environment, and security approval. Those inputs were not supplied, so the
prototype deliberately does not pretend to provide a real connection.

## Anticipated value and measurement plan

The expected benefit is less repetitive copying between survey instructions,
rating inputs, and review templates, with missing or contradictory information
surfaced earlier. **No productivity improvement or time saving has been
measured.**

To evaluate the hypothesis in a future controlled pilot:

1. Select comparable synthetic survey packets and define the same start/end
   points for both manual and assisted workflows.
2. Record elapsed analyst time, fields corrected, missing-input findings,
   unresolved exceptions, reviewer rework, and scenario coverage.
3. Have reviewers verify source citations and calculated/simulated outputs.
4. Report sample size, method, and results; do not generalize beyond the tested
   material.

Until that evaluation is performed, describe productivity as an anticipated
benefit, not a measured result.
