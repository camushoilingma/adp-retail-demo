#!/usr/bin/env python3
"""
Download the Brazilian E-Commerce dataset from Kaggle (olistbr/brazilian-ecommerce)
and upload the CSVs to Google Cloud Storage and/or BigQuery.

BigQuery: creates a new dataset if it does not exist, then one table per CSV file.

Prerequisites:
  - Kaggle API: pip install kaggle
    Then create ~/.kaggle/kaggle.json with {"username":"YOUR_USER","key":"YOUR_KEY"}
    Or set KAGGLE_USERNAME and KAGGLE_KEY.
  - GCP: pip install google-cloud-storage google-cloud-bigquery
    Authenticate: gcloud auth application-default login
    Or set GOOGLE_APPLICATION_CREDENTIALS to a service account JSON.

Usage:
  # Download only (to ./data/brazilian-ecommerce)
  python kaggle_to_gcp.py --download-only

  # Download and upload to a GCS bucket
  python kaggle_to_gcp.py --bucket YOUR_BUCKET [--gcs-prefix olist/]

  # Download and load into BigQuery only (creates dataset + one table per CSV)
  python kaggle_to_gcp.py --bigquery-dataset YOUR_DATASET

  # Download, upload to GCS, and load into BigQuery
  python kaggle_to_gcp.py --bucket YOUR_BUCKET --bigquery-dataset YOUR_DATASET
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Kaggle dataset identifier (owner/dataset-slug)
KAGGLE_DATASET = "olistbr/brazilian-ecommerce"
DEFAULT_DOWNLOAD_DIR = Path(__file__).resolve().parent / "brazilian-ecommerce"


def download_from_kaggle(dest_dir: Path, force: bool = False) -> list[Path]:
    """Download and unzip the dataset from Kaggle. Returns list of CSV paths."""
    try:
        from kaggle.api.kaggle_api_extended import KaggleApi
    except ImportError:
        print("Install Kaggle API: pip install kaggle", file=sys.stderr)
        sys.exit(1)

    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    api = KaggleApi()
    api.authenticate()
    api.dataset_download_files(KAGGLE_DATASET, path=str(dest_dir), unzip=True, force=force)
    # Files are extracted into dest_dir; sometimes they're in a subfolder with the dataset name
    csvs = list(dest_dir.rglob("*.csv"))
    if not csvs:
        # Zip might extract into a subdir like brazilian-ecommerce/
        sub = dest_dir / "brazilian-ecommerce"
        if sub.exists():
            csvs = list(sub.rglob("*.csv"))
    return csvs


def upload_to_gcs(csv_paths: list[Path], bucket_name: str, prefix: str = "") -> list[str]:
    """Upload CSV files to a GCS bucket. Returns list of gs:// URIs."""
    try:
        from google.cloud import storage
    except ImportError:
        print("Install GCS client: pip install google-cloud-storage", file=sys.stderr)
        sys.exit(1)

    client = storage.Client()
    bucket = client.bucket(bucket_name)
    uris = []
    for path in csv_paths:
        blob_name = f"{prefix}{path.name}".strip("/")
        blob = bucket.blob(blob_name)
        blob.upload_from_filename(str(path), content_type="text/csv")
        uris.append(f"gs://{bucket_name}/{blob_name}")
        print(f"Uploaded {path.name} -> gs://{bucket_name}/{blob_name}")
    return uris


def ensure_bigquery_dataset(
    client: "bigquery.Client", dataset_id: str, location: str = "US"
) -> None:
    """Create the BigQuery dataset if it does not exist."""
    from google.cloud import bigquery

    dataset_ref = bigquery.Dataset(f"{client.project}.{dataset_id}")
    dataset_ref.location = location
    try:
        client.get_dataset(dataset_ref)
        print(f"BigQuery dataset {dataset_id} already exists.")
    except Exception:
        client.create_dataset(dataset_ref)
        print(f"Created BigQuery dataset {client.project}.{dataset_id} in {location}.")


