"""
Categorize documents already uploaded to the ADP knowledge base.

Creates categories and assigns each document to the appropriate one
based on filename pattern matching.

Usage:
    python adp_categorize.py
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from tencentcloud.common import credential
from tencentcloud.common.profile.client_profile import ClientProfile
from tencentcloud.common.profile.http_profile import HttpProfile
from tencentcloud.lke.v20231130 import lke_client, models as lke_models


CATEGORIES = {
    "Retururi": [
        "retur_gratuit",
        "retur_in_showroom",
        "retur_la_easybox",
        "retur_la_un_oficiu",
        "retur_prin_curier",
        "cum_nregistrezi_un_retur",
        "cum_verifici_statusul_returului",
        "banii_napoi",
        "c_nd_prime_ti_banii",
        "nu_i_place_se_rezolv_magic",
        "vrei_s_dai_napoi",
        "vrei_s_returnezi",
        "ce_faci_dac_nu_e_ti_contactat_de_curier",
        "ce_faci_dac_returul_t_u",
        "condi_ii_generale_de_verificat",
    ],
    "Livrare": [
        "livrarea_prin_curier",
        "ridicarea_comenzilor",
        "deschiderea_coletului",
        "ce_faci_dac_nu_ai_ridicat_comanda",
        "ce_faci_dac_sertarul_easybox",
        "vrei_s_tii_ce_taxe_de_livrare",
    ],
    "Genius": [
        "ce_este_genius",
        "regulament_genius",
    ],
    "Garantie & Service": [
        "garan_ia_plus",
        "cum_po_i_nregistra_o_fi_service",
        "cum_beneficiez_de_service_pick_up",
    ],
    "Marketplace": [
        "ce_trebuie_s_tii_despre_comenzile_pe_tcshop_marketplace",
    ],
    "Produse & Resigilate": [
        "resigilate_de_la_tcshop",
    ],
    "General": [
        "contact",
        "termene_si_conditii",
    ],
}


def _load_dotenv():
    repo_root = Path(__file__).resolve().parent.parent.parent
    env_path = repo_root / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def build_client():
    secret_id = os.environ.get("TENCENT_SECRET_ID")
    secret_key = os.environ.get("TENCENT_SECRET_KEY")
    region = os.environ.get("ADP_REGION", "ap-jakarta")
    if not secret_id or not secret_key:
        sys.exit("ERROR: TENCENT_SECRET_ID and TENCENT_SECRET_KEY must be set.")
    cred = credential.Credential(secret_id, secret_key)
    hp = HttpProfile()
    hp.endpoint = "lke.tencentcloudapi.com"
    cp = ClientProfile()
    cp.httpProfile = hp
    return lke_client.LkeClient(cred, region, cp)


def list_all_docs(client, bot_biz_id):
    docs = []
    page = 1
    while True:
        req = lke_models.ListDocRequest()
        req.BotBizId = bot_biz_id
        req.PageNumber = page
        req.PageSize = 100
        resp = client.ListDoc(req)
        if resp.List:
            docs.extend(resp.List)
        if len(docs) >= int(resp.Total):
            break
        page += 1
    return docs


def create_category(client, bot_biz_id, name, parent_biz_id=""):
    req = lke_models.CreateDocCateRequest()
    req.BotBizId = bot_biz_id
    req.Name = name
    req.ParentBizId = parent_biz_id
    resp = client.CreateDocCate(req)
    print(f"  Created category '{name}' -> CateBizId: {resp.CateBizId}")
    return resp.CateBizId


def assign_docs_to_category(client, bot_biz_id, cate_biz_id, doc_biz_ids):
    if not doc_biz_ids:
        return
    req = lke_models.GroupDocRequest()
    req.BotBizId = bot_biz_id
    req.CateBizId = cate_biz_id
    req.BizIds = doc_biz_ids
    client.GroupDoc(req)


def match_category(filename):
    name_lower = filename.lower()
    for category, patterns in CATEGORIES.items():
        for pattern in patterns:
            if name_lower.startswith(pattern):
                return category
    return "General"


def main():
    _load_dotenv()

    bot_biz_id = os.environ.get("ADP_BOT_BIZ_ID")
    if not bot_biz_id:
        sys.exit("ERROR: ADP_BOT_BIZ_ID must be set.")

    client = build_client()

    print("Fetching documents from knowledge base...")
    docs = list_all_docs(client, bot_biz_id)
    print(f"Found {len(docs)} documents.\n")

    if not docs:
        print("No documents to categorize.")
        return

    doc_by_category: dict[str, list[str]] = {}
    for doc in docs:
        cat = match_category(doc.FileName)
        doc_by_category.setdefault(cat, []).append(doc.DocBizId)

    print("Category assignments:")
    for cat in sorted(doc_by_category):
        print(f"  {cat}: {len(doc_by_category[cat])} docs")
    print()

    print("Creating categories in ADP...")
    cate_ids: dict[str, str] = {}
    for cat_name in sorted(doc_by_category):
        cate_ids[cat_name] = create_category(client, bot_biz_id, cat_name)
    print()

    print("Assigning documents to categories...")
    for cat_name, doc_ids in doc_by_category.items():
        print(f"  {cat_name}: assigning {len(doc_ids)} docs...")
        assign_docs_to_category(client, bot_biz_id, cate_ids[cat_name], doc_ids)
    print()

    print("Done! All documents categorized.")


if __name__ == "__main__":
    main()
