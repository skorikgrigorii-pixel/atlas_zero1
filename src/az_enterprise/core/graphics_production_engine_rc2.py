from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence
import json
import math

from PIL import Image, ImageDraw, ImageFont


@dataclass(frozen=True)
class GraphicRenderResultRC2:
    asset_id: str
    output_path: str
    width: int
    height: int
    language: str
    template: str
    production_ready: bool = False


class GraphicsProductionEngineRC2:
    """
    ATLAS ZERO RC2 — SYSTEM-WIDE DOCUMENTARY GRAPHICS RENDERER

    Responsibilities:
      - render factual documentary graphics
      - inherit project language
      - preserve exact factual text/numbers
      - produce broadcast-safe 16:9 masters
      - never delegate factual text/numbers to generative image models

    This engine does NOT own:
      - story planning
      - factual research
      - semantic beat planning
      - final human approval
    """

    VERSION = "RC2"

    def __init__(
        self,
        *,
        project_id: str,
        root: str | Path,
        language: str = "ru",
        width: int = 3840,
        height: int = 2160,
    ):
        self.project_id = project_id
        self.root = Path(root)
        self.language = (language or "ru").lower()
        self.width = int(width)
        self.height = int(height)

    # ------------------------------------------------------------------
    # FONT
    # ------------------------------------------------------------------

    def _font_candidates(self, bold: bool = False) -> list[str]:
        win = Path("C:/Windows/Fonts")

        if bold:
            names = [
                "arialbd.ttf",
                "segoeuib.ttf",
                "calibrib.ttf",
            ]
        else:
            names = [
                "arial.ttf",
                "segoeui.ttf",
                "calibri.ttf",
            ]

        return [str(win / x) for x in names]

    def _font(self, size: int, bold: bool = False):
        for candidate in self._font_candidates(bold):
            if Path(candidate).exists():
                return ImageFont.truetype(candidate, size=size)

        return ImageFont.load_default()

    # ------------------------------------------------------------------
    # LANGUAGE
    # ------------------------------------------------------------------

    def _copy(self) -> dict[str, str]:
        packs = {
            "ru": {
                "budget_title": "СКОЛЬКО СТОИТ ГОД ЖИЗНИ?",
                "budget_subtitle": "Годовой бюджет семьи · 8 городов Южной Америки",
                "normal": "ОБЫЧНЫЙ",
                "comfortable": "КОМФОРТНЫЙ",
                "high": "ВЫСОКИЙ",
                "year": "В ГОД",
                "estimate": "Оценка годовых расходов семьи · USD",
            },
            "en": {
                "budget_title": "WHAT DOES A YEAR OF LIFE COST?",
                "budget_subtitle": "Annual family budget · 8 South American cities",
                "normal": "NORMAL",
                "comfortable": "COMFORTABLE",
                "high": "HIGH",
                "year": "PER YEAR",
                "estimate": "Estimated annual family spending · USD",
            },
            "es": {
                "budget_title": "¿CUÁNTO CUESTA UN AÑO DE VIDA?",
                "budget_subtitle": "Presupuesto familiar anual · 8 ciudades de Sudamérica",
                "normal": "NORMAL",
                "comfortable": "CÓMODO",
                "high": "ALTO",
                "year": "AL AÑO",
                "estimate": "Gasto familiar anual estimado · USD",
            },
        }

        return packs.get(self.language, packs["en"])

    # ------------------------------------------------------------------
    # HELPERS
    # ------------------------------------------------------------------

    @staticmethod
    def _money_range(values: Sequence[int]) -> str:
        lo, hi = int(values[0]), int(values[1])
        return f"${lo // 1000}–{hi // 1000} тыс."

    @staticmethod
    def _mid(values: Sequence[int]) -> float:
        return (float(values[0]) + float(values[1])) / 2.0

    @staticmethod
    def _fit_text(draw, text, max_width, start_size, min_size, bold, font_getter):
        size = start_size

        while size >= min_size:
            font = font_getter(size, bold)
            box = draw.textbbox((0, 0), text, font=font)
            if box[2] - box[0] <= max_width:
                return font
            size -= 2

        return font_getter(min_size, bold)

    # ------------------------------------------------------------------
    # DOCUMENTARY BUDGET BOARD
    # ------------------------------------------------------------------

    def render_budget_comparison(
        self,
        *,
        asset_id: str,
        rows: Sequence[dict[str, Any]],
        output_path: str | Path,
    ) -> GraphicRenderResultRC2:

        copy = self._copy()

        W, H = self.width, self.height

        # Documentary/broadcast canvas.
        bg = (14, 17, 22)
        panel = (24, 29, 37)
        panel_alt = (29, 35, 44)
        white = (244, 246, 248)
        secondary = (163, 173, 185)
        accent = (221, 185, 91)
        line = (53, 61, 72)

        im = Image.new("RGB", (W, H), bg)
        d = ImageDraw.Draw(im)

        title_font = self._font(118, True)
        subtitle_font = self._font(48, False)
        city_font = self._font(48, True)
        country_font = self._font(31, False)
        big_font = self._font(51, True)
        small_font = self._font(29, False)
        label_font = self._font(25, True)
        footer_font = self._font(24, False)

        left = 210
        right = W - 210

        # Header accent.
        d.rounded_rectangle(
            (left, 130, left + 118, 150),
            radius=10,
            fill=accent,
        )

        d.text(
            (left, 195),
            copy["budget_title"],
            font=title_font,
            fill=white,
        )

        d.text(
            (left, 335),
            copy["budget_subtitle"],
            font=subtitle_font,
            fill=secondary,
        )

        # Sort cheapest -> most expensive by comfortable midpoint.
        ordered = sorted(
            rows,
            key=lambda x: self._mid(x["comfortable"]),
        )

        # Main table/cards.
        top = 500
        row_h = 165
        gap = 14

        city_x = left + 45
        normal_x = 1500
        comfortable_x = 2220
        high_x = 2960

        # Column headings.
        d.text(
            (normal_x, top - 72),
            copy["normal"],
            font=label_font,
            fill=secondary,
        )
        d.text(
            (comfortable_x, top - 72),
            copy["comfortable"],
            font=label_font,
            fill=accent,
        )
        d.text(
            (high_x, top - 72),
            copy["high"],
            font=label_font,
            fill=secondary,
        )

        for i, row in enumerate(ordered):
            y1 = top + i * (row_h + gap)
            y2 = y1 + row_h

            fill = panel if i % 2 == 0 else panel_alt

            d.rounded_rectangle(
                (left, y1, right, y2),
                radius=22,
                fill=fill,
            )

            # Rank.
            rank = f"{i + 1:02d}"
            d.text(
                (city_x, y1 + 54),
                rank,
                font=self._font(28, True),
                fill=accent,
            )

            # City.
            d.text(
                (city_x + 85, y1 + 34),
                row["city"],
                font=city_font,
                fill=white,
            )

            d.text(
                (city_x + 87, y1 + 98),
                row["country"],
                font=country_font,
                fill=secondary,
            )

            # Normal.
            d.text(
                (normal_x, y1 + 55),
                self._money_range(row["normal"]),
                font=big_font,
                fill=white,
            )

            # Comfortable — visual focus.
            d.rounded_rectangle(
                (
                    comfortable_x - 35,
                    y1 + 25,
                    comfortable_x + 610,
                    y2 - 25,
                ),
                radius=18,
                outline=accent,
                width=4,
            )

            d.text(
                (comfortable_x, y1 + 55),
                self._money_range(row["comfortable"]),
                font=big_font,
                fill=accent,
            )

            # High.
            d.text(
                (high_x, y1 + 55),
                self._money_range(row["high"]),
                font=big_font,
                fill=white,
            )

        footer_y = H - 155

        d.line(
            (left, footer_y - 35, right, footer_y - 35),
            fill=line,
            width=2,
        )

        d.text(
            (left, footer_y),
            copy["estimate"],
            font=footer_font,
            fill=secondary,
        )

        d.text(
            (right, footer_y),
            "ATLAS ZERO",
            font=footer_font,
            fill=secondary,
            anchor="ra",
        )

        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        im.save(out, "PNG")

        return GraphicRenderResultRC2(
            asset_id=asset_id,
            output_path=str(out),
            width=W,
            height=H,
            language=self.language,
            template="DOCUMENTARY_BUDGET_BOARD",
            production_ready=False,
        )


    # ------------------------------------------------------------------
    # COUNTRY BUDGET CARD
    # ------------------------------------------------------------------

    def render_country_budget_card(
        self,
        *,
        asset_id: str,
        background_path: str | Path,
        country: str,
        city: str,
        normal: Sequence[int],
        comfortable: Sequence[int],
        high: Sequence[int],
        output_path: str | Path,
    ) -> GraphicRenderResultRC2:

        from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

        W, H = self.width, self.height
        src = Image.open(background_path).convert("RGB")

        # Full-screen 16:9 cinematic crop.
        scale = max(W / src.width, H / src.height)
        nw = int(src.width * scale)
        nh = int(src.height * scale)

        src = src.resize((nw, nh), Image.Resampling.LANCZOS)

        x0 = max(0, (nw - W) // 2)
        y0 = max(0, (nh - H) // 2)

        src = src.crop((x0, y0, x0 + W, y0 + H))

        # Slightly cinematic treatment without destroying the photograph.
        src = ImageEnhance.Contrast(src).enhance(1.06)
        src = ImageEnhance.Color(src).enhance(0.92)
        src = ImageEnhance.Brightness(src).enhance(0.90)

        base = src.convert("RGBA")

        # Left-side cinematic gradient. No rectangular infographic panel.
        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)

        gradient_width = int(W * 0.64)

        for x in range(gradient_width):
            t = x / max(1, gradient_width - 1)

            # Strong at left, smoothly disappearing toward image.
            alpha = int(218 * ((1.0 - t) ** 1.65))

            od.line(
                [(x, 0), (x, H)],
                fill=(5, 8, 13, alpha),
                width=1
            )

        # Gentle overall lower darkening for broadcast readability.
        for y in range(H):
            t = y / max(1, H - 1)
            alpha = int(35 + 38 * t)
            od.line(
                [(0, y), (W, y)],
                fill=(0, 0, 0, alpha),
                width=1
            )

        base = Image.alpha_composite(base, overlay)
        d = ImageDraw.Draw(base)

        white = (248, 248, 246, 255)
        soft = (202, 207, 210, 255)
        accent = (232, 193, 102, 255)
        dim = (160, 167, 172, 255)

        left = 230

        country_font = self._font(145, True)
        city_font = self._font(65, False)
        headline_font = self._font(76, True)
        amount_main_font = self._font(165, True)
        amount_font = self._font(125, True)
        level_font = self._font(43, True)
        footer_font = self._font(25, False)

        # Country identity.
        d.text(
            (left, 155),
            country.upper(),
            font=country_font,
            fill=white
        )

        d.text(
            (left + 4, 330),
            city,
            font=city_font,
            fill=soft
        )

        # Small accent rule.
        d.rounded_rectangle(
            (left, 440, left + 150, 454),
            radius=6,
            fill=accent
        )

        d.text(
            (left, 505),
            "БЮДЖЕТ СЕМЬИ НА ГОД",
            font=headline_font,
            fill=white
        )

        def money(values):
            lo = int(values[0]) // 1000
            hi = int(values[1]) // 1000
            return f"${lo}–{hi} тыс."

        # Normal
        y = 690

        d.text(
            (left, y),
            money(normal),
            font=amount_font,
            fill=white
        )
        d.text(
            (left + 5, y + 145),
            "ОБЫЧНЫЙ УРОВЕНЬ",
            font=level_font,
            fill=dim
        )

        # Comfortable — main recommendation / visual anchor.
        y = 1030

        d.text(
            (left, y),
            money(comfortable),
            font=amount_main_font,
            fill=accent
        )
        d.text(
            (left + 5, y + 185),
            "КОМФОРТНЫЙ УРОВЕНЬ",
            font=level_font,
            fill=accent
        )

        # High
        y = 1410

        d.text(
            (left, y),
            money(high),
            font=amount_font,
            fill=white
        )
        d.text(
            (left + 5, y + 145),
            "ВЫСОКИЙ УРОВЕНЬ",
            font=level_font,
            fill=dim
        )

        # Quiet factual footer.
        d.text(
            (left, H - 190),
            "Ориентировочный годовой бюджет семьи · USD",
            font=footer_font,
            fill=soft
        )

        d.text(
            (W - 220, H - 190),
            "ATLAS ZERO",
            font=footer_font,
            fill=(175, 180, 184, 220),
            anchor="ra"
        )

        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)

        base.convert("RGB").save(
            out,
            "PNG",
            optimize=True
        )

        return GraphicRenderResultRC2(
            asset_id=asset_id,
            output_path=str(out),
            width=W,
            height=H,
            language=self.language,
            template="COUNTRY_BUDGET_CARD",
            production_ready=False,
        )

    # ------------------------------------------------------------------
    # MANIFEST
    # ------------------------------------------------------------------


    def render_citizenship_comparison(
        self,
        *,
        rows,
        output_path,
        title="ПУТЬ К ГРАЖДАНСТВУ",
        subtitle="Срок — это только часть маршрута",
        background_path=None,
        footer="ATLAS ZERO · данные проверены по официальным источникам",
    ):
        """
        Documentary 4-country citizenship comparison.

        Factual content MUST be supplied by ATLAS ZERO.
        Renderer does not generate or reinterpret legal facts.
        """

        from pathlib import Path
        from PIL import Image, ImageDraw, ImageFont, ImageFilter
        import textwrap

        output_path = Path(output_path)
        output_path.parent.mkdir(parents=True, exist_ok=True)

        W, H = 3840, 2160

        # ----------------------------------------------------
        # BACKGROUND
        # ----------------------------------------------------

        if background_path:
            bg_path = Path(background_path)

            if bg_path.suffix.lower() in {
                ".jpg", ".jpeg", ".png", ".webp"
            }:
                img = Image.open(bg_path).convert("RGB")
                img.thumbnail((W, H))

                canvas = Image.new("RGB", (W, H), (15, 18, 22))

                x = (W - img.width) // 2
                y = (H - img.height) // 2
                canvas.paste(img, (x, y))

                canvas = canvas.resize((W, H))

            else:
                canvas = Image.new("RGB", (W, H), (16, 20, 25))
        else:
            canvas = Image.new("RGB", (W, H), (16, 20, 25))

        canvas = canvas.filter(ImageFilter.GaussianBlur(radius=2))

        overlay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(overlay)

        # Full documentary darkening.
        od.rectangle(
            (0, 0, W, H),
            fill=(5, 8, 12, 125)
        )

        # Stronger left/top information field.
        for x in range(W):
            alpha = int(
                max(
                    35,
                    205 * (1.0 - x / W)
                )
            )
            od.line(
                [(x, 0), (x, H)],
                fill=(0, 0, 0, alpha)
            )

        canvas = Image.alpha_composite(
            canvas.convert("RGBA"),
            overlay
        ).convert("RGB")

        draw = ImageDraw.Draw(canvas)

        # ----------------------------------------------------
        # FONTS
        # ----------------------------------------------------

        candidates_bold = [
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\segoeuib.ttf",
        ]

        candidates_regular = [
            r"C:\Windows\Fonts\arial.ttf",
            r"C:\Windows\Fonts\segoeui.ttf",
        ]

        def font(paths, size):
            for p in paths:
                if Path(p).exists():
                    return ImageFont.truetype(p, size=size)
            return ImageFont.load_default()

        f_title = font(candidates_bold, 128)
        f_subtitle = font(candidates_regular, 50)

        f_country = font(candidates_bold, 68)
        f_years = font(candidates_bold, 118)

        f_label = font(candidates_bold, 35)
        f_text = font(candidates_regular, 42)

        f_footer = font(candidates_regular, 28)

        WHITE = (244, 246, 248)
        SECONDARY = (220, 226, 231)
        MUTED = (170, 180, 188)
        GOLD = (221, 180, 92)
        LINE = (105, 115, 124)

        # ----------------------------------------------------
        # HEADER
        # ----------------------------------------------------

        draw.text(
            (180, 120),
            title,
            font=f_title,
            fill=WHITE
        )

        draw.text(
            (185, 275),
            subtitle,
            font=f_subtitle,
            fill=SECONDARY
        )

        draw.line(
            (185, 365, 3655, 365),
            fill=GOLD,
            width=5
        )

        # ----------------------------------------------------
        # 4 COUNTRY COLUMNS
        # ----------------------------------------------------

        if len(rows) != 4:
            raise ValueError(
                "citizenship comparison requires exactly 4 rows"
            )

        left = 180
        right = 180
        gap = 65

        usable = W - left - right - gap * 3
        col_w = usable // 4

        y0 = 470

        for i, row in enumerate(rows):

            x = left + i * (col_w + gap)

            if i:
                draw.line(
                    (x - gap // 2, 470, x - gap // 2, 1910),
                    fill=LINE,
                    width=2
                )

            country = str(row["country"]).upper()
            years = str(row["years"])
            clock = str(row["clock_start"])
            rule = str(row["critical_rule"])

            status = str(
                row.get("status", "")
            )

            draw.text(
                (x, y0),
                country,
                font=f_country,
                fill=WHITE
            )

            draw.text(
                (x, y0 + 125),
                years,
                font=f_years,
                fill=GOLD
            )

            # START OF CLOCK
            draw.text(
                (x, y0 + 315),
                "ОТКУДА СЧИТАЕМ",
                font=f_label,
                fill=MUTED
            )

            yy = y0 + 375

            for line in textwrap.wrap(
                clock,
                width=30
            ):
                draw.text(
                    (x, yy),
                    line,
                    font=f_text,
                    fill=SECONDARY
                )
                yy += 58

            # CRITICAL RULE
            yy += 70

            draw.text(
                (x, yy),
                "ВАЖНО",
                font=f_label,
                fill=MUTED
            )

            yy += 62

            for line in textwrap.wrap(
                rule,
                width=31
            ):
                draw.text(
                    (x, yy),
                    line,
                    font=f_text,
                    fill=WHITE
                )
                yy += 58

            # Special source-conflict marker.
            if status == "OFFICIAL_SOURCE_CONFLICT":
                yy += 45

                draw.rounded_rectangle(
                    (
                        x,
                        yy,
                        x + col_w - 25,
                        yy + 105
                    ),
                    radius=18,
                    fill=(78, 55, 28)
                )

                draw.text(
                    (x + 22, yy + 27),
                    "ОФИЦИАЛЬНЫЕ ИСТОЧНИКИ РАСХОДЯТСЯ",
                    font=font(candidates_bold, 27),
                    fill=GOLD
                )

        # ----------------------------------------------------
        # FOOTER
        # ----------------------------------------------------

        draw.line(
            (185, 1960, 3655, 1960),
            fill=LINE,
            width=2
        )

        draw.text(
            (185, 2005),
            footer,
            font=f_footer,
            fill=MUTED
        )

        draw.text(
            (3370, 2005),
            "ATLAS ZERO",
            font=font(candidates_bold, 32),
            fill=SECONDARY
        )

        canvas.save(
            output_path,
            format="PNG",
            optimize=True
        )

        return {
            "output": str(output_path),
            "width": W,
            "height": H,
            "rows": len(rows),
            "template": "CITIZENSHIP_COMPARISON",
            "human_approval_required": True,
            "production_ready": False,
        }


    def write_manifest(
        self,
        result: GraphicRenderResultRC2,
        *,
        path: str | Path,
        factual_payload: dict[str, Any] | None = None,
    ) -> Path:

        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)

        payload = {
            "schema": "ATLAS_ZERO_GRAPHICS_PRODUCTION_RC2",
            "engine": "GraphicsProductionEngineRC2",
            "version": self.VERSION,
            "project_id": self.project_id,
            "asset_id": result.asset_id,
            "output_path": result.output_path,
            "width": result.width,
            "height": result.height,
            "language": result.language,
            "template": result.template,
            "production_ready": result.production_ready,
            "human_approval_required": True,
            "factual_text_generated_by_external_model": False,
            "factual_payload": factual_payload or {},
        }

        p.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

        return p
