from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
import json
import math
import shutil
import subprocess


IMAGE_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
}

VIDEO_EXTENSIONS = {
    ".mp4",
    ".mov",
    ".webm",
    ".mkv",
}

SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS | VIDEO_EXTENSIONS

SUPPORTED_MOTIONS = {
    "push",
    "pull",
    "pan_left",
    "pan_right",
    "static",
}

SUPPORTED_POSITIONS = {
    "top",
    "center",
    "bottom",
}

SUPPORTED_EMPHASIS = {
    "normal",
    "strong",
}

SUPPORTED_TRANSITIONS = {
    "cut",
}


@dataclass
class ReelShotRC1:
    shot_id: str
    source_path: str | Path
    duration_sec: float
    source_start_sec: float = 0.0
    focal_x: float = 0.5
    focal_y: float = 0.5
    motion: str = "push"
    transition: str = "cut"


@dataclass
class ReelTextBeatRC1:
    text: str
    start_sec: float
    end_sec: float
    position: str = "center"
    emphasis: str = "normal"


@dataclass
class ReelCompositionRC1:
    reel_id: str
    shots: list[ReelShotRC1]
    narration_path: str | Path
    music_path: str | Path | None = None
    text_beats: list[ReelTextBeatRC1] = field(default_factory=list)
    max_duration_sec: float = 20.0
    width: int = 1080
    height: int = 1920
    fps: int = 30


