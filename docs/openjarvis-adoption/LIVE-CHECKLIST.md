# Live checklist

Things that can only be verified on a running PC / phone / with real accounts. Filled in as items are built. Tick when verified, with the date and what you saw.

| Item | Check | Done |
|---|---|---|
| A1 | Send Jasper a prompt that makes it repeat the same tool call; it should stop with a clear message after the 4th-5th identical call | [ ] |
| A3 | Open the Data boundaries screen; every provider you actually use is listed; nothing unexpected appears | [ ] |
| A2 | Run `python -m evalset.runner --judge --nightly`; check the judge's reasons look sensible on 3-4 tasks | [ ] |
| B3 | Chat a few messages; `/api/system/traces/summary` shows them with route and latency, and no message text | [ ] |
| B1 | Run the first backfill; compare the indexed email count with Gmail for the same date range; ask 3 questions that need an old mail; check memory use and DB size | [ ] |
| B1 | Wipe the index from Settings; confirm the file is empty and chat still works (falls back to live Gmail) | [ ] |
| B2 | Create a rule from an approval on the phone (fingerprint); use it; see the notice; revoke it; confirm the next send asks again | [ ] |
| C3 | Trigger "send now": notification arrives, tap it, the digest opens and plays the spoken version in your language | [ ] |
| C1/C2 | Import one Hermes skill; it shows as unreviewed; Jasper can use it; a skill asking for a dangerous capability is refused until approved | [ ] |
| C4 | Block Edge TTS (offline test) and confirm the fallback voice or a clear message | [ ] |
| C5 | Enable one operator; confirm its run appears at the scheduled time and its state persists across a restart | [ ] |
