# Astra Resume

Tailor one resume to **up to 60 job descriptions** with your choice of four models. **GPT-6.2 Astra with Extra High reasoning** is the default. Check which job requirements have supporting evidence, rerun a saved resume with another model and download a clean Word document, PDF, plain text or a separate evaluation report.

**Save each candidate once.** Select their name for future batches and enter only the new job descriptions. Confirm again when you change the source resume. The dashboard tailors the **professional summary, technical skills and client responsibilities** for each posting. The separate Profile section and other confirmed details stay fixed. Generated text never replaces your saved source.

[Preview the shared PDF template](examples/Resume-Template.pdf) · [Download the Word example](https://github.com/pogula-disc/astra-resume/raw/main/examples/Resume-Template.docx) · [Sample source text](examples/template.txt)

Queue your jobs and close the tab. Return to the dashboard to filter by date, open resumes in your browser and check estimated costs. Keep the server running for Standard and Fast processing. For lower rates, choose OpenAI Batch if you can wait up to 24 hours.

## Write a fictional resume from the job description

For an existing result such as **Original retained**, select **Rerun → Workflow → JD-first · fictional test · aim for 100 → Queue fictional test**. For a new posting choose the same workflow in **Generation settings**. Job match remains the default for applications. The dashboard now shows the recorded decision for older unchanged results when available. Rerunning creates a separate version.

1. **Write from the posting.** Astra receives the fixed outline with empty spaces for the editable content. It can invent projects, responsibilities, tools, scope and metrics for this grading exercise. The writer skips the original editable text and previous job drafts. The grader receives the original for comparison. Recognized engineering titles can become Software Engineer or Senior Software Engineer. Contact details, separate Profile, employers, clients, dates and education stay fixed. Use clear headings and one role per line. Ambiguous or unrecognized text can remain locked.
2. **Grade and revise automatically.** A separate request scores the source and draft against the posting. The lowest of Machine, Recruiter and Engineering determines the score. Each further round can use the specific deductions to revise the strongest generated draft and grade it again. There are no evidence questions. A low score never switches the test back to the source.
3. **Set a limit before starting.** One round allows up to two requests per posting. Two rounds allow up to four, including a correction and a fresh review. Choose 1–5 rounds. At two rounds, 60 postings can use 240 requests. Extra High is the default. Lower the effort for a quicker trial. Standard and paid Fast support this workflow. The limit caps requests, while token charges and elapsed time vary.
4. **Read the result.** The loop ends at 100 on all three dimensions, when no rewrite can resolve the remaining deductions, or at the limit. A draft with fixable gaps stays marked unfinished. Open **Review → Test results and exact changes** or **Download report** for the original score, ranked gaps, keywords, replacement text, quality checks, final scores, residual deductions, rationale and resume. These are internal estimates. A perfect score cannot guarantee employer screening or shortlisting.
5. **Keep the server running.** You can close the tab. If review fails, the app keeps the best graded test or labels usable ungraded work as a draft. Missing blocks are identified. A restart can recover a saved test draft without making another paid request. An interruption before usable responsibilities arrive can still require a retry.

Use these fictional results only for grading. The dashboard, report, browser warning, dated **TEST-** folder and **TEST ONLY** filenames identify them. Word and PDF use the shared resume template without a test footer. Filter by **Application workflows** before downloading a ZIP for applications. Test reruns stay in test mode. To write an application, start a new job with the confirmed profile. Generated work never updates that profile.

## Choose a resume for an application

Use **Job match · write, review and improve**, the default for Standard submissions and reruns. A high internal score cannot guarantee an interview. Check the actual posting and application questions before submitting.

1. The writer puts relevant skills, client work and supported results first. It gets a chance to improve the original even when some requirements are missing.
2. A separate request compares the original and proposed versions. It sees the posting and both texts without the writer’s rationale or previous scores. The reviewer can prefer a clearer draft even if an internal score falls. The app keeps the original if edits fail validation, the reviewer flags unsupported claims, or the comparison detects lost support for a required qualification or core duty.
3. With **Apply reviewer fixes and rescore when needed** enabled, the reviewer also writes corrections based on its findings in that same second response. Astra checks the proposed edits locally. If they produce a different draft, a third request verifies the exact new text and rescores it against the same requirements. The correction must pass the evidence checks, win the comparison and preserve or improve every score relative to the version retained in step 2. If verification fails, the earlier reviewed version remains available. There is at most one correction round.
4. The dashboard shows the saved Machine, Recruiter and Engineering scores. Open **Review** for a side-by-side comparison of **Source**, **First draft**, **Correction** (when scored) and **Saved**. Use the Saved column to identify the exported version. A rejected correction can appear for comparison. Older jobs keep their existing scores.
5. Open **Check requirements** on a completed job. Read the quoted posting and evidence in the saved version. Required qualifications, core duties, preferences and screening conditions are separate. Check authorization, location and other screening answers yourself.
6. If you have relevant experience missing from the source, select **Update evidence**. The form loads the latest linked profile and the same posting. If the profile is gone, it starts from the original snapshot. Add the tool, what you did, which client it was for and any result you can substantiate. Confirm the updated source and queue a new version. Skip unsupported claims.
7. Filter by **Required evidence found** to see drafts with traceable support for every identified minimum. **Check requirements** also flags screening conditions, gaps in core work, uncertain citations or postings without explicit minimums. The filters can overlap. Compare interview invitations across similar applications when judging whether a change helps.

Quote checks ignore case and whitespace and require the supplied resume block. They establish that text is present. A model can still overlook a requirement, misread a quote or miss an unsupported claim. A preferred skill does not count toward required coverage. A posting with no identified minimums never receives automatic full coverage.

## Optional Sol + Astra workflow

Choose **Generation settings → Workflow → Sol + Astra · plan, write and review** for new postings. For an existing resume choose **Rerun** and select the same workflow. Standard and paid Fast processing support this option. Both models must be available on your API project. The default stays Astra-only Job match.

| Request | Model | Work |
| --- | --- | --- |
| 1 | GPT-6.2 Sol High | Identify minimums, core duties, preferences, keywords and screening conditions. Match them to source quotes and propose edits by client. |
| 2 | GPT-6.2 Astra Extra High | Write the first draft from the original, the posting and supported suggestions. Only the professional summary, technical skills and client responsibilities are eligible. |
| 3 | GPT-6.2 Sol High | Compare the original and draft in a fresh request without the planning suggestions. Score Machine, Recruiter and Engineering. Propose corrections if enabled. |
| 4, only for a changed correction | GPT-6.2 Sol High | Check the corrected text against the same requirements and rescore it. Keep the earlier reviewed version if the correction fails checks or lowers any score. |

Astra receives the plan as suggestions. Local checks filter untraceable posting excerpts, source quotes and disallowed targets. A client target needs evidence from that same block. Missing qualifications and screening conditions stay separate. These checks cannot establish whether a claim is true. Verify the final text.

- **Check requirements → View Sol’s initial plan** shows the suggestions and citations alongside the independent findings. The text report includes the plan. The resume contains only the saved version.
- **Details** shows each request’s model, reasoning effort, duration and estimated cost when available. A completed rerun involving Sol + Astra also links both versions while both are saved.
- **View free Sol + Astra example** uses fictional local responses when this workflow is selected. It makes no API requests.

At 4,000 uncached input and 3,000 output tokens per request, the Standard example is **$0.228–$0.266 per posting** or **$13.68–$15.96 for 60**. This includes one Astra call and two or three Sol calls. Actual token counts, cost and speed vary. Selecting paid Fast applies its rates to both models.

For a meaningful comparison, use the same saved source and ten identical postings in separate new submissions for each workflow. A rerun can use hints from the earlier draft. Keep processing and correction settings equal. Compare elapsed time, cost, unsupported claims and coverage. Have the same reviewer assess both sets without seeing which workflow wrote them. Scores from different models can differ even for identical text.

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

Let any active Standard or Fast jobs finish before restarting. Back up your export folder if you have other tools that rely on the old paths. In the terminal running the app, press Ctrl+C once and wait for it to exit. From the existing project folder run the following commands. Your ignored local `.env` stays in place.

```bash
git pull --ff-only origin main
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m astra
```

Reload the page at [127.0.0.1:8765](http://127.0.0.1:8765).

## Saved candidates

1. Open **New batch → Saved candidates**. On the first launch after upgrading, the app imports distinct original sources from earlier local batches. It skips fictional tests. Select an imported name and verify it once because older records lack a reusable confirmation. If there is no saved source, choose **+ New candidate**.
2. Upload a resume or paste its text. New uploads are saved locally as drafts immediately. Pasted text is saved when you start reviewing it. The app uses the candidate name from the resume and keeps the full extracted text, contact information, education, work history, dates, skills and responsibilities.
3. Click **Review and save profile**. Correct any extraction errors, confirm the details and select **Save candidate profile**. This works without a job description or API key. You can also save during your first generation.
4. For future applications, choose the saved name and add job descriptions. The app remembers the most recently used profile on restart. Verify the displayed name and email before queuing. Each new generation uses the saved original. Tailored versions never replace it.

### Manage profiles

- **Edit or replace source** updates the chosen profile after you confirm the revised details. Existing jobs keep their copies. To generate from updated information, start a new batch. Rerun uses the source from the original job.
- **+ New candidate** keeps different people or resume versions separate. Identical sources reuse one record. Matching names with different sources have distinct IDs in the picker.
- The dashboard **Candidate** filter narrows progress, costs and downloads to one profile.
- **Delete profile** removes the reusable record and its dashboard grouping. Previously submitted jobs keep their source copies and exports. Deleting an individual generated resume leaves the reusable profile intact.
- Profiles are local records in this single-user app. Anyone who can access the local app can view them. Back up `~/Astra-Resumes/queue.sqlite` while the app is stopped to preserve your profiles. If you use `ASTRA_HOME`, back up the database in that folder.

## Generate a batch

1. Choose **New batch** and select the saved candidate. You can generate as many batches as needed, with up to 60 active jobs at a time.
2. Paste a job description and use **+ Add job** for additional postings. You can also select multiple job files or import a UTF-8 CSV using the [template](astra/static/jobs-template.csv). Replace the sample rows before importing. Quote descriptions containing commas or line breaks.
3. Check the target title and optional hiring client on each posting. The app recognizes common labels such as Job Title, Client, End Client and Company, plus titles written as “Engineer at Example”. Unusual postings may need manual corrections. Clear the client field to omit it. The target client comes from the posting or your entry. Past resume clients stay unchanged.
4. For a new or changed source only, choose **Review candidate details**. Check the name, phone, email, LinkedIn, education, clients, job titles and dates. Expand a role to see its detected responsibilities. Use **Correct missing or inaccurate details** and **Update details** if needed. Preview the original text in the shared template.
5. Choose the model, processing type and reasoning effort. Open **Compare costs and edit assumptions** to compare the whole submission. Click **Queue**. A confirmed profile skips the candidate check. Wait for the batch to appear on the dashboard. Unsubmitted job descriptions and unsaved corrections are temporary.
6. You can now close the tab or browser. Return to [the dashboard](http://127.0.0.1:8765) at any time. For Standard or Fast processing on a Mac you can launch with `caffeinate -i python -m astra` to prevent idle system sleep while the server runs. Keep the laptop open, connected to the internet and powered on.

### Queue controls and recovery

- Up to **60 queued plus running jobs** across batches. Completed jobs remain available and free up queue slots. Different batches can have different base resumes.
- Standard and Fast share **four concurrent jobs** by default. Change **Parallel jobs** on the dashboard to any value from 1 to 60 and click **Apply**. The setting persists. Actual throughput depends on account limits and response time. Reducing the limit lets active jobs finish first.
- The dashboard refreshes every two seconds while visible. Filter by date, batch, status, candidate, title or client. **Open resume** opens a clean reading and printing view in a new browser tab. Use **View PDF** for the exported layout in supported browsers, or download Word or PDF directly. No external document viewer or new model request is needed. Expand **Details** for the activity history, downloads and **Reuse source resume**. Open **Review** for the scores and resume. The detailed evaluation remains available as a separate report download under **Details**.
- **Pause queue** prevents new starts while active jobs finish. **Cancel** stops one queued job or running Standard or Fast job. OpenAI Batch has a separate group cancellation control. Submitted API work may still be billed. **Retry** submits a fresh attempt for a failed, cancelled or interrupted job.
- Queued jobs survive a server restart and resume unless paused. Interrupted Standard and Fast requests require a manual retry to avoid duplicate charges. Results already saved before export are formatted locally on recovery. Completed reviews survive restarts.
- If a Standard or Fast API call returns HTTP 401, 403, 404 or 429, new starts pause. Check credentials, billing and rate limits, lower concurrency if needed, then resume and retry affected jobs. There are no automatic billable retries.
- Completed means the review finished. Check **Needs attention** for scores below target, errors, incomplete exports or unchanged originals. Review every result before applying.

### Rerun and delete

- **Rerun** is available on a completed dashboard row and its review page. Choose a model, reasoning effort and processing mode, check the estimated cost and select **Queue new version**. The default rerun uses Astra Extra High with Job match and up to three paid requests. Clear the automatic corrections checkbox to cap Job match at two. Quick and Batch use one.
- Each rerun gets a new dated batch folder. The previous version remains available under **All batches**. The app shows its score for comparison. Models may grade differently. The source score on a new run comes from reassessing the original.
- An application rerun uses the same job posting, confirmed source and eligible responsibility blocks. Previous bullet wording and fixable gaps guide the writer. The original remains the evidence source. To supply new facts, use **New batch → Edit or replace source**, update the source and confirm it for a new submission. Legacy fictional test runs require this fresh confirmation.
- **Delete** asks for confirmation before permanently removing a completed version from local history and deleting the files recorded for that version, including edits saved at those paths. Move any files you want to keep first. Missing exports are skipped. The app leaves other files and folders alone. If a filesystem error interrupts deletion, correct the problem and retry.
- When the last job in a batch is deleted, the batch copy of its source is removed. Its saved candidate profile remains available. Other batches, including reruns with their own copy of the source and previous writing suggestions, remain independent. Separate downloads, backups, provider records and incurred charges remain. Dashboard cost totals cover retained jobs.

### Files and downloads

The app automatically saves Word, PDF, plain text and a separate evaluation report under `~/Astra-Resumes/exports/YYYY-MM-DD/HHMMSS_batchID/`. Each day uses the local date when you queued the postings, even if processing finishes the next day. Each submission has its own time and ID subfolder. ZIP downloads preserve this layout. Reports are under `reports/`. In Finder press **Command + Shift + G** and paste the export path. The dashboard also shows the exact location.

On the first restart after updating, Astra moves recognized older batch folders into their date folders and updates the dashboard paths. If a destination conflicts or permissions prevent a move, the original stays in place and the dashboard shows a warning. Untracked folders are left alone. Update any external shortcuts to moved files.

| Hiring client | Example saved Word filename |
| --- | --- |
| Northwind | `Alex Morgan - Senior Software Engineer - Northwind.docx` |
| Unavailable | `Alex Morgan - Senior Software Engineer.docx` |
| Duplicate within the batch | `Alex Morgan - Senior Software Engineer (2).docx` |

Unsafe characters are removed and very long components shortened. Test mode adds a TEST ONLY prefix. Download individual files or choose a ZIP containing up to 60 matching completed jobs in Word, PDF, text, reports or all formats. Batch subfolders prevent duplicate ZIP names. If an export format fails, the dashboard flags it and keeps the reviewed result and remaining formats.

## Choose cost and turnaround

**GPT-6.2 Astra, Extra High reasoning, Standard pricing and Job match remain the defaults.** For a slow resume, open **Dashboard → Details**. New jobs show queue time, duration of each request, time to first text and reported reasoning tokens when available. Older entries show elapsed time between recorded milestones. Increasing parallel jobs can shorten a queue. A single resume still needs its draft before review and its corrections before verification.

For a faster run, choose an option in **Generation settings** or **Rerun**. Try the same posting once to compare speed, cost and accuracy before scaling up.

- **Use Low at Standard rates** keeps your model and workflow, selects Low reasoning and uses Standard processing. This can reduce reasoning time at the usual token rates. Check the draft for missed details.
- **OpenAI processing → OpenAI Fast** requests [Fast mode](https://developers.openai.com/api/docs/guides/fast-mode) for all calls in this submission. Leave reasoning at Extra High if you want to preserve that setting. Fast costs **2× the Standard token rates** on the supported models. Latency and availability vary. The form returns to Standard after a paid Fast submission. A retry uses the original processing setting. The app requests the Standard tier explicitly for ordinary dashboard jobs and uses the returned tier for cost estimates when available.
- **Quick + Low** uses one self-assessed request. Stay on Job match if you want independent review, corrections and rescoring.
- **Batch** uses the [OpenAI Batch API](https://developers.openai.com/api/docs/guides/batch) at half the global Standard token rates. Use it for independent Quick rewrites that can wait up to 24 hours. You can keep Astra Extra High with this discount. Separate review rounds require Standard or Fast because later calls depend on earlier results.

### Example cost for 60 Quick resumes

These examples assume 4,000 uncached input tokens and 3,000 total output tokens, including reasoning, per posting. Each posting uses one request. Actual usage can differ substantially with long resumes, detailed reports and higher reasoning effort.

| Model | Standard total | Batch total |
| --- | ---: | ---: |
| GPT-6.2 Astra | $9.12 | $4.56 |
| GPT-6.2 Sol | $2.28 | $1.14 |
| GPT-6.1 Terra | $1.14 | $0.57 |
| GPT-6 Luna | $0.114 | $0.057 |

The [pricing page](https://developers.openai.com/api/docs/pricing) shows different rates for each processing option. Astra at $4 input and $20 output per million already includes the Batch discount. The app uses the global endpoint and applies the discount once. Estimates exclude regional premiums, taxes and account-specific pricing.

Use **Compare costs and edit assumptions** before queuing. For a more useful estimate, run one representative job and divide the input and output totals from **Details** by the number of requests and enter those averages. The comparison assumes uncached input and all configured review rounds. The estimate imposes no spending cap.

After generation, the dashboard estimates costs from returned usage, including reported cached reads and reasoning within output. Reported cache writes use the 30-minute rate. During comparison the app sends unchanged blocks once and identifies replacements by block ID. Local checks still use the complete source and draft. Common resume content precedes the varying posting to help prefix reuse where available. Cache hits are not guaranteed. Totals cover the selected date and batch, including priced retries. Older jobs, missing usage, failed requests and long contexts may be unpriced. Check OpenAI billing for actual charges. The app uses a local rate table.

### How discounted Batch works

1. Select **Batch** explicitly. It uploads a JSONL request file. Your project needs access to the chosen model, Responses, Files and Batches, including reading results. OpenAI schedules these jobs independently of the local parallel setting.
2. Wait for the OpenAI batch ID to appear on the dashboard before stopping the server. Once accepted, the batch runs even if your computer sleeps. Keep the local queue database. Restart with the same project key within seven days to collect results before the output files expire.
3. While running, the app checks OpenAI about once a minute and shows group counts. When the batch ends, it matches results to postings by ID, checks the original edit permissions and saves each valid result locally. There is no streaming preview during remote processing.
4. Pausing holds new submissions. **Cancel whole batch** requests cancellation for the entire submitted group. Cancellation can take time. Completed requests can still be billed. Expired or cancelled batches may return partial results. Check individual job statuses.
5. On restart the app reconnects to existing batches. If a submission reply was lost, it checks OpenAI for the original before marking an unresolved submission interrupted. Verify the input file ID in your OpenAI project before manually retrying. A retry may incur another charge. There is no automatic switch to Standard.

**Privacy for Batch.** Requests include the same masked model input as Standard. Batch also stores uploaded and generated files with OpenAI. The app requests expiry after two days for input and seven days for output and error files, measured from each file’s creation. These settings do not remove local history or control all provider records. Batch is incompatible with Zero Data Retention. Check [data controls and residency](https://developers.openai.com/api/docs/guides/your-data) before uploading sensitive material.

## Choose speed or additional review

| Browser settings | API calls | What happens |
| --- | ---: | --- |
| Quick + Low | 1 | Fastest option. The model rewrites and scores in one response with less reasoning. |
| Quick + Extra High | 1 | Same workflow with more reasoning. Can still take several minutes. |
| Sol + Astra | 3–4 | Sol plans and reviews, Astra writes, and Sol checks any changed correction. |
| Job match (Standard default) | 2–3 | Write, review and propose fixes. Verify and rescore a changed draft before accepting it. |
| Job match with automatic corrections off | 2 | Write once, compare both versions and check evidence for the posting. |
| JD-first fictional test | Up to 2, 4, 6, 8 or 10 | Write from the posting, score separately and revise within the chosen limit. |
| Aim for 99+ | Up to 3, 5, 7, 9 or 11 | Score the original, then alternate writing and independent review for 1–5 rounds. |

Quick mode produces a **draft** with self-assessed scores. Application workflows apply the same local checks for locked lines, numeric evidence, source references and copied phrases. A separate model request provides another opportunity to catch unsupported statements. Selecting Low may reduce review depth. Paid Fast processing is opt-in.

The table gives the call count **per posting**. A batch of 60 Quick jobs uses up to 60 calls. For 60 postings Job match uses up to 180 calls, or 120 with automatic corrections off. Aim for 99+ can use up to 300 calls with two rounds or 420 with three. Token usage varies by workflow. Check your API budget before starting. Each Standard or Fast call has a 15-minute timeout. For both, the dashboard reports elapsed time, the current stage, received character counts, reported token usage and average processing time for completed jobs. Actual remaining time varies.

## Use your own resume for applications

1. Paste or upload both documents. Supported inputs include DOCX, text PDFs, UTF-8 TXT and Markdown. Use the [example resume](examples/resume.txt) and [job posting](examples/job.txt) for a first run.
2. Check the imported text and reading order. Put headings on separate lines. Keep each role, client, date range and responsibility on its own line. Join any PDF lines that split a single bullet. Repair missing content before continuing.
3. Select **Review candidate details**. The detector uses English headings, labels and patterns. Review each role and the template preview, including any items marked **Not detected**. The original text controls the final wording. The extracted labels help with checking and never replace or reorder the source. The confirmed candidate name also supplies the filename.
4. If a role is missing, add a **Professional Experience** heading, use separate **Client**, **Role** and date lines, then put one bullet per responsibility under **Responsibilities**. For education, use an **Education** heading. A missing LinkedIn profile is optional. Correcting the source requires fresh confirmation. If no duties are found, generation waits for a corrected source.
5. Confirm once per source version. Review the resulting changes and verify every factual claim. Unsupported edits are rejected. The app flags unchanged responsibility blocks, including when the original is retained.

| Content | Treatment for new dashboard submissions |
| --- | --- |
| Responsibilities under each client | Tailor detected duties using evidence from the same block |
| Professional summary and technical skills | Prioritize relevant, supported facts from the source |
| Separate Profile section | Keep the confirmed wording |
| Contact details, links, employers, clients, titles, locations, dates, education, credentials and remaining sections | Copy from the confirmed source in order |
| Browser, Word and PDF | Use one single-column design with a prominent name, teal section headings, fine rules and hanging bullet indents |

The server identifies editable blocks automatically. Place **Professional Summary** and **Technical Skills** on their own lines with the content below. Missing sections are never inserted. The form flags sections without detected editable text. Mixed heading and content lines, dates and other protected metadata can stay locked. A source revision check prevents approval from carrying over after a correction. Inline responsibility headings may be split from the following text before review. A role with no detected duties keeps its original text. No missing experience is invented. Older queued jobs and retries retain their original edit scope. Use **Reuse source resume** for the new confirmation workflow.

The template applies to new exports and browser previews. Fonts, wrapping and page breaks can vary by viewer. Existing downloaded and saved Word and PDF files are left intact.

**The reviewed text is the preservation boundary.** Imports can flatten tables, reorder PDF text or omit images and unusual Word elements. DOCX header and footer text can appear in the body. Check all names, dates and links in the preview. Exports normalize spacing and do not preserve the original template. No score, watermark or generated footer is added. Use Word or TXT if the PDF font cannot represent a character. For a scanned document, paste verified text.

## Scoring and evidence

The model identifies posting requirements and critical terms. In separate review mode a writer proposes scoped changes. A separate reviewer evaluates each candidate against the same ordered checklist and original evidence. Python checks the checklist, term order and deduction arithmetic. It computes case-insensitive literal matches separately from the model’s conceptual and hands-on evidence assessments.

Each dimension starts at 100. The app subtracts its named deductions. The internal overall score is the **minimum** of machine match, recruiter shortlist strength and engineering credibility. For example, scores of 97, 93 and 95 yield 93. The report includes the original gaps ranked by points, keyword evidence, precise removals and replacements, quality checks, the three scores, residual deductions and the complete resume.

Filter the dashboard by **Score target met** or **Below score target**. Application workflows use 99 on every axis. Fictional JD-first tests use 100. For example, Machine 61, Recruiter 71 and Engineering 47 yield an overall 47.

In **Aim for 99+**, the writer prioritizes the weakest dimension. Each changed draft gets a separate assessment against the same checklist. The best validated version wins, with the sum of scores breaking ties. Processing stops when all three scores reach 99, only evidence or structural gaps remain, or the round limit is reached. Below-target versions remain available as drafts. The app can retain the original if no improvement passes. No score is automatically raised to meet the target.

Normal mode instructs the writer to use only supplied facts. Checks reject unsupported new numeric tokens, long copied JD phrases, invalid source references, cross-block responsibility citations and claims flagged by the reviewer. These checks cannot prove factual accuracy. Verify every bullet, especially technology, ownership, dates and metrics.


## API usage and privacy

- The [Responses API](https://developers.openai.com/api/docs/models/gpt-6.2-astra) receives the selected model (default `gpt-6.2-astra`), your chosen reasoning effort (default `xhigh`), strict JSON schemas and `store=false`. No silent model substitution. Your API project needs access and billing.
- The default Standard workflow can use up to three billable calls per posting. Quick and Batch use one. Extra High reasoning can be slow and expensive. Review [pricing](https://openai.com/api/pricing/) and account limits before running.
- Saved candidate profiles, drafts, submitted resumes, postings, detected edit targets, job progress and results persist locally in plain text in `~/Astra-Resumes/queue.sqlite` and the export directory. Use a private, protected folder. There is no automatic expiration. To remove local history, stop the app first and remove only data you no longer need. Removing the database clears profiles, dashboard history and the pending queue. Exported files are separate.
- Override the local data directory with `ASTRA_HOME` in `.env` before starting. Switching folders opens a separate history. Keep this directory outside the public repository. Only one server may own a data directory at a time.
- Import, candidate confirmation, example and exports require no OpenAI call. Live runs send the job posting and resume text, including locked context. Common email, URL and phone patterns in the resume are masked on the model copy. Names, employers, addresses and other sensitive details may remain. Only use material you are authorized to send. See [OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data).
- Keep the server on loopback. There is no multi-user authentication. Keep private files outside the repository or in the ignored `private/` directory. Never commit a key, a real resume or a confidential posting.
- Each input file is limited to 5 MB. PDFs must be unlocked and at most 30 pages. Resume text is limited to 80,000 characters and 1,800 lines. Job descriptions are limited to 45,000 characters.

## Development

The profile endpoints require the local `X-Astra: 1` header. Use `POST /queue/profiles/draft` to store an imported source, `GET /queue/profiles` to list candidates and `GET /queue/profiles/{key}` to load one. The browser uses `POST /candidate` for correction previews. It confirms a profile with `POST /queue/profiles`, passing the reviewed text, revision and explicit confirmation. Updates also carry the profile ID and previous revision.

For Sol + Astra, include `"hybrid":true, "match":true, "single":false, "model":"gpt-6.2-astra", "effort":"xhigh"`. Use `"refine":true` to enable corrections and `"tailor_overview":true` on saved profile generation and reruns to include summary and skills. The app selects Sol High for planning and review. The result includes `fit.plan` and the queue records the model used for each request under `timings`. Existing callers default to `hybrid=false`.

Queue endpoints accept `processing` values `standard`, `fast` (paid) or `batch`. To request the dashboard defaults via the API, pass `"processing":"standard", "single":false, "match":true, "refine":true, "tailor_overview":true` on profile generation or rerun. Job match ignores rounds and requires real source evidence. Omitting `refine` preserves the two-request Job match behavior for existing clients and queued jobs. Quick and iterative workflows can also opt into summary and skills edits with `tailor_overview`. Saved jobs retain the actual selected blocks.

For reuse, `POST /queue/profiles/{key}/generate` takes a revision, unique 32-character lowercase hexadecimal request ID, settings and 1–60 postings. The server checks the saved revision and confirmation, then copies the stored source and responsibility IDs into the batch. Reuse the request ID after a lost response. `POST /queue/profiles/{key}/delete` requires the current revision and explicit confirmation. The existing `POST /queue/confirmed` route also saves a reusable profile.

For a completed job, `POST /queue/jobs/{key}/rerun` takes a fresh request ID and optional model, effort, processing, single and rounds settings. Reuse the same request ID when recovering from a lost reply. `POST /queue/jobs/{key}/delete` requires `{"confirmed":true}`. Both routes require the local header.

Legacy integrations may still submit explicit edit IDs to `POST /queue/batches`. This older interface can edit selected summaries and skills. Direct clients may also use `POST /run/live`, a connection-bound newline-delimited JSON stream that stops on disconnect. Each event has a type and elapsed seconds. Only the final result contains the resume. Legacy `POST /run` returns a single JSON response and retains its iterative default for existing integrations. Both accept `single` (boolean), `effort` (low, medium, high or xhigh), `rounds`, `resume`, `job`, `selected` and `calibration`. Set `single: true` to use one request. For the separate JD-first exercise set `simulation: true`, `single: false` and use Astra with match, hybrid and refine disabled. An ungraded recovery has null before and after scores. Both routes require the local `X-Astra: 1` header.

```bash
python -m unittest discover -v
for js in astra/static/*.js; do node --check "$js"; done
```

Tests run offline, including an end-to-end request with simulated OpenAI responses. The offline example is never used as a fallback for live failures.

| File | Responsibility |
| --- | --- |
| [profiles.py](astra/profiles.py) | Saved originals, confirmations, historical import and candidate grouping |
| [candidate.py](astra/candidate.py) | Local extraction, role grouping, confirmation checks and automatic targeting |
| [layout.py](astra/layout.py) | Section detection, approved blocks, locked text assembly |
| [model.py](astra/model.py) | Prompts, structured output contracts, API client |
| [planning.py](astra/planning.py) | Sol and Astra routing, planning suggestions and source checks |
| [matching.py](astra/matching.py) | Job criteria, evidence tracing and comparison checks |
| [engine.py](astra/engine.py) | Validation, iteration, score calculation and report |
| [queue.py](astra/queue.py) | Persistent scheduling, cancellation, recovery, file storage and ZIP exports |
| [dates.py](astra/dates.py) | Local date folders and legacy export migration |
| [pricing.py](astra/pricing.py) | Model choices and usage estimates |
| [remote.py](astra/remote.py) | OpenAI Batch submission, status, recovery and result matching |
| [batches.py](astra/batches.py) | Batch input validation, CSV import and filename rules |
| [progress.py](astra/progress.py) | Streaming status, heartbeats, cancellation and call timeouts |
| [files.py](astra/files.py) | Text extraction and Word/PDF rendering |
| [web.py](astra/web.py) and [static](astra/static) | Local HTTP endpoints and browser interface |

An HTTP 401 usually means the key needs attention. For 403 or 404, check access to the requested model. For 429, check project billing and rate limits. The app keeps the best reviewed draft if a later API call fails.
