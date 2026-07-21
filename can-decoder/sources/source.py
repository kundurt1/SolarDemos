"""Abstract frame source interface. Every concrete source yields `Frame`s in
non-decreasing timestamp order; nothing about *how* frames are produced is
assumed here."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator

from decode.frame import Frame


class Source(ABC):
    @abstractmethod
    def frames(self) -> Iterator[Frame]:
        """Yield frames, oldest first."""
        raise NotImplementedError

    def __iter__(self) -> Iterator[Frame]:
        return self.frames()
