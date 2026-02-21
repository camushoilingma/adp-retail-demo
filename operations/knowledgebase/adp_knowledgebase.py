"""
Tencent Cloud ADP Knowledge Base Manager
=========================================
Creates/manages a knowledge base in Tencent Cloud's Agent Development
Platform (ADP) and uploads files (HTML, PDF, DOCX, TXT, MD, XLSX, and images: JPG, PNG, GIF, BMP, TIFF) to it.
Images: max 50MB each. Document chunking (SplitRule) does not apply to images.

The ADP knowledge base is part of an application identified by BotBizId.
Applications are created via the ADP console; this script handles the
document upload workflow:

  1. Resolve BotBizId (from AppKey or direct config)
  2. Get temporary COS credentials via DescribeStorageCredential
  3. Upload file to COS
  4. Register the file in the knowledge base via SaveDoc

Environment variables (or .env file):
    TENCENT_SECRET_ID    - Tencent Cloud API SecretId
    TENCENT_SECRET_KEY   - Tencent Cloud API SecretKey
    ADP_BOT_BIZ_ID       - Application BotBizId  (set this OR ADP_APP_KEY)
    ADP_APP_KEY           - Application AppKey    (alternative to BotBizId)
    ADP_REGION            - API region (default: ap-jakarta)

Usage:
    # Upload a single file
    python adp_knowledgebase.py upload path/to/file.pdf

    # Upload all files in a directory (documents and/or images)
    python adp_knowledgebase.py upload-dir ./tcshop_html
    # Upload to a shared knowledge base (KnowledgeBizId from ADP shareCenter URL):
    python adp_knowledgebase.py upload-dir ./data/retail_images_flat --knowledge-biz-id 2025100550163559616 --max-files 500

    # List documents already in the knowledge base
    python adp_knowledgebase.py list-docs

    # Delete all documents from a knowledge base (e.g. before re-uploading)
    python adp_knowledgebase.py delete-all-docs --knowledge-biz-id 2025100550163559616

    # List applications under your account
    python adp_knowledgebase.py list-apps

    # Create a new agent/application in ADP
    python adp_knowledgebase.py create-app "TCShop Support Agent" --desc "Customer support agent for TCShop"

XLSX settings (applied automatically when uploading .xlsx):
    The script sends a SplitRule so ADP chunks the sheet for RAG. Defaults:
    - header_interval: [1, 1]  (row 1 = header)
    - content_start: 2          (data from row 2)
    - split_row: 20            (chunk every 20 rows)
    - table_style: "md"        (Markdown tables; use "html" for HTML)
    To change these, edit _default_xlsx_split_rule() in this file.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path
from typing import Optional

from tencentcloud.common import credential
from tencentcloud.common.profile.client_profile import ClientProfile
from tencentcloud.common.profile.http_profile import HttpProfile
from tencentcloud.common.exception.tencent_cloud_sdk_exception import (
    TencentCloudSDKException,
)
from tencentcloud.lke.v20231130 import lke_client, models as lke_models
from qcloud_cos import CosConfig, CosS3Client

# Documents (SaveDoc supports these; images max 50MB each per API docs)
SUPPORTED_EXTENSIONS = {
    ".md", ".txt", ".docx", ".pdf", ".xlsx", ".csv", ".html",
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".tiff",
}

DEFAULT_REGION = "ap-jakarta"


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _env(name: str, default: str | None = None, required: bool = False) -> str:
    val = os.environ.get(name, default)
    if required and not val:
        sys.exit(f"ERROR: environment variable {name} is required but not set.")
    return val


def _load_dotenv():
    """Best-effort .env loader (no extra dependency). Load from repo root."""
    repo_root = Path(__file__).resolve().parent.parent.parent
    env_path = repo_root / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip("'\"")
        os.environ.setdefault(key, value)


def _file_type(path: Path) -> str:
    ext = path.suffix.lower().lstrip(".")
    mapping = {"htm": "html", "jpeg": "jpg"}
    return mapping.get(ext, ext)


def _default_xlsx_split_rule(
    header_rows: int = 1,
    content_start: int = 2,
    split_row: int = 20,
    table_style: str = "md",
) -> str:
    """Build SplitRule JSON for XLSX. ADP uses this to chunk and index the sheet.

    - header_interval: rows treated as header (1-based). E.g. [1, 1] = row 1 only.
    - content_start: first data row (1-based).
    - split_row: chunk size in rows (each chunk becomes a retrievable block).
    - table_style: "md" (Markdown) or "html" for table output to the model.
    """
    import json
    return json.dumps({
        "xlsx_splitter": {
            "header_interval": [1, header_rows],
            "content_start": content_start,
            "split_row": split_row,
        },
        "table_style": table_style,
    })


def _build_lke_client(secret_id: str, secret_key: str, region: str) -> lke_client.LkeClient:
    cred = credential.Credential(secret_id, secret_key)
    http_prof = HttpProfile()
    http_prof.endpoint = "lke.tencentcloudapi.com"
    client_prof = ClientProfile()
    client_prof.httpProfile = http_prof
    return lke_client.LkeClient(cred, region, client_prof)


# ------------------------------------------------------------------
# ADP operations
# ------------------------------------------------------------------

def resolve_bot_biz_id(client: lke_client.LkeClient, app_key: str) -> str:
    """Convert an AppKey to a BotBizId via DescribeRobotBizIDByAppKey."""
    req = lke_models.DescribeRobotBizIDByAppKeyRequest()
    req.AppKey = app_key
    resp = client.DescribeRobotBizIDByAppKey(req)
    bot_biz_id = resp.BotBizId
    print(f"Resolved AppKey -> BotBizId: {bot_biz_id}")
    return bot_biz_id


def list_apps(client: lke_client.LkeClient):
    """List applications under the account."""
    req = lke_models.ListAppRequest()
    req.PageSize = 50
    req.PageNumber = 1
    resp = client.ListApp(req)

    print(f"\nApplications ({resp.Total} total):\n")
    if not resp.List:
        print("  (none)")
        return

    for app in resp.List:
        status = getattr(app, "StatusDesc", getattr(app, "Status", ""))
        name = getattr(app, "AppName", "") or getattr(app, "Name", "") or "unnamed"
        print(f"  {app.AppBizId}  |  {app.AppType:<15}  |  {name}  [{status}]")
    print()


def create_app(
    client: lke_client.LkeClient,
    name: str,
    desc: str = "",
    avatar: str = "",
    app_type: str = "knowledge_qa",
) -> str:
    """Create a new agent/application in ADP via the CreateApp API."""
    req = lke_models.CreateAppRequest()
    req.AppType = app_type

    base_config = lke_models.BaseConfig()
    base_config.Name = name
    if desc:
        base_config.Desc = desc
    if avatar:
        base_config.Avatar = avatar
    req.BaseConfig = base_config

    resp = client.CreateApp(req)
    app_biz_id = resp.AppBizId

    print(f"\nApplication created successfully!")
    print(f"  AppBizId : {app_biz_id}")
    print(f"  Name     : {name}")
    print(f"  Type     : {app_type}")
    if desc:
        print(f"  Desc     : {desc}")
    print(f"\nYou can now set ADP_BOT_BIZ_ID={app_biz_id} in your .env file")
    print(f"to upload documents to this application's knowledge base.\n")
    return app_biz_id


def get_storage_credential(
    client: lke_client.LkeClient,
    bot_biz_id: str,
    file_type: str,
) -> dict:
    """Get temporary COS credentials for uploading a file."""
    req = lke_models.DescribeStorageCredentialRequest()
    req.BotBizId = bot_biz_id
    req.FileType = file_type
    req.IsPublic = False
    resp = client.DescribeStorageCredential(req)

    return {
        "tmp_secret_id": resp.Credentials.TmpSecretId,
        "tmp_secret_key": resp.Credentials.TmpSecretKey,
        "token": resp.Credentials.Token,
        "bucket": resp.Bucket,
        "region": resp.Region,
        "upload_path": resp.UploadPath,
        "file_path": resp.FilePath,
        "expired_time": resp.ExpiredTime,
    }


def upload_to_cos(cred_info: dict, local_path: Path) -> dict:
    """Upload a local file to COS using the temporary credentials."""
    config = CosConfig(
        Region=cred_info["region"],
        SecretId=cred_info["tmp_secret_id"],
        SecretKey=cred_info["tmp_secret_key"],
        Token=cred_info["token"],
    )
    cos_client = CosS3Client(config)

    cos_key = cred_info["upload_path"]
    file_body = local_path.read_bytes()
    response = cos_client.put_object(
        Bucket=cred_info["bucket"],
        Body=file_body,
        Key=cos_key,
    )

    return {
        "etag": response.get("ETag", "").strip('"'),
        "crc64": response.get("x-cos-hash-crc64ecma", ""),
        "cos_url": cred_info["upload_path"],
    }


def save_doc(
    client: lke_client.LkeClient,
    bot_biz_id: str,
    file_name: str,
    file_type: str,
    cos_url: str,
    etag: str,
    cos_hash: str,
    size: int,
    split_rule: str | None = None,
) -> str:
    """Register an uploaded file in the ADP knowledge base.

    Uses AttrRange=1 (apply to all), Source=0 (file import). For XLSX, pass split_rule
    (e.g. from _default_xlsx_split_rule()) to control chunking. The embedding/vector
    model cannot be configured via SaveDoc; it is fixed per app or set in the ADP console.
    """
    req = lke_models.SaveDocRequest()
    req.BotBizId = bot_biz_id
    req.FileName = file_name
    req.FileType = file_type
    req.CosUrl = cos_url
    req.ETag = etag
    req.CosHash = cos_hash
    req.Size = str(size)
    req.AttrRange = 1  # applicable to all
    req.Source = 0      # source file import
    if split_rule:
        req.SplitRule = split_rule

    resp = client.SaveDoc(req)
    doc_biz_id = resp.DocBizId
    print(f"  Registered in knowledge base  DocBizId: {doc_biz_id}")
    return doc_biz_id


def upload_file(
    client: lke_client.LkeClient,
    bot_biz_id: str,
    local_path: Path,
) -> str | None:
    """Full pipeline: get credentials -> upload to COS -> register in KB."""
    ft = _file_type(local_path)
    if f".{ft}" not in SUPPORTED_EXTENSIONS:
        print(f"  [SKIP] Unsupported file type: .{ft}")
        return None

    size = local_path.stat().st_size
    if size == 0:
        print(f"  [SKIP] Empty file")
        return None

    print(f"  Uploading: {local_path.name} ({size:,} bytes, type={ft})")

    split_rule = None
    if ft == "xlsx":
        split_rule = _default_xlsx_split_rule(
            header_rows=1,
            content_start=2,
            split_row=20,
            table_style="md",
        )

    cred_info = get_storage_credential(client, bot_biz_id, ft)
    cos_result = upload_to_cos(cred_info, local_path)
    doc_id = save_doc(
        client,
        bot_biz_id,
        local_path.name,
        ft,
        cos_result["cos_url"],
        cos_result["etag"],
        cos_result["crc64"],
        size,
        split_rule=split_rule,
    )
    return doc_id


def upload_directory(
    client: lke_client.LkeClient,
    bot_biz_id: str,
    directory: Path,
    delay: float = 0.5,
    max_files: int | None = None,
):
    """Upload every supported file in a directory (optionally limited to max_files)."""
    files = sorted(
        f for f in directory.iterdir()
        if f.is_file() and f.suffix.lower() in SUPPORTED_EXTENSIONS
    )
    if max_files is not None and max_files > 0:
        files = files[:max_files]
        print(f"Limiting to first {max_files} file(s).")

    if not files:
        print(f"No supported files found in {directory}")
        return

    print(f"\nUploading {len(files)} file(s) from {directory} ...\n")

    success, failed = 0, 0
    for i, fpath in enumerate(files, 1):
        print(f"[{i}/{len(files)}]")
        try:
            doc_id = upload_file(client, bot_biz_id, fpath)
            if doc_id:
                success += 1
        except TencentCloudSDKException as exc:
            print(f"  [ERROR] {exc}")
            failed += 1

        if i < len(files):
            time.sleep(delay)

    print(f"\nDone. Uploaded: {success}  |  Failed: {failed}")


def list_doc_filenames(
    client: lke_client.LkeClient,
    target_id: str,
    page_size: int = 200,
) -> list[str]:
    """List all document filenames in the knowledge base (paginates). Returns list of FileName."""
    filenames: list[str] = []
    page = 1
    while True:
        req = lke_models.ListDocRequest()
        req.BotBizId = target_id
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
    return filenames


def list_docs(client: lke_client.LkeClient, bot_biz_id: str):
    """List documents in the knowledge base."""
    req = lke_models.ListDocRequest()
    req.BotBizId = bot_biz_id
    req.PageNumber = 1
    req.PageSize = 50

    resp = client.ListDoc(req)
    total = resp.Total

    print(f"\nDocuments in knowledge base ({total} total):\n")
    if not resp.List:
        print("  (none)")
        return

    for doc in resp.List:
        status = getattr(doc, "StatusDesc", getattr(doc, "Status", ""))
        name = getattr(doc, "FileName", "unknown")
        doc_id = getattr(doc, "DocBizId", "")
        print(f"  {doc_id}  |  {name:<50}  |  {status}")
    print()


def list_doc_ids(
    client: lke_client.LkeClient,
    target_id: str,
    page_size: int = 200,
) -> list[str]:
    """List all DocBizIds in the knowledge base (paginates)."""
    doc_ids: list[str] = []
    page = 1
    while True:
        req = lke_models.ListDocRequest()
        req.BotBizId = target_id
        req.PageNumber = page
        req.PageSize = page_size
        resp = client.ListDoc(req)
        if not resp.List:
            break
        for doc in resp.List:
            doc_id = getattr(doc, "DocBizId", None)
            if doc_id:
                doc_ids.append(doc_id)
        if len(resp.List) < page_size:
            break
        page += 1
    return doc_ids


def delete_all_docs(
    client: lke_client.LkeClient,
    target_id: str,
    batch_size: int = 50,
) -> None:
    """Delete all documents from the knowledge base. Uses DeleteDoc in batches."""
    doc_ids = list_doc_ids(client, target_id)
    if not doc_ids:
        print("No documents to delete.")
        return
    print(f"Deleting {len(doc_ids)} document(s) from knowledge base ...")
    deleted = 0
    for i in range(0, len(doc_ids), batch_size):
        batch = doc_ids[i : i + batch_size]
        req = lke_models.DeleteDocRequest()
        req.BotBizId = target_id
        req.DocBizIds = batch
        try:
            client.DeleteDoc(req)
            deleted += len(batch)
            print(f"  Deleted batch {1 + i // batch_size}: {len(batch)} doc(s) (total {deleted})")
        except TencentCloudSDKException as exc:
            print(f"  [ERROR] {exc}")
        if i + batch_size < len(doc_ids):
            time.sleep(0.3)
    print(f"Done. Deleted {deleted} document(s).\n")


# ------------------------------------------------------------------
# CLI
# ------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Tencent Cloud ADP Knowledge Base Manager",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_upload = sub.add_parser("upload", help="Upload a single file")
    p_upload.add_argument("file", type=Path, help="Path to the file")
    p_upload.add_argument(
        "--knowledge-biz-id", type=str, default=None,
        help="Shared knowledge base ID (use instead of app BotBizId).",
    )

    p_upload_dir = sub.add_parser("upload-dir", help="Upload all files in a directory")
    p_upload_dir.add_argument("directory", type=Path, help="Directory containing files")
    p_upload_dir.add_argument(
        "--delay", type=float, default=0.5,
        help="Seconds between uploads (default: 0.5)",
    )
    p_upload_dir.add_argument(
        "--max-files", type=int, default=None,
        help="Max number of files to upload (default: all). E.g. 500 for a subset.",
    )
    p_upload_dir.add_argument(
        "--knowledge-biz-id", type=str, default=None,
        help="Shared knowledge base ID (use instead of app BotBizId). From ADP shareCenter URL knowledge_biz_id=...",
    )

    p_list = sub.add_parser("list-docs", help="List documents in the knowledge base")
    p_list.add_argument(
        "--knowledge-biz-id", type=str, default=None,
        help="Shared knowledge base ID (list docs in this KB instead of app).",
    )
    p_delete_all = sub.add_parser("delete-all-docs", help="Delete all documents from the knowledge base")
    p_delete_all.add_argument(
        "--knowledge-biz-id", type=str, default=None,
        help="Shared knowledge base ID (required for shared KB).",
    )
    sub.add_parser("list-apps", help="List applications under the account")

    p_create = sub.add_parser("create-app", help="Create a new agent/application in ADP")
    p_create.add_argument("name", help="Application name")
    p_create.add_argument("--desc", default="", help="Application description")
    p_create.add_argument("--avatar", default="", help="Avatar URL for the application")
    p_create.add_argument(
        "--app-type", default="knowledge_qa",
        help="Application type (default: knowledge_qa)",
    )

    return parser


def main():
    _load_dotenv()

    secret_id = _env("TENCENT_SECRET_ID", required=True)
    secret_key = _env("TENCENT_SECRET_KEY", required=True)
    region = _env("ADP_REGION", default=DEFAULT_REGION)
    bot_biz_id = _env("ADP_BOT_BIZ_ID")
    app_key = _env("ADP_APP_KEY")

    parser = build_parser()
    args = parser.parse_args()

    client = _build_lke_client(secret_id, secret_key, region)

    if args.command == "list-apps":
        list_apps(client)
        return

    if args.command == "create-app":
        create_app(client, args.name, args.desc, args.avatar, args.app_type)
        return

    # For upload, upload-dir, list-docs, or delete-all-docs with --knowledge-biz-id, use that as target (shared KB)
    use_kb_id = getattr(args, "knowledge_biz_id", None)
    if use_kb_id and args.command in ("upload", "upload-dir", "list-docs", "delete-all-docs"):
        target_id = use_kb_id
        print(f"Using shared knowledge base KnowledgeBizId: {target_id}")
    else:
        if not bot_biz_id:
            if app_key:
                bot_biz_id = resolve_bot_biz_id(client, app_key)
            else:
                sys.exit(
                    "ERROR: set ADP_BOT_BIZ_ID or ADP_APP_KEY, or use --knowledge-biz-id for shared KB."
                )
        target_id = bot_biz_id

    if args.command == "delete-all-docs":
        if not use_kb_id:
            sys.exit("ERROR: delete-all-docs requires --knowledge-biz-id (shared KB).")
        delete_all_docs(client, target_id)

    elif args.command == "upload":
        if not args.file.exists():
            sys.exit(f"ERROR: file not found: {args.file}")
        upload_file(client, target_id, args.file)

    elif args.command == "upload-dir":
        if not args.directory.is_dir():
            sys.exit(f"ERROR: directory not found: {args.directory}")
        upload_directory(
            client,
            target_id,
            args.directory,
            args.delay,
            max_files=getattr(args, "max_files", None),
        )

    elif args.command == "list-docs":
        list_docs(client, target_id)


if __name__ == "__main__":
    main()
