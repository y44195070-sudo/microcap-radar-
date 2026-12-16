# Phase 3D15 · Third Note history

From the D13 replay directory use a writable copy of probe12. Use the V3
checkout at REPO. For the first run set SEC_USER_AGENT to the project's
SEC contact and append --fetch-missing. By default this runs offline.

    python REPO/v3/note_history.py batch13.json probe12 Radar-History.html > history.json
    python -m unittest discover -s REPO/v3

The D13 cache already contains the submissions index and changed note.
The additional original required for this replay is
https://www.sec.gov/Archives/edgar/data/1966750/000121390026100775/0001213900-26-100775.txt
with SHA256 2924e141c167b8e6c39fdc1b1295d02f09814f6cf6399bed329e17373c48f422.
Fresh capture timestamps will differ. Review pending even on exit code zero.

Only D13 note rows matching the Third Note language with an intervening
reverse split and a unique original 6-K on the issuance date are supported.
A repeated matched amendment in the input is held for review. The two
snapshots cannot establish continuity between days or current terms.
The cap is in original shares. No share conversion or balance inference.
The HTML and linked JSON are retrospective. Do not feed them into rankings.
history(versions, cutoff) requires both public disclosure and local evidence.
Use captured=False for retrospective SEC disclosure replay only. Dates of
execution and the split in the change entry become visible with that entry.
