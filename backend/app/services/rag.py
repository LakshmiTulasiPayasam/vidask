"""Vector store: one Chroma collection per video. chromadb is imported lazily."""
from ..config import settings

_client = None


def _collection(video_id: int, create: bool = True):
    global _client
    import chromadb

    if _client is None:
        _client = chromadb.PersistentClient(path=settings.chroma_path)
    name = f"video_{video_id}"
    return _client.get_or_create_collection(name) if create else _client.get_collection(name)


def index_chunks(video_id: int, chunks: list[dict]) -> None:
    col = _collection(video_id)
    col.add(
        ids=[f"{video_id}-{i}" for i in range(len(chunks))],
        documents=[c["text"] for c in chunks],
        metadatas=[{"start": float(c["start"])} for c in chunks],
    )


def search(video_id: int, question: str, k: int = 5) -> list[dict]:
    try:
        col = _collection(video_id, create=False)
    except Exception:
        return []
    res = col.query(query_texts=[question], n_results=k)
    docs, metas = res["documents"][0], res["metadatas"][0]
    hits = [{"text": d, "start": m["start"]} for d, m in zip(docs, metas)]
    return sorted(hits, key=lambda h: h["start"])


def delete_index(video_id: int) -> None:
    global _client
    try:
        import chromadb

        if _client is None:
            _client = chromadb.PersistentClient(path=settings.chroma_path)
        _client.delete_collection(f"video_{video_id}")
    except Exception:
        pass
