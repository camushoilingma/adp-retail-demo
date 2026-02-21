# Uploading retail images to ADP knowledge base

## Best way to upload

1. **Images (one flat folder)**  
   Your images are already in `data/retail_images_flat/` with names **`class_id-product_id.jpg`** (e.g. `1260-4387.jpg`). That **is** the mapping: the filename encodes class and product.

2. **Upload images to ADP**
   ```bash
   cd /path/to/tcshop-demo
   python operations/knowledgebase/adp_knowledgebase.py upload-dir ./data/retail_images_flat --delay 0.5
   ```
   For a **shared knowledge base** (KnowledgeBizId from ADP shareCenter):
   ```bash
   python operations/knowledgebase/adp_knowledgebase.py upload-dir ./data/retail_images_flat \
     --knowledge-biz-id YOUR_KNOWLEDGE_BIZ_ID --delay 0.5
   ```
   To test with a subset first (e.g. 500 files):
   ```bash
   python operations/knowledgebase/adp_knowledgebase.py upload-dir ./data/retail_images_flat --max-files 500
   ```

3. **Upload the mapping table (optional)**  
   Upload the xlsx so it lives in the same knowledge base and can be retrieved by RAG (e.g. “how many products in class 1260?”):
   ```bash
   python operations/knowledgebase/adp_knowledgebase.py upload ./data/retail_images_mapping.xlsx
   ```

## Can ADP “make” the mapping?

- **From the image alone:** Yes, by convention. ADP stores the **FileName** (e.g. `1260-4387.jpg`). When RAG returns a hit, your app gets that filename and can parse **class_id** and **product_id** from it. No separate mapping step inside ADP.
- **From the xlsx:** If you upload `retail_images_mapping.xlsx`, ADP will index it as a document. RAG can then retrieve table rows (e.g. by class_id or product_id). ADP does not automatically “join” the table to the images; your app can use the filename from image hits as the key and look up the same row in the xlsx (or in a local CSV) if you need extra columns (e.g. split).

So in practice:

- **Mapping for images:** Use the filename: `class_id, product_id = filename.replace(".jpg","").split("-")` (or use the first two parts if you have `-train`/`-test` suffix).
- **Full table (optional):** Keep `data/retail_images_mapping.xlsx` (or `.csv`) in your app and use the filename as the key when you need full row metadata; or rely on RAG over the uploaded xlsx for questions about the table itself.

## Summary

| What              | Where                         | Role in ADP |
|-------------------|-------------------------------|-------------|
| Images            | `data/retail_images_flat/`    | Upload with `upload-dir`; filename = `class_id-product_id.jpg` is the mapping. |
| Mapping table     | `data/retail_images_mapping.xlsx` | Optional: upload with `upload` so RAG can answer questions over the table. |
| Your app          | —                             | Parse class_id/product_id from returned image filename; optionally look up row in xlsx/csv by filename. |

No need to put “title = product and class” in a separate field: the **filename is the title** and already carries that information.
