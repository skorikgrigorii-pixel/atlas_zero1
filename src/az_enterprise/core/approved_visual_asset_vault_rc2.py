from __future__ import annotations

from pathlib import Path
from datetime import datetime, timezone
from typing import Any, Optional
import sqlite3
import hashlib
import shutil
import json
import re


class ApprovedVisualAssetVaultRC2:
    """
    ATLAS ZERO ? ApprovedVisualAssetVaultRC2

    System-wide owner of persistent visual approval state.

    Contract:
      * HUMAN_APPROVED is created ONLY by explicit human decision.
      * HUMAN_REJECTED is created ONLY by explicit human decision.
      * Importers/discovery/semantic/assignment modules may not manufacture
        either human state.
      * Approved physical media is copied into the canonical vault.
      * Canonical identity is SHA256.
      * Duplicate SHA256 never creates a second canonical media copy.
      * Original discovery files are never deleted by approval.
      * Approval means production-eligible asset, NOT shot compatibility.
      * Country/entity/fact/visual-intent/rights gates remain downstream.
    """

    SCHEMA = "atlas_zero.approved_visual_asset_vault.rc2"

    APPROVED = "HUMAN_APPROVED"
    REJECTED = "HUMAN_REJECTED"

    def __init__(
        self,
        root_dir: Path,
        registry_db: Optional[Path] = None,
    ) -> None:

        self.root_dir = Path(root_dir).resolve()

        self.vault_root = (
            self.root_dir /
            "workspace" /
            "approved_visual_assets"
        )

        self.real_root = self.vault_root / "real"
        self.generated_root = self.vault_root / "generated"
        self.graphics_root = self.vault_root / "graphics"

        self.registry_db = (
            Path(registry_db).resolve()
            if registry_db
            else self.vault_root /
            "approved_visual_assets_rc2.sqlite3"
        )

        for p in (
            self.vault_root,
            self.real_root,
            self.generated_root,
            self.graphics_root,
        ):
            p.mkdir(parents=True, exist_ok=True)

        self._init_registry()

    @staticmethod
    def _utc_now() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _sha256(path: Path) -> str:
        h = hashlib.sha256()

        with path.open("rb") as f:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                h.update(chunk)

        return h.hexdigest()

    @staticmethod
    def _safe_component(value: str) -> str:
        value = str(value or "").strip()

        value = re.sub(
            r'[<>:"/\\|?*\x00-\x1f]',
            "_",
            value,
        )

        value = re.sub(
            r"\s+",
            "_",
            value,
        )

        value = value.strip(" ._")

        return value or "UNKNOWN"

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.registry_db)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_registry(self) -> None:
        conn = self._connect()

        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS visual_asset_registry (
                sha256 TEXT PRIMARY KEY,
                approval_state TEXT NOT NULL,
                canonical_path TEXT,
                media_type TEXT,
                asset_kind TEXT NOT NULL,
                country TEXT,
                city TEXT,
                visual_roles_json TEXT NOT NULL DEFAULT '[]',
                rights_status TEXT,
                rights_source TEXT,
                project_id TEXT,
                source_asset_id TEXT,
                original_path TEXT,
                original_filename TEXT,
                human_approved_at TEXT,
                human_rejected_at TEXT,
                decision_source TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS
                idx_visual_asset_registry_state
            ON visual_asset_registry(approval_state);

            CREATE INDEX IF NOT EXISTS
                idx_visual_asset_registry_country
            ON visual_asset_registry(country);

            CREATE TABLE IF NOT EXISTS visual_asset_provenance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sha256 TEXT NOT NULL,
                project_id TEXT,
                source_asset_id TEXT,
                original_path TEXT NOT NULL,
                observed_at TEXT NOT NULL,
                UNIQUE(sha256, original_path)
            );

            CREATE TABLE IF NOT EXISTS visual_asset_decisions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sha256 TEXT NOT NULL,
                project_id TEXT,
                source_asset_id TEXT,
                decision TEXT NOT NULL,
                country TEXT,
                city TEXT,
                original_path TEXT NOT NULL,
                decision_source TEXT NOT NULL,
                decided_at TEXT NOT NULL
            );
            """
        )

        conn.commit()
        conn.close()

    def get_state_by_sha256(
        self,
        sha256: str,
    ) -> Optional[dict]:

        conn = self._connect()

        row = conn.execute(
            """
            SELECT *
            FROM visual_asset_registry
            WHERE sha256=?
            """,
            (sha256,),
        ).fetchone()

        conn.close()

        return dict(row) if row else None

    def get_state_for_path(
        self,
        source_path: Path,
    ) -> Optional[dict]:

        source_path = Path(source_path).resolve()

        if not source_path.exists():
            raise FileNotFoundError(source_path)

        return self.get_state_by_sha256(
            self._sha256(source_path)
        )

    def approve(
        self,
        *,
        source_path: Path,
        project_id: str,
        source_asset_id: Optional[str],
        asset_kind: str = "real",
        country: Optional[str] = None,
        city: Optional[str] = None,
        media_type: Optional[str] = None,
        visual_roles: Optional[list[str]] = None,
        rights_status: Optional[str] = None,
        rights_source: Optional[str] = None,
        decision_source: str = "EXPLICIT_HUMAN_REVIEW",
    ) -> dict:

        source_path = Path(source_path).resolve()

        if not source_path.exists():
            raise FileNotFoundError(source_path)

        if not source_path.is_file():
            raise RuntimeError(
                f"Not a file: {source_path}"
            )

        sha256 = self._sha256(source_path)
        now = self._utc_now()

        existing = self.get_state_by_sha256(sha256)

        if existing:
            existing_state = str(
                existing.get("approval_state") or ""
            ).upper()

            if existing_state == self.REJECTED:
                raise RuntimeError(
                    "STOP: SHA256 is already HUMAN_REJECTED. "
                    "Explicit reversal operation is required."
                )

        kind = str(asset_kind or "real").lower()

        if kind == "generated":
            base = self.generated_root
        elif kind == "graphic":
            base = self.graphics_root
        else:
            kind = "real"
            base = self.real_root

        country_dir = self._safe_component(
            country or "UNCLASSIFIED"
        )

        destination_dir = base / country_dir
        destination_dir.mkdir(
            parents=True,
            exist_ok=True
        )

        suffix = source_path.suffix.lower()

        canonical_name = (
            sha256[:16] +
            "__" +
            self._safe_component(source_path.stem)[:120] +
            suffix
        )

        canonical_path = (
            destination_dir /
            canonical_name
        )

        if not canonical_path.exists():
            shutil.copy2(
                source_path,
                canonical_path
            )
        else:
            canonical_sha = self._sha256(
                canonical_path
            )

            if canonical_sha != sha256:
                raise RuntimeError(
                    "Canonical vault collision."
                )

        conn = self._connect()

        conn.execute(
            """
            INSERT OR REPLACE INTO visual_asset_registry (
                sha256,
                approval_state,
                canonical_path,
                media_type,
                asset_kind,
                country,
                city,
                visual_roles_json,
                rights_status,
                rights_source,
                project_id,
                source_asset_id,
                original_path,
                original_filename,
                human_approved_at,
                human_rejected_at,
                decision_source,
                created_at,
                updated_at
            )
            VALUES (
                ?,?,?,?,?,?,?,?,?,?,
                ?,?,?,?,?,?,?,?,?
            )
            """,
            (
                sha256,
                self.APPROVED,
                str(canonical_path),
                media_type,
                kind,
                country,
                city,
                json.dumps(
                    visual_roles or [],
                    ensure_ascii=False,
                ),
                rights_status,
                rights_source,
                project_id,
                source_asset_id,
                str(source_path),
                source_path.name,
                now,
                None,
                decision_source,
                existing.get("created_at")
                if existing
                else now,
                now,
            ),
        )

        conn.execute(
            """
            INSERT OR IGNORE INTO visual_asset_provenance (
                sha256,
                project_id,
                source_asset_id,
                original_path,
                observed_at
            )
            VALUES (?,?,?,?,?)
            """,
            (
                sha256,
                project_id,
                source_asset_id,
                str(source_path),
                now,
            ),
        )

        conn.execute(
            """
            INSERT INTO visual_asset_decisions (
                sha256,
                project_id,
                source_asset_id,
                decision,
                country,
                city,
                original_path,
                decision_source,
                decided_at
            )
            VALUES (?,?,?,?,?,?,?,?,?)
            """,
            (
                sha256,
                project_id,
                source_asset_id,
                self.APPROVED,
                country,
                city,
                str(source_path),
                decision_source,
                now,
            ),
        )

        conn.commit()
        conn.close()

        return {
            "sha256": sha256,
            "approval_state": self.APPROVED,
            "canonical_path": str(canonical_path),
            "original_path": str(source_path),
        }

    def reject(
        self,
        *,
        source_path: Path,
        project_id: str,
        source_asset_id: Optional[str],
        country: Optional[str] = None,
        city: Optional[str] = None,
        media_type: Optional[str] = None,
        decision_source: str = "EXPLICIT_HUMAN_REVIEW",
    ) -> dict:

        source_path = Path(source_path).resolve()

        if not source_path.exists():
            raise FileNotFoundError(source_path)

        sha256 = self._sha256(source_path)
        now = self._utc_now()

        existing = self.get_state_by_sha256(sha256)

        if existing:
            existing_state = str(
                existing.get("approval_state") or ""
            ).upper()

            if existing_state == self.APPROVED:
                raise RuntimeError(
                    "STOP: SHA256 is already HUMAN_APPROVED. "
                    "Explicit reversal operation is required."
                )

        conn = self._connect()

        conn.execute(
            """
            INSERT OR REPLACE INTO visual_asset_registry (
                sha256,
                approval_state,
                canonical_path,
                media_type,
                asset_kind,
                country,
                city,
                visual_roles_json,
                rights_status,
                rights_source,
                project_id,
                source_asset_id,
                original_path,
                original_filename,
                human_approved_at,
                human_rejected_at,
                decision_source,
                created_at,
                updated_at
            )
            VALUES (
                ?,?,?,?,?,?,?,?,?,?,
                ?,?,?,?,?,?,?,?,?
            )
            """,
            (
                sha256,
                self.REJECTED,
                None,
                media_type,
                "real",
                country,
                city,
                "[]",
                None,
                None,
                project_id,
                source_asset_id,
                str(source_path),
                source_path.name,
                None,
                now,
                decision_source,
                existing.get("created_at")
                if existing
                else now,
                now,
            ),
        )

        conn.execute(
            """
            INSERT OR IGNORE INTO visual_asset_provenance (
                sha256,
                project_id,
                source_asset_id,
                original_path,
                observed_at
            )
            VALUES (?,?,?,?,?)
            """,
            (
                sha256,
                project_id,
                source_asset_id,
                str(source_path),
                now,
            ),
        )

        conn.execute(
            """
            INSERT INTO visual_asset_decisions (
                sha256,
                project_id,
                source_asset_id,
                decision,
                country,
                city,
                original_path,
                decision_source,
                decided_at
            )
            VALUES (?,?,?,?,?,?,?,?,?)
            """,
            (
                sha256,
                project_id,
                source_asset_id,
                self.REJECTED,
                country,
                city,
                str(source_path),
                decision_source,
                now,
            ),
        )

        conn.commit()
        conn.close()

        return {
            "sha256": sha256,
            "approval_state": self.REJECTED,
            "canonical_path": None,
            "original_path": str(source_path),
        }
