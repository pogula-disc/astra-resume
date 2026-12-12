# Astra Resume

Generate a software engineering resume for one candidate and one job. A separate **Batch processing** page supports up to 60 job descriptions. Astra writes the summary, skills and responsibilities and scores each resume against its posting.

[Preview the shared PDF template](examples/Resume-Template.pdf) · [Sample posting](examples/job.txt) · [CSV template](astra/static/jobs-template.csv)

## Create a resume

1. Open **New resume**. Select a saved candidate or use **+ New candidate** to enter details manually or import a resume. Review and confirm new profiles once. Generate stays disabled until a candidate is confirmed.
2. Paste the full job posting or select **Upload job file**. Check the suggested title and optionally enter the hiring client for the filename.
3. Keep **Standard** processing and **Low** reasoning. Click **Generate resume**. Astra automatically corrects fixable gaps or invalid output once.
4. Follow progress and the score beside the posting. Choose **+ New resume** to start another while the first runs. Each submission has an independent job ID, score, cancellation, history and export folder.
5. Click a status or score to open that job’s expanded dashboard details. Use **Back to resume** to return to the form. **Dashboard** opens the full queue. From there, open a resume in the browser, download Word or PDF, or select **Review** for the scores and report.

You can close the tab once the jobs show a status. Keep the server running for Standard and Fast. On macOS, `caffeinate -i python -m astra` helps prevent idle sleep.

## Batch processing

Open **Batch processing** in the top navigation. Select a candidate, then use **+ Add job**, **Upload job files** or **Import CSV**. OpenAI Batch is preselected here for discounted processing. For immediate processing of multiple postings, choose Standard or Fast. Review the count and select **Submit batch**. Each result has its own progress and score.

The two pages keep their job descriptions, processing choices, reasoning settings and progress lists separate. Switching pages never submits a draft. The individual form and rerun dialog offer Standard and Fast only.

| Setting | Requests per posting | Purpose |
| --- | ---: | --- |
| Standard (default) | 1–2 | GPT-6.3 Astra writes and self-scores the resume. One automatic correction is available when needed. |
| Paid Fast processing | 1–2 | Apply the same correction rules using the selected priority tier. Access and speed vary. |
| Discounted Batch | 1 | Submit asynchronously for lower rates when turnaround can take up to 24 hours. |

