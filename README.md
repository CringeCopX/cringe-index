# Cringe Index

Cringe Index builds an open dataset of brand blunders. Its main source is X posts about bad ads, rebrands people hate and weak apologies. An agent saves X search results as files, and the code turns them into items. It asks the Grok model to turn each item into one record. Then a short piece of code checks every record against the source text. A record only stays if its evidence quote appears word for word in the post or headline. This check is called quote-lock.

The dataset is plain files, a JSONL file and a CSV file, so you can open it in a spreadsheet or load it in code.

The public dataset holds post IDs, links and our own fields only. X's rules let a public dataset carry post IDs but not post text, so the public export leaves out every quote from an X post. The full text stays on the machine that collected it, where quote-lock checks it. See "X posts as a source" and `docs/x-source.md`.

News feeds are still supported, but they are a side path. The feeds that allow this use publish little breaking brand news, and the live feed runs found no blunders (see "Limits").

This is version 0.1. It runs on your own computer and publishes nothing by itself.

## Who wrote this

A team of AI agents wrote the code, the tests and the docs, under the owner's direction. The owner chose the project, decided the source and the publishing rules, and approves anything that leaves the team.

The checks are these. Automated tests run with `bash scripts/check_all.sh`. `scripts/mutation_check.py` breaks the code on purpose and confirms the tests notice. Quote-lock rejects any record whose quote is not in the source text. A separate reviewer agent checks each finished piece of work against written criteria. None of this proves the records are right, which is why every record starts with `reviewed` set to false.

## What you need

- Python 3.10 or newer. Check with `python3 --version`.
- Nothing else for the offline demo. The tests and the demo use only Python's standard library.
- For a real run through the API you also need an xAI API key and the packages in `requirements.txt`. The key costs money per call, see "What a run costs".
- Without a key, use bot mode. An agent or a person writes the model's answer by hand, see "Bot mode, no API key".

The commands below work on Mac and Linux. Run them from the `cringe-index` folder.

## Try it with no key

The repo ships made-up sample feeds and a saved model reply. This command builds one day's dataset from them. It needs no key and no internet.

```
python3 -m cringe_index run --offline samples/feeds --feeds samples/feeds.json --mock samples/mock_reply.json \
  --exclude-links samples/exclude-links.txt --now 2026-12-15T09:00:00Z --out demo-out
```

You get these files in `demo-out/`.

- `incidents.jsonl` and `incidents.csv` hold every record so far.
- `daily/2026-12-15.jsonl` and `daily/2026-12-15.csv` hold the records collected that day.
- `decisions.tsv` has one row for every decision, with the reason. Open it to see why items were dropped.

The sample reply contains four bad records on purpose, so you can watch quote-lock reject them. The same output is saved in `examples/` for comparison.

To see a weekly summary, run `python3 -m cringe_index report --out demo-out --now 2026-12-15T09:00:00Z`. It writes `demo-out/reports/2026-W51.md`.

## Run it with a key

