"""What the web app needs: the daily update, bids, checks, news and history.

- ``daily_update`` runs every step of an update, ``runs`` shows its progress and allows only one at a time
- ``reading`` and ``prepare`` read new documents and get them ready
- ``findings`` puts together what was found in a tender, ``checks`` what a person decided about it
- ``fit``, ``alerts`` and ``readiness`` compare with a company: the score, the news and the bid check
- ``bids``, ``tasks`` and ``reminders`` belong to the tenders that somebody follows
- ``market`` counts past results

Each service creates its own tables when it first needs them, so an old database keeps working.
"""
