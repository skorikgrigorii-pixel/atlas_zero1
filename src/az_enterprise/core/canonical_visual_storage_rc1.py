from __future__ import annotations

from pathlib import Path
from dataclasses import dataclass
from typing import Iterable
import hashlib
import json
import re


RENDER_MEDIA_TYPES = {
    "PHOTO",
    "VIDEO",
    "INFOGRAPHICS",
}

NON_RENDER_MEDIA_TYPES = {
    "REFERENCES",
}

TOP_LEVEL_DIRS = (
    "APPROVED",
    "REVIEW",
    "QUARANTINE",
    "TEMP",
)

ENTITY_DIRS = (
    "PHOTO",
    "VIDEO",
    "INFOGRAPHICS",
    "REFERENCES",
    "MANIFEST",
)


@dataclass(frozen=True)
class CanonicalVisualAssetRC1:
    asset_id: str
    sha256: str
    project_id: str
    entity: str
    media_type: str
    physical_path: str
    origin: str
    human_approved: bool
    production_eligible: bool
    render_eligible: bool
    semantic_labels: tuple[str, ...]
    source: str | None = None
    source_url: str | None = None
    license: str | None = None
    duration_sec: float | None = None
    restrictions: tuple[str, ...] = ()


class CanonicalVisualStorageRC1:

    POLICY_NAME = "CANONICAL_VISUAL_ASSET_STORAGE_RC1"

    def __init__(self, project_root: str | Path):
        self.project_root = Path(project_root).resolve()
        self.visual_root = self.project_root / "02_Visuals"
        self.approved_root = self.visual_root / "APPROVED"
        self.review_root = self.visual_root / "REVIEW"
        self.quarantine_root = self.visual_root / "QUARANTINE"
        self.temp_root = self.visual_root / "TEMP"

    @staticmethod
    def sha256(path: str | Path) -> str:
        path = Path(path)

        h = hashlib.sha256()

        with path.open("rb") as f:
            while True:
                block = f.read(1024 * 1024)

                if not block:
                    break

                h.update(block)

        return h.hexdigest()

    @staticmethod
    def safe_entity_name(entity: str) -> str:

        entity = str(entity).strip()

        if not entity:
            raise ValueError("Entity cannot be empty")

        entity = re.sub(r'[<>:"/\\|?*]+', "_", entity)
        entity = re.sub(r"\s+", " ", entity).strip()

        return entity

    def ensure_base_structure(self, create: bool = False):

        paths = [
            self.approved_root,
            self.review_root,
            self.quarantine_root,
            self.temp_root,
        ]

        if create:
            for p in paths:
                p.mkdir(parents=True, exist_ok=True)

        return paths

    def entity_root(self, entity: str) -> Path:

        entity = self.safe_entity_name(entity)

        return self.approved_root / entity

    def ensure_entity_structure(
        self,
        entity: str,
        create: bool = False
    ):

        root = self.entity_root(entity)

        paths = {
            name: root / name
            for name in ENTITY_DIRS
        }

        if create:
            for p in paths.values():
                p.mkdir(parents=True, exist_ok=True)

        return paths

    def canonical_path(
        self,
        entity: str,
        media_type: str,
        filename: str,
    ) -> Path:

        media_type = media_type.upper()

        if media_type not in ENTITY_DIRS:
            raise ValueError(
                f"Unsupported media type: {media_type}"
            )

        dirs = self.ensure_entity_structure(
            entity,
            create=False
        )

        return dirs[media_type] / Path(filename).name

    @staticmethod
    def is_render_candidate(asset: dict) -> bool:
        """
        Canonical runtime production authority.

        APPROVED manifest membership establishes editorial/human
        approval. Runtime eligibility is then fail-closed on:
        - renderable media role;
        - production_eligible;
        - render_eligible;
        - valid SHA256 identity;
        - acceptable rights status.

        Semantic labels are assignment metadata and are not a
        storage-level eligibility requirement.
        """
        media_type = str(
            asset.get("media_type", "")
        ).upper()

        if media_type not in RENDER_MEDIA_TYPES:
            return False

        if not bool(
            asset.get("production_eligible")
        ):
            return False

        if not bool(
            asset.get("render_eligible")
        ):
            return False

        sha = str(
            asset.get("sha256") or ""
        ).strip().lower()

        if (
            len(sha) != 64
            or any(
                ch not in "0123456789abcdef"
                for ch in sha
            )
        ):
            return False

        rights_status = str(
            asset.get("rights_status") or ""
        ).strip().upper()

        license_value = str(
            asset.get("license") or ""
        ).strip().upper()

        origin = str(
            asset.get("origin") or ""
        ).strip().upper()

        rights_allowed = (
            rights_status in {
                "PROJECT_OWNED",
            "LEGACY_PRODUCTION_APPROVED",
                "VERIFIED",
                "LICENSED",
                "PUBLIC_DOMAIN",
                "CC0",
                "CC_BY",
                "CC_BY_SA",
            }
            or license_value in {
                "PROJECT_OWNED",
            "LEGACY_PRODUCTION_APPROVED",
                "PUBLIC_DOMAIN",
                "CC0",
                "CC BY 2.0",
                "CC BY 3.0",
                "CC BY 4.0",
                "CC BY-SA 2.0",
                "CC BY-SA 3.0",
                "CC BY-SA 4.0",
            }
            or (
                origin in {
                    "GENERATED",
                    "PROJECT_CREATED",
                }
                and rights_status not in {
                    "",
                    "UNKNOWN",
                    "UNVERIFIED",
                    "PENDING",
                    "RIGHTS_PENDING",
                }
            )
        )

        if not rights_allowed:
            return False

        return True

    @staticmethod
    def validate_manifest_record(asset: dict):

        required = (
            "asset_id",
            "sha256",
            "project_id",
            "entity",
            "media_type",
            "physical_path",
            "origin",
            "human_approved",
            "production_eligible",
            "render_eligible",
            "semantic_labels",
            "source",
            "source_url",
            "license",
            "duration_sec",
            "restrictions",
        )

        missing = [
            key
            for key in required
            if key not in asset
        ]

        if missing:
            raise ValueError(
                f"Missing manifest fields: {missing}"
            )

        media_type = str(
            asset["media_type"]
        ).upper()

        if media_type == "REFERENCES":
            if asset["render_eligible"]:
                raise ValueError(
                    "REFERENCE cannot be render eligible"
                )

        return True

    @staticmethod
    def normalize_manifest_record(
        raw: dict,
        *,
        project_id: str = "",
        entity: str = "",
    ) -> dict:
        """
        Normalize persisted canonical migration manifests into the
        runtime canonical asset contract.

        Persisted migration fields remain authoritative. Missing
        approval/semantic metadata is never invented.
        """
        record = dict(raw)

        role = str(
            record.get("role")
            or record.get("media_type")
            or ""
        ).strip().upper()

        record["media_type"] = role

        record["project_id"] = str(
            record.get("project_id")
            or project_id
            or ""
        ).strip()

        record["entity"] = str(
            record.get("entity")
            or entity
            or ""
        ).strip()

        record["physical_path"] = str(
            record.get("physical_path")
            or record.get("canonical_path")
            or ""
        ).strip()

        # Persistent canonical SHA is the physical asset identity.
        record["asset_id"] = str(
            record.get("asset_id")
            or record.get("sha256")
            or ""
        ).strip()

        # Do not infer human approval merely from APPROVED directory
        # membership. Explicit recovery/migration evidence may prove it.
        if "human_approved" not in record:
            decision = str(
                record.get("decision") or ""
            ).strip().upper()

            recovered = bool(
                record.get("approval_recovered")
            )

            record["human_approved"] = bool(
                recovered
                or decision in {
                    "APPROVED",
                    "APPROVE",
                    "PROPOSE_APPROVED",
                }
            )

        if "production_eligible" not in record:
            record["production_eligible"] = False

        if "render_eligible" not in record:
            record["render_eligible"] = False

        labels = record.get("semantic_labels")

        if isinstance(labels, str):
            labels = [
                item.strip()
                for item in labels.split(",")
                if item.strip()
            ]

        if not isinstance(labels, (list, tuple)):
            labels = []

        record["semantic_labels"] = tuple(labels)

        restrictions = record.get("restrictions")

        if isinstance(restrictions, str):
            restrictions = [
                restrictions
            ] if restrictions.strip() else []

        if not isinstance(
            restrictions,
            (list, tuple),
        ):
            restrictions = []

        record["restrictions"] = tuple(
            restrictions
        )

        record.setdefault("origin", "")
        record.setdefault("source", None)
        record.setdefault("source_url", None)
        record.setdefault("license", None)
        record.setdefault("duration_sec", None)

        return record

    def load_approved_assets(self) -> list[dict]:
        """
        Load only live canonical entity manifests:
        APPROVED/<ENTITY>/MANIFEST/assets.json

        Backup manifests are intentionally ignored.
        """
        records = []

        if not self.approved_root.is_dir():
            return records

        for manifest_path in sorted(
            self.approved_root.glob(
                "*/MANIFEST/assets.json"
            )
        ):
            try:
                payload = json.loads(
                    manifest_path.read_text(
                        encoding="utf-8"
                    )
                )
            except Exception:
                continue

            assets = payload.get("assets")

            if not isinstance(assets, list):
                continue

            project_id = str(
                payload.get("project_id") or ""
            ).strip()

            entity = str(
                payload.get("entity") or ""
            ).strip()

            for raw in assets:
                if not isinstance(raw, dict):
                    continue

                record = self.normalize_manifest_record(
                    raw,
                    project_id=project_id,
                    entity=entity,
                )

                try:
                    self.validate_manifest_record(
                        record
                    )
                except Exception:
                    continue

                record["_manifest_path"] = str(
                    manifest_path.resolve()
                )

                records.append(record)

        return records

    def resolve_by_sha256(
        self,
        sha256_value: str,
    ) -> dict | None:

        wanted = str(
            sha256_value or ""
        ).strip().lower()

        if len(wanted) != 64:
            return None

        matches = [
            record
            for record in self.load_approved_assets()
            if str(
                record.get("sha256") or ""
            ).strip().lower() == wanted
        ]

        if len(matches) != 1:
            return None

        record = dict(matches[0])

        physical_path = Path(
            str(
                record.get("physical_path")
                or ""
            )
        )

        if not physical_path.is_absolute():
            physical_path = (
                self.project_root
                / physical_path
            ).resolve()
        else:
            physical_path = (
                physical_path.resolve()
            )

        try:
            physical_path.relative_to(
                self.approved_root.resolve()
            )
        except ValueError:
            return None

        if not physical_path.is_file():
            return None

        try:
            actual_sha = self.sha256(
                physical_path
            ).lower()
        except Exception:
            return None

        if actual_sha != wanted:
            return None

        record["physical_path"] = str(
            physical_path
        )

        return record

    def resolve_render_candidate(
        self,
        sha256_value: str,
    ) -> dict | None:

        record = self.resolve_by_sha256(
            sha256_value
        )

        if record is None:
            return None

        if not self.is_render_candidate(
            record
        ):
            return None

        media_type = str(
            record.get("media_type") or ""
        ).upper()

        expected_root = (
            self.entity_root(
                str(record.get("entity") or "")
            )
            / media_type
        ).resolve()

        physical_path = Path(
            record["physical_path"]
        ).resolve()

        try:
            physical_path.relative_to(
                expected_root
            )
        except ValueError:
            return None

        return record

    def write_entity_manifest(
        self,
        entity: str,
        records: Iterable[dict],
        create_dirs: bool = False,
    ) -> Path:

        dirs = self.ensure_entity_structure(
            entity,
            create=create_dirs
        )

        records = list(records)

        for record in records:
            self.validate_manifest_record(record)

        output = (
            dirs["MANIFEST"]
            / "assets.json"
        )

        if create_dirs:
            output.parent.mkdir(
                parents=True,
                exist_ok=True
            )

        payload = {
            "schema":
                "ATLAS_ZERO_CANONICAL_ENTITY_MANIFEST_RC1",
            "entity":
                self.safe_entity_name(entity),
            "assets":
                records,
        }

        output.write_text(
            json.dumps(
                payload,
                ensure_ascii=False,
                indent=2
            ),
            encoding="utf-8"
        )

        return output
