from __future__ import annotations

from pathlib import Path
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class CanonicalAssetNameRC1:
    filename: str
    entity: str
    role: str
    sha12: str


class CanonicalAssetIdentityRC1:

    TECHNICAL_DERIVATIVE_PATTERNS = (
        r"contact[_\-\s]?sheet",
        r"thumbnail",
        r"thumb[_\-\s]?\d*",
        r"preview",
        r"storyboard",
        r"frame[_\-\s]?export",
        r"video[_\-\s]?reference[_\-\s]?frames",
        r"analysis[_\-\s]?frame",
        r"semantic[_\-\s]?frame",
    )

    @staticmethod
    def safe_token(value: str) -> str:

        value = str(value).strip().upper()

        value = re.sub(
            r"[^A-Z0-9]+",
            "_",
            value
        )

        value = re.sub(
            r"_+",
            "_",
            value
        ).strip("_")

        return value or "GENERAL"

    @classmethod
    def is_technical_derivative(
        cls,
        path: str | Path
    ) -> bool:

        text = str(path).replace(
            "\\", "/"
        ).lower()

        name = Path(path).name.lower()

        for pattern in (
            cls.TECHNICAL_DERIVATIVE_PATTERNS
        ):

            if (
                re.search(pattern, text, re.I)
                or
                re.search(pattern, name, re.I)
            ):
                return True

        return False

    @classmethod
    def canonical_filename(
        cls,
        *,
        entity: str,
        role: str,
        sha256: str,
        source_path: str | Path
    ) -> CanonicalAssetNameRC1:

        sha = str(sha256).lower().strip()

        if len(sha) < 12:
            raise ValueError(
                "Valid SHA256 required"
            )

        sha12 = sha[:12]

        entity_token = cls.safe_token(
            entity
        )

        role_token = cls.safe_token(
            role
        )

        suffix = Path(
            source_path
        ).suffix.lower()

        if not suffix:
            raise ValueError(
                "Source extension required"
            )

        filename = (
            f"{entity_token}_"
            f"{role_token}_"
            f"{sha12}"
            f"{suffix}"
        )

        return CanonicalAssetNameRC1(
            filename=filename,
            entity=entity_token,
            role=role_token,
            sha12=sha12
        )
