# CitedWhere 2.0

Find papers that cite your work. Open the reference, read the passage and keep a record of how other researchers used your findings.

**[Download CitedWhere for Mac](https://github.com/mehmet-bicakci/citedwhere/releases/latest)** · Apple silicon · macOS 14 or later · MIT license

Download the macOS ARM64 ZIP and its SHA-256 checksum from **Assets**. Unzip it and move **citedwhere.app** to Applications. The app includes Python. The build is ad hoc signed and has no Apple notarization. macOS may block the first launch.

## Get started

Choose **New library** for an empty workbook and inbox, **Open library** for an existing public-edition folder, or **Try the demo** for a fictional paper. The Mac app opens an integrated workspace. The library manager remains available from the Library menu.

1. Choose **Add publication** and enter a title, year, authors and DOI when available. Choose **Profiles and indexing → Add profile** to link an account. Pick a service or add a custom HTTPS page with your own label. You can edit, archive and restore profiles. Each library keeps its own list and dated observations. You can use the library without any profiles.
2. Select **Update citations** to check the inbox and search OpenAlex, Semantic Scholar and OpenCitations. **Refresh view** reads saved records offline. To focus an online search, select a publication in Citation searches and choose **Update this paper**.
3. In **Inbox**, select **Add PDFs** or check existing files. Choose **Review matches** to inspect the title and byline, compare possible matches and record the reference page for each work you verified. Select the version and evidence type before confirming. You can file several relationships together. No JSON editing is needed in the Mac app.
4. In **Citation contexts**, find a passage and check it in the PDF. Save the quotation, page, role, interpretation and limitations. Review the reading before saving it as an impact example.

**Try it in the demo.** The fictional paper by Casey Sample was published in 2026. Its citation to Taylor Example appears on PDF page 1. Its reference is on page 2. You can practice the review form or use **Library → Apply a review file** with the supplied `review.json`. Then check how the page 1 passage is used. Keep this fictional library separate from your own research.

## What you can do

- **Follow one publication** across citations, contexts and saved search results. Compare links, unique sources, complete PDFs and accepted evidence excerpts. Select a year, author relationship, document type or index evidence category to inspect the underlying records.
- **Check the evidence.** The PDF finder suggests author–year and numbered references, including ranges. Compare up to three saved passages. Correct an interpretation or mark it unclear. A reference can be verified even when no attributable in-text passage is found. Scanned PDFs may need manual review.
- **Prepare an impact example.** Select reviewed examples and copy paraphrases with limitations and source locators. A citation alone does not demonstrate endorsement or measure impact. Check every claim against the original paper.
- **Review incoming work.** The Review desk separates leads from missing PDFs. Record a note, exclude a candidate, identify a duplicate or reverse an exclusion. For a long volume, prepare a short evidence excerpt and page map. A complete copy can be filed for an existing verified record after strict checks and explicit confirmation.
- **Check coverage.** Retry unfinished checks. Inspect an exact OpenAlex DOI, add Europe PMC to one eligible search or check TR Dizin for leads. Google Scholar links open a manual search. Availability and rate limits vary.
- **Compare profiles.** Keep dated observations under your own profile links and compare paper-level records. Online checks support OpenAlex, Semantic Scholar and authorized Scopus access. Other counts can be recorded manually. Preview a saved HTML or text snapshot before confirming it. Scopus and Web of Science document evidence is distinct from a journal’s coverage in the publication year.
- **Work with an assistant.** Prepare a scoped reading request or ask a signed-in local Codex client for a summary of counts and coverage. The app asks before sending the summary. See [Connect a local agent](docs/agent.md) for read-only access and optional reviewed updates.

## Privacy and upgrades

New libraries start without publications, selected profiles or identity settings. Only the demo creates fictional data. Keep each library folder outside this checkout. Back up the entire folder before upgrading, including the workbook, catalogue, PDF files, context notes and profile observations. Version 2 opens public 1.x libraries without importing other data folders. Use one app version at a time.

The workbook remains authoritative for citations. The Mac app verifies the current saved evidence before opening a checked quotation. Local HTML, CSV exports, excerpts, prompts and agent responses can contain personal information. Review them before sharing. API credentials entered through the Mac app use Keychain and are available across your libraries on that Mac. Online searches and profile checks send the selected bibliographic queries or identifiers to the relevant providers. Optional AI and agent connections have separate controls. There is no background harvesting or built-in cloud sync.

## Browse saved citations

**Refresh view** (⇧⌘R) rebuilds the local view from the saved workbook, file catalogue and search results. **Check inbox only** scans for new files. On the command line, run `python3 citedwhere.py --library /path/to/library refresh --open`. Omit `--open` to rebuild without launching a browser. The standalone HTML view supports browsing and filtering. Use the Mac app to edit, file evidence and save readings.

- **Find a work** (⌘K in the Mac app or Shift+K in the browser) accepts titles, author names, years, work IDs and registered DOIs. Choose a destination and use the arrow keys and Return to open a work. Viewing saved searches does not contact providers.
- **Latest additions** shows the newest recorded link date. Combine a date with a publication year to see older papers that were added recently.
- Search for a citing work, a cited work, an evidence ID or a complete DOI. A citation must meet every condition on the same link. A filtered CSV keeps one row per citing source and lists only the matching work IDs, link dates, evidence IDs, PDF paths and saved providers.
- **All provider histories** compares registered links with saved database observations. “Only” means no other provider reported that pair in the saved history. Imports are excluded. A missing observation does not invalidate a reference. If the history is unavailable, check the last saved search and reconcile it with your workbook.

## Install from source

for a source installation on macos or linux, use git and python 3.11 or later.

```sh
git clone https://github.com/mehmet-bicakci/citedwhere.git
cd citedwhere
python3 --version
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## try your first citation

start with an offline demo. the setup script creates a temporary library outside the checkout, tracks one fictional article, and puts a two-page citing pdf and its matching review file in that library. this walkthrough uses no provider accounts or api keys.

```sh
demo_dir="$(mktemp -d)/citation-demo"
.venv/bin/python examples/prepare_demo.py "$demo_dir"
.venv/bin/python citedwhere.py --library "$demo_dir" scan
```

the scan should show one ready pdf. open the pdf from the demo's `inbox/` folder and check the reference on pdf page 2. the supplied `review.json` points to that page and to the tracked work, `W0001`. then file it and validate the library:

```sh
.venv/bin/python citedwhere.py --library "$demo_dir" apply "$demo_dir/review.json"
.venv/bin/python citedwhere.py --library "$demo_dir" validate
.venv/bin/python citedwhere.py --library "$demo_dir" open
```

validation should report **1 citing work, 1 citation link, and 1 directly verified link**. the inbox is now empty and the pdf is filed under the tracked work and year. in the browser, find the citing article and open its evidence to see the page link. if no browser opens, open `Library.html` directly from the demo folder printed by the setup script.

## start your own library

choose a new folder outside the checkout. use your publication details and add `--doi "10.…"` when you know the doi. the command prints the work id, which you’ll use when reviewing a citation.

```sh
.venv/bin/python citedwhere.py init ~/my-citations
.venv/bin/python citedwhere.py --library ~/my-citations add-work \
  --title "your publication title" --year 2025 --authors "Your Name; Coauthor Name"
.venv/bin/python citedwhere.py --library ~/my-citations open
```

## Collect and review papers from the command line

1. put a citing pdf in your library's `inbox/` folder or use a [database search](#search-access-and-imports).
2. run the inbox scan. the scanner gives newly copied files time to finish. if it reports a waiting file, wait about 15 seconds and scan again. open the browser's inbox view for suggested work ids and pdf pages.
3. check the citing paper's title, authors, year, version, and actual reference. save a review file as `~/my-citations/review.json` and apply it. keep unresolved files in the inbox until you have enough evidence.

```sh
.venv/bin/python citedwhere.py --library ~/my-citations scan
.venv/bin/python citedwhere.py --library ~/my-citations apply ~/my-citations/review.json
.venv/bin/python citedwhere.py --library ~/my-citations validate
```

use this example as a template. set `pdf` to the path relative to your library folder, including `inbox/`. change the other fields to match what you inspected. count pdf pages from 1.

```json
{
  "pdf": "inbox/sample citing article.pdf",
  "title": "a sample citing article",
  "authors": "Alex Chen; Sam Lee",
  "year": 2026,
  "surname": "chen",
  "kind": "full_text",
  "verification": "Publisher verified",
  "links": [
    {"work_id": "W0001", "page": 3, "notes": "reference list on pdf page 3"}
  ]
}
```

optional fields include `doi`, `source_url`, and `venue`, and each link can include `notes` and `overlap`. use `kind: "excerpt"` when you have only part of the publication and choose the verification grade the evidence supports. available grades are `Publisher verified`, `Institution verified`, and `Excerpt only`. add a link for each work you verified in that pdf.

applying a review files the pdf under each cited work and publication year, updates the workbook and catalogue, and records the reference page. the installer checks the resulting library before removing the inbox original. when the citation is already verified, a distinct local reference or corrected page can refresh its evidence without adding a citation link. weaker evidence does not replace stronger proof, and applying identical evidence again does not duplicate it.

## search access and imports

configure providers in your library's `catalog/search_config.json`. coverage depends on provider access and rate limits. partial and blocked searches are recorded alongside the results already collected.

```sh
.venv/bin/python citedwhere.py --library ~/my-citations search
```

| provider | environment variable |
| --- | --- |
| openalex | `OPENALEX_API_KEY` |
| semantic scholar | `SEMANTIC_SCHOLAR_API_KEY` |
| opencitations | `OPENCITATIONS_TOKEN` |
| unpaywall, optional open pdf lookup | `UNPAYWALL_EMAIL`, or `unpaywall_email` in local settings |

openalex and semantic scholar can supply open pdf links. opencitations supplies citation relationships, and optional unpaywall access can look up open pdfs for doi-only results. the collector checks each file before saving it to `inbox/automatic/`. review the paper and its references before adding it as a verified citation.

### compare saved searches with registered citations

in **automatic searches**, expand **discovery gaps**. each registered pair of citing source and tracked work counts once across saved searches. imported lists and unresolved candidates do not count as provider matches. use **provider history** to check a single database. select a work in the sidebar to narrow the comparison.

**gaps on completed works** shows known links absent from the selected history even though a provider finished a query for the target in the latest search. a completed query can return zero results. **check identity** flags works that need a title, byline or version check. expand a work and then a link to inspect its evidence without changing the review queue. an empty queue can coexist with gaps.

the comparison uses saved results only. a later file import preserves the last provider search. if the workbook has changed, reconcile saved results before relying on the comparison.

### try a live search with a public example

track the published [f3dasm paper](https://joss.theoj.org/papers/10.21105/joss.06912) in a separate temporary library. this search sends only the public example to the configured providers and starts with one pdf download allowed.

```sh
live_dir="$(mktemp -d)/citation-live-demo"
.venv/bin/python citedwhere.py init "$live_dir"
.venv/bin/python citedwhere.py --library "$live_dir" add-work \
  --title "f3dasm: Framework for Data-Driven Design and Analysis of Structures and Materials" \
  --year 2024 --authors "M. P. van der Schelling; B. P. Ferreira; M. A. Bessa" \
  --doi 10.21105/joss.06912
.venv/bin/python helpers/harvest.py --root "$live_dir" --work-id W0001 --max-pdfs 1
.venv/bin/python citedwhere.py --library "$live_dir" open
```

look for provider coverage and the download status in the browser's automatic searches view. live results vary with provider access and repository availability. an exit code of 1 means some providers were unavailable or only partly searched. successful results and downloads are still saved. `--max-pdfs` limits new pdfs saved. `--max-pdf-candidates` limits how many candidates can be checked, so one unavailable link does not use up the download allowance.

### import citation exports

for a search with no pdf downloads or an import of a citing export for a particular tracked work, use the collector directly.

```sh
.venv/bin/python helpers/harvest.py --root ~/my-citations --no-download
.venv/bin/python helpers/harvest.py --root ~/my-citations \
  --import-file citations.ris --import-source "citation export" --work-id W0001
```

use the collector's `--status` to see the latest run and `--help` for other options. the main command's `reconcile` matches already collected candidates against updated records and refreshes the browser view.

## weekly maintenance

keep the library folder outside this checkout so your workbook, papers, source exports, and settings stay out of git. the workbook is the master copy and the browser is a generated view. the [weekly review guide](docs/weekly-review.md) covers assistant scheduling, unresolved pdfs, recovery, and an optional notion overview.

<details>
<summary>build and test the app</summary>

to build from source on an apple silicon mac with the xcode command line tools, use the virtual environment from the [source installation](#install). activate it with `source .venv/bin/activate`, install `python -m pip install pyinstaller==6.22.3`, and run `bash mac/build.sh ../citation-build` followed by `python mac/smoke.py "../citation-build/citedwhere.app"`.

see the [maintainer guide](docs/maintainers.md) for contribution guidelines.

to run the offline search and intake tests:

```sh
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -B -m unittest discover -s helpers -p 'test_*.py'
.venv/bin/python -m playwright install --only-shell chromium
.venv/bin/python -B -m unittest discover -s tests -p 'test_*.py'
```

## linux workflow check

github actions runs the offline suite and a full workflow check on ubuntu with python 3.11 and 3.12 for pull requests and pushes to `main`. both versions run the fictional first-citation demo and check its page 2 evidence link. the browser workflow uses public bibliographic samples from materials engineering, health sciences, and psycholinguistics. it serves fixed openalex responses and generated pdfs, so the check runs without provider accounts or live searches.

it checks that the collector downloads each pdf, the review files it under the right work and year, and the workbook and chromium point to the exact evidence page. a repeat search must skip the filed pdfs and preserve the existing records. the [workflow file](.github/workflows/linux-workflow.yml) contains the commands for running the same check locally.

## weekly live openalex check

a separate [github actions workflow](.github/workflows/weekly-openalex.yml) runs on mondays at 08:37 berlin time, on manual request, and when its own files change on `main`. it searches openalex for citations to the public f3dasm paper, downloads one available open pdf, and checks its receipt and readability. it uses a fresh temporary library without api keys or private data. a failed run can indicate a provider or repository outage. github can [disable scheduled runs](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule) after 60 days of inactivity in a public repository.

failed runs on `main` open an issue assigned to the repository owner or post a mention on the existing alert issue. the issue names the failing stage and links to the run. it distinguishes openalex search, pdf download or validation, and workflow setup or execution. close the alert issue once it is resolved.

to run the same live check locally after installing the library's dependencies:

```sh
.venv/bin/python -B tests/live_openalex.py
```

</details>
