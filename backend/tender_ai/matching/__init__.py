"""Compare tenders with a company profile.

- ``engine`` gives each tender a score and a decision, from the signals below
- ``services``, ``turnover`` and ``eligibility`` each give one signal
- ``records`` reads the certificates and past contracts of a company
- ``requirement_checks`` compares every single rule of the buyer with those records

Missing data never counts as a pass. A result says "review" or "unknown" whenever a person has to decide.
"""
