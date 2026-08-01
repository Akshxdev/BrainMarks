from typing import List, Dict, Any


def chunk_text(
    text: str,
    chunk_size: int = 2000,
    overlap: int = 200
) -> List[Dict[str, Any]]:
    if not text or not text.strip():
        return []

    text_len = len(text)
    chunks = []
    chunk_index = 0
    start = 0

    step = max(1, chunk_size - overlap)

    while start < text_len:
        end = min(start + chunk_size, text_len)
        chunk_str = text[start:end]

        chunks.append({
            "chunk_index": chunk_index,
            "text": chunk_str,
            "start_char": start,
            "end_char": end
        })

        chunk_index += 1
        if end >= text_len:
            break
        start += step

    return chunks
