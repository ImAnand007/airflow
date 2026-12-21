from __future__ import annotations

from typing import TYPE_CHECKING

from .. import ocrprivacy
from ..host.levels import Label, TextReader
from .diff import (
    NormalizedBox,
    boxes_intersect,
    changed_tiles,
    is_inside,
    is_localized,
    map_crop_label,
    normalized_box,
    padded_crop_box,
    touches_interior_crop_edge,
)
from .schema import Crop, Identity, Pixels, PixelBox, copy_labels, validated_labels

if TYPE_CHECKING:
    from PIL import Image


class IncrementalOcr:
    def __init__(self, pixels: Pixels, crop: Crop, read: TextReader) -> None:
        self._pixels = pixels
        self._crop = crop
        self._read = read
        self._identity: Identity | None = None
        self._image: Image.Image | None = None
        self._labels: list[Label] = []

    def clear(self) -> None:
        """Drop the cached frame and labels."""
        self._identity = None
        self._image = None
        self._labels = []

    def read(self, identity: Identity, image: object) -> list[Label]:
        """Read labels for an identity and captured image, reusing the last frame when exact.

        Readings are an OCR cache only and must not be used for security decisions.
        """
        normalized = self._pixels(image)
        if normalized is None:
            self.clear()
            return []

        if normalized.mode != "RGB":
            normalized = normalized.convert("RGB")

        if normalized.size != identity.image_size:
            self.clear()
            raise ValueError("the normalized image size does not match the identity")

        if self._identity != identity or self._image is None:
            return self._full_read(identity, normalized)

        changed = changed_tiles(self._image, normalized)
        if changed is None:
            return copy_labels(self._labels)

        if not is_localized(changed, normalized.size):
            return self._full_read(identity, normalized)

        return self._partial_read(identity, normalized, changed)

    def _full_read(self, identity: Identity, image: Image.Image) -> list[Label]:
        accepted_labels = validated_labels(self._read_configured(image, identity))
        if accepted_labels is None:
            self.clear()
            return []

        if ocrprivacy.has_sensitive_labels(accepted_labels):
            self.clear()
            return accepted_labels

        self._remember(identity, image, accepted_labels)

        return copy_labels(accepted_labels)

    def _partial_read(self, identity: Identity, image: Image.Image, changed: PixelBox) -> list[Label]:
        crop_box = padded_crop_box(changed, image.size)
        normalized_crop = normalized_box(crop_box, image.size)
        if self._crosses_crop_boundary(normalized_crop):
            return self._full_read(identity, image)

        fresh_labels = self._read_crop(identity, image, crop_box)
        if fresh_labels is None:
            return self._full_read(identity, image)

        unaffected_labels = [label for label in self._labels
                             if not boxes_intersect(label[1], normalized_crop)]
        merged_labels = unaffected_labels + fresh_labels
        if ocrprivacy.has_sensitive_labels(merged_labels):
            self.clear()
            return copy_labels(merged_labels)

        self._remember(identity, image, merged_labels)

        return copy_labels(merged_labels)

    def _read_crop(self, identity: Identity, image: Image.Image,
                   crop_box: PixelBox) -> list[Label] | None:
        cropped = self._crop(image, crop_box)
        expected_size = (crop_box[2] - crop_box[0], crop_box[3] - crop_box[1])
        if cropped is None or cropped.size != expected_size:
            return None

        fresh_labels = validated_labels(self._read_configured(cropped, identity))
        if fresh_labels is None:
            return None

        return self._mapped_crop_labels(fresh_labels, crop_box, image.size)

    def _mapped_crop_labels(self, fresh_labels: list[Label], crop_box: PixelBox,
                            image_size: tuple[int, int]) -> list[Label] | None:
        mapped_labels = validated_labels(
            [map_crop_label(label, crop_box, image_size) for label in fresh_labels])
        if mapped_labels is None:
            return None

        normalized_crop = normalized_box(crop_box, image_size)
        if any(touches_interior_crop_edge(box, crop_box, normalized_crop, image_size)
               for _, box in mapped_labels):
            return None

        return mapped_labels

    def _crosses_crop_boundary(self, normalized_crop: NormalizedBox) -> bool:
        for _, box in self._labels:
            if boxes_intersect(box, normalized_crop) and not is_inside(box, normalized_crop):
                return True

        return False

    def _read_configured(self, image: object, identity: Identity) -> list[Label]:
        settings = identity.settings

        return self._read(image, settings.languages, settings.min_confidence,
                          settings.max_words_per_line, settings.level)

    def _remember(self, identity: Identity, image: Image.Image, labels: list[Label]) -> None:
        self._identity = identity
        self._image = image.copy()
        self._labels = copy_labels(labels)
