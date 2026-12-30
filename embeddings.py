"""
embeddings.py

Manages the Pinecone vector index for semantic search over listings.
Embeds listing text using sentence-transformers and upserts to Pinecone.
"""

import hashlib
import json
import os

from dotenv import load_dotenv
from sentence_transformers import SentenceTransformer
from pinecone import Pinecone, ServerlessSpec

from utils.data_loader import load_listings

load_dotenv()

MODEL_NAME = "all-MiniLM-L6-v2"
INDEX_NAME = "fitfindr-listings"
DIMENSION = 384  # MiniLM-L6-v2 output dimension
UPSERT_BATCH = 100

# Where the index records what it was built from (see build_index)
META_NAMESPACE = "fitfindr-meta"
FINGERPRINT_ID = "listings-fingerprint"

_model = None
_index = None


def _get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        _model = SentenceTransformer(MODEL_NAME)
    return _model


def _get_index():
    global _index
    if _index is not None:
        return _index

    api_key = os.environ.get("PINECONE_API_KEY")
    if not api_key:
        raise ValueError("PINECONE_API_KEY not set. Add it to .env.")

    pc = Pinecone(api_key=api_key)

    if INDEX_NAME not in [idx.name for idx in pc.list_indexes()]:
        pc.create_index(
            name=INDEX_NAME,
            dimension=DIMENSION,
            metric="cosine",
            spec=ServerlessSpec(cloud="aws", region="us-east-1"),
        )

    _index = pc.Index(INDEX_NAME)
    return _index


def _listing_to_text(listing: dict) -> str:
    """Convert a listing dict to a searchable text string."""
    return (
        f"{listing['title']}. {listing['description']}. "
        f"Category: {listing['category']}. "
        f"Style: {', '.join(listing['style_tags'])}. "
        f"Colors: {', '.join(listing['colors'])}."
    )


def _metadata(listing: dict) -> dict:
    return {
        "title": listing["title"],
        "price": listing["price"],
        "size": listing["size"],
        "category": listing["category"],
        "json": json.dumps(listing),
    }


def fingerprint(listings: list[dict]) -> str:
    """A hash of everything that goes into the index: the model, each listing's text and metadata."""
    source = [MODEL_NAME] + [[l["id"], _listing_to_text(l), _metadata(l)] for l in listings]
    return hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()


def _stored_fingerprint(index) -> str | None:
    try:
        found = index.fetch(ids=[FINGERPRINT_ID], namespace=META_NAMESPACE).vectors
        return (found[FINGERPRINT_ID].metadata or {}).get("hash") if FINGERPRINT_ID in found else None
    except Exception:  # no record yet, or the index can't say: rebuild to be safe
        return None


def _store_fingerprint(index, value: str) -> None:
    # Pinecone needs a vector, and cosine can't use all zeros. It lives in its own
    # namespace, so searches (in the default namespace) never see it.
    placeholder = [1.0] + [0.0] * (DIMENSION - 1)
    index.upsert(vectors=[{"id": FINGERPRINT_ID, "values": placeholder, "metadata": {"hash": value}}],
                 namespace=META_NAMESPACE)


def build_index(force: bool = False) -> tuple[int, bool]:
    """
    Make sure Pinecone holds every listing. The listings are embedded only when
    they, or the model, have changed since the last build: the index keeps a
    fingerprint of what it was built from. Set FITFINDR_REINDEX=1, or pass
    force, to rebuild anyway.

    Returns (number of listings, whether they were embedded this time).
    """
    index = _get_index()
    listings = load_listings()
    current = fingerprint(listings)
    force = force or os.environ.get("FITFINDR_REINDEX") == "1"
    if not force and _stored_fingerprint(index) == current:
        return len(listings), False

    model = _get_model()
    embeddings = model.encode([_listing_to_text(l) for l in listings]).tolist()
    vectors = [
        {"id": listing["id"], "values": embedding, "metadata": _metadata(listing)}
        for listing, embedding in zip(listings, embeddings)
    ]

    # Pinecone caps one request at 2 MB, so send the vectors in batches
    for start in range(0, len(vectors), UPSERT_BATCH):
        index.upsert(vectors=vectors[start:start + UPSERT_BATCH])

    _remove_stale(index, {v["id"] for v in vectors})
    _store_fingerprint(index, current)  # last, so a build that fails partway runs again
    return len(vectors), True


def _remove_stale(index, current_ids: set[str]) -> None:
    """Delete vectors for listings that are no longer in listings.json, so search can't return them."""
    try:
        ids = (getattr(item, "id", item) for page in index.list() for item in page)  # strings or ListItems
        stale = [vid for vid in ids if vid not in current_ids]
    except Exception as e:  # listing IDs isn't available on every index type
        print(f"Couldn't check for old listings in the index: {e}")
        return
    for start in range(0, len(stale), 1000):
        index.delete(ids=stale[start:start + 1000])
    if stale:
        print(f"Removed {len(stale)} old listings from the index")


def semantic_search(
    query: str,
    size: str | None = None,
    max_price: float | None = None,
    top_k: int = 5,
) -> list[dict]:
    """
    Search listings by semantic similarity, with optional filters.

    Returns a list of listing dicts sorted by relevance.
    """
    model = _get_model()
    index = _get_index()

    query_embedding = model.encode(query).tolist()

    # Build metadata filter
    filter_dict = {}
    if max_price is not None:
        filter_dict["price"] = {"$lte": max_price}
    if size is not None:
        filter_dict["size"] = {"$eq": size}

    results = index.query(
        vector=query_embedding,
        top_k=top_k,
        include_metadata=True,
        filter=filter_dict if filter_dict else None,
    )

    listings = []
    for match in results.matches:
        listing = json.loads(match.metadata["json"])
        listing["_score"] = match.score
        listings.append(listing)

    return listings


if __name__ == "__main__":
    count = build_index()
    print(f"Indexed {count} listings to Pinecone.")

    # Test query
    results = semantic_search("cozy fall layer")
    print(f"\nQuery: 'cozy fall layer'")
    for r in results[:3]:
        print(f"  {r['title']} (${r['price']}) — score: {r['_score']:.3f}")
