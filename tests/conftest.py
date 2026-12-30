import os
import sys
import types

import pytest
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# The real module downloads a model and needs a Pinecone key.
embeddings = types.ModuleType("embeddings")
embeddings.semantic_search = lambda **kwargs: []
embeddings.build_index = lambda force=False: (0, False)
sys.modules["embeddings"] = embeddings


@pytest.fixture(autouse=True)
def wardrobe_dir(tmp_path, monkeypatch):
    """A wardrobe folder for the test. FITFINDR_WARDROBE_DIR is cleared, so the app uses private folders."""
    monkeypatch.delenv("FITFINDR_WARDROBE_DIR", raising=False)
    return str(tmp_path / "wardrobe")


@pytest.fixture
def photo(tmp_path):
    path = tmp_path / "closet.png"
    Image.new("RGB", (400, 200), "navy").save(path)
    return str(path)


@pytest.fixture(autouse=True)
def fresh_limits(monkeypatch):
    """Each test starts with no Gemini requests counted."""
    import app
    from guard import DAILY_LIMIT, VISITOR_LIMIT, VISITOR_WINDOW, RateLimiter
    monkeypatch.setattr(app, "limiter", RateLimiter(VISITOR_LIMIT, VISITOR_WINDOW, DAILY_LIMIT))
