from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class VisualIntentContractRC1:
    """
    Locked shot-level visual intent contract.

    Fundamental invariant:

        narrative topic != physical visual intent

    Generation must obey physical_visual_intent.

    The shot is the primary source of truth.
    """

    shot_id: str
    country: str
    physical_visual_intent: str
    duration_sec: float

    narrative_topic: Optional[str] = None
    city: Optional[str] = None
    visual_need: Optional[str] = None
    narration: Optional[str] = None

    def __post_init__(self):

        if not str(self.shot_id).strip():
            raise ValueError("shot_id is required")

        if not str(self.country).strip():
            raise ValueError("country is required")

        if not str(self.physical_visual_intent).strip():
            raise ValueError(
                "physical_visual_intent is required"
            )

        if float(self.duration_sec) <= 0:
            raise ValueError(
                "duration_sec must be > 0"
            )

    @property
    def locked_physical_visual_intent(self) -> str:
        return self.physical_visual_intent

    def to_dict(self):

        return {
            "shot_id":
                self.shot_id,

            "country":
                self.country,

            "city":
                self.city,

            "narrative_topic":
                self.narrative_topic,

            "physical_visual_intent":
                self.physical_visual_intent,

            "locked_physical_visual_intent":
                self.physical_visual_intent,

            "duration_sec":
                float(self.duration_sec),

            "visual_need":
                self.visual_need,

            "narration":
                self.narration,
        }
