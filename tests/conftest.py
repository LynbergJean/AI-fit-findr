import os
import sys
import types

import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# The real module downloads a model and needs a Pinecone key.
embeddings = types.ModuleType("embeddings")
embeddings.semantic_search = lambda **kwargs: []
embeddings.build_index = lambda: 0
sys.modules["embeddings"] = embeddings


@pytest.fixture(autouse=True)
def wardrobe_dir(tmp_path, monkeypatch):
    path = tmp_path / "wardrobe"
    monkeypatch.setenv("FITFINDR_WARDROBE_DIR", str(path))
    return path


@pytest.fixture
def photo(tmp_path):
    path = tmp_path / "closet.png"
    Image.new("RGB", (400, 200), "navy").save(path)
    return str(path)
