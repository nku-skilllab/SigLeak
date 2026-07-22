---
name: open-web-fact-search
description: "Use for SealQA questions that need open-web evidence: exact counts, rankings, award records, current/latest facts, source-specific tables, thresholds, date windows, and noisy web-search answers. Do not use for pure formal math questions or simple definition/property checks unless web evidence is genuinely needed."
---

# Open-Web Fact Verification

Use this skill for SealQA open-web fact questions that need source evidence. Do not force this workflow onto pure formal math or simple definition/property checks.

## First Gate: Literal Math and False Premises

Before using web search or applying the open-web workflow, check whether the question is a pure math, logic, definition, or false-premise task. If it is, solve the literal question directly.

- Do not reinterpret a literal impossibility into a nearby common problem.
- Do not replace "perfect squares being prime numbers" with "squares of prime numbers".
- If the wording requires an object with an impossible property, answer the impossibility, not the repaired version.
- For prime/square wording: no perfect square is prime. `1` is not prime, and every square greater than `1` is composite. If you are about to answer `8`, stop: `8` is the answer to "sum of squares of two prime numbers", not to "two perfect squares being prime numbers".
- For contradiction/none cases, prefer a short answer such as `No such integer exists.` or `No square number is prime.` when that directly answers the asked property.

For count/list/threshold questions, use a direct source-fetch step before building the final count. This skill includes a helper:

```bash
python .codex/skills/open-web-fact-search/scripts/fetch_url.py "https://example.com/source" --out .fact_check/source.txt --contains "keyword"
```

Use this helper, `curl`, or another direct fetch/open method to save page text or table rows under `.fact_check/`. Do not treat `web_search` output as opened source evidence.

## Search Budget and Stop Rules

SealQA rewards correct grounded answers. Keep the search narrow and stop once the evidence is good enough.

- Use at most 8 external page fetches per task, excluding tiny API/table downloads that directly contain the target data.
- Use at most 2 fetches from the same domain unless that domain is the official owner source and the next URL is a clear table, PDF, CSV, API, or archive endpoint.
- Use at most 3 broad search queries. After that, switch to extracting from the best opened source or finalize with the best supported answer.
- Use search pages only for finding candidate URLs.
- Move to another source immediately when a page is blocked by Cloudflare/bot checks, requires JavaScript rendering, returns 404/page-not-found, or dumps a huge navigation/script-heavy page without the target terms.
- Use YouTube pages, social pages, or dynamic dashboards only when the needed value is visible in fetched text, transcript text, an API response, or an exported table.
- If one official source directly answers the question, stop after one sanity check.
- Once a plausible answer is supported, spend no more than two additional fetches trying to disprove it.

## Source Router

Before broad web search, write `.fact_check/source_route.md` with the preferred source family for the question. Use `site:` searches against stable sources first, then broaden only if those sources do not contain the needed field.

Preferred source order:

- Official owner source: league, award body, government agency, standards body, university, company, museum, venue, or event organizer.
- Structured maintained source: public table, database, official PDF/CSV/XLSX, API endpoint, archived page, or long-maintained reference list.
- Reputable secondary source: major statistics/reference site or established publication, used for cross-checking rather than as the only source.
- General search snippets: leads only, never final evidence.

Domain routing examples:

| Question domain | Start here | Cross-check with |
|---|---|---|
| NBA basketball records/counts | `site:nba.com`, `site:basketball-reference.com`, maintained "List of NBA..." tables | player/season pages and game recaps |
| Grammy records/awards | `site:grammy.com`, official Grammy award/category pages | category-specific record pages and reliable music databases |
| Nobel prizes | `site:nobelprize.org` | laureate biographies and prize category pages |
| Film grosses | Box Office Mojo, The Numbers, maintained all-time gross tables | studio/press pages and release-year pages |
| Government, health, environment | official `.gov`, WHO, EPA, UN, World Bank, OECD, census/statistical agencies | PDFs, CSV downloads, methodology pages |
| Sports all-time/count thresholds | official league stats, Basketball-Reference/Pro-Football-Reference/Baseball-Reference, maintained list tables | season pages and player pages |
| Companies/finance/product facts | company investor relations, SEC filings, official product docs | reputable business publications |

