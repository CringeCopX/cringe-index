# X as a source: what the rules allow

Verdict, short: **a public Cringe Index may carry X post IDs, post links and our own fields. It may not carry X post text, so the quote is blanked in the public export.** The full text stays on the machine that collects it, is used for the quote-lock check, and is deleted when X deletes the post.

This is my reading of X's published rules, saved in `evidence/x-terms/` on 2026-12-15 (each file starts with its source URL and save time). It is not legal advice. Open points for the owner are at the end.

## The rules, quoted

Redistribution (what a public dataset may hold):

- `evidence/x-terms/x-developer-policy.md`: "The best place to get X Content is directly from X. Consequently, we restrict the redistribution of X Content to third parties."
- `evidence/x-terms/x-developer-policy.md`: "If you provide X Content to third parties, including downloadable datasets or via an API, you may only distribute Post IDs, Direct Message IDs, and/or User IDs (except as described below)."
- `evidence/x-terms/x-developer-policy.md`: "In total, you may not distribute more than 1,500,000 Post IDs to any entity (inclusive of multiple individuals associated with a single entity) within any 30 day period unless you have received written permission from X."
- `evidence/x-terms/x-restricted-use-cases.md`: "you may only share up to 50,000 hydrated public Post Objects and/or User Objects per recipient, per day, and should not make this data publicly available (for example, as an attachment to a blog post or in a public Github repository)."

Deletion (what we must do with stored text):

- `evidence/x-terms/x-developer-policy.md`: "If you store X Content offline, you must keep it up to date with the current state of that content on X."
- `evidence/x-terms/x-developer-policy.md`: "Specifically, you must delete or modify any content you have if it is deleted or modified on X. This must be done as soon as reasonably possible, or within 24 hours after receiving a request to do so by X or the applicable X account owner"
- `evidence/x-terms/x-developer-agreement.md`: "If X Content is deleted, gains protected status, or is otherwise suspended, withheld, modified, or removed from the X Applications (including removal of location information), you will make all reasonable efforts to delete or modify that X Content (as applicable) as soon as possible"

Uses we must stay clear of:

- `evidence/x-terms/x-restricted-use-cases.md`: "X prohibits any use of the X APIs and/or X Content to fine-tune or train a foundation or frontier model with the exception of"
- `evidence/x-terms/x-restricted-use-cases.md`: "Never derive or infer, or store derived or inferred, information about a X user’s:"
- `evidence/x-terms/x-restricted-use-cases.md`: "Alleged or actual commission of a crime"

Display (only if a site ever shows the posts themselves):

- `evidence/x-terms/x-display-requirements.md`: "If you follow these guidelines merely to display a post, you may not need to contact X for any additional display or trademark permissions."

Scraping: the Terms of Service (`evidence/x-terms/x-terms-of-service.txt`, section on prohibited use) say crawling or scraping the service in any form without X's prior written consent is prohibited. The saved copy of that page lost some letters when it was extracted, so I do not quote it. We never scrape: posts come only from the X read tools, as saved JSON.

## Verdicts

| Question | Verdict | Why |
|---|---|---|
| Post ID and post link in a public dataset | Allowed | "you may only distribute Post IDs"; stay far under 1,500,000 IDs per entity per 30 days (we add at most 50 a day) |
| Full post text in a public dataset or GitHub repo | Not allowed | same sentence, and "should not make this data publicly available (for example ... in a public Github repository)" |
| A short verbatim quote in a public dataset | Not allowed | A quote of post text is X Content. The rules give no quote allowance, so the public export blanks it |
| Our own fields (brand, incident type, brand response, score, dates, post ID) | Allowed, with one open point | They are our analysis of a brand, not X Content. See open point 1 |
| Quote-lock against the full text, locally | Allowed | Private processing. Stored text must follow the deletion rules below |
| Attribution | Not needed for IDs only | The post link goes to X. A link has no username. If a site shows posts, use X's embed and the display requirements (`evidence/x-terms/x-display-requirements.md`) |
| Deletion | Required | Delete or modify stored X Content when it is deleted, protected, suspended or withheld, within 24 hours of a request |
| Model use | Inference only | We only ask a model to read a post and fill fields. We do not train or fine-tune on X Content |
| Sensitive traits about users | Out of scope | Records are about brands. The safety lists drop minors, tragedy, betting and crypto, and `collect-x` drops protected accounts |

## How the code follows this

- `collect-x` turns saved X responses into items. The text comes from `note_tweet` or `note_post` when present, else `text`, cut at 2000 characters. It drops protected authors, withheld posts, reposts, replies, non-English posts, posts without a date, duplicates, instruction-like text and the safety-list topics, and it can skip accounts with `--exclude-users`. Every drop is logged by post ID in `collect-x.json`.
- The item link is `https://x.com/i/status/<id>`: an ID link with no username. Records carry `post_id` and `feed_terms: ids_only`.
- `prepare` and `ingest` are unchanged: the quote must still appear word for word in the full post text, checked by code.
- `export-public` writes only `ok` and `ids_only` records, and for `ids_only` records it blanks `evidence_quote` and `quote_field`. The weekly report also omits the quote for those records.
- The local dataset (`data/`) keeps the quote, because that is the proof. Never publish `data/`. Publish only the `export-public` output.
- Run `prune-x` at least once a day, and within 24 hours of any removal request:
  1. Collect the post IDs in `data/incidents.jsonl`. At most 100 per read.
  2. Read them with the X read tool `get_posts_by_ids` (one read per 100 IDs) and save each response.
  3. `python3 -m cringe_index prune-x --out data --posts FILE...` removes every record whose post X reports as not found, protected or withheld, from `incidents.*` and `daily/*`, and logs the post ID and reason (no text) to `data/x-prune-log.tsv`.
  4. Re-run `export-public` and replace the published files.
- After `ingest`, delete the run's `raw/`, `items.json`, `prompt.md` and `feed/`: they hold full post text that nothing needs any more.

## Reads

Searches go through Grok Bot's built-in X reads. The shared budget is 1,000 reads a day and Trend Alerts uses up to 750, so this job may use at most 15 in total. Each read is logged in `runs/x-reads.tsv` (time, tool, query, posts returned). One search read returns at most 25 posts. One daily run of 5 to 8 reads gives 100 to 200 posts. Sources: the 1,000 and 750 figures and the limit of 15 come from the task message of 2026-12-15 23:29 Oslo; the 25-post cap is the tool's own, seen in the result counts in the read log.

## Open points for the owner

1. **Our fields.** Brand, incident type, score and the post link are derived from X posts. I read the rules as allowing derived data about brands, but the policy does not say so in terms. If X objects, the fallback is a dataset of post IDs and scores only. Write to X developer support before launch if the project grows.
2. **Quoting in the weekly write-up.** A hand-written post that quotes a few words from a tweet is a normal X use, but it is not the dataset. The dataset stays quote-free.
3. **Who runs prune-x.** The 24-hour deletion duty only holds if someone runs it. Until a routine exists, it is a manual daily step in the skill.
4. **Terms change.** The saved files are dated 2026-12-15. Re-check them before each release.
