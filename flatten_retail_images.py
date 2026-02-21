"""
Flatten retail_visual_rag_pipeline images into one folder with names
class_id-product_id.jpg and export the mapping to Excel (xlsx).
Requires: pip install openpyxl
"""
import shutil
from pathlib import Path

import pandas as pd

# Paths
CACHE_ROOT = Path(__file__).resolve().parent / ".hf_cache"
SNAPSHOT = (
    CACHE_ROOT
    / "datasets--blamm--retail_visual_rag_pipeline"
    / "snapshots"
    / "bfb2f6e411b2e0976c899bb5618eb629f94c7b04"
)
OUT_DIR = Path(__file__).resolve().parent / "data" / "retail_images_flat"
DATA_DIR = Path(__file__).resolve().parent / "data"
XLSX_PATH = DATA_DIR / "retail_images_mapping.xlsx"
CSV_PATH = DATA_DIR / "retail_images_mapping.csv"


def main():
    if not SNAPSHOT.exists():
        raise FileNotFoundError(
            f"Snapshot not found at {SNAPSHOT}. Run download_retail_dataset.py first."
        )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_DIR.parent.mkdir(parents=True, exist_ok=True)

    rows = []
    used_names = set()

    for split in ("train", "test"):
        split_dir = SNAPSHOT / split
        if not split_dir.exists():
            continue
        for class_dir in sorted(split_dir.iterdir()):
            if not class_dir.is_dir():
                continue
            class_id = class_dir.name
            for img_path in class_dir.glob("*.jpg"):
                product_id = img_path.stem
                base_name = f"{class_id}-{product_id}.jpg"
                if base_name in used_names:
                    base_name = f"{class_id}-{product_id}-{split}.jpg"
                used_names.add(base_name)

                dest = OUT_DIR / base_name
                shutil.copy2(img_path, dest)

                rows.append(
                    {
                        "filename": base_name,
                        "class_id": class_id,
                        "product_id": product_id,
                    }
                )

    df = pd.DataFrame(rows)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    df.to_csv(CSV_PATH, index=False)

    try:
        df.to_excel(XLSX_PATH, index=False, engine="openpyxl")
        print(f"Mapping saved to {XLSX_PATH}")
    except ModuleNotFoundError:
        print(f"Install openpyxl for xlsx: pip install openpyxl")
        print(f"Mapping saved to {CSV_PATH} (open in Excel)")

    print(f"Copied {len(rows)} images to {OUT_DIR}")
    print(df.head(10).to_string())


if __name__ == "__main__":
    main()
