"""Visit the buyers' websites and download the documents of a tender.

- ``batch`` visits many tenders, several websites at once, but never two tenders on the same provider
- ``crawler`` searches one buyer page for documents and downloads them
- ``start_pages`` and ``title_match`` find the right tender when the notice only links to a start page
- ``file_choice`` decides by its name which file is useful
- ``portals`` knows the websites that work in a way of their own
- ``site_rules`` obeys robots.txt, and ``by_hand`` takes files that a person downloaded

The program says who it is and does not get around bot checks. What it may not or cannot open is left to a person.
"""
