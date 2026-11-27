from pathlib import Path
from dataclasses import dataclass
import re


VIDEO_EXT = {
    ".mp4", ".mov", ".mkv",
    ".webm", ".avi", ".m4v"
}

IMAGE_EXT = {
    ".jpg", ".jpeg", ".png",
    ".webp", ".tif", ".tiff",
    ".bmp"
}


@dataclass(frozen=True)
class AssetRoleDecisionRC1:
    role: str
    render_eligible_by_role: bool
    confidence: str
    reason: str


class VisualAssetRoleClassifierRC1:
    """
    Determines WHAT ROLE an asset has in ATLAS ZERO.

    It does NOT determine:
      - geography
      - semantic shot fit
      - copyright safety
      - final production eligibility

    Those remain independent gates.
    """

    REFERENCE_PATH_TOKENS = (
        "reference_acquisition",
        "references",
        "reference_only",
        "reference_purpose",
    )

    REFERENCE_NAME_PATTERNS = (
        r"(^|[_\-\s])ref([_\-\s]|\d|$)",
        r"reference",
        r"contact[_\-\s]?sheet",
    )

    INFOGRAPHIC_PATH_TOKENS = (
        "infographic",
        "infographics",
        "graphics_v",
        "country_budget_cards",
    )

    INFOGRAPHIC_NAME_PATTERNS = (
        r"budget[_\-\s]?card",
        r"country[_\-\s]?card",
        r"infographic",
        r"comparison[_\-\s]?card",
        r"data[_\-\s]?card",
        r"stat[_\-\s]?card",
        r"map[_\-\s]?graphic",
    )

    REVIEW_PATH_TOKENS = (
        "review_pending",
        "remaining_to_review",
    )

    QUARANTINE_PATH_TOKENS = (
        "quarantine",
        "rejected",
        "invalid_media",
    )

    @staticmethod
    def _text(path):
        return str(path).replace("\\", "/").lower()

    @staticmethod
    def _name(path):
        return Path(path).name.lower()

    @classmethod
    def _matches_name(cls, name, patterns):
        return any(
            re.search(pattern, name, re.I)
            for pattern in patterns
        )

    @classmethod
    def classify(
        cls,
        path,
        *,
        valid_media=True,
        explicit_reference=False,
        explicit_infographic=False,
        explicit_review=False,
        explicit_quarantine=False,
    ):

        p = cls._text(path)
        name = cls._name(path)
        ext = Path(path).suffix.lower()

        # ----------------------------------------------------
        # INVALID / QUARANTINE
        # ----------------------------------------------------

        if not valid_media:
            return AssetRoleDecisionRC1(
                role="QUARANTINE",
                render_eligible_by_role=False,
                confidence="HIGH",
                reason="INVALID_MEDIA"
            )

        if explicit_quarantine or any(
            token in p
            for token in cls.QUARANTINE_PATH_TOKENS
        ):
            return AssetRoleDecisionRC1(
                role="QUARANTINE",
                render_eligible_by_role=False,
                confidence="HIGH",
                reason="EXPLICIT_QUARANTINE"
            )

        # ----------------------------------------------------
        # REFERENCES
        #
        # Must happen BEFORE PHOTO classification.
        # ----------------------------------------------------

        if (
            explicit_reference
            or any(
                token in p
                for token in cls.REFERENCE_PATH_TOKENS
            )
            or cls._matches_name(
                name,
                cls.REFERENCE_NAME_PATTERNS
            )
        ):
            return AssetRoleDecisionRC1(
                role="REFERENCES",
                render_eligible_by_role=False,
                confidence="HIGH",
                reason="REFERENCE_EVIDENCE"
            )

        # ----------------------------------------------------
        # INFOGRAPHICS
        #
        # Must happen BEFORE generic PHOTO.
        # ----------------------------------------------------

        if (
            explicit_infographic
            or any(
                token in p
                for token in cls.INFOGRAPHIC_PATH_TOKENS
            )
            or cls._matches_name(
                name,
                cls.INFOGRAPHIC_NAME_PATTERNS
            )
        ):
            return AssetRoleDecisionRC1(
                role="INFOGRAPHICS",
                render_eligible_by_role=True,
                confidence="HIGH",
                reason="INFOGRAPHIC_EVIDENCE"
            )

        # ----------------------------------------------------
        # REVIEW
        # ----------------------------------------------------

        if (
            explicit_review
            or any(
                token in p
                for token in cls.REVIEW_PATH_TOKENS
            )
        ):
            return AssetRoleDecisionRC1(
                role="REVIEW",
                render_eligible_by_role=False,
                confidence="HIGH",
                reason="EXPLICIT_REVIEW"
            )

        # ----------------------------------------------------
        # PHYSICAL MEDIA TYPE
        # ----------------------------------------------------

        if ext in VIDEO_EXT:
            return AssetRoleDecisionRC1(
                role="VIDEO",
                render_eligible_by_role=True,
                confidence="HIGH",
                reason="VALID_VIDEO_MEDIA"
            )

        if ext in IMAGE_EXT:
            return AssetRoleDecisionRC1(
                role="PHOTO",
                render_eligible_by_role=True,
                confidence="HIGH",
                reason="VALID_IMAGE_MEDIA"
            )

        return AssetRoleDecisionRC1(
            role="REVIEW",
            render_eligible_by_role=False,
            confidence="LOW",
            reason="UNKNOWN_MEDIA_ROLE"
        )
