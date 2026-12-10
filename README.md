# Astra Resume

Tailor a resume to a job description with **GPT-6.2 Astra**. Extra High reasoning is selected by default. Review the proposed changes for each client, see what still costs points, and download a clean Word document, PDF, plain text or a separate evaluation report.

The app aims for 100/100 on its own rubric. Employers use different screening systems. A perfect internal score cannot guarantee an external score or an interview.

## Start on macOS or Linux

Use Python 3.11 or later. The tests were run on Python 3.12.

```bash
git clone https://github.com/pogula-disc/astra-resume.git
cd astra-resume
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
```

For live generation, put your [OpenAI API key](https://platform.openai.com/api-keys) after `OPENAI_API_KEY=` in the local `.env` file. On a Mac, use `open -e .env`. Save the file as plain text. You can also set the environment variable directly. Keep the key private. This repository is public.

```bash
python -m astra
```

Open [127.0.0.1:8765](http://127.0.0.1:8765). Choose **View offline example** to test the report and downloads for free, even without a key. It uses fixed fictional data. Press Ctrl+C to stop. After changing the key, restart the app.

On Windows PowerShell, create the environment with `py -3.12 -m venv .venv`, activate with `.\.venv\Scripts\Activate.ps1`, install the same requirements, and create a plain text `.env` using the example. Launch with `python -m astra`.

## Update an existing installation

Save any results you want from an older run before restarting. The new progress display applies to new runs. In the terminal running the app, press Ctrl+C once and wait for it to exit. From the existing project folder run the following commands. Your ignored local `.env` stays in place.

```bash
git pull --ff-only origin main
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m astra
```

Reload the page at [127.0.0.1:8765](http://127.0.0.1:8765).

## Choose speed or additional review

| Browser settings | API calls | What happens |
| --- | ---: | --- |
| Quick + Low | 1 | Fastest option. Astra rewrites and scores in one response with less reasoning. |
| Quick + Extra High (default) | 1 | Same workflow with more reasoning. Can still take several minutes. |
| Separate review rounds | Up to 3, 5, 7, 9 or 11 | Score the original, then alternate writing and independent review for 1–5 rounds. |

Quick mode produces a **draft** with self-assessed scores. Both workflows apply the same local checks for locked lines, numeric evidence, source references and copied phrases. A separate model request provides another opportunity to catch unsupported statements. All modes use GPT-6.2 Astra. Selecting Low may reduce review depth. No paid priority processing is enabled.

The live screen shows elapsed time, the current call, when OpenAI accepts it, streamed character counts, and local connection updates every three seconds. A local update confirms the app is reachable. A model may spend time reasoning before returning text. The app shows the previous completed duration for the same settings when available. It cannot predict the exact time remaining. The result shows total elapsed time, request count and any reported token usage.

**Stop run** discards the current run, keeps the form inputs and closes the stream. Later rounds stop when the server detects disconnection. Work already submitted may still incur charges. Avoid opening another run while waiting. Each live API call has a 15-minute timeout.

## Use your own resume

1. Paste or upload both documents. Supported inputs include DOCX, text PDFs, UTF-8 TXT and Markdown. Use the [example resume](examples/resume.txt) and [job posting](examples/job.txt) for a first run.
2. Check the imported text and reading order. Put headings on separate lines. Keep each role, client, date range and responsibility on its own line. Join any PDF lines that split a single bullet. Repair missing content before continuing.
3. Select **Review editable lines**. Check only the lines that can change. Uncheck anything misclassified. Check that each client has the intended bullets selected. The detector uses common English headings and patterns and can miss unusual layouts.
4. Choose the workflow and reasoning effort, confirm the selection, and select **Tailor and score**. Keep the tab open. Review the before/after changes, remaining deductions and every factual claim.
5. Download the resume and, separately, the full report. To address missing evidence, add verified details to the appropriate original role and run again.

| Content | Treatment |
| --- | --- |
| Professional Summary | Rewrite selected text for relevance, supported scope and impact |
| Technical Skills | Prioritize relevant skills and reorganize categories |
| Responsibilities under each client | Rewrite selected bullets within that block, combining repetitive ones when useful |
| Name, contact details, profile, links, client and employer names, job titles, locations, all employment and education dates, credentials and other unselected lines | Copy from the reviewed source in order |
| Source formatting | Rebuild as a single column with standard headings, readable type and selectable text |

The app never replaces the entire resume with model output. It groups adjacent approved lines into numbered blocks. Python rejects edits outside those blocks and reconstructs the resume from the original and accepted replacements. A separate Profile stays fixed. Job titles stay fixed even when the target role uses a different title. Missing sections are never inserted automatically.

**The reviewed text is the preservation boundary.** Imports can flatten tables, reorder PDF text or omit images and unusual Word elements. DOCX header and footer text can appear in the body. Check all names, dates and links in the preview. Exports normalize spacing and do not preserve the original template. No score, watermark or generated footer is added. Use Word or TXT if the PDF font cannot represent a character. For a scanned document, paste verified text.

## Scoring and evidence

The initial assessment extracts JD requirements and critical terms. In separate review mode a writer proposes scoped changes. A separate reviewer evaluates each candidate against the same ordered checklist and original evidence. Python checks the checklist, term order and deduction arithmetic. It computes case-insensitive literal matches separately from the model’s conceptual and hands-on evidence assessments.

Each dimension starts at 100. The app subtracts its named deductions. The projection is the **minimum** of machine match, recruiter shortlist strength and engineering credibility. For example, scores of 97, 93 and 95 yield 93. The report includes the original gaps ranked by points, keyword evidence, precise removals and replacements, quality checks, the three scores, residual deductions and the complete resume.

In separate review mode the best reviewed version wins, with the sum of scores breaking ties. A perfect score or only evidence and structural gaps ends the loop. If fixable deductions remain at the round limit, the output is a **draft**. A rejected change cannot improve the score. The app can retain the original when nothing better passes. Model judgments can vary.

Normal mode instructs the writer to use only supplied facts. Checks reject unsupported new numeric tokens, long copied JD phrases, invalid source references, cross-block responsibility citations and claims flagged by the reviewer. These checks cannot prove factual accuracy. Verify every bullet, especially technology, ownership, dates and metrics.

**Fictional test mode** is explicitly opt-in under rewrite settings. It permits invented details within selected blocks for grading experiments only. The interface, report and filenames identify these tests. Never submit fictional claims for employment.

## API usage and privacy

- The [Responses API](https://developers.openai.com/api/docs/models/gpt-6.2-astra) receives `model="gpt-6.2-astra"`, your chosen reasoning effort (default `xhigh`), strict JSON schemas and `store=false`. No silent model substitution. Your API project needs access and billing.
- The browser defaults to one billable call. Extra High reasoning can be slow and expensive. Review [pricing](https://openai.com/api/pricing/) and account limits before running.
- The browser stores only a duration in local storage for each settings combination. It never stores the resume or job description there.
- Inputs and results stay in memory in this local, single-user app. Import, permission review, example and exports require no OpenAI call. Live runs send the job posting and resume text, including locked context. Common email, URL and phone patterns in the resume are masked on the model copy. Names, employers, addresses and other sensitive details may remain. Only use material you are authorized to send. See [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data).
- Keep the server on loopback. There is no multi-user authentication. Keep private files outside the repository or in the ignored `private/` directory. Never commit a key, a real resume or a confidential posting.
- Each input file is limited to 5 MB. PDFs must be unlocked and at most 30 pages. Resume text is limited to 80,000 characters and 1,800 lines. Job descriptions are limited to 45,000 characters.

## Development

The browser uses `POST /run/live`, a newline-delimited JSON stream. Each event has a type and elapsed seconds. Only the final result contains the resume. Legacy `POST /run` returns a single JSON response and retains its iterative default for existing integrations. Both accept `single` (boolean), `effort` (low, medium, high or xhigh), `rounds`, `resume`, `job`, `selected` and `calibration`. Set `single: true` to use one request. Both routes require the local `X-Astra: 1` header.

```bash
python -m unittest discover -v
```

Tests run offline, including an end-to-end request with simulated OpenAI responses. The offline example is never used as a fallback for live failures.

| File | Responsibility |
| --- | --- |
| [layout.py](astra/layout.py) | Section detection, approved blocks, locked text assembly |
| [model.py](astra/model.py) | Prompts, structured output contracts, API client |
| [engine.py](astra/engine.py) | Validation, iteration, score calculation and report |
| [progress.py](astra/progress.py) | Streaming status, heartbeats, cancellation and call timeouts |
| [files.py](astra/files.py) | Text extraction and Word/PDF rendering |
| [web.py](astra/web.py) and [static](astra/static) | Local HTTP endpoints and browser interface |

An HTTP 401 usually means the key needs attention. For 403 or 404, check access to the requested model. For 429, check project billing and rate limits. The app keeps the best reviewed draft if a later API call fails.
