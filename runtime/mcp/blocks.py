from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TextBlock:
    text: str

    def as_object(self) -> dict:
        """This block as the JSON-RPC content object a client reads."""
        return {"type": "text", "text": self.text}


@dataclass(frozen=True)
class ImageBlock:
    data: str
    mime_type: str

    def as_object(self) -> dict:
        """This block as the base64 image content object a client reads."""
        return {"type": "image", "data": self.data, "mimeType": self.mime_type}


@dataclass(frozen=True)
class ToolResult:
    blocks: tuple[TextBlock | ImageBlock, ...]
    is_error: bool = False

    def as_object(self) -> dict:
        """This result as the object a tools/call answers with."""
        return {"content": [block.as_object() for block in self.blocks], "isError": self.is_error}
