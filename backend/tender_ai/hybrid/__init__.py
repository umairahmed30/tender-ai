"""Read tender documents with rules and an LLM, and check one against the other.

``schema`` fixes the form of an answer, ``pages`` picks the pages to send, ``client``
calls the model, ``validate`` rejects what the pages do not prove, ``rules`` adapts the
existing extractor, ``merge`` compares both and ``pipeline`` joins the steps.
"""