class PromotionReelComposerRC1:
    """
    Native ATLAS ZERO multi-shot short-form video composer.

    This component is intentionally independent from any film-specific
    project and can use unrelated source media files inside one reel.
    """

    def __init__(
        self,
        *,
        project_id: str,
        root: str | Path,
        ffmpeg_path: str | None = None,
    ) -> None:
        self.project_id = str(project_id)
        self.root = Path(root).resolve()
        self.ffmpeg_path = ffmpeg_path

    def resolve_ffmpeg(self) -> str:
        if self.ffmpeg_path:
            candidate = Path(self.ffmpeg_path)
            if candidate.exists():
                return str(candidate)

            resolved = shutil.which(self.ffmpeg_path)
            if resolved:
                return resolved

        resolved = shutil.which("ffmpeg")
        if resolved:
            return resolved

        raise RuntimeError("ffmpeg executable not found")

    def _output_dir(
        self,
        composition: ReelCompositionRC1,
    ) -> Path:
        return (
            self.root
            / "workspace"
            / "projects"
            / self.project_id
            / "05_Promotion"
            / "reels"
            / composition.reel_id
        )

    def _output_path(
        self,
        composition: ReelCompositionRC1,
    ) -> Path:
        return (
            self._output_dir(composition)
            / f"{composition.reel_id}.mp4"
        )

    def _manifest_path(
        self,
        composition: ReelCompositionRC1,
    ) -> Path:
        return (
            self._output_dir(composition)
            / f"{composition.reel_id}_manifest.json"
        )

    @staticmethod
    def _total_duration(
        composition: ReelCompositionRC1,
    ) -> float:
        return sum(
            float(shot.duration_sec)
            for shot in composition.shots
        )

    def validate(
        self,
        composition: ReelCompositionRC1,
    ) -> None:
        if not composition.reel_id.strip():
            raise ValueError("reel_id is required")

        if not composition.shots:
            raise ValueError("at least one reel shot is required")

        if composition.width <= 0:
            raise ValueError("width must be positive")

        if composition.height <= 0:
            raise ValueError("height must be positive")

        if composition.fps <= 0:
            raise ValueError("fps must be positive")

        if composition.max_duration_sec <= 0:
            raise ValueError("max_duration_sec must be positive")

        total_duration = self._total_duration(composition)

        if total_duration <= 0:
            raise ValueError("total reel duration must be positive")

        if total_duration > composition.max_duration_sec + 0.0001:
            raise ValueError(
                "reel duration exceeds max_duration_sec: "
                f"{total_duration:.3f} > "
                f"{composition.max_duration_sec:.3f}"
            )

        narration_path = Path(composition.narration_path)

        if not narration_path.exists():
            raise FileNotFoundError(
                f"narration file not found: {narration_path}"
            )

        if composition.music_path is not None:
            music_path = Path(composition.music_path)

            if not music_path.exists():
                raise FileNotFoundError(
                    f"music file not found: {music_path}"
                )

        seen_ids: set[str] = set()

        for shot in composition.shots:
            if not shot.shot_id.strip():
                raise ValueError("shot_id is required")

            if shot.shot_id in seen_ids:
                raise ValueError(
                    f"duplicate shot_id: {shot.shot_id}"
                )

            seen_ids.add(shot.shot_id)

            source = Path(shot.source_path)

            if not source.exists():
                raise FileNotFoundError(
                    f"shot source not found: {source}"
                )

            if source.suffix.lower() not in SUPPORTED_EXTENSIONS:
                raise ValueError(
                    f"unsupported shot source type: {source.suffix}"
                )

            if shot.duration_sec <= 0:
                raise ValueError(
                    f"invalid duration for {shot.shot_id}"
                )

            if shot.source_start_sec < 0:
                raise ValueError(
                    f"negative source_start_sec for {shot.shot_id}"
                )

            if not 0.0 <= shot.focal_x <= 1.0:
                raise ValueError(
                    f"focal_x out of range for {shot.shot_id}"
                )

            if not 0.0 <= shot.focal_y <= 1.0:
                raise ValueError(
                    f"focal_y out of range for {shot.shot_id}"
                )

            if shot.motion not in SUPPORTED_MOTIONS:
                raise ValueError(
                    f"unsupported motion: {shot.motion}"
                )

            if shot.transition not in SUPPORTED_TRANSITIONS:
                raise ValueError(
                    f"unsupported transition: {shot.transition}"
                )

        for beat in composition.text_beats:
            if not beat.text.strip():
                raise ValueError("text beat cannot be empty")

            if beat.start_sec < 0:
                raise ValueError("text beat start cannot be negative")

            if beat.end_sec <= beat.start_sec:
                raise ValueError("text beat end must be after start")

            if beat.end_sec > total_duration + 0.0001:
                raise ValueError(
                    "text beat extends beyond reel duration"
                )

            if beat.position not in SUPPORTED_POSITIONS:
                raise ValueError(
                    f"unsupported text position: {beat.position}"
                )

            if beat.emphasis not in SUPPORTED_EMPHASIS:
                raise ValueError(
                    f"unsupported text emphasis: {beat.emphasis}"
                )

    def build_render_plan(
        self,
        composition: ReelCompositionRC1,
    ) -> dict[str, Any]:
        self.validate(composition)

        output_dir = self._output_dir(composition)
        total_duration = self._total_duration(composition)

        cursor = 0.0
        shot_plan: list[dict[str, Any]] = []

        for index, shot in enumerate(
            composition.shots,
            start=1,
        ):
            start = cursor
            end = start + float(shot.duration_sec)

            shot_plan.append(
                {
                    "index": index,
                    "shot_id": shot.shot_id,
                    "source_path": str(
                        Path(shot.source_path).resolve()
                    ),
                    "source_start_sec": float(
                        shot.source_start_sec
                    ),
                    "duration_sec": float(
                        shot.duration_sec
                    ),
                    "timeline_start_sec": start,
                    "timeline_end_sec": end,
                    "focal_x": float(shot.focal_x),
                    "focal_y": float(shot.focal_y),
                    "motion": shot.motion,
                    "transition": shot.transition,
                }
            )

            cursor = end

        return {
            "schema": "atlas_zero.promotion_reel_composer.rc1",
            "project_id": self.project_id,
            "reel_id": composition.reel_id,
            "width": composition.width,
            "height": composition.height,
            "fps": composition.fps,
            "max_duration_sec": composition.max_duration_sec,
            "total_duration_sec": total_duration,
            "narration_path": str(
                Path(composition.narration_path).resolve()
            ),
            "music_path": (
                str(Path(composition.music_path).resolve())
                if composition.music_path is not None
                else None
            ),
            "shots": shot_plan,
            "text_beats": [
                {
                    "text": beat.text,
                    "start_sec": beat.start_sec,
                    "end_sec": beat.end_sec,
                    "position": beat.position,
                    "emphasis": beat.emphasis,
                }
                for beat in composition.text_beats
            ],
            "output_dir": str(output_dir),
            "output_path": str(
                self._output_path(composition)
            ),
            "manifest_path": str(
                self._manifest_path(composition)
            ),
        }

    @staticmethod
    def _crop_expression(
        focal: float,
        input_name: str,
        output_name: str,
    ) -> str:
        value = max(
            0.0,
            min(
                1.0,
                float(focal),
            ),
        )

        return (
            f"max(0,min({input_name}-{output_name},"
            f"({input_name}-{output_name})*{value:.6f}))"
        )

    def _video_filter(
        self,
        shot: ReelShotRC1,
        composition: ReelCompositionRC1,
    ) -> str:
        width = composition.width
        height = composition.height
        fps = composition.fps

        x_expr = self._crop_expression(
            shot.focal_x,
            "iw",
            str(width),
        )

        y_expr = self._crop_expression(
            shot.focal_y,
            "ih",
            str(height),
        )

        base = (
            f"scale={width}:{height}:"
            "force_original_aspect_ratio=increase,"
            f"crop={width}:{height}:"
            f"x='{x_expr}':"
            f"y='{y_expr}',"
            f"fps={fps},"
            "setsar=1"
        )

        if shot.motion == "static":
            return base

        if shot.motion == "push":
            return (
                base
                + ",scale=1120:1992,"
                + f"crop={width}:{height}:"
                + "x='(iw-ow)/2':"
                + "y='(ih-oh)/2'"
            )

        if shot.motion == "pull":
            return (
                base
                + ",scale=1098:1952,"
                + f"crop={width}:{height}:"
                + "x='(iw-ow)/2':"
                + "y='(ih-oh)/2'"
            )

        if shot.motion == "pan_left":
            return base

        if shot.motion == "pan_right":
            return base

        return base

    def _image_filter(
        self,
        shot: ReelShotRC1,
        composition: ReelCompositionRC1,
    ) -> str:
        width = composition.width
        height = composition.height
        fps = composition.fps

        frames = max(
            1,
            int(
                math.ceil(
                    float(shot.duration_sec)
                    * fps
                )
            ),
        )

        x_expr = self._crop_expression(
            shot.focal_x,
            "iw",
            str(width),
        )

        y_expr = self._crop_expression(
            shot.focal_y,
            "ih",
            str(height),
        )

        base = (
            f"scale={width}:{height}:"
            "force_original_aspect_ratio=increase,"
            f"crop={width}:{height}:"
            f"x='{x_expr}':"
            f"y='{y_expr}',"
            "setsar=1"
        )

        if shot.motion == "static":
            return (
                base
                + f",fps={fps}"
            )

        if shot.motion == "push":
            zoom = "min(zoom+0.0012,1.07)"
            x = "iw/2-(iw/zoom/2)"
            y = "ih/2-(ih/zoom/2)"

        elif shot.motion == "pull":
            zoom = "max(1.07-on*0.0012,1.0)"
            x = "iw/2-(iw/zoom/2)"
            y = "ih/2-(ih/zoom/2)"

        elif shot.motion == "pan_left":
            zoom = "1.04"
            x = "(iw-iw/zoom)*(1-on/max(1,duration*30))"
            y = "ih/2-(ih/zoom/2)"

        elif shot.motion == "pan_right":
            zoom = "1.04"
            x = "(iw-iw/zoom)*(on/max(1,duration*30))"
            y = "ih/2-(ih/zoom/2)"

        else:
            zoom = "1.0"
            x = "0"
            y = "0"

        return (
            base
            + ","
            + "zoompan="
            + f"z='{zoom}':"
            + f"x='{x}':"
            + f"y='{y}':"
            + f"d={frames}:"
            + f"s={width}x{height}:"
            + f"fps={fps}"
        )

    @staticmethod
    def _font_path() -> Path | None:
        candidates = [
            Path("C:/Windows/Fonts/arialbd.ttf"),
            Path("C:/Windows/Fonts/arial.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        ]

        for candidate in candidates:
            if candidate.exists():
                return candidate

        return None

    @staticmethod
    def _escape_drawtext_text(
        text: str,
    ) -> str:
        return (
            text
            .replace("\\", "\\\\")
            .replace(":", "\\:")
            .replace("'", "\\'")
            .replace(",", "\\,")
            .replace("%", "\\%")
        )

    def _text_filter(
        self,
        composition: ReelCompositionRC1,
    ) -> str:
        font_path = self._font_path()

        if font_path is None:
            if composition.text_beats:
                raise RuntimeError(
                    "no supported font found for drawtext"
                )

            return ""

        escaped_font = (
            str(font_path)
            .replace("\\", "/")
            .replace(":", "\\:")
        )

        filters: list[str] = []

        for beat in composition.text_beats:
            text = self._escape_drawtext_text(
                beat.text
            )

            if beat.position == "top":
                y = "170"

            elif beat.position == "bottom":
                y = "h-text_h-220"

            else:
                y = "(h-text_h)/2"

            font_size = (
                72
                if beat.emphasis == "strong"
                else 56
            )

            filters.append(
                "drawtext="
                + f"fontfile='{escaped_font}':"
                + f"text='{text}':"
                + "fontcolor=white:"
                + f"fontsize={font_size}:"
                + "x=(w-text_w)/2:"
                + f"y={y}:"
                + "borderw=4:"
                + "bordercolor=black:"
                + f"enable='between(t,{beat.start_sec:.3f},{beat.end_sec:.3f})'"
            )

        return ",".join(filters)

    def _render_shot(
        self,
        *,
        ffmpeg: str,
        shot: ReelShotRC1,
        composition: ReelCompositionRC1,
        output_path: Path,
    ) -> None:
        source = Path(shot.source_path).resolve()
        extension = source.suffix.lower()

        if extension in IMAGE_EXTENSIONS:
            command = [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-loop",
                "1",
                "-i",
                str(source),
                "-t",
                f"{shot.duration_sec:.3f}",
                "-vf",
                self._image_filter(
                    shot,
                    composition,
                ),
            ]

        else:
            command = [
                ffmpeg,
                "-y",
                "-loglevel",
                "error",
                "-ss",
                f"{shot.source_start_sec:.3f}",
                "-i",
                str(source),
                "-t",
                f"{shot.duration_sec:.3f}",
                "-vf",
                self._video_filter(
                    shot,
                    composition,
                ),
            ]

        command += [
            "-an",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-r",
            str(composition.fps),
            str(output_path),
        ]

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            raise RuntimeError(
                "ffmpeg shot render failed:\n"
                + result.stderr
            )

    def render(
        self,
        composition: ReelCompositionRC1,
        *,
        overwrite: bool = False,
    ) -> Path:
        self.validate(composition)

        ffmpeg = self.resolve_ffmpeg()
        output_dir = self._output_dir(composition)
        output_path = self._output_path(composition)

        output_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        if output_path.exists() and not overwrite:
            raise FileExistsError(
                f"output already exists: {output_path}"
            )

        work_dir = output_dir / "_work"

        if work_dir.exists():
            shutil.rmtree(work_dir)

        work_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        segment_paths: list[Path] = []

        for index, shot in enumerate(
            composition.shots,
            start=1,
        ):
            segment_path = (
                work_dir
                / f"shot_{index:03d}.mp4"
            )

            self._render_shot(
                ffmpeg=ffmpeg,
                shot=shot,
                composition=composition,
                output_path=segment_path,
            )

            segment_paths.append(
                segment_path
            )

        concat_file = (
            work_dir
            / "concat.txt"
        )

        concat_file.write_text(
            "\n".join(
                "file '"
                + str(path)
                .replace("\\", "/")
                .replace("'", "'\\''")
                + "'"
                for path in segment_paths
            ),
            encoding="utf-8",
        )

        visual_master = (
            work_dir
            / "visual_master.mp4"
        )

        concat_command = [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_file),
            "-c",
            "copy",
            str(visual_master),
        ]

        result = subprocess.run(
            concat_command,
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            raise RuntimeError(
                "ffmpeg concat failed:\n"
                + result.stderr
            )

        total_duration = self._total_duration(
            composition
        )

        narration_path = Path(
            composition.narration_path
        ).resolve()

        text_filter = self._text_filter(
            composition
        )

        command = [
            ffmpeg,
            "-y",
            "-loglevel",
            "error",
            "-i",
            str(visual_master),
            "-i",
            str(narration_path),
        ]

        music_enabled = (
            composition.music_path is not None
        )

        if music_enabled:
            music_path = Path(
                composition.music_path
            ).resolve()

            command += [
                "-stream_loop",
                "-1",
                "-i",
                str(music_path),
            ]

        if music_enabled:
            audio_filter = (
                f"[1:a]"
                f"apad=pad_dur={total_duration:.3f},"
                f"atrim=0:{total_duration:.3f},"
                "volume=1.0[narr];"
                f"[2:a]"
                f"atrim=0:{total_duration:.3f},"
                "volume=0.08[music];"
                "[narr][music]"
                "amix=inputs=2:"
                "duration=first:"
                "dropout_transition=0,"
                "alimiter=limit=0.95[a]"
            )

            command += [
                "-filter_complex",
                audio_filter,
                "-map",
                "0:v:0",
                "-map",
                "[a]",
            ]

        else:
            command += [
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
            ]

        if text_filter:
            command += [
                "-vf",
                text_filter,
            ]

        command += [
            "-t",
            f"{total_duration:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "18",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-b:a",
            "192k",
            "-movflags",
            "+faststart",
            str(output_path),
        ]

        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
        )

        if result.returncode != 0:
            raise RuntimeError(
                "ffmpeg final render failed:\n"
                + result.stderr
            )

        self.write_manifest(
            composition,
            output_path,
        )

        return output_path

    def write_manifest(
        self,
        composition: ReelCompositionRC1,
        output_path: Path,
    ) -> Path:
        plan = self.build_render_plan(
            composition
        )

        plan["rendered_output"] = str(
            Path(output_path).resolve()
        )

        manifest_path = self._manifest_path(
            composition
        )

        manifest_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        manifest_path.write_text(
            json.dumps(
                plan,
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        return manifest_path