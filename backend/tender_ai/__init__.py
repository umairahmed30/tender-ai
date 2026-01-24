"""Tender AI: find Italian public tenders, read their documents and check them against a company.

New here? Follow one tender through the folders:

1. ``ted`` and ``anac`` get the public notice and save it in ``database``.
2. ``collector`` visits the buyer's website and downloads the documents.
3. ``documents`` turns each file into numbered pages of text.
4. ``extraction`` finds deadlines, amounts and rules in the pages, each with its page and words.
5. ``matching`` compares the tender with a company.
6. ``services`` joins all this for the web app, and ``api`` answers its requests.

``services/daily_update.py`` runs steps 1 to 5 in this order and is the best file to read first.

Some Italian words appear everywhere: "gara" or "bando" is a tender, "disciplinare" holds the rules for
bidders, "lotto" is a lot, "CIG" is the code of a lot, "fatturato" is turnover and "SOA" is a qualification
for building works. CPV is the EU's code for a kind of work, NUTS its code for a region.
"""