def load_csvs_into_bigquery(
    dataset_id: str,
    csv_paths: list[Path] | None = None,
    bucket_name: str | None = None,
    gcs_prefix: str = "",
    project: str | None = None,
    location: str = "US",
) -> None:
    """
    Create the dataset if needed, then create one BigQuery table per CSV.
    Data can be loaded from local files (csv_paths) or from GCS (bucket_name + gcs_prefix).
    """
    try:
        from google.cloud import bigquery
    except ImportError:
        print("Install BigQuery client: pip install google-cloud-bigquery", file=sys.stderr)
        sys.exit(1)

    client = bigquery.Client(project=project)
    dataset_ref = f"{client.project}.{dataset_id}"

    ensure_bigquery_dataset(client, dataset_id, location)

    job_config = bigquery.LoadJobConfig(
        source_format=bigquery.SourceFormat.CSV,
        skip_leading_rows=1,
        autodetect=True,
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,
    )

    if csv_paths:
        # Load from local CSV files
        for path in csv_paths:
            table_id = path.stem.replace("-", "_")
            with open(path, "rb") as f:
                load_job = client.load_table_from_file(
                    f, f"{dataset_ref}.{table_id}", job_config=job_config
                )
            load_job.result()
            print(f"Loaded {path.name} -> {dataset_ref}.{table_id}")
        return

    if not bucket_name:
        print("Provide either csv_paths or bucket_name for BigQuery load.", file=sys.stderr)
        sys.exit(1)

    # Load from GCS
    from google.cloud import storage
    gcs = storage.Client(project=project)
    bucket = gcs.bucket(bucket_name)
    prefix = (gcs_prefix or "").rstrip("/")
    blobs = list(bucket.list_blobs(prefix=prefix)) if prefix else list(bucket.list_blobs())
    csv_blobs = [b for b in blobs if b.name.endswith(".csv")]

    for blob in csv_blobs:
        table_id = blob.name.split("/")[-1].replace(".csv", "").replace("-", "_")
        uri = f"gs://{bucket_name}/{blob.name}"
        load_job = client.load_table_from_uri(
            uri, f"{dataset_ref}.{table_id}", job_config=job_config
        )
        load_job.result()
        print(f"Loaded {uri} -> {dataset_ref}.{table_id}")


def main():
    parser = argparse.ArgumentParser(description="Download Kaggle Brazilian E-Commerce and upload to GCP")
    parser.add_argument("--download-dir", type=Path, default=DEFAULT_DOWNLOAD_DIR, help="Local directory for downloaded CSVs")
    parser.add_argument("--download-only", action="store_true", help="Only download from Kaggle, do not upload")
    parser.add_argument("--force", action="store_true", help="Force re-download from Kaggle")
    parser.add_argument("--bucket", type=str, help="GCS bucket name for upload")
    parser.add_argument("--gcs-prefix", type=str, default="olist/", help="Prefix inside bucket (e.g. olist/)")
    parser.add_argument("--bigquery-dataset", type=str, help="BigQuery dataset id to load CSVs into")
    parser.add_argument("--bigquery-location", type=str, default="US", help="BigQuery dataset location")
    args = parser.parse_args()

    print(f"Downloading {KAGGLE_DATASET} to {args.download_dir} ...")
    csv_paths = download_from_kaggle(args.download_dir, force=args.force)
    print(f"Downloaded {len(csv_paths)} CSV(s): {[p.name for p in csv_paths]}")

    if args.download_only:
        return

    if args.bucket:
        upload_to_gcs(csv_paths, args.bucket, args.gcs_prefix)

    if args.bigquery_dataset:
        print(f"Creating dataset (if needed) and loading CSVs into BigQuery dataset {args.bigquery_dataset} ...")
        load_csvs_into_bigquery(
            dataset_id=args.bigquery_dataset,
            csv_paths=csv_paths,
            bucket_name=args.bucket if not csv_paths else None,
            gcs_prefix=args.gcs_prefix,
            location=args.bigquery_location,
        )
    elif not args.bucket:
        print("Specify --bucket and/or --bigquery-dataset to upload to GCS and/or BigQuery.", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
