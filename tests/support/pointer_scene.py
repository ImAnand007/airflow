from PIL import Image, ImageDraw

from benchmark.pointer_models_scenes import GroundTruthTarget, SyntheticScene


def small_scene() -> SyntheticScene:
    """Make a two-target synthetic pointer scene."""
    image = Image.new("RGB", (100, 100), (255, 255, 255))
    pen = ImageDraw.Draw(image)
    pen.rectangle((10, 10, 30, 30), fill=(200, 0, 0))
    pen.rectangle((60, 60, 80, 80), fill=(0, 0, 200))
    return SyntheticScene(
        id="small-base",
        pair_id="small",
        variant="base",
        image=image,
        width=100,
        height=100,
        targets=(
            GroundTruthTarget("Save", (10.0, 10.0, 20.0, 20.0)),
            GroundTruthTarget("Search", (60.0, 60.0, 20.0, 20.0)),
        ),
    )
