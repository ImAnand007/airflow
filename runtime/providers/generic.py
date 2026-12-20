from __future__ import annotations

from collections.abc import Callable

from .. import environment, secrets
from ..planner import BrainError, ChatBrain
from .base import Brain
from .custom import CustomEndpoint, read_custom_endpoint
from .schema import Vendor


class ChatProvider:
    """One vendor of data/providers.yaml behind the account name the user chooses."""

    def __init__(self, vendor: Vendor, *, model: str | None = None, api_key: str | None = None,
                 stored: Callable[[str], bool] = secrets.stored,
                 build: Callable[[], Brain] | None = None,
                 endpoint: CustomEndpoint | None = None) -> None:
        self.vendor = vendor
        self.name = vendor.account
        self._model = model
        self._api_key = api_key
        self._stored = stored
        self._build = build
        self._endpoint = endpoint

    def usable(self) -> bool:
        """A local server is always tried; a cloud vendor needs a key stored on purpose."""
        if self.vendor.key_env is None:
            return True

        return bool(self._stored(self.vendor.key_env))

    def brain(self) -> Brain:
        """The brain of this vendor, built without contacting it. Raises BrainError when it cannot."""
        if self._build is not None:
            return self._build()

        model = self._selected_model()
        if self.vendor.wire == "anthropic":
            return self._native_brain(model)

        return self._chat_brain(model)

    def with_model(self, model: str) -> ChatProvider:
        """The same vendor pinned to one model, with the same collaborators."""
        return ChatProvider(self.vendor, model=model, api_key=self._api_key, stored=self._stored,
                            build=self._build, endpoint=self._endpoint)

    def warm(self) -> None:
        """The chat brain opens its connection on the first request; nothing to start here."""
        return None

    def _selected_model(self) -> str:
        model = self._model or environment.variable("MODEL") or self._default_model()
        if not model:
            raise BrainError(f"no model chosen for the {self.name} planner; pick one from its list")

        return model

    def _default_model(self) -> str:
        if not self.vendor.reads_endpoint_from_settings:
            return self.vendor.default_model

        return self._custom_endpoint().model

    def _base_url(self) -> str:
        if not self.vendor.reads_endpoint_from_settings:
            return self.vendor.base_url

        return self._custom_endpoint().base_url

    def _custom_endpoint(self) -> CustomEndpoint:
        if self._endpoint is None:
            try:
                self._endpoint = read_custom_endpoint()
            except ValueError as error:
                raise BrainError(str(error)) from None

        return self._endpoint

    def _chat_brain(self, model: str) -> Brain:
        return ChatBrain(self.vendor.name, model=model, base_url=self._base_url(), api_key=self._api_key)

    def _native_brain(self, model: str) -> Brain:
        from .anthropic import AnthropicBrain

        return AnthropicBrain(model, self._api_key)