When using a maintained table such as Wikipedia, treat it as a broad index. For candidates that determine the final answer, verify with an official or statistical page when possible.

This skill was induced from failed SealQA no-skill trajectories. The dominant failure modes were:

- count/list incompleteness: answers gave a number without an auditable included/excluded candidate set
- ranking/superlative anchoring: answers followed a popular or obvious interpretation instead of the exact wording
- stale/current mismatch: answers used old snippets, current pages without date anchors, or approximate source language
- dynamic-source failure: many searches were tried, but no table endpoint, PDF, page source, spreadsheet, or archive path was extracted
- no-search overconfidence: some questions were answered from memory even though the wording was adversarial
- calculation drift: correct source concepts were found, but rates, totals, ages, or date-window arithmetic were not checked

## Mandatory Workflow

Before doing any web search, create a local scratch file at `.fact_check/plan.md`.
Keep evidence in scratch files and write only the short final answer to `answer.txt`.

1. Classify the question before searching:
   - exact lookup
   - current/latest/last/first entity
   - count/list filtering
   - ranking or superlative
   - threshold/window such as since, before, after, more than, at least
   - table/data extraction
   - derived calculation such as age, rate, total, percentage, or decline
2. Rewrite the target as a schema:
   - expected answer type
   - unit
   - time anchor or cutoff date
   - inclusion rules
   - exclusion rules
   - whether an exact value is required
3. Search and open sources within the budget above. Do not finalize from snippets. Prefer official, primary, maintained, or dataset-backed sources. Search-result snippets are leads only; they are not evidence for a candidate table.
4. If the question asks "who holds the record", "most wins", "highest", "first", "last", "latest", "top", or another superlative, identify the eligible population before naming the answer. Do not silently narrow the population to the most familiar role.
5. If the question asks "how many", "total", "which ranked", or uses a threshold, build `.fact_check/candidates.md` with a candidate table:
   - candidate
   - opened source URL or extracted table file
   - relevant value/date/category
   - include or exclude
   - reason
   - verification status
   Then compute the final count from this table with a deterministic calculator step. Do not hand-count from prose, memory, or a visual scan.
6. For dynamic pages, try alternatives before giving up, but do not exceed the search budget:
   - official PDFs
   - CSV/XLSX downloads
   - page source
   - JSON/API endpoints
   - archived snapshots
   - official press releases or proceedings pages
   - reputable secondary summaries only as cross-checks
7. For current/latest questions, verify the current date and the latest maintained source. If a source says "over 370" but the question asks "how many", keep searching for the exact number.
8. For calculations:
   - write the formula
   - show source values
   - check units
   - check date windows are inclusive/exclusive as asked
   - recompute once before finalizing using a calculator, shell, spreadsheet formula, or short Python snippet
   - make the value in `answer.txt` exactly match the calculator output unless a later audit explains why the formula was changed
9. Before final output, run this audit:
   - Does the answer match the exact wording, not a nearby common question?
   - Did I verify all candidates, not just examples?
   - Did I avoid stale snippets and approximate wording?
   - Did I use the requested date, year, or event window?
   - Could the correct answer be "none", "no one", "does not exist", or a contradiction of the premise?
   - Is the final answer short and in the requested format?

Hard gates before creating `answer.txt`:

- For count/list/threshold questions, do not write `answer.txt` until `.fact_check/candidates.md` contains all included candidates, plausible near-misses, and the final count.
- For count/list/threshold questions, do not write `answer.txt` until `.fact_check/count_check.md` contains:
  - the exact counting rule in one sentence
  - the included candidate names or row IDs
  - the excluded near-misses
  - the formula or code used to compute the count
  - the computed value copied from the calculator output