Extra High remains available in the reasoning selector. It can take longer. For 60 postings, discounted processing uses 60 paid requests. Standard or Fast can use 60–120. The second request includes feedback and can use a different number of tokens. Estimated costs depend on token usage. See [API pricing](https://openai.com/api/pricing/) before large runs.

## What gets generated

Every new resume uses the selected candidate’s name. Clearing the selection preserves the job descriptions and disables generation. The offline example is separate from the live queue.

**Total work experience** appears during candidate confirmation, on the saved candidate card and in the professional summary. Astra counts each calendar month worked once, including the first and last months of each role. It excludes gaps, education and future months. **Present** runs through the month you submit the job. Rerunning recalculates the total from the original work dates. The calculation runs locally without an extra API call.

The displayed total uses completed years followed by **+**. For example, 12 years and 8 months becomes **12+ years**, and 10 years and 2 months becomes **10+ years**. Totals below one year display **less than 1 year**.

Use month and year for every role, for example **Jan 2021 – Mar 2024**. For year-only dates, Astra labels the midpoint of the possible totals as an estimate rounded to whole years. If a range is missing or invalid, generation continues without a calculated total. Edit the candidate’s work dates to include it.

The app sends client names, client locations, employment dates and education with the posting and target title. It inserts contact details, separate Profile text and any manually supplied titles locally. The model scores the titles it proposes. Old summaries, skills, responsibilities and previous job scores are excluded from the generation and scoring inputs. The optional hiring client names the export.

**Rerun** uses the original candidate details and posting. For an older job without a candidate, **Choose candidate** reopens its posting, title and hiring client. Select or add a candidate before generating a new version. On upgrade, unassigned jobs waiting for submission are marked interrupted. Existing results remain available and provider batches already submitted can still return their original results.

## If a request finished but validation failed

For a failed job with a candidate, choose **Rerun**. Reruns default to Standard processing and Low reasoning with up to two paid requests. Both rerun and retry can incur charges.

The app accepts search metrics such as NDCG@10 and Recall@K, preserves leading decimals and normalizes common spacing issues locally. A rejected field is identified by section and position without quoting its contents. If a usable role remains, the app can save a partial draft and explain omissions in the report. It withholds the score when the exported text differs materially from the scored version. Jobs can still fail when no usable responsibilities remain or roles cannot be matched safely to fixed clients.

Older failed jobs that only recorded a generic error lack the discarded response. Updating the app does not recover that response.

## Scores and limits

Standard and Fast apply the same rules to new jobs and reruns. Both calls use the selected model, reasoning level and processing tier.

- A valid 100 or a result with only unfixable deductions finishes after one call.
- A fixable deduction or a completed response that fails resume or score validation triggers one correction. No third call is made.
- A refusal, timeout, connection failure or API error stops the attempt. If a valid first draft exists, Astra keeps it.
- Expand **Details** to see the time, estimated cost and available score for each pass. **Saved draft** marks the retained version. **Review** shows the three score dimensions.
- Jobs queued before this update and **Retry same settings** preserve their original request limit. The default parallelism stays at four. Existing custom limits stay in effect.

Astra targets 100 on Machine, Recruiter and Engineering. It reports its own deductions for the generated text. Python subtracts the named points and takes the lowest of the three dimensions. For example, 100, 96 and 89 yield 89. There is no independent reviewer or original resume score. A second pass cannot raise the score for unchanged text. An interrupted correction can leave the first draft available. If no score can be validated for a usable draft, the app marks it unscored. If no usable text was returned, retry the job.

These scores are internal estimates. They cannot guarantee a particular employer ATS result or a shortlist. The report includes requirements, keywords, quality checks and remaining gaps.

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

Open [127.0.0.1:8765](http://127.0.0.1:8765). Choose **View offline example** to test the report and downloads for free, even without a key. It uses sample data. Press Ctrl+C to stop. After changing the key, restart the app.

On Windows PowerShell, create the environment with `py -3.12 -m venv .venv`, activate with `.\.venv\Scripts\Activate.ps1`, install the same requirements, and create a plain text `.env` using the example. Launch with `python -m astra`.

## Update an existing installation

New resumes, corrections, reruns and local retries use [GPT-6.3 Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra) (`gpt-6.3-astra`) by default. The existing API key works if its project has access. Previously submitted OpenAI batches finish on their original model. Saved resumes retain their original model labels.

Let any active Standard or Fast jobs finish before restarting. Back up your export folder if you have other tools that rely on the old paths. In the terminal running the app, press Ctrl+C once and wait for it to exit. From the existing project folder run the following commands. Your ignored local `.env` stays in place.

```bash
git pull --ff-only origin main
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m astra
```

Reload the page at [127.0.0.1:8765](http://127.0.0.1:8765).

## Candidate profiles

### Add a candidate

1. Select **+ New candidate** on **New resume**. **Enter manually** opens by default. Enter a full name and at least one client or employer. The other fields are optional.
2. Fill in email, phone, location, LinkedIn, website and any separate Profile text to keep.
3. List work experience in the order you want it displayed. Use **+ Add role** for each additional client. Enter the client location separately and choose **Current role** for an end date of Present. Enter an exact job title to keep it or leave it blank for Astra to choose.
4. Add school, degree, field of study, location and dates. Use **+ Add education** for additional entries.
5. Choose **Review and save profile**, check the details, confirm and select **Save candidate profile**. This works locally without a job description, resume or API key.

### Import a resume

Select **Import resume** and drop one file onto the upload area, choose **browse files**, or paste the text. You can also drop a file directly onto the open **Enter manually** form. Astra asks before replacing unsaved candidate edits.

Files can be up to 5 MB. Astra reads DOCX, Word 97–2003 DOC, RTF, OpenDocument text (ODT), TXT, Markdown (`.md` or `.markdown`) and unlocked PDFs with selectable text on every page (up to 30 pages). For image-only scans, use text recognition first or paste the text. Import runs locally without a model request.

Select **Enter manually** to edit the extracted contact details, profile, roles and education. From candidate confirmation, select **Edit fields** to open the same form. Check dates and locations before saving. When you save through the form, any job title left in a field stays fixed. Clear a title to let Astra choose it.

### Manage profiles

- **Edit candidate** opens the filled form for saved candidates, including earlier imports. You can still view the imported text under **Import resume**. The text stays local when you save through the form. Confirm the revised fields to update the same profile. Existing jobs and reruns keep their original details. Start a new resume to use an updated profile.
- **+ New candidate** keeps different people or resume versions separate. Identical sources reuse one record. Matching names with different sources have distinct IDs in the picker.
- The dashboard **Candidate** filter narrows progress, costs and downloads to one profile.
- **Delete profile** removes the reusable record and its dashboard grouping. Previously submitted jobs keep their source copies and exports. Deleting an individual generated resume leaves the reusable profile intact.
- Profiles are local records in this single-user app. Anyone who can access the local app can view them. Back up `~/Astra-Resumes/queue.sqlite` while the app is stopped to preserve your profiles. If you use `ASTRA_HOME`, back up the database in that folder.

### Queue controls and recovery

- Each generation page refreshes its active jobs every two seconds while visible. The timer shows elapsed processing time. During corrections the first score is provisional. The final score belongs to the saved draft. Expand a title to read its submitted posting.
- Reloading the same tab restores up to 60 submitted jobs per page using job IDs in session storage. A new tab can reach all saved jobs from **Dashboard**. Unsubmitted edits are kept when switching views within the page and are lost on reload.
- Up to **60 queued plus running jobs** across both pages. Completed jobs remain available and free up queue slots.
- Standard and Fast share **four concurrent jobs** by default. Expand **Queue controls and usage** on the dashboard and change **Parallel jobs** to any value from 1 to 60 and click **Apply**. The setting persists. Actual throughput depends on account limits and response time. Reducing the limit lets active jobs finish first.
- The dashboard refreshes every two seconds while visible. Filter by date, status, candidate, title or client. When grouped jobs exist, the **Show** menu offers individual resumes or a specific group. **Open resume** opens a clean reading and printing view in a new browser tab. Use **View PDF** for the exported layout in supported browsers, or download Word or PDF directly. No external document viewer or new model request is needed. Expand **Details** for the activity history, downloads and optional **Reuse fixed details**. Open **Review** for the scores and resume. The detailed evaluation remains available as a separate report download under **Details**.
- **Pause queue** prevents new starts while active jobs finish. **Cancel** stops one queued job or running Standard or Fast job. OpenAI Batch has a separate group cancellation control. Submitted API work may still be billed. **Retry same settings** repeats the original processing, reasoning and correction settings. **Rerun** lets you change those settings and keeps the earlier job in your history.
- Queued jobs survive a server restart and resume unless paused. Interrupted Standard and Fast requests require a manual retry to avoid duplicate charges. Results already saved before export are formatted locally on recovery. Completed reviews survive restarts.
- If a Standard or Fast API call returns HTTP 401, 403, 404 or 429, new starts pause. Check credentials, billing and rate limits, lower concurrency if needed, then resume and retry affected jobs. A failed provider request is never silently repeated.

### Delete and export

- The status menu shows **All statuses**, **Queued**, **Running**, **Completed**, **Failed**, **Interrupted** and **Cancelled**. Scores and review warnings stay on each job. A finished resume with a warning appears under **Completed**.
- **Delete** is available on every job. Confirm to permanently remove its local history, drafts and tracked files, including edits saved at those paths. Move any files you want to keep first. Missing exports are skipped. If a filesystem error interrupts deletion, correct the problem and retry.
- Deleting a queued job removes it from the queue. Deleting a running Standard or Fast job stops its local worker. Work already sent to OpenAI may still be billed.
- For OpenAI Batch, deletion excludes the job from pending submissions. If already submitted, Astra discards that job’s result and keeps other pending jobs running. When you delete the last pending job, Astra requests cancellation of the submitted batch. Keep the server running while it contacts OpenAI. Charges may still apply.
- When the last job in a batch is deleted, the batch copy of its source is removed. Its saved candidate profile remains available. Other batches, including reruns with their own copy of the source, remain independent. Separate downloads, backups, provider records and incurred charges remain. Dashboard cost totals cover retained jobs.

### Files and downloads

Client headings preserve location parentheses, including when the dates also appear in parentheses. If an older resume is missing a closing parenthesis, reopen it from the dashboard and download it again. Astra corrects the preview and downloads locally, including ZIP exports. No paid rerun is needed. For affected resumes, Word and PDF downloads use the saved resume text. Any manual changes to the original files remain in your export folder.

The app automatically saves Word, PDF, plain text and a separate evaluation report under `~/Astra-Resumes/exports/YYYY-MM-DD/HHMMSS_requestID/`. Each day uses the local date when you queued the postings, even if processing finishes the next day. Each submission has its own time and ID subfolder. ZIP downloads preserve this layout. Reports are under `reports/`. In Finder press **Command + Shift + G** and paste the export path. The dashboard also shows the exact location.

On the first restart after updating, Astra moves recognized older batch folders into their date folders and updates the dashboard paths. If a destination conflicts or permissions prevent a move, the original stays in place and the dashboard shows a warning. Untracked folders are left alone. Update any external shortcuts to moved files.

| Hiring client | Example saved Word filename |
| --- | --- |
| Northwind | `Alex Morgan - Senior Software Engineer - Northwind.docx` |
| Unavailable | `Alex Morgan - Senior Software Engineer.docx` |
| Duplicate within the batch | `Alex Morgan - Senior Software Engineer (2).docx` |

Previously saved files keep their original paths on disk. The dashboard and new downloads use the current naming format. Unsafe characters are removed and very long components shortened. Download individual files or choose a ZIP containing up to 60 matching completed jobs in Word, PDF, text, reports or all formats. Separate submission folders prevent duplicate ZIP names. If an export format fails, the dashboard flags it and keeps the reviewed result and remaining formats.

### How discounted Batch works

1. On **Batch processing**, select **OpenAI Batch** and submit the postings. Astra uploads a JSONL request file. Your project needs access to the chosen model, Responses, Files and Batches, including reading results. OpenAI schedules these jobs independently of the local parallel setting.
2. Wait for the OpenAI batch ID to appear on the dashboard before stopping the server. Once accepted, the batch runs even if your computer sleeps. Keep the local queue database. Restart with the same project key within seven days to collect results before the output files expire.
3. While running, the app checks OpenAI about once a minute and shows group counts. When the batch ends, it matches results to postings by ID, validates the response and saves each valid result locally. There is no streaming preview during remote processing.
4. Pausing holds new submissions. **Cancel whole batch** requests cancellation for the entire submitted group. Cancellation can take time. Completed requests can still be billed. Expired or cancelled batches may return partial results. Check individual job statuses.
5. On restart the app reconnects to existing batches. If a submission reply was lost, it checks OpenAI for the original before marking an unresolved submission interrupted. Verify the input file ID in your OpenAI project before manually retrying. A retry may incur another charge. There is no automatic switch to Standard.

**Privacy for Batch.** Requests include the same model input as Standard. Batch also stores uploaded and generated files with OpenAI. The app requests expiry after two days for input and seven days for output and error files, measured from each file’s creation. These settings do not remove local history or control all provider records. Batch is incompatible with Zero Data Retention. Check [data controls and residency](https://developers.openai.com/api/docs/guides/your-data) before uploading sensitive material.

## Privacy and API

The app binds to loopback for a single local user. Profiles, optional source snapshots, postings, drafts, costs and results persist locally in plain text. Keep the data directory and API key private. Set `ASTRA_HOME` to change the data directory. No automatic local expiration is configured. Responses requests use `store=false`. The provider may retain other records. Only include information you are authorized to send. Review [data controls](https://developers.openai.com/api/docs/guides/your-data).

Local generation routes require the `X-Astra: 1` header and explicit `"generated": true`. The previous API spelling remains supported. The old scoring code remains for compatibility with historical records and in-flight provider results.

- `POST /queue/profiles/{key}/resume` takes the confirmed profile’s `revision`, a unique 32-character lowercase hexadecimal `request_id`, `generated: true` and one `posting` with `title`, `job` and optional `client`. It accepts optional `effort` and `processing` (`standard` or `fast`) and returns a single `job_id`. Reuse the same request ID if a response was lost.
- `POST /queue/profiles/{key}/generate` takes the confirmed profile’s `revision`, a unique 32-character lowercase hexadecimal `request_id`, `generated: true` and 1–60 `postings`, each with `title`, `job` and optional `client`. Reuse that ID after a lost response to prevent duplicate charges. Posting-only routes reject requests before queueing.
- The bulk response includes `batch` and `job_ids` in submission order. `POST /queue/progress` takes `ids` for up to 60 jobs and returns progress keyed by job ID. Deleted jobs are omitted. Set `include_postings: true` to restore the submitted titles, clients, descriptions and candidate names.
- Bulk API settings include `effort` (default `low`), `processing` (default `standard`, also `fast` or `batch`) and `improve` (defaults to true for Standard and Fast, false for Batch). API clients can explicitly send `improve: false` for a single request. Batch rejects `improve: true`.
- `POST /candidate` and imported profile responses include editable suggestions in `manual_prefill`. These may be incomplete. `POST /candidate/manual` validates structured details and returns a revision. `POST /queue/profiles/manual` saves the reviewed `manual` object with its `revision` and `confirmed: true`. Edits also include `profile_id` and `previous_revision`. The optional `import_source` retains the imported text locally for the source editor.
- `POST /queue/jobs/{key}/rerun` takes a new request ID, generation flag, `keep_details: true` and optional settings. The original job must have candidate details.
- `POST /run` and `POST /run/live` require a candidate resume in `resume`, a posting in `job`, the generation flag and `keep_details: true`. The live route is connection-bound. Use the queue for background work. For direct `POST /queue/batches` submissions, also supply `keep_details: true` and ensure the candidate name matches the resume.
- `POST /queue/jobs/{key}/delete` requires explicit confirmation.

Run `python -m unittest discover` for offline regression tests. Check browser JavaScript with `node --check astra/static/app.js`.
