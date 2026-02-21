# Brazilian E-Commerce data (Kaggle → GCP)

This folder contains scripts to **download** the [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) from Kaggle and **upload** the CSVs to Google Cloud Platform (GCS and optionally BigQuery).

## 1. Download the CSVs from Kaggle

### Option A: Kaggle API (recommended for automation)

1. **Install the Kaggle CLI/API**
   ```bash
   pip install kaggle
   ```

2. **Get your API credentials**
   - Go to [Kaggle Account](https://www.kaggle.com/settings) → “Create New Token”.
   - This downloads `kaggle.json`. Place it at:
     - **Linux/macOS:** `~/.kaggle/kaggle.json`
     - **Windows:** `C:\Users\<user>\.kaggle\kaggle.json`
   - Or set env vars: `KAGGLE_USERNAME` and `KAGGLE_KEY`.

3. **Download (and optionally unzip) via script**
   ```bash
   cd operations/data
   python kaggle_to_gcp.py --download-only
   ```
   Files are extracted to `operations/data/brazilian-ecommerce/`.

### Option B: Manual download from the Kaggle page

- Open: https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce
- Click **Download** (you must be logged in and have accepted the dataset rules).
- Unzip the archive; you’ll get multiple CSVs (e.g. `olist_orders_dataset.csv`, `olist_customers_dataset.csv`, etc.).

---

## 2. Upload the CSVs to GCP

### 2a. Upload to Google Cloud Storage (GCS)

1. **Install the GCP client and authenticate**
   ```bash
   pip install google-cloud-storage
   gcloud auth application-default login
   ```
   Or use a service account: set `GOOGLE_APPLICATION_CREDENTIALS` to the path of your JSON key.

2. **Create a bucket** (if you don’t have one)
   ```bash
   gcloud storage buckets create gs://YOUR_BUCKET_NAME --location=US
   ```

3. **Run the script to download from Kaggle and upload to GCS**
   ```bash
   python kaggle_to_gcp.py --bucket YOUR_BUCKET_NAME [--gcs-prefix olist/]
   ```
   This downloads the dataset, then uploads each CSV to `gs://YOUR_BUCKET_NAME/olist/<filename>.csv`.

### 2b. Load into BigQuery (new dataset + one table per CSV)

1. **Install BigQuery client**
   ```bash
   pip install google-cloud-bigquery
   ```

2. **Run the script with `--bigquery-dataset`**
   - The script **creates a new BigQuery dataset** if it doesn’t exist.
   - It then creates **one table per CSV file** (e.g. `olist_orders_dataset`, `olist_customers_dataset`), with schema auto-detected.

   **BigQuery only** (no GCS bucket required):
   ```bash
   python kaggle_to_gcp.py --bigquery-dataset YOUR_DATASET_ID [--bigquery-location US]
   ```

   **GCS + BigQuery:**
   ```bash
   python kaggle_to_gcp.py --bucket YOUR_BUCKET_NAME --bigquery-dataset YOUR_DATASET_ID [--gcs-prefix olist/]
   ```

---

## Summary

| Step              | What to do |
|-------------------|------------|
| **Download CSVs** | Kaggle API: `kaggle_to_gcp.py --download-only` — or manual download from the dataset page. |
| **Upload to GCP** | Run `kaggle_to_gcp.py --bucket YOUR_BUCKET` to upload to GCS; add `--bigquery-dataset YOUR_DATASET` to also load into BigQuery. |

Dataset reference: **olistbr/brazilian-ecommerce** on Kaggle (100k orders, 2016–2018, orders, customers, products, reviews, geolocation, etc.).