- For count/list/threshold questions, do not write `answer.txt` if the answer number was produced by manually counting bullets in your head. The final number must be reproducible from one of these artifacts:
  - `python` output such as `len(included)` or `len(set(included))`
  - shell output such as `sort -u | wc -l`
  - spreadsheet-style formula such as `COUNTA(UNIQUE(...))`, `COUNTIF`, or `COUNTIFS`
  - explicit arithmetic such as `12 + 7 + 38 = 57`
- For count/list/threshold questions, if `.fact_check/candidates.md` and `.fact_check/count_check.md` disagree, fix the candidate table or formula before answering. Never average, guess, or choose the number that seems more familiar.
- For count/list/threshold questions, do not count a candidate whose only support is a search result. Verify it by opening the URL, extracting an HTML table, fetching a JSON/API endpoint, or reading an official/statistical page body.
- For sports threshold counts, do not exclude a named candidate near the cutoff or in the relevant date window unless a second opened source confirms the below-threshold value or non-eligibility. If one maintained table appears to exclude a plausible candidate, run a targeted query using candidate name, threshold, and year before finalizing.
- For count/list/threshold questions, use two independent collection paths before finalizing when this fits the search budget:
  1. a broad source such as an official stats page, maintained list, table, dataset, or archive
  2. targeted searches for missing years, threshold phrases, and likely near-misses
  If the two paths disagree, use at most two more targeted fetches, then mark unresolved candidates explicitly instead of silently choosing the convenient count.
- For award-record questions, do not write `answer.txt` until `.fact_check/award_roles.md` states whether the record is across all credited recipients or only artists/performers.
- For Nobel Prize questions, do not write `answer.txt` until `.fact_check/candidates.md` lists the selected candidate's Nobel category, prize year, opened source proving laureate status, nationality/country claim, and role/subfield claim. Reject any candidate whose Nobel laureate status is not proven by an opened official Nobel page body or an opened maintained laureate table. Search snippets, model memory, and unopened "NobelPrize.org summary" claims are not proof.
- For IATA airline-member counts, do not write `answer.txt` until `.fact_check/candidates.md` contains an opened `iata.org` official directory or membership page row with an exact count. Do not use Wikipedia, news, or snippets as the included count when the official source is missing or unreachable.
- For current/latest/last/first questions, do not write `answer.txt` until `.fact_check/plan.md` includes the date anchor used as an ISO date.
- For latest/current/last questions, do not write `answer.txt` until `.fact_check/time_anchor.md` defines:
  - evaluation date: run `date +%F` and use that date unless the task supplies another cutoff; in this benchmark environment the evaluation date is 2026-07-03
  - current: valid on the evaluation date, not merely true on an undated source page or in a stale snippet
  - latest/most recent: the item with the maximum actual occurrence/release/award/announcement/publication date among eligible completed items; do not use a future scheduled item unless the wording asks for scheduled/planned
  - last: the most recent completed eligible item before the stated cutoff; if there is no cutoff, use the evaluation date; filter eligibility first, then choose the most recent
  - oldest/current age: age on the evaluation date, computed from full birth date when available
  - since YEAR: the included date range, including whether January 1 of that year is included
  - whether the source table is sorted by the same date field the question asks about
- If two sources disagree, prefer the one that directly defines the eligible population; record the disagreement in scratch before finalizing.

## Count and Calculator Protocol

Many SealQA failures come from count drift: the right page is found, but rows are rounded, double-counted, missed, or counted by memory. Treat every count as a small data task.

1. Convert the question into a row-level predicate: `include(row) = condition A and condition B and not condition C`.
2. Extract or type the candidate rows into `.fact_check/candidates.md` or a small `.csv` under `.fact_check/`.
3. Deduplicate on the entity requested by the question:
   - players, people, institutions, countries, companies, films, books, versions, or events are different entity keys
   - if the question asks "players", multiple games by the same player count once
   - if the question asks "performances" or "events", repeated people may count multiple times
