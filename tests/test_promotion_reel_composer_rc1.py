from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


from src.az_enterprise.core.promotion_reel_composer_rc1 import (
    PromotionReelComposerRC1,
    ReelCompositionRC1,
    ReelShotRC1,
    ReelTextBeatRC1,
)


class PromotionReelComposerRC1Tests(unittest.TestCase):

    def make_environment(self):
        temp = tempfile.TemporaryDirectory()
        root = Path(temp.name)

        project = (
            root
            / "workspace"
            / "projects"
            / "test_project"
        )

        project.mkdir(
            parents=True,
            exist_ok=True,
        )

        image = project / "image.jpg"
        video = project / "video.mp4"
        narration = project / "voice.mp3"
        music = project / "music.mp3"

        image.write_bytes(b"x")
        video.write_bytes(b"x")
        narration.write_bytes(b"x")
        music.write_bytes(b"x")

        return (
            temp,
            root,
            image,
            video,
            narration,
            music,
        )

    def test_multi_shot_mixed_media_contract(self):
        temp, root, image, video, narration, music = (
            self.make_environment()
        )

        try:
            composer = PromotionReelComposerRC1(
                project_id="test_project",
                root=root,
            )

            composition = ReelCompositionRC1(
                reel_id="test_reel",
                shots=[
                    ReelShotRC1(
                        shot_id="s1",
                        source_path=image,
                        duration_sec=1.25,
                    ),
                    ReelShotRC1(
                        shot_id="s2",
                        source_path=video,
                        duration_sec=2.75,
                    ),
                ],
                narration_path=narration,
                music_path=music,
            )

            composer.validate(
                composition
            )

            plan = composer.build_render_plan(
                composition
            )

            self.assertEqual(
                len(plan["shots"]),
                2,
            )

            self.assertAlmostEqual(
                plan["total_duration_sec"],
                4.0,
            )

            self.assertEqual(
                plan["width"],
                1080,
            )

            self.assertEqual(
                plan["height"],
                1920,
            )

            self.assertEqual(
                plan["fps"],
                30,
            )

        finally:
            temp.cleanup()

    def test_variable_shot_durations_are_preserved(self):
        temp, root, image, video, narration, music = (
            self.make_environment()
        )

        try:
            composer = PromotionReelComposerRC1(
                project_id="test_project",
                root=root,
            )

            composition = ReelCompositionRC1(
                reel_id="rhythm_test",
                shots=[
                    ReelShotRC1(
                        shot_id="a",
                        source_path=image,
                        duration_sec=0.7,
                    ),
                    ReelShotRC1(
                        shot_id="b",
                        source_path=video,
                        duration_sec=1.9,
                    ),
                    ReelShotRC1(
                        shot_id="c",
                        source_path=image,
                        duration_sec=3.1,
                    ),
                ],
                narration_path=narration,
            )

            plan = composer.build_render_plan(
                composition
            )

            durations = [
                item["duration_sec"]
                for item in plan["shots"]
            ]

            self.assertEqual(
                durations,
                [0.7, 1.9, 3.1],
            )

        finally:
            temp.cleanup()

    def test_max_duration_gate(self):
        temp, root, image, video, narration, music = (
            self.make_environment()
        )

        try:
            composer = PromotionReelComposerRC1(
                project_id="test_project",
                root=root,
            )

            composition = ReelCompositionRC1(
                reel_id="too_long",
                shots=[
                    ReelShotRC1(
                        shot_id="a",
                        source_path=image,
                        duration_sec=10.5,
                    ),
                    ReelShotRC1(
                        shot_id="b",
                        source_path=video,
                        duration_sec=10.5,
                    ),
                ],
                narration_path=narration,
                max_duration_sec=20.0,
            )

            with self.assertRaises(
                ValueError
            ):
                composer.validate(
                    composition
                )

        finally:
            temp.cleanup()

    def test_focal_point_validation(self):
        temp, root, image, video, narration, music = (
            self.make_environment()
        )

        try:
            composer = PromotionReelComposerRC1(
                project_id="test_project",
                root=root,
            )

            composition = ReelCompositionRC1(
                reel_id="bad_focal",
                shots=[
                    ReelShotRC1(
                        shot_id="a",
                        source_path=image,
                        duration_sec=2.0,
                        focal_x=1.5,
                    )
                ],
                narration_path=narration,
            )

            with self.assertRaises(
                ValueError
            ):
                composer.validate(
                    composition
                )

        finally:
            temp.cleanup()

    def test_text_beats_contract(self):
        temp, root, image, video, narration, music = (
            self.make_environment()
        )

        try:
            composer = PromotionReelComposerRC1(
                project_id="test_project",
                root=root,
            )

            composition = ReelCompositionRC1(
                reel_id="text_test",
                shots=[
                    ReelShotRC1(
                        shot_id="a",
                        source_path=image,
                        duration_sec=4.0,
                    )
                ],
                narration_path=narration,
                text_beats=[
                    ReelTextBeatRC1(
                        text="HOOK",
                        start_sec=0.0,
                        end_sec=1.0,
                        position="center",
                        emphasis="strong",
                    )
                ],
            )

            composer.validate(
                composition
            )

            plan = composer.build_render_plan(
                composition
            )

            self.assertEqual(
                len(plan["text_beats"]),
                1,
            )

        finally:
            temp.cleanup()

    def test_output_path_contract(self):
        temp, root, image, video, narration, music = (
            self.make_environment()
        )

        try:
            composer = PromotionReelComposerRC1(
                project_id="test_project",
                root=root,
            )

            composition = ReelCompositionRC1(
                reel_id="path_test",
                shots=[
                    ReelShotRC1(
                        shot_id="a",
                        source_path=image,
                        duration_sec=2.0,
                    )
                ],
                narration_path=narration,
            )

            plan = composer.build_render_plan(
                composition
            )

            expected = (
                root
                / "workspace"
                / "projects"
                / "test_project"
                / "05_Promotion"
                / "reels"
                / "path_test"
                / "path_test.mp4"
            )

            self.assertEqual(
                Path(plan["output_path"]),
                expected,
            )

        finally:
            temp.cleanup()

    def test_module_has_no_film_specific_name(self):
        module_path = (
            ROOT
            / "src"
            / "az_enterprise"
            / "core"
            / "promotion_reel_composer_rc1.py"
        )

        text = module_path.read_text(
            encoding="utf-8-sig"
        ).lower()

        forbidden = [
            "irkutsk",
            "plague_2026",
            "daria",
            "shipilova",
            "tsydenov",
        ]

        for token in forbidden:
            self.assertNotIn(
                token,
                text,
            )


if __name__ == "__main__":
    unittest.main(
        verbosity=2
    )