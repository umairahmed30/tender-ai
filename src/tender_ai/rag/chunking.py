"""Split page text into overlapping word windows for embedding."""


def word_chunks(text, size=80, overlap=20):
    """Return overlapping chunks of at most ``size`` words."""
    if size <= 0 or overlap < 0 or overlap >= size:
        raise ValueError("Chunk size must be positive and overlap smaller than size.")
    words = str(text or "").split()
    if not words:
        return []
    chunks = []
    step = size - overlap
    for start in range(0, len(words), step):
        part = words[start : start + size]
        if not part:
            break
        chunks.append(" ".join(part))
        if start + size >= len(words):
            break
    return chunks


def chunk_pages(pages, size=80, overlap=20):
    """Turn ``(path, page, text)`` rows into indexed chunk rows."""
    rows = []
    for path, page, text in pages:
        for chunk, chunk_text in enumerate(word_chunks(text, size, overlap)):
            rows.append((str(path), int(page), chunk, chunk_text))
    return rows