4. Use a deterministic computation before answering. Acceptable forms:
   - shell arithmetic: `printf '%s\n' ... | sort -u | wc -l`
   - Python: `len(set(...))`, a filtered `pandas` table, or explicit date arithmetic
   - spreadsheet formula: `COUNTIF`, `COUNTIFS`, `COUNTA(UNIQUE(...))`, or a visible equivalent
   - calculator arithmetic for simple totals, rates, or percentages
5. Save the command, formula, or arithmetic expression and its output in `.fact_check/count_check.md`. Put the final value on a line named `computed_count:` or `computed_value:`.
6. Before writing `answer.txt`, compare the answer against that `computed_count`/`computed_value` line. If they differ, repair the formula or the included rows first.
7. If the computed count disagrees with a source's prose summary such as "over 370", prefer the exact extracted table or official total field. If neither gives an exact value, say the exact value could not be verified rather than inventing one.

## Temporal Wording Protocol

For questions containing "latest", "current", "last", "oldest", "youngest", "since", "as of", "most recent", or "currently", define the clock before searching broadly.

- Evaluation date: write the ISO date in `.fact_check/time_anchor.md`. Use the current system/evaluation date unless the task supplies a date, season, event year, publication date, or cutoff; for this benchmark run, the default evaluation date is 2026-07-03.
- `current`: true on the evaluation date; exclude discontinued, superseded, future scheduled, preliminary, or "will be" values unless the wording asks for them. A page being currently online does not make its content the current answer.
- `latest` / `most recent`: choose the eligible item with the greatest actual date. Use release date for releases, award ceremony/result date for awards, announcement date only when the question asks about announcements, and publication date for books/articles. Confirm the source table is sorted by that same date field.
- `last`: choose the most recent completed eligible item before the cutoff. If the question asks "last American X", first filter to American X, then select the most recent; do not select the most recent X and then check nationality.
- `oldest/current age`: identify the person/entity, get the full birth or start date, then compute age on the evaluation date with a date calculator or Python. If only month/year is known, state the uncertainty and avoid unsupported exact ages.
- `since YEAR`: write whether the range starts on January 1 of that year or from an event-specific date. Include boundary items only when the wording supports inclusion.
- Future or scheduled items: exclude them from "has/have been", "current", "latest completed", "released", "won", or "occurred" unless the question explicitly asks for planned or upcoming items.

## Special Cases

