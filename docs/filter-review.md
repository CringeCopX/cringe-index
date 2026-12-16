# Filter review: why so few items passed, and what changed

Task: all 180 saved news items at 7 days selected 0. Was the keyword list or the brand-context rule too strict? Method: re-run the filter on saved feeds with `scripts/filter_report.py` (counts only here, no feed text is stored in the repo), and hand-label every item whose fate changed.

## Findings

1. **News feeds: the filter is not the cause.** 7 saved feeds, 180 items, 168-hour window. 166 items have no blunder keyword and 14 are older than the window. Reading the 166 headlines by hand found no brand blunder among them (they are analysis, opinion and trade news). The result with the extra keywords is the same: 0 and 0. No loosening was made for news feeds because nothing real was being dropped.
2. **X posts: clustering was the big problem.** 74 posts passed the keyword and context rules, but only 3 stories reached the prompt, because 22 posts were merged into other stories. Cause: the story-merge rule from radar (two shared non-generic words) was written for 10-word headlines. Posts end in `https://t.co/...` links, so every post shared the words `https` and `co`, and long posts shared common words like `they` and `why`.
3. **X posts: two real blunders were dropped by the off-topic rule** (an AI holiday ad, and a sponsor termination after staff resignations), because words like `film`, `parliament` and `government` count as off-topic even when the text is about an ad.

## Changes

| Change | Where | Why |
|---|---|---|
| Story matching uses the first 140 characters, without links | `collect.story_text` | Links and long tails made unrelated posts one story |
| About 90 common words are ignored when matching stories | `collect.STORY_STOP` | Posts sharing only "they", "why", "did" are not one story |
| 7 new fail phrases (for example "marketing fail", "who approved this") and 3 spellings of cringe | `keywords_extra.json` | Posts use these phrases; none of them occurs in a normal sentence |
| `ceo` and `startup` count as organisation context | `keywords_extra.json` | Brand stunts by a company's founder were dropped |
| `film`, `movie`, `actor`, `actress` do not drop a text that also says ad, ads, advert, adverts, advertisement or advertising | `keywords_extra.json`, `Filters.off_topic` | Ad stories about a film-style ad were dropped |

`keywords.json` and `radar.py` stay byte-identical to the copies. `tests/test_filters.py` pins the sha256 of each file (`test_keywords_json_is_still_the_unchanged_radar_copy`, `test_radar_py_is_still_the_unchanged_radar_copy`). Our additions live in `keywords_extra.json`.

## Tried and left out

| Candidate | Result on the saved X posts | Verdict |
|---|---|---|
| `company` as context | 10 more posts passed. About 1 was a brand post; the rest were idioms ("mixed company"), private people and a chat-style rant | Left out: junk |
| `corporate` as context | 1 more post passed, a jobs statistic | Left out |
| `commercial` as an ad word that excuses off-topic | A talk-show post ("cut to a commercial") passed | Left out |
| `parliament`, `government`, `royal`, `stock`, `shares`, `hiring`, `podcast` as weak off-topic words | Let a defence-contract story through; those words mostly mark politics and finance | Left out |
| Dropping a single weak off-topic hit | A post about a chip maker and a congress hearing would pass | Left out |

## Counts on the saved runs

Reproduce with `python3 scripts/filter_report.py --offline FOLDER --hours H --now TIME`. "Before" turns the extra keywords off; the clustering fix applies to both columns.

| Saved run | Items | Reason | Before | After |
|---|---|---|---|---|
| 7 news feeds, 168 hours | 180 | selected | 0 | 0 |
| | | no blunder keyword | 166 | 166 |
| | | too old | 14 | 14 |
| X posts, 48 hours | 74 | passed keywords and context | 25 | 29 |
| | | no blunder keyword | 11 | 8 |
| | | no organisation context | 33 | 32 |
| | | off-topic | 5 | 5 |

Stories that reached the prompt on the X posts (the same 131 saved posts, cap raised to 30):

| Step | Stories |
|---|---|
| Original rules | 3 |
| After story matching ignores links and long tails | 21 |
| After the extra keywords | 23 |
| After common words are ignored when matching | 26 (the live run also skips the owner's own post: 73 items) |

Of the 4 posts the extra keywords let in: 1 was a real brand blunder (an AI-made holiday ad), 1 was a company stunt with no brand named, and 2 were opinion posts. None was an idiom or a private-person post. The extra keywords rescue the holiday ad. The sponsor-termination post still drops on the word `parliament`, but a second post about the same story passes, so the story reaches the prompt. The model step (done by hand in the live run) skipped the three that were not brand blunders.

## What this does not show

- The saved news feeds hold no blunders, so they cannot show that the loosened rules still keep junk out. The synthetic tests in `tests/test_filters.py` cover these cases only: new fail phrases pass, and fail without the extras; `ceo` and `startup` count as context; `company` does not (two idioms still drop); film talk without an ad word still drops as off-topic; a talk-show "commercial" does not excuse a film post; a congress post with an ad word still drops; a tragedy post stays dropped even with an extra phrase; links and long tails do not merge unrelated posts; a real same-story pair still merges. Nothing tests the other left-out candidates (`corporate`, `parliament`, `government` and the rest): their verdicts rest on the hand labels above.
- The hand labels are one person's reading of one day of X posts.