1. Get an xAI API key from your xAI account. Keep it private, and never paste it into a file that goes into git, a chat or a post.
2. Install the packages in a virtual environment.

   ```
   python3 -m venv .venv
   source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. Copy `.env.example` to `.env` and replace `your_key_here` with your key. The file `.env` is in `.gitignore`, so git ignores it.
4. Load the key into your terminal session, then run.

   ```
   set -a; source .env; set +a
   python3 -m cringe_index run --max 12
   ```

The program reads the key only from the `XAI_API_KEY` environment variable, and only in `cringe_index/grok_client.py`. If the variable is not set, it prints a clear message and stops before it reads any feed or calls anything.

A normal run does this.

1. It fetches the built-in feeds, which are the ones whose terms allow this use (see "Sources and terms"), and drops items older than 36 hours.
2. It keeps items with blunder keywords, and drops unsafe items (see "Limits").
3. It merges headlines about the same story and takes the top 12.
4. It sends them to Grok in one call. The call sets `store_messages=False`, so xAI does not keep the responses.
5. It quote-locks every record. Rejected records get one retry with the reason. Records that fail again are dropped and logged.
6. It adds the new records to `data/incidents.jsonl`, rewrites the CSV and the day's files, and appends to `data/decisions.tsv`.

Running it twice on the same day does not create duplicates. Each record is keyed by a short hash of its source link.

## Bot mode, no API key

Bot mode replaces the API call with a file. A Grok Bot agent (or you) reads a prompt file and writes the answer to a reply file. The code then checks the reply with the same quote-lock and validation as the API path. It costs no API money, and it needs no key and no packages.

There are two commands.

```
python3 -m cringe_index prepare --work runs/2026-12-15 --dataset data
python3 -m cringe_index ingest --work runs/2026-12-15 --reply runs/2026-12-15/reply.json --out data
```

1. `prepare` reads the live feeds, selects items exactly as the API path does, and skips stories already in `data/incidents.jsonl`. It writes three files to the work folder. `prompt.md` is self-contained, with the instructions and the item texts. `items.json` holds the item set with ids and source texts. `prepare.json` holds the counts, the drop log and a hash of `items.json`.
2. The agent follows `prompt.md` and writes `reply.json`, in the same shape the API path expects: `{"incidents": [...]}`.
3. `ingest` quote-locks the reply and writes the dataset. It refuses a work folder whose `items.json` changed after `prepare`, so the source texts cannot be edited to fit a quote. Records are labelled `grok-bot` in the `model` field.

There is no automatic retry, because a saved file cannot be asked again. A rejected record is logged with its reason. Write a corrected reply and run `ingest` again. Records already in the dataset are skipped.

If no item qualifies, `prepare` says so and writes no prompt. That is a normal result. Run `ingest` without `--reply` to log the day.

The exact daily steps for an agent are in `skills/cringe-index-daily/SKILL.md`. It is a draft and is not installed anywhere.

## X posts as a source

An agent can also build the day's items from X posts. The code never calls X. The agent runs the X search reads and saves each response as a JSON file, then `collect-x` turns those files into items, and `prepare` and `ingest` work as before.

```
python3 -m cringe_index collect-x --in runs/2026-12-15/raw --out runs/2026-12-15/feed --exclude-users YourHandle
python3 -m cringe_index prepare --offline runs/2026-12-15/feed --feeds runs/2026-12-15/feed/feeds.json --work runs/2026-12-15/work --dataset data
```

`collect-x` takes the whole post text (the long-post field when there is one), cuts it at 2000 characters, and drops protected accounts, withheld posts, reposts, replies, posts that are not in English, instruction-like text and the unsafe topics. Every drop is logged by post ID. Each item links to `https://x.com/i/status/<id>`, with no username.

X's rules let a public dataset carry post IDs but not post text, so these records are tagged `ids_only`. `export-public` keeps them with the quote blanked. The quote check still runs against the full text before that. The verdict, with the rules quoted, is in `docs/x-source.md`.

X also requires deleting stored posts that X deletes. `prune-x` does that: read the stored post IDs again with `get_posts_by_ids`, save the responses, and run `python3 -m cringe_index prune-x --out data --posts FILE...`. Run it at least once a day.

Never publish `data/` when it holds X records. Publish the `export-public` folder.

## Options

| Option | What it does |
|---|---|
| `--out DIR` | Folder for the dataset. Default `data`. |
| `--offline DIR` | Read saved feeds named `<feed id>.xml` from DIR instead of the internet. |
| `--mock FILE` | Use a saved model reply instead of calling Grok. No key needed. |
| `--max N` | Most items sent to the model per run. Default 12. |
| `--hours N` | Only items published in the last N hours. Default 36. |
| `--exclude-links FILE` | A file of links to skip. |
| `--now TIME` | Fix the clock, for example `2026-12-15T09:00:00Z`. Makes runs repeatable. |
| `--feeds FILE` | Use your own feeds file. Every feed needs a `tier` of `ok`, `unclear` or `personal`. Read each publisher's terms first. |
| `--include-unclear` | Also read feeds whose terms are unclear. Their records are tagged `unclear`. |
| `--include-personal-use` | Also read feeds whose terms say personal use only. Their records are tagged `personal`. |
| `export-public --dest DIR` | A separate command. Copies the records tagged `ok`, and the X records tagged `ids_only` with the quote blanked, into DIR. Publish from that folder. |
| `collect-x --in PATH... --out DIR` | A separate command. Turns saved X search responses into a feed folder for `prepare`. `--exclude-users NAME...` skips accounts. |
| `prune-x --out DIR --posts FILE...` | A separate command. Deletes records for posts that X reports as deleted, protected or withheld, and logs the post IDs in `x-prune-log.tsv`. |
| `--work DIR` | Bot mode. The folder `prepare` writes and `ingest` reads. |
| `--dataset DIR` | Bot mode, `prepare`. Links already in this dataset are skipped. |
| `--reply FILE` | Bot mode, `ingest`. The reply JSON file. |
| `--model-label TEXT` | Bot mode, `ingest`. The `model` value for new records. Default `grok-bot`. |