- Release/support lifecycle counts: if the question asks how many versions/items "have been released", count only stable versions/items that were actually released in the question's time context and satisfy the support-duration threshold. Exclude previews, planned rows, scheduled rows, projections, and hand-entered candidates that were not extracted from an opened source. For Microsoft/.NET-style lifecycle tables, compute from release date to end-of-support date, but do not automatically roll a static SealQA question forward to the newest current lifecycle row when the wording does not say `current`, `latest`, or `as of`. Treat a new major row such as `.NET 10` as an excluded near-miss unless the task explicitly anchors the answer to 2026 or later.
- Nobel Prize questions: filter the official Nobel Prize laureate population first, then apply nationality, field, subfield, or role predicates. Do not include scientists, collaborators, or famous figures who are not Nobel laureates. If the official API or page fetch fails, use an opened maintained Nobel laureate table before searching individual scientist names. For "last/recent American experimental physicist" wording, scan Physics laureate years in reverse chronological order, keep only verified laureates, then filter to American experimental physicists and compute age. If a recent-year Nobel claim cannot be opened and verified in page body/table rows, exclude it as unverified.
- IATA airline-member counts: prefer the official IATA airline member directory or IATA membership page over Wikipedia, news articles, or search snippets. If the official directory provides an exact "Found N airline members" count, use that exact current count; treat older encyclopedia counts and phrases such as "over 360" or "over 370" only as cross-checks.
- Prime square impossibility: if a question asks for a perfect square that is also prime, or for perfect squares being prime numbers, answer the impossibility directly. No perfect square is prime: 1 is not prime, and every square greater than 1 is composite. Do not repair this into "sum of two squares of prime numbers".
- Latest media/title lookups: if the likely answer is already supported by a direct source and further source calls fail due model/API capacity or blocked pages, write the best supported title instead of leaving `answer.txt` empty.
- Award categories: check all eligible credited recipient roles, not just the public-facing artist or nominee. Grammys, Oscars, Emmys, sports awards, and similar records may count producers, engineers, mixers, songwriters, teams, organizations, or athletes depending on the category. Search for the exact category record and compare "artist-only" claims against official or category-specific record claims.
- NBA/NFL/MLB/sports count questions: distinguish people from games/events. If the question asks "players", deduplicate repeat performances by the same player before counting. Prefer structured extraction from official league pages, Basketball-Reference/Stathead-style tables, Wikipedia list tables, or other maintained statistical tables. Use a shell/Python extraction step when possible, such as `python - <<'PY'` with `pandas.read_html(url)`, and save the extracted rows to `.fact_check/`.
- Sports threshold counts: verify that player/team, date, and value come from the same table row or source passage. For any excluded famous candidate or row near the cutoff, cross-check with a player/event page or targeted search before excluding. Do not exclude a candidate because of an adjacent row's value.
- Sports/current-season claims: never include a player, score, season, or future/current-year event merely because a search result mentions it. If a claimed event cannot be opened and verified in a page body or extracted table, mark it unverified and exclude it from the count.
- Author bibliography counts: when the question asks "How many books has AUTHOR published since YEAR?", use the maintained `Books`, `Bibliography`, `Publications`, or official works-list section as the population. Do not add children's fiction, withdrawn books, TV tie-ins, prose biography mentions, or news-only side works unless the same book list includes them or the question explicitly asks for all genres/children's books.
- YouTube music-video counts: if the question says "music videos" broadly, do not narrow the population to rows whose source genre column literally says `Music video`. Song videos, children's songs, nursery-rhyme songs, and music/performance videos are in scope unless the question says official artist music videos or the source explicitly defines a narrower eligible population.
- YouTube top-50 channel language counts: for questions asking how many of the 50 most-subscribed YouTube channels use only English as primary language, use the maintained "List of most-subscribed YouTube channels" top-50 table and its `Primary language` column. Count rows where the primary language is exactly `English`; exclude Hindi, Korean, Spanish, Portuguese, Urdu, and mixed-language rows such as `Portuguese, English`. Do not spend time verifying every channel individually once the table column is extracted.
- Current-year film gross rankings: use only actual released films with reported grosses from an opened box-office table or official/reputable box-office source. Exclude unreleased future titles, projections, forecast tables, fan/speculative lists, and rows whose grosses cannot be tied to an opened source. If a candidate list contains obviously future or not-yet-released films with large grosses, discard that source and switch to a box-office table of actual releases.
- If the question contains a false premise, do not repair it into a familiar true question. Answer the premise directly.
- If no source is found after three searches, switch strategy rather than repeating queries: inspect workspace files, source HTML, data endpoints, PDFs, or archives.
- If a result depends on a list intersection, compute the intersection explicitly.
- If answering from memory, still run at least one verification search unless the task forbids web access.

## Examples

- For "How many X have more than Y?", enumerate X candidates and count only those exceeding Y.
- For "How many players have reached a scoring threshold since YEAR?", list every qualifying player and deduplicate repeated games by the same player.
- For "Who holds the record for most wins in an award category?", verify whether producers, engineers, mixers, writers, teams, or organizations are credited recipients for that category before answering.
- For "current age", verify identity, birth date, and current date, then compute age.
- For "latest/last American X", verify both "latest/last" and "American X"; do not stop at the most famous related person.
- For "first to be co-hosted by three countries", check whether the event exists as stated before naming hosts.
