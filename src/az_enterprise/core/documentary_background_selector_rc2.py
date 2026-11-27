from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Sequence
import re


@dataclass(frozen=True)
class BackgroundCandidateRC2:
    path: str
    country: str
    city: str
    media_type: str
    score: float
    decision: str
    reasons: tuple[str, ...]


class DocumentaryBackgroundSelectorRC2:
    """
    ATLAS ZERO RC2 — SYSTEM-WIDE DOCUMENTARY BACKGROUND SELECTOR

    Selects candidate visual backgrounds for factual documentary overlays.

    It does NOT grant rights approval.
    It does NOT convert reference-only assets into production assets.
    It does NOT override human rejection.
    """

    VERSION = "RC2"

    MEDIA_EXTENSIONS = {
        ".jpg", ".jpeg", ".png", ".webp",
        ".mp4", ".mov", ".webm"
    }

    HARD_NEGATIVE_TERMS = (
        "lamborghini",
        "ferrari",
        "supercar",
        "tiger_shrimp",
        "tiger shrimp",
        "ganesha",
        "vietnam",
        "microsoft_teams",
        "microsoft teams",
        "prezi",
        "siurana",
        "rijeka",
        "gornji_karin",
        "parrizal",
        "beceite",
    )

    LOW_VALUE_TERMS = (
        "religion",
        "flag",
        "bandera",
        "game_jam",
        "wallpaper",
        "stock_photos",
    )

    POSITIVE_VISUAL_TERMS = (
        "aerial",
        "skyline",
        "panorama",
        "cityscape",
        "downtown",
        "coast",
        "waterfront",
        "rambla",
        "avenue",
        "city",
        "drone",
        "market",
        "plaza",
    )

    def __init__(self, *, visuals_root: str | Path):
        self.visuals_root = Path(visuals_root)

    @staticmethod
    def _norm(value: str) -> str:
        value = value.lower()
        value = (
            value.replace("á", "a")
                 .replace("é", "e")
                 .replace("í", "i")
                 .replace("ó", "o")
                 .replace("ú", "u")
                 .replace("ñ", "n")
        )
        return value

    def _hard_negative(self, text: str) -> str | None:
        n = self._norm(text)

        for term in self.HARD_NEGATIVE_TERMS:
            if self._norm(term) in n:
                return term

        return None

    def discover(
        self,
        *,
        country: str,
        city: str,
        country_aliases: Sequence[str] = (),
        city_aliases: Sequence[str] = (),
    ) -> list[BackgroundCandidateRC2]:

        aliases_country = {
            self._norm(country),
            *(self._norm(x) for x in country_aliases)
        }

        aliases_city = {
            self._norm(city),
            *(self._norm(x) for x in city_aliases)
        }

        results: list[BackgroundCandidateRC2] = []
        seen_names: set[str] = set()

        for path in self.visuals_root.rglob("*"):

            if not path.is_file():
                continue

            if path.suffix.lower() not in self.MEDIA_EXTENSIONS:
                continue

            full = self._norm(str(path))
            name = self._norm(path.name)

            # Never render human copyrighted references.
            if "reference_only" in full:
                continue

            # Never use generated graphics/contact sheets as source photography.
            if "graphics_v18" in full or "contact_sheet" in full:
                continue

            # country_pool is duplicate inventory. Prefer original source.
            if "country_pool" in full:
                continue

            # Deduplicate filename identity.
            identity = re.sub(
                r"^(archive__|cinematic__|cinematic_photos__|cinematic_photos_v12_approved__)",
                "",
                name
            )

            if identity in seen_names:
                continue

            seen_names.add(identity)

            reasons: list[str] = []
            score = 0.0

            bad = self._hard_negative(name)

            if bad:
                results.append(
                    BackgroundCandidateRC2(
                        path=str(path),
                        country=country,
                        city=city,
                        media_type="VIDEO" if path.suffix.lower() in {".mp4",".mov",".webm"} else "PHOTO",
                        score=-100.0,
                        decision="REJECT",
                        reasons=(f"HARD_NEGATIVE:{bad}",)
                    )
                )
                continue

            country_hit = any(x and x in full for x in aliases_country)
            city_hit = any(x and x in full for x in aliases_city)

            # Geography is mandatory.
            if not country_hit and not city_hit:
                continue

            if city_hit:
                score += 5.0
                reasons.append("CITY_MATCH")

            if country_hit:
                score += 2.0
                reasons.append("COUNTRY_MATCH")

            if path.suffix.lower() in {".mp4", ".mov", ".webm"}:
                score += 1.25
                reasons.append("CINEMATIC_VIDEO")

            for term in self.POSITIVE_VISUAL_TERMS:
                if term in name:
                    score += 0.35
                    reasons.append(f"VISUAL:{term}")

            for term in self.LOW_VALUE_TERMS:
                if term in name:
                    score -= 2.0
                    reasons.append(f"LOW_VALUE:{term}")

            # Explicit cinematic source gets preference.
            if "\\cinematic\\" in full or "/cinematic/" in full:
                score += 1.0
                reasons.append("CURATED_CINEMATIC_POOL")

            # Old v12 approved directory is NOT trusted merely by its name.
            if "cinematic_photos_v12_approved" in full:
                score -= 1.0
                reasons.append("LEGACY_CONTAMINATED_POOL")

            decision = "PASS" if score >= 3.0 else "REVIEW"

            results.append(
                BackgroundCandidateRC2(
                    path=str(path),
                    country=country,
                    city=city,
                    media_type="VIDEO" if path.suffix.lower() in {".mp4",".mov",".webm"} else "PHOTO",
                    score=round(score, 3),
                    decision=decision,
                    reasons=tuple(reasons),
                )
            )

        return sorted(
            results,
            key=lambda x: (
                x.decision == "PASS",
                x.score
            ),
            reverse=True
        )

    def best(self, **kwargs) -> BackgroundCandidateRC2 | None:
        candidates = self.discover(**kwargs)

        for candidate in candidates:
            if candidate.decision == "PASS":
                return candidate

        return None
