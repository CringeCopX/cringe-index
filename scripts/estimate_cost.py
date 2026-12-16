#!/usr/bin/env python3
"""Estimate what one daily run costs on grok-4.7. Every number below is an assumption you can change with a flag.

Input size is measured from the real prompt (system text plus items) at about 4 characters per token.
Reasoning tokens are the big unknown: the model decides how many it uses. The first live run prints the real
token counts; replace these assumptions with them.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from cringe_index.grok_client import PRICE_INPUT_PER_M, PRICE_OUTPUT_PER_M, SYSTEM_PROMPT  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--items", type=int, default=12, help="items per run (default 12, the --max default)")
ap.add_argument("--headline-chars", type=int, default=90)
ap.add_argument("--summary-chars", type=int, default=300, help="feed summaries are cut at 600; 300 is a typical length (assumption)")
ap.add_argument("--record-tokens", type=int, default=70, help="output tokens per record (assumption)")
ap.add_argument("--reasoning", type=int, default=4000, help="reasoning tokens per call (assumption; the plan used 4000)")
ap.add_argument("--retry-rate", type=float, default=0.2, help="share of runs that need the retry call (assumption; the plan used 20%%)")
ap.add_argument("--retry-items", type=int, default=3)
a = ap.parse_args()


def call(n_items, reasoning):
    payload = [{"item_id": "0123456789ab", "headline": "h" * a.headline_chars, "summary": "s" * a.summary_chars}] * n_items
    chars = len(SYSTEM_PROMPT) + len(json.dumps(payload, indent=1)) + 120
    tin = chars // 4
    tout = n_items * a.record_tokens + 20
    cost = (tin * PRICE_INPUT_PER_M + (tout + reasoning) * PRICE_OUTPUT_PER_M) / 1e6
    return tin, tout, cost


print("prices: $%.2f per 1M input tokens, $%.2f per 1M output tokens (reasoning billed at the output rate: assumption)" % (PRICE_INPUT_PER_M, PRICE_OUTPUT_PER_M))
print("assumptions: %d items, %d-char headline, %d-char summary, %d output tokens per record, retry in %d%% of runs with %d items" % (
    a.items, a.headline_chars, a.summary_chars, a.record_tokens, round(a.retry_rate * 100), a.retry_items))
for label, r in (("low (no reasoning)", 0), ("expected", a.reasoning), ("high (2x reasoning)", a.reasoning * 2)):
    tin, tout, c1 = call(a.items, r)
    _, _, c2 = call(a.retry_items, r)
    run = c1 + a.retry_rate * c2
    print("%-20s input %5d tok, output %4d tok, reasoning %5d tok -> $%.4f per run, $%.2f per 30 days" % (label, tin, tout, r, run, run * 30))
