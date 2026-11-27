from __future__ import annotations

from pathlib import Path
import hashlib
import json


class PreEditSourceFirewallRC2:

    # SOURCE_FIREWALL_HUMAN_APPROVAL_AUTHORITY_RC2
    def _human_approved_vault_decision(self, value):
        """Resolve final HUMAN_APPROVED Vault authority before stale
        pre-review YELLOW/HARD_DENY SHA classifications.

        This is deliberately narrow and fail-closed:
        - path must physically exist;
        - file SHA256 must match a registry row;
        - registry approval_state must be HUMAN_APPROVED;
        - registry canonical_path must resolve to the same content;
        - canonical path must be inside an approved production Vault root.

        No other approval state is promoted.
        """
        from pathlib import Path
        import sqlite3
        import hashlib

        if value is None:
            return None

        try:
            candidate = Path(str(value)).resolve()
        except Exception:
            return None

        if not candidate.is_file():
            return None

        root = None

        for attr in (
            "root",
            "_root",
            "workspace_root",
            "repo_root",
        ):
            raw = getattr(
                self,
                attr,
                None,
            )

            if raw:
                try:
                    root = Path(raw).resolve()
                    break
                except Exception:
                    pass

        if root is None:
            root = Path(__file__).resolve().parents[3]

        vault_root = (
            root /
            "workspace" /
            "approved_visual_assets"
        ).resolve()

        approved_roots = (
            (
                vault_root /
                "01_APPROVED_PHOTOS"
            ).resolve(),
            (
                vault_root /
                "02_APPROVED_VIDEOS"
            ).resolve(),
            (
                vault_root /
                "03_APPROVED_GRAPHICS"
            ).resolve(),
        )

        try:
            candidate.relative_to(
                vault_root
            )
        except Exception:
            return None

        if not any(
            candidate == approved_root
            or approved_root in candidate.parents
            for approved_root in approved_roots
        ):
            return None

        digest = hashlib.sha256()

        try:
            with candidate.open(
                "rb"
            ) as handle:

                for chunk in iter(
                    lambda: handle.read(
                        1024 * 1024
                    ),
                    b"",
                ):
                    digest.update(
                        chunk
                    )
        except Exception:
            return None

        sha256 = digest.hexdigest().lower()

        registry = (
            vault_root /
            "approved_visual_assets_rc2.sqlite3"
        )

        if not registry.is_file():
            return None

        try:
            conn = sqlite3.connect(
                str(registry)
            )

            conn.row_factory = sqlite3.Row

            row = conn.execute(
                """
                SELECT
                    sha256,
                    approval_state,
                    canonical_path
                FROM visual_asset_registry
                WHERE lower(sha256)=?
                LIMIT 1
                """,
                (sha256,)
            ).fetchone()

            conn.close()

        except Exception:
            return None

        if row is None:
            return None

        if (
            str(
                row["approval_state"]
                or ""
            ).strip().upper()
            !=
            "HUMAN_APPROVED"
        ):
            return None

        try:
            registry_path = Path(
                str(
                    row["canonical_path"]
                    or ""
                )
            ).resolve()
        except Exception:
            return None

        if not registry_path.is_file():
            return None

        try:
            registry_path.relative_to(
                vault_root
            )
        except Exception:
            return None

        if not any(
            registry_path == approved_root
            or approved_root in registry_path.parents
            for approved_root in approved_roots
        ):
            return None

        registry_digest = hashlib.sha256()

        try:
            with registry_path.open(
                "rb"
            ) as handle:

                for chunk in iter(
                    lambda: handle.read(
                        1024 * 1024
                    ),
                    b"",
                ):
                    registry_digest.update(
                        chunk
                    )
        except Exception:
            return None

        if (
            registry_digest.hexdigest().lower()
            !=
            sha256
        ):
            return None

        return {
            "allowed": True,
            "classification": "DIRECT_ALLOW",
            "reason":
                "human_approved_canonical_vault_authority",
            "sha256":
                sha256,
            "canonical_physical_path":
                str(registry_path),
        }

    """
    ATLAS ZERO production source firewall.

    DIRECT_ALLOW:
        Canonical approved vault assets.

    CONDITIONAL:
        Downloaded YELLOW candidates. Presence alone is NOT production
        approval. AssignmentPolicy must additionally pass its normal
        editorial / approval gates.

    HARD_DENY:
        Reference-only, hard-blocked, legacy-dangerous and forbidden paths.

    Unknown physical sources fail closed.
    """

    def __init__(self, root: Path, project_id: str):
        self.root = Path(root).resolve()
        self.project_id = str(project_id)

        project = (
            self.root / "workspace" / "projects" / self.project_id /
            "00_Production" / "pre_edit_source_firewall_rc2"
        )

        self.allow_path = project / "PRE_EDIT_DIRECT_ALLOWLIST_RC2.json"
        self.conditional_path = project / "PRE_EDIT_CONDITIONAL_YELLOW_RC2.json"
        self.deny_path = project / "PRE_EDIT_HARD_DENYLIST_RC2.json"

        self._allow = self._load_sha(self.allow_path)
        self._conditional = self._load_sha(self.conditional_path)

        deny_data = json.loads(
            self.deny_path.read_text(encoding="utf-8")
        )

        self._deny = {
            str(x.get("sha256"))
            for x in deny_data.get("assets", [])
            if x.get("sha256")
        }

        self._forbidden_tokens = tuple(
            str(x).lower()
            for x in deny_data.get("forbidden_path_tokens", [])
        )

        self._sha_cache = {}

    @staticmethod
    def _load_sha(path: Path):
        data = json.loads(path.read_text(encoding="utf-8"))
        return {
            str(x)
            for x in data.get("sha256", [])
            if x
        } or {
            str(x.get("sha256"))
            for x in data.get("assets", [])
            if x.get("sha256")
        }

    def _sha256(self, path: Path):
        key = str(path.resolve())

        if key in self._sha_cache:
            return self._sha_cache[key]

        h = hashlib.sha256()

        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)

        value = h.hexdigest()
        self._sha_cache[key] = value
        return value

    def classify_path(self, value):
        # SOURCE_FIREWALL_HUMAN_APPROVAL_AUTHORITY_RC2_GATE
        _human_authority = self._human_approved_vault_decision(value)
        if _human_authority is not None:
            return _human_authority

        if not value:
            return {
                "allowed": False,
                "classification": "HARD_DENY",
                "reason": "missing_physical_path",
            }

        path = Path(str(value))

        low = str(path).replace("\\", "/").lower()

        if any(token in low for token in self._forbidden_tokens):
            return {
                "allowed": False,
                "classification": "HARD_DENY",
                "reason": "forbidden_path_pattern",
            }

        if not path.exists() or not path.is_file():
            return {
                "allowed": False,
                "classification": "HARD_DENY",
                "reason": "physical_file_missing",
            }

        digest = self._sha256(path)

        # Canonical human approval has highest positive authority.
        if digest in self._allow:
            return {
                "allowed": True,
                "classification": "DIRECT_ALLOW",
                "reason": "canonical_approved_sha",
                "sha256": digest,
            }

        if digest in self._deny:
            return {
                "allowed": False,
                "classification": "HARD_DENY",
                "reason": "hard_deny_sha",
                "sha256": digest,
            }

        if digest in self._conditional:
            return {
                "allowed": True,
                "classification": "CONDITIONAL",
                "reason": "yellow_requires_normal_assignment_gates",
                "sha256": digest,
            }

        return {
            "allowed": False,
            "classification": "HARD_DENY",
            "reason": "unknown_source_fail_closed",
            "sha256": digest,
        }

    def source_allowed(self, value) -> bool:
        return bool(self.classify_path(value)["allowed"])