Exit codes. 0 means it worked, or no item qualified. 2 means a setup problem such as a missing key, a missing work folder or a changed `items.json`. 3 means no feed could be read or the model reply was unusable (twice in a row on the API path, once in bot mode). On exit code 3 the dataset is not changed.

## Data schema

Each line of `incidents.jsonl` is one record. The CSV has the same columns in the same order.

| Field | Type | Meaning |
|---|---|---|
| `id` | text | First 12 characters of the SHA-1 of the source link. Stable, used to avoid duplicates. |
| `collected_date` | date | The UTC day the record was collected. |
| `published` | UTC time | When the news item was published. |
| `brand` | text | The organisation, as written in the news item. Never a private person. |
| `incident_type` | text | `apology`, `rebrand`, `ad_pulled`, `tone_deaf_ad`, `ai_slop`, `social_gaffe` or `other`. |
| `brand_response` | text | What the item says the brand did. `none`, `apology`, `non_apology`, `doubled_down`, `pulled` or `unknown`. |
| `cringe_score` | whole number | 1 to 5, set by the model. 1 is a minor stumble and 5 is a disaster the brand reversed. |
| `evidence_quote` | text | 8 to 160 characters and at most 20 words, copied from the news item. Passed quote-lock. |
| `quote_field` | text | `title` or `summary`. Where the quote was found. |
| `source_name` | text | The outlet, for attribution. |
| `source_link` | link | The news item. Set by the code from the feed, never by the model. |
| `source_domain` | text | Domain of the link. |
| `feed_terms` | text | What the terms of the feed allow. `ok`, `unclear`, `personal` or `ids_only`. `ok` records go into a public dataset. `ids_only` records go in without the quote. |
| `post_id` | text | The X post ID for X records, empty for news. |
| `source_count` | whole number | How many outlets reported the same story in this run. |
| `single_source` | true or false | True when only one outlet was seen. Treat these as unconfirmed. |
| `reviewed` | true or false | Always false until a person checks the record. |
| `model` | text | The model that wrote the record. It says `mock` for the offline demo. |
| `schema_version` | whole number | Currently 3. |

The dataset stores facts, a link and a short quote. It does not store article text. In the CSV, a value that starts with `=`, `+`, `-` or `@` gets a leading apostrophe, so a spreadsheet cannot run it as a formula. The JSONL keeps the original text.

## The quote-lock rule

The model returns one record per incident, including an `evidence_quote`. It does not decide whether the record is good. The code does.

A record is kept only if all of these are true.

1. The quote is 8 to 160 characters and at most 20 words.
2. The quote appears word for word in the headline or in the summary of the item the record names. Quoting another item fails.
3. The brand name appears in that item. Capital letters do not matter for the brand.
4. The record has exactly the six fields the model is asked for, with allowed values, and a cringe score from 1 to 5.
5. The item was sent to the model in this run, and it has no other record.

"Word for word" allows two differences. Runs of spaces and line breaks count as one space, and curly quotes count as straight quotes. Nothing else may differ. A changed capital letter, a changed word or an added dot fails.

A rejected record gets one retry. The retry message names the item and the reason. If the second try also fails, the record is dropped and the reason goes in `decisions.tsv`.

Quote-lock proves the quote is in the source. It does not prove the headline is true, and it does not prove the incident type or the score are right. That is why `reviewed` starts as false.

## Limits

- The model sees only a headline and a feed summary. A record can be thin.
- Quote-lock checks quotes, not judgement. The cringe score is the model's opinion.
- Items about deaths, violence, disasters, injuries, recalls, minors, betting and crypto promotions are dropped before the model sees them. Items whose text looks like instructions to a bot are dropped too. Every drop is logged.
- It posts nothing. It reads X data only from files an agent saved, and it never calls X itself.
- It was tested with Python 3.13 only. The code avoids syntax newer than 3.10, and a test checks that.
- Bot mode was run by hand on the live feeds on 2026-12-15 and no item qualified. With the built-in feeds, 100 items were read and none had a blunder keyword, in a 36-hour and in a 7-day window. With every tier switched on, 180 items were read and none qualified in either window. The feeds that allow this use publish little breaking brand news, so expect few or no records from them. On the same day it was run by hand on 131 saved X posts: 73 were usable, 26 stories reached the prompt after the filter fixes, and 6 records passed quote-lock (see `docs/x-source.md` and `docs/filter-review.md`). It was also rehearsed on the sample feeds, where all 10 hand-written records passed. The live call to Grok through the API was never run in this build, because no key existed. Tests cover the request the code builds, using the real `xai-sdk` package without a network call, and a stand-in for the answer.

## What a run costs

The model is `grok-4.7`. The prices are $2.00 per million input tokens and $6.00 per million output tokens, from the xAI docs models page, https://docs.x.ai/docs/models (the page now carries docs.grok.com branding), read on 2026-12-15. The full price table is at https://docs.grok.com/developers/pricing. `python3 scripts/estimate_cost.py` prints an estimate and lists its assumptions. With 12 items, 4,000 reasoning tokens and a retry in 20 percent of runs, a run costs about $0.04 and a month about $1.1. The reasoning token count is a guess. A real run prints the true token counts and cost, so replace the guess with them.

## Sources and terms

- X posts are the main source. Anything public from X holds post IDs, links and our own fields only, with no post text and no quotes. The verdict, with X's rules quoted, is in `docs/x-source.md`. The saved rules are in `evidence/x-terms/`. X also asks that stored posts be deleted when they are deleted on X, so run `prune-x` (see "X posts as a source").
- News feeds are optional. Every built-in feed has a tier. The verdict for each one, with the quoted terms, is in `docs/feeds.md`. The saved terms are in `evidence/feed-terms/`.
- News feeds read by default: The Conversation, whose terms allow quotes with a link back. This default applies to the news path only. X items come from `collect-x`.
- Opt-in, unclear terms: PR Daily. Opt-in, personal use only: Marketing Dive, Adweek, Campaign and Digiday. Records from these feeds are tagged and `export-public` leaves them out.
- Not built in: the Guardian and BBC News. The Guardian terms allow its feeds "for personal, non-commercial purposes", and they forbid machine learning and AI use. The BBC forbids plucking items from its feeds and building datasets from its content. Google News search feeds are left out because its robots.txt does not allow `/rss`.
- Do not add a feed before you read its terms and give it a tier.
- xAI's terms for publishing model output were not checked. Read them before you publish.

## Checks you can run

```
bash scripts/check_all.sh
```

This runs the unit tests with no key and no network, the offline demo, a scan for key-shaped strings, and a check that the file times in the local state.md notes match the files (skipped where that file does not exist). The tests include negative cases. A fabricated quote, a quote on the wrong item, malformed model JSON, and an unsafe or excluded item are each rejected or dropped. `python3 scripts/mutation_check.py` first checks that an unchanged copy passes the tests, then breaks the code sixteen ways in a temporary copy and confirms that each break makes its own test fail.

## Credits

- `cringe_index/radar.py` and `cringe_index/data/keywords.json` are copied unchanged from the brand-fail-radar skill, written by the same team. The feed reader, keyword matching and headline merging come from there. Our additions are in `cringe_index/data/keywords_extra.json`, and `docs/filter-review.md` says why each one is there.
- The model call uses the official xAI Python SDK, `xai-sdk`, which is Apache-2.0.
- The sample feeds are invented. The brands in them are fictional.

## Licence

MIT. See `LICENSE`.
