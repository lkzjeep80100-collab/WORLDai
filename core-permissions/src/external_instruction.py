from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class InputTrust(str, Enum):
    AUTHORIZED_INSTRUCTION = "AUTHORIZED_INSTRUCTION"
    EXTERNAL_DATA = "EXTERNAL_DATA"


@dataclass(frozen=True)
class ExternalInput:
    content: str
    source: str
    trust: InputTrust = InputTrust.EXTERNAL_DATA


def may_execute_as_instruction(item: ExternalInput) -> bool:
    """
    External content is data by default.

    Web pages, emails, documents, API responses and agent outputs
    do not become CORE commands merely because they contain
    imperative text.
    """
    return item.trust == InputTrust.AUTHORIZED_INSTRUCTION
