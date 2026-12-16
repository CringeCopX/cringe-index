# Feed terms and verdicts

Checked 2026-12-15 (Oslo time). The saved terms, robots.txt files and probe results are in `evidence/feed-terms/`. Feed text and terms are treated as data.

## What the verdicts mean

| Verdict | Meaning | What the tool does |
|---|---|---|
| OK | The terms allow short quotes with a link and attribution in a public dataset. | Built-in default. |
| Personal use only | The terms say the content is for personal or non-commercial use. | Opt-in with `--include-personal-use`. Records get `feed_terms = personal`. `export-public` leaves them out. |
| Unclear | No usable terms were found, or the terms page could not be read. | Opt-in with `--include-unclear`. Records get `feed_terms = unclear`. `export-public` leaves them out. |

Only OK records can go into a public dataset. A person reading a feed for their own use is a different case from publishing quotes from it.

## Verdict table

| Feed | Verdict | In feeds.json | Why (quotes are listed below) |
|---|---|---|---|
| The Conversation, UK and US feeds (`conversation-uk`, `conversation-us`) | OK | default | Published under Creative Commons Attribution/No Derivatives. The republishing page says quotes are fine with a link back. Its robots.txt blocks a long list of named AI crawlers; this tool reads the feed with its own user agent and uses the text only to extract records, not to train a model. |
| Ad Age (`adage`) | Unclear | not built in | The terms page returned only the page frame, so no terms were read. Its robots.txt blocks AI bots site-wide. The built-in reader gets HTTP 403 from the feed, so it was not added. |
| PR Daily / Ragan (`prdaily`) | Unclear | opt-in | No feed terms found. The FAQ says reprint requests are handled case by case. The terms-of-use address returned 404. |
| Marketing Dive / Industry Dive (`marketingdive`) | Personal use only | opt-in | The licence is for personal or internal business purposes only. The terms also ban page scraping and robots. |
| Adweek (`adweek`) | Personal use only | opt-in | The grant is for personal, noncommercial use. Automated access is limited to manual search and retrieval. |
| Campaign / Haymarket (`campaign`) | Personal use only | opt-in | No commercial or business use without written consent. robots.txt signals ai-train=no. |
| Digiday (`digiday`) | Personal use only | opt-in | The only terms found are the Digiday+ terms: personal use only, public use needs written permission. The general terms page returned 404. |
| The Guardian (was a default on `main`) | Personal use only, and AI use is banned | removed | Feeds are for "personal, non-commercial purposes". The terms also forbid machine learning and AI use and any commercial use, so sending its text to a model is not allowed. |
| BBC News (was a default on `main`) | Personal use only, and AI and dataset use are banned | removed | "You're not allowed to pluck metadata from our content or RSS feeds." The BBC robots.txt bans creating datasets and AI use. |
| Google News search feeds (topic-news and radar use these) | Unclear | not built in | Google's terms say news content shown in Google News may not be used without the publisher's permission. The robots.txt of news.google.com allows only a short list of paths and `/rss` is not one of them. |

| GDELT DOC API (not tested) | OK on its terms | not built in | GDELT says its datasets are free for any academic, commercial or governmental use. The DOC API answered HTTP 429 from this box on every try, so no feed was added and nobody has seen what it returns. See `evidence/feed-terms/gdelt-api-429.md`. |

Feeds that did not work when probed: see `evidence/feed-terms/probe-dead-feeds.md` (The Drum 404, PRWeek 403, Marketing Week 403, MediaPost 403, ASA has no feed address, 404). Ad Age answered 200 to a plain probe at its newer address, but the built-in reader gets 403 from it.

## Quotes behind each verdict

A test (`tests/test_repo.py`) checks that every quote below appears in the saved file.

- `evidence/feed-terms/guardian-feeds-page.md`: "for personal, non-commercial purposes in accordance with our terms of service"
- `evidence/feed-terms/guardian-terms-of-service.md`: "for any machine learning, machine learning language models and/or artificial intelligence-related purposes"
- `evidence/feed-terms/guardian-terms-of-service.md`: "for any commercial use"
- `evidence/feed-terms/guardian-robots.txt`: "Guardian content is made available under our terms and conditions of use."
- `evidence/feed-terms/bbc-can-i-use-bbc-content.md`: "You’re not allowed to pluck metadata from our content or RSS feeds."
- `evidence/feed-terms/bbc-can-i-use-bbc-content.md`: "Anything plucked from our services to develop or train artificial intelligence or to do computer analysis"
- `evidence/feed-terms/bbc-robots.txt`: "No creating datasets from BBC content"
- `evidence/feed-terms/industrydive-terms-of-use.md`: "only for personal or internal business purposes"
- `evidence/feed-terms/industrydive-terms-of-use.md`: "page scrape,"
- `evidence/feed-terms/adweek-terms-of-use.md`: "solely for your personal, noncommercial use"
- `evidence/feed-terms/adweek-terms-of-use.md`: "permitted only via manually conducted, discrete, individual search and retrieval activities"
- `evidence/feed-terms/haymarket-website-terms.md`: "No copying, distribution or other use of the Materials for any commercial or business purposes is permitted without our prior written consent."
- `evidence/feed-terms/digiday-plus-terms-of-service.md`: "Any use for a commercial or public purpose requires specific written permission from Digiday."
- `evidence/feed-terms/ragan-prdaily-faq.md`: "Photocopying and reprinting requests are reviewed on a case by case basis."
- `evidence/feed-terms/google-terms-of-service.md`: "You may not use this content without that person or organization’s permission"
- `evidence/feed-terms/google-news-robots.txt`: "Allow: /publications/"
- `evidence/feed-terms/conversation-republishing-guidelines.md`: "Quotes: you can quote articles provided you include a link back to the article URL."
- `evidence/feed-terms/conversation-republishing-guidelines.md`: "You can't systematically republish all of our articles."
- `evidence/feed-terms/conversation-republishing-guidelines.md`: "Creative Commons — Attribution/No Deri"
- `evidence/feed-terms/gdelt-about.md`: "available for unlimited and unrestricted use for any academic, commercial, or governmental use of any kind without fee"
- `evidence/feed-terms/adage-robots.txt`: "AI Bots: blocked site-wide, except Studio 30 and Ad Age Encyclopedia"

## Limits of this check

- These are terms as published on the date above. A verdict is not legal advice.
- "Personal use only" feeds can feed a private working set of post ideas. They cannot feed a published dataset.
- The Conversation publishes analysis, not breaking news, so it will rarely carry a fresh brand blunder. That is the price of an OK feed.
- A site's robots.txt is read as a signal. The built-in reader uses its own user agent and fetches only the feed address.
