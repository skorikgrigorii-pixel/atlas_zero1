from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .visual_intent_contract_rc1 import (
    VisualIntentContractRC1,
)


@dataclass
class GenerationGateResultRC1:

    status: str
    blockers: List[str] = field(
        default_factory=list
    )

    def to_dict(self):

        return {
            "status":
                self.status,

            "blockers":
                list(self.blockers),
        }


class GenerationIntegrityGateRC1:
    """
    Fail-closed gate immediately before generation.

    Validates:

      shot
        -> physical intent
        -> reference role
        -> prompt intent
        -> geography
        -> output type
        -> duration

    Returns PASS or BLOCK only.
    """

    VIDEO_MAX_SEC = 10.0
    IMAGE_MAX_SEC = 5.0

    ROLE_COMPATIBILITY = {

        "TRANSPORT": {
            "TRANSPORT",
        },

        "IMMIGRATION_DOCUMENT": {
            "IMMIGRATION_DOCUMENT",
            "GOVERNMENT_BUREAUCRACY",
        },

        "GOVERNMENT_BUREAUCRACY": {
            "GOVERNMENT_BUREAUCRACY",
        },

        "CLIMATE_NATURE": {
            "CLIMATE_NATURE",
        },
    }

    def validate(
        self,
        *,
        contract: VisualIntentContractRC1,
        reference_country: str,
        reference_role: str,
        prompt_physical_intent: str,
        output_type: str,
        output_duration_sec: float,
        reference_id: Optional[str] = None,
    ) -> GenerationGateResultRC1:

        blockers = []

        shot_intent = (
            contract.locked_physical_visual_intent
        )

        # ----------------------------------------------------------
        # Geography
        # ----------------------------------------------------------

        if (
            str(reference_country).upper()
            != str(contract.country).upper()
        ):
            blockers.append(
                "GEOGRAPHY_MISMATCH:"
                f"{contract.country}!={reference_country}"
            )

        # ----------------------------------------------------------
        # Prompt must obey physical visual intent exactly.
        # ----------------------------------------------------------

        if (
            str(prompt_physical_intent).upper()
            != str(shot_intent).upper()
        ):
            blockers.append(
                "PROMPT_PHYSICAL_INTENT_MISMATCH:"
                f"{shot_intent}!={prompt_physical_intent}"
            )

        # ----------------------------------------------------------
        # Reference role compatibility
        # ----------------------------------------------------------

        allowed_roles = (
            self.ROLE_COMPATIBILITY.get(
                str(shot_intent).upper(),
                {str(shot_intent).upper()}
            )
        )

        if str(reference_role).upper() not in allowed_roles:

            blockers.append(
                "REFERENCE_ROLE_MISMATCH:"
                f"{shot_intent}!={reference_role}"
            )

        # ----------------------------------------------------------
        # Output type / duration
        # ----------------------------------------------------------

        output_type = str(
            output_type
        ).upper()

        duration = float(
            output_duration_sec
        )

        if output_type not in {
            "VIDEO",
            "IMAGE",
        }:
            blockers.append(
                f"INVALID_OUTPUT_TYPE:{output_type}"
            )

        if duration <= 0:
            blockers.append(
                "INVALID_DURATION"
            )

        if (
            output_type == "VIDEO"
            and duration > self.VIDEO_MAX_SEC + 1e-9
        ):
            blockers.append(
                "VIDEO_DURATION_EXCEEDS_10_SEC:"
                f"{duration}"
            )

        if (
            output_type == "IMAGE"
            and duration > self.IMAGE_MAX_SEC + 1e-9
        ):
            blockers.append(
                "IMAGE_DURATION_EXCEEDS_5_SEC:"
                f"{duration}"
            )

        # ----------------------------------------------------------
        # Reference required
        # ----------------------------------------------------------

        if not reference_id:
            blockers.append(
                "REFERENCE_ID_MISSING"
            )

        return GenerationGateResultRC1(
            status=(
                "PASS"
                if not blockers
                else "BLOCK"
            ),
            blockers=blockers,
        )
