# TCShop help content (HTML)

**You populate this folder** with the HTML files you want in the TCShop knowledge base. The repo does not ship with any content here.

Add your help pages (e.g. returns, payments, delivery, FAQ) as HTML files, then upload to ADP from the repo root:

```bash
python operations/knowledgebase/adp_knowledgebase.py upload-dir operations/knowledgebase/tcshop_html
```

Use the TCShop support application’s knowledge base (or shared KB) when uploading.
