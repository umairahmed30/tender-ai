"""Find dates, amounts, codes, requirements and penalties, each with its page.

Everything here works with fixed rules (regular expressions on Italian text), not with an AI model.

- ``extract`` finds deadlines, values and CPV codes, and is the command ``tender.py extract``
- ``deadlines`` and ``tables`` help it with dates and with tables
- ``key_facts`` compares those three with the official notice
- ``requirements`` finds who can bid, and the penalties
- ``award`` and ``lots`` find how the winner is chosen, and the lots
- ``checklist`` finds the documents to hand in
- ``saved_rules`` keeps the results in the database

Careful: the app reads all documents again after any change to ``requirements``, and after a change to
``extract``, ``deadlines``, ``tables`` or ``key_facts`` too. Even a new comment counts, because the version
of the saved results is made from the text of these files. Only write new rules for the answer key ``tune``.
The other keys measure how good the rules are, and can only do that when no rule was made for them.
"""
