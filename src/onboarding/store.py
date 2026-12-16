"""Where cases live between steps.

`JsonFileStore` is for the CLI and tests. `CosmosStore` is the Azure option: Entra ID authentication through
DefaultAzureCredential (the account has local key auth disabled), one document per case, partitioned by case id.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Protocol

from .workflow import HUMAN_STAGES, Case


class CaseStore(Protocol):
    def save(self, case: Case) -> None: ...
    def load(self, case_id: str) -> Case: ...
    def pending(self) -> list[Case]: ...


class JsonFileStore:
    def __init__(self, folder: str | Path = ".cases"):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def _path(self, case_id: str) -> Path:
        if not case_id.replace("-", "").isalnum():
            raise ValueError("invalid case id")
        return self.folder / f"{case_id}.json"

    def save(self, case: Case) -> None:
        self._path(case.id).write_text(json.dumps(case.to_dict(), indent=2), encoding="utf-8")

    def load(self, case_id: str) -> Case:
        return Case.from_dict(json.loads(self._path(case_id).read_text(encoding="utf-8")))

    def pending(self) -> list[Case]:
        cases = [Case.from_dict(json.loads(p.read_text(encoding="utf-8"))) for p in sorted(self.folder.glob("case-*.json"))]
        return [c for c in cases if c.stage not in HUMAN_STAGES]


class CosmosStore:
    def __init__(self, endpoint: str | None = None, database: str = "onboarding", container: str = "cases"):
        from azure.cosmos import CosmosClient  # noqa: PLC0415 - optional dependency
        from azure.identity import DefaultAzureCredential  # noqa: PLC0415

        client = CosmosClient(endpoint or os.environ["COSMOS_ENDPOINT"], credential=DefaultAzureCredential())
        self._container = client.get_database_client(database).get_container_client(container)

    def save(self, case: Case) -> None:
        self._container.upsert_item(case.to_dict())

    def load(self, case_id: str) -> Case:
        return Case.from_dict(self._container.read_item(item=case_id, partition_key=case_id))

    def pending(self) -> list[Case]:
        query = "SELECT * FROM c WHERE NOT ARRAY_CONTAINS(@human, c.stage)"
        items = self._container.query_items(query, parameters=[{"name": "@human", "value": sorted(HUMAN_STAGES)}], enable_cross_partition_query=True)
        return [Case.from_dict(i) for i in items]
