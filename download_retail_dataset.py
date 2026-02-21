"""Download retail_visual_rag_pipeline dataset from Hugging Face using credentials from ./hf.

Uses token from the project's `hf` file. Caches under .hf_cache in the project.
If you hit rate limits (429), run again—already-downloaded files are reused.
"""
import os
from pathlib import Path

# Cache inside project (set before any huggingface import)
_cache_dir = Path(__file__).resolve().parent / ".hf_cache"
_cache_dir.mkdir(exist_ok=True)
os.environ["HF_HUB_CACHE"] = str(_cache_dir)
# Disable Xet backend (can panic in sandbox/restricted envs)
os.environ["HF_HUB_DISABLE_XET"] = "1"

from datasets import load_dataset

def load_retail_dataset():
    """Load retail_visual_rag_pipeline from project cache. Returns DatasetDict with 'train' and 'test'."""
    hf_file = Path(__file__).resolve().parent / "hf"
    token = hf_file.read_text().strip()
    return load_dataset(
        "blamm/retail_visual_rag_pipeline",
        token=token,
        cache_dir=str(_cache_dir),
    )


if __name__ == "__main__":
    ds = load_retail_dataset()
    print(ds)
