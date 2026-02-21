"""
Compare ADP shared knowledge base contents with local retail_images_mapping + folder.

Finds which image filenames are missing from the KB so you can re-upload them.
Requires .env with TENCENT_SECRET_ID, TENCENT_SECRET_KEY.

Usage:
  # Compare KB vs CSV + flat folder; report missing (no upload)
  python operations/knowledgebase/retail_kb_diff.py --knowledge-biz-id 2025100550163559616

  # Same and upload missing images from data/retail_images_flat
  python operations/knowledgebase/retail_kb_diff.py --knowledge-biz-id 2025100550163559616 --upload-missing
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

# Repo root
REPO_ROOT = Path(__file__).resolve().parent.parent.parent
DATA_DIR = REPO_ROOT / "data"
CSV_PATH = DATA_DIR / "retail_images_mapping.csv"
FLAT_DIR = DATA_DIR / "retail_images_flat"


def _load_dotenv():
    env_path = REPO_ROOT / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip("'\"")
        if key and value:
            __import__("os").environ.setdefault(key, value)


def get_kb_filenames(knowledge_biz_id: str) -> set[str]:
    """Return set of filenames currently in the shared KB."""
    _load_dotenv()
    from tencentcloud.common import credential
    from tencentcloud.common.profile.client_profile import ClientProfile
    from tencentcloud.common.profile.http_profile import HttpProfile
    from tencentcloud.lke.v20231130 import lke_client, models as lke_models

    secret_id = __import__("os").environ.get("TENCENT_SECRET_ID")
    secret_key = __import__("os").environ.get("TENCENT_SECRET_KEY")
    region = __import__("os").environ.get("ADP_REGION", "ap-jakarta")
    if not secret_id or not secret_key:
        sys.exit("ERROR: set TENCENT_SECRET_ID and TENCENT_SECRET_KEY in .env")

    cred = credential.Credential(secret_id, secret_key)
    hp = HttpProfile()
    hp.endpoint = "lke.tencentcloudapi.com"
    cp = ClientProfile()
    cp.httpProfile = hp
    client = lke_client.LkeClient(cred, region, cp)

    filenames: list[str] = []
    page, page_size = 1, 200
    while True:
        req = lke_models.ListDocRequest()
        req.BotBizId = knowledge_biz_id
        req.PageNumber = page
        req.PageSize = page_size
        resp = client.ListDoc(req)
        if not resp.List:
            break
        for doc in resp.List:
            name = getattr(doc, "FileName", None)
            if name:
                filenames.append(name)
        if len(resp.List) < page_size:
            break
        page += 1
    return set(filenames)


def get_expected_image_filenames() -> set[str]:
    """Expected image filenames from CSV (and optionally flat dir)."""
    if CSV_PATH.exists():
        import pandas as pd
        df = pd.read_csv(CSV_PATH)
        if "filename" in df.columns:
            return set(df["filename"].astype(str).str.strip())
    if FLAT_DIR.exists():
        return {f.name for f in FLAT_DIR.iterdir() if f.is_file() and f.suffix.lower() in {".jpg", ".jpeg", ".png"}}
    return set()


def main():
    parser = argparse.ArgumentParser(description="Compare retail KB with local files; optionally upload missing.")
    parser.add_argument("--knowledge-biz-id", required=True, help="Shared KB ID (e.g. 2025100550163559616)")
    parser.add_argument("--upload-missing", action="store_true", help="Upload missing image files from data/retail_images_flat")
    parser.add_argument("--delay", type=float, default=0.4, help="Delay between uploads in seconds")
    args = parser.parse_args()

    print("Fetching filenames from knowledge base...")
    kb_set = get_kb_filenames(args.knowledge_biz_id)
    print(f"  KB has {len(kb_set)} file(s)")

    expected = get_expected_image_filenames()
    print(f"  Expected (from CSV/flat): {len(expected)} image(s)")

    # Only consider image-like filenames as "expected" for missing
    image_expected = {f for f in expected if f.lower().endswith((".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff"))}
    missing = image_expected - kb_set
    extra_in_kb = kb_set - image_expected  # e.g. xlsx, or other files

    print(f"\nMissing from KB (expected but not in KB): {len(missing)}")
    if missing:
        for f in sorted(missing)[:30]:
            print(f"  - {f}")
        if len(missing) > 30:
            print(f"  ... and {len(missing) - 30} more")
    if extra_in_kb:
        print(f"\nIn KB but not in expected image list: {len(extra_in_kb)} (e.g. xlsx or other)")

    if not missing:
        print("\nNo missing images. KB is in sync with expected list.")
        return

    if not args.upload_missing:
        print(f"\nTo upload {len(missing)} missing file(s), run:")
        print(f"  python operations/knowledgebase/retail_kb_diff.py --knowledge-biz-id {args.knowledge_biz_id} --upload-missing")
        return

    if not FLAT_DIR.exists():
        print(f"\nERROR: {FLAT_DIR} not found. Cannot upload missing files.")
        sys.exit(1)

    # Upload only missing files (use adp_knowledgebase)
    import time
    from tencentcloud.common.exception.tencent_cloud_sdk_exception import TencentCloudSDKException

    _load_dotenv()
    os = __import__("os")
    if not os.environ.get("TENCENT_SECRET_ID") or not os.environ.get("TENCENT_SECRET_KEY"):
        sys.exit("ERROR: TENCENT_SECRET_ID and TENCENT_SECRET_KEY required in .env for upload")
    sys.path.insert(0, str(REPO_ROOT))
    from operations.knowledgebase import adp_knowledgebase as adp
    client = adp._build_lke_client(
        os.environ["TENCENT_SECRET_ID"],
        os.environ["TENCENT_SECRET_KEY"],
        os.environ.get("ADP_REGION", "ap-jakarta"),
    )
    to_upload = [FLAT_DIR / f for f in sorted(missing) if (FLAT_DIR / f).is_file()]
    print(f"\nUploading {len(to_upload)} missing file(s)...")
    success, failed = 0, 0
    for i, path in enumerate(to_upload, 1):
        print(f"  [{i}/{len(to_upload)}] {path.name}")
        try:
            if adp.upload_file(client, args.knowledge_biz_id, path):
                success += 1
        except TencentCloudSDKException as e:
            print(f"    ERROR: {e}")
            failed += 1
        if i < len(to_upload):
            time.sleep(args.delay)
    print(f"\nDone. Uploaded: {success}  Failed: {failed}")


if __name__ == "__main__":
    main()
