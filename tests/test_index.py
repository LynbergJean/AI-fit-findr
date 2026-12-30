"""The listings are embedded once, and again only when they change."""

import importlib.util
import os
from types import SimpleNamespace

import pytest


@pytest.fixture
def real():
    """The real embeddings module (conftest swaps in a stub), with a fake index and model."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "embeddings.py")
    spec = importlib.util.spec_from_file_location("real_embeddings", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    store = {}  # namespace -> {id: vector}
    encoded = []

    def upsert(vectors, namespace=""):
        store.setdefault(namespace, {}).update({v["id"]: v for v in vectors})

    def fetch(ids, namespace=""):
        found = {i: SimpleNamespace(metadata=store.get(namespace, {})[i]["metadata"])
                 for i in ids if i in store.get(namespace, {})}
        return SimpleNamespace(vectors=found)

    index = SimpleNamespace(
        upsert=upsert, fetch=fetch,
        list=lambda: iter([list(store.get("", {}))]),
        delete=lambda ids: [store[""].pop(i) for i in ids],
    )

    class Model:
        def encode(self, texts):
            encoded.append(len(texts))
            return SimpleNamespace(tolist=lambda: [[0.1] * module.DIMENSION for _ in texts])

    module._index, module._model = index, Model()
    module.store, module.encoded = store, encoded
    return module


def test_first_start_embeds_then_later_starts_skip(real, monkeypatch):
    monkeypatch.delenv("FITFINDR_REINDEX", raising=False)
    count, embedded = real.build_index()
    assert embedded and count == len(real.load_listings()) == len(real.store[""])
    assert real.FINGERPRINT_ID not in real.store[""]  # kept out of the searched namespace

    assert real.build_index() == (count, False)
    assert real.encoded == [count]  # embedded only once


def test_changed_listings_are_embedded_again(real, monkeypatch):
    monkeypatch.delenv("FITFINDR_REINDEX", raising=False)
    listings = real.load_listings()
    real.build_index()
    changed = [dict(listings[0], price=listings[0]["price"] + 1)] + listings[1:]
    monkeypatch.setattr(real, "load_listings", lambda: changed)
    assert real.build_index()[1] is True
    assert real.fingerprint(changed) != real.fingerprint(listings)


def test_a_rebuild_can_be_forced(real, monkeypatch):
    real.build_index()
    monkeypatch.setenv("FITFINDR_REINDEX", "1")
    assert real.build_index()[1] is True
    monkeypatch.delenv("FITFINDR_REINDEX")
    assert real.build_index(force=True)[1] is True
