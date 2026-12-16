"""Contoso supplier policies for grounding: split into clauses and indexed in Azure AI Search.

Each clause becomes one search document carrying its policy id and clause number, so the Risk analyst can cite
exactly what it relied on and the guard can check the citation exists.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

KNOWLEDGE_DIR = Path(__file__).resolve().parents[2] / "knowledge"
INDEX_NAME = "contoso-supplier-policies"


def chunk_policies(folder: Path = KNOWLEDGE_DIR) -> list[dict[str, Any]]:
    docs = []
    for path in sorted(folder.glob("POL-*.md")):
        text = path.read_text(encoding="utf-8")
        meta = dict(re.findall(r"^(\w+):\s*(.+)$", text.split("---")[1], flags=re.MULTILINE))
        body = text.split("---", 2)[2]
        for section in re.split(r"^## ", body, flags=re.MULTILINE)[1:]:
            heading, _, content = section.partition("\n")
            number, _, name = heading.partition(" ")
            clauses = re.findall(r"^(\d+\.\d+) (.+?)(?=^\d+\.\d+ |\Z)", content, flags=re.MULTILINE | re.DOTALL)
            for clause, clause_text in clauses or [(number, content)]:
                docs.append({
                    "id": f"{meta['policy_id']}-{clause}".replace(".", "_"),
                    "policy_id": meta["policy_id"],
                    "clause": clause,
                    "title": f"{meta['policy_id']} {meta['title']}: {number} {name}",
                    "content": " ".join(clause_text.split()),
                })
    return docs


def create_index(endpoint: str, docs: list[dict[str, Any]], index_name: str = INDEX_NAME) -> int:
    """Create or update the index and upload the clauses, with Entra ID auth (the search service has keys disabled)."""
    from azure.identity import DefaultAzureCredential  # noqa: PLC0415 - optional dependency
    from azure.search.documents import SearchClient  # noqa: PLC0415
    from azure.search.documents.indexes import SearchIndexClient  # noqa: PLC0415
    from azure.search.documents.indexes.models import (  # noqa: PLC0415
        SearchableField,
        SearchIndex,
        SemanticConfiguration,
        SemanticField,
        SemanticPrioritizedFields,
        SemanticSearch,
        SimpleField,
    )

    credential = DefaultAzureCredential()
    index = SearchIndex(
        name=index_name,
        fields=[
            SimpleField(name="id", type="Edm.String", key=True),
            SimpleField(name="policy_id", type="Edm.String", filterable=True, facetable=True),
            SimpleField(name="clause", type="Edm.String", filterable=True),
            SearchableField(name="title", type="Edm.String"),
            SearchableField(name="content", type="Edm.String", analyzer_name="en.microsoft"),
        ],
        semantic_search=SemanticSearch(default_configuration_name="default", configurations=[
            SemanticConfiguration(name="default", prioritized_fields=SemanticPrioritizedFields(title_field=SemanticField(field_name="title"), content_fields=[SemanticField(field_name="content")])),
        ]),
    )
    SearchIndexClient(endpoint, credential).create_or_update_index(index)
    results = SearchClient(endpoint, index_name, credential).upload_documents(docs)
    return sum(1 for r in results if r.succeeded)


if __name__ == "__main__":
    import argparse
    import json
    import os

    p = argparse.ArgumentParser(description="Index Contoso policies in Azure AI Search")
    p.add_argument("--dry-run", action="store_true", help="print the clauses, call nothing")
    args = p.parse_args()
    chunks = chunk_policies()
    if args.dry_run:
        print(json.dumps(chunks, indent=2))
    else:
        print(f"indexed {create_index(os.environ['SEARCH_ENDPOINT'], chunks)} of {len(chunks)} clauses")
