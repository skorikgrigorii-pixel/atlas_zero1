from dataclasses import dataclass, asdict
import re


@dataclass
class PreflightDecisionRC2:
    status: str
    allowed_to_download: bool
    score: float
    reasons: list[str]

    def to_dict(self):
        return asdict(self)


class VisualCandidatePreflightRC2:

    PASS = "PRE_DOWNLOAD_PASS"
    REVIEW = "PRE_DOWNLOAD_REVIEW"
    REJECT = "PRE_DOWNLOAD_REJECT"

    COUNTRY_ALIASES = {
        "Brazil": [
            "brazil", "brasil",
            "florianopolis", "florianópolis",
            "santa catarina",
            "lagoa da conceicao",
            "lagoa da conceição",
            "hercilio luz", "hercílio luz",
        ],
        "Paraguay": [
            "paraguay",
            "asuncion", "asunción",
            "costanera de asuncion",
            "río paraguay", "rio paraguay",
        ],
        "Bolivia": [
            "bolivia",
            "la paz",
            "uyuni",
            "salar de uyuni",
            "mi teleferico",
            "mi teleférico",
        ],
        "Colombia": [
            "colombia",
            "medellin", "medellín",
            "antioquia",
            "metrocable",
        ],
        "Suriname": [
            "suriname",
            "paramaribo",
            "surinam",
        ],
        "Guyana": [
            "guyana",
            "georgetown guyana",
            "kaieteur",
            "essequibo",
        ],
    }

    NEGATIVE_PATTERNS = {
        "SOFTWARE_UI": [
            r"\bmicrosoft teams\b",
            r"\bsoftware\b",
            r"\buser interface\b",
            r"\bwindows 11\b",
            r"\bapplication screenshot\b",
        ],
        "NETWORK_DIAGRAM": [
            r"\bp2p\b",
            r"\bpeer[- ]to[- ]peer\b",
            r"\bnetwork topology\b",
            r"\bcomputer network\b",
            r"\bosi model\b",
            r"\bcommunication diagram\b",
        ],
        "PRESENTATION": [
            r"\bpowerpoint\b",
            r"\bpresentation slide\b",
            r"\bslide deck\b",
        ],
        "TUTORIAL": [
            r"\btutorial\b",
            r"\bcamera settings\b",
            r"\bdslr\b",
            r"\bhow to\b",
        ],
        "CRAFT": [
            r"\bsonic screwdriver\b",
            r"\bpapercraft\b",
            r"\bsewing\b",
            r"\bknitting\b",
            r"\bdiy\b",
        ],
        "PRODUCT": [
            r"\blamborghini\b",
            r"\bsmartphone\b",
            r"\bphone review\b",
            r"\bproduct shot\b",
        ],
    }

    FOREIGN_GEO = [
        "new york",
        "london",
        "madrid",
        "barcelona",
        "berlin",
        "paris",
        "rome",
        "istanbul",
        "singapore",
        "pasig",
        "funchal",
        "united states",
        "united kingdom",
    ]


    def evaluate(
        self,
        *,
        title="",
        description="",
        source_url="",
        target_country=None,
        search_query=None,
        visual_positive_score=None,
        visual_negative_score=None,
        editorial_reference_score=None,
    ):

        # IMPORTANT:
        # search_query is provenance only and MUST NOT affect scoring.
        text = " ".join([
            title or "",
            description or "",
            source_url or "",
        ]).lower()

        reasons = []

        for group, patterns in self.NEGATIVE_PATTERNS.items():
            for pattern in patterns:
                if re.search(pattern, text, re.I):

                    return PreflightDecisionRC2(
                        status=self.REJECT,
                        allowed_to_download=False,
                        score=0.0,
                        reasons=[f"NEGATIVE_CLASS:{group}"],
                    )

        foreign_hits = [
            place
            for place in self.FOREIGN_GEO
            if place in text
        ]

        if foreign_hits:

            return PreflightDecisionRC2(
                status=self.REJECT,
                allowed_to_download=False,
                score=0.0,
                reasons=[
                    "FOREIGN_GEO:" + ",".join(foreign_hits)
                ],
            )

        if not target_country:

            return PreflightDecisionRC2(
                status=self.REVIEW,
                allowed_to_download=False,
                score=0.0,
                reasons=["TARGET_COUNTRY_MISSING"],
            )

        aliases = self.COUNTRY_ALIASES.get(
            target_country,
            [target_country.lower()],
        )

        entity_confirmed = any(
            alias.lower() in text
            for alias in aliases
        )

        if not entity_confirmed:

            return PreflightDecisionRC2(
                status=self.REVIEW,
                allowed_to_download=False,
                score=0.0,
                reasons=["ENTITY_NOT_CONFIRMED"],
            )

        score = 0.70
        reasons.append("ENTITY_CONFIRMED")

        if (
            visual_positive_score is not None
            and visual_negative_score is not None
        ):

            margin = (
                visual_positive_score
                - visual_negative_score
            )

            if margin >= 0.10:
                score += 0.30
                reasons.append("VISUAL_STRONG")

            elif margin >= 0.03:
                score += 0.15
                reasons.append("VISUAL_PARTIAL")

            else:

                return PreflightDecisionRC2(
                    status=self.REVIEW,
                    allowed_to_download=False,
                    score=score,
                    reasons=[
                        "ENTITY_CONFIRMED",
                        "VISUAL_NOT_CONFIRMED",
                    ],
                )

        # ----------------------------------------------------------
        # HUMAN-APPROVED EDITORIAL REFERENCE FIT — RC2 / V16.4
        #
        # This is an additional pre-download visual usability gate.
        #
        # It never substitutes:
        #   - entity / geography confirmation;
        #   - semantic visual confirmation;
        #   - rights clearance.
        #
        # None preserves legacy projects which do not yet provide
        # human-approved reference similarity.
        # ----------------------------------------------------------

        if editorial_reference_score is not None:

            try:
                reference_fit = float(
                    editorial_reference_score
                )
            except (TypeError, ValueError):
                reference_fit = 0.0

            reference_fit = max(
                0.0,
                min(1.0, reference_fit),
            )

            if reference_fit >= 0.70:

                score += 0.20
                reasons.append(
                    "EDITORIAL_REFERENCE_STRONG"
                )

            elif reference_fit >= 0.55:

                score += 0.10
                reasons.append(
                    "EDITORIAL_REFERENCE_PARTIAL"
                )

            else:

                return PreflightDecisionRC2(
                    status=self.REVIEW,
                    allowed_to_download=False,
                    score=min(
                        round(score, 3),
                        1.0,
                    ),
                    reasons=reasons + [
                        "EDITORIAL_REFERENCE_NOT_CONFIRMED"
                    ],
                )

        return PreflightDecisionRC2(
            status=self.PASS,
            allowed_to_download=True,
            score=min(round(score, 3), 1.0),
            reasons=reasons,
        )


    def assert_downloadable(self, decision):

        if (
            decision.status != self.PASS
            or not decision.allowed_to_download
        ):
            raise RuntimeError(
                "Candidate blocked by "
                "VisualCandidatePreflightRC2: "
                + "; ".join(decision.reasons)
            )

        return True
