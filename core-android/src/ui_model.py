from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable
import re
import xml.etree.ElementTree as ET


_BOUNDS_RE = re.compile(
    r"^\[(\d+),(\d+)\]\[(\d+),(\d+)\]$"
)


@dataclass(frozen=True)
class Bounds:
    left: int
    top: int
    right: int
    bottom: int

    @classmethod
    def parse(cls, raw: str) -> "Bounds":
        match = _BOUNDS_RE.match(raw or "")
        if not match:
            raise ValueError(f"invalid Android bounds: {raw!r}")
        left, top, right, bottom = map(int, match.groups())
        return cls(left, top, right, bottom)

    @property
    def center(self) -> tuple[int, int]:
        return (
            (self.left + self.right) // 2,
            (self.top + self.bottom) // 2,
        )


@dataclass(frozen=True)
class UINode:
    text: str
    content_desc: str
    resource_id: str
    class_name: str
    package: str
    clickable: bool
    enabled: bool
    scrollable: bool
    bounds: Bounds

    @property
    def label(self) -> str:
        return self.text or self.content_desc or self.resource_id

    def as_dict(self) -> dict:
        return {
            "text": self.text,
            "content_desc": self.content_desc,
            "resource_id": self.resource_id,
            "class": self.class_name,
            "package": self.package,
            "clickable": self.clickable,
            "enabled": self.enabled,
            "scrollable": self.scrollable,
            "bounds": {
                "left": self.bounds.left,
                "top": self.bounds.top,
                "right": self.bounds.right,
                "bottom": self.bounds.bottom,
                "center": list(self.bounds.center),
            },
        }


class UIHierarchy:
    def __init__(self, nodes: Iterable[UINode]) -> None:
        self.nodes = tuple(nodes)

    @classmethod
    def from_xml(cls, xml_text: str) -> "UIHierarchy":
        root = ET.fromstring(xml_text)
        nodes: list[UINode] = []
        for element in root.iter("node"):
            attrs = element.attrib
            try:
                bounds = Bounds.parse(attrs.get("bounds", ""))
            except ValueError:
                continue
            nodes.append(
                UINode(
                    text=attrs.get("text", ""),
                    content_desc=attrs.get(
                        "content-desc",
                        "",
                    ),
                    resource_id=attrs.get(
                        "resource-id",
                        "",
                    ),
                    class_name=attrs.get("class", ""),
                    package=attrs.get("package", ""),
                    clickable=attrs.get("clickable") == "true",
                    enabled=attrs.get("enabled") != "false",
                    scrollable=attrs.get("scrollable") == "true",
                    bounds=bounds,
                )
            )
        return cls(nodes)

    def visible_nodes(self) -> tuple[UINode, ...]:
        return tuple(
            node
            for node in self.nodes
            if node.label and node.enabled
        )

    def clickable_nodes(self) -> tuple[UINode, ...]:
        return tuple(
            node
            for node in self.nodes
            if node.clickable and node.enabled
        )

    def find(
        self,
        *,
        text: str | None = None,
        content_desc: str | None = None,
        resource_id: str | None = None,
        exact: bool = True,
    ) -> tuple[UINode, ...]:
        criteria = {
            "text": text,
            "content_desc": content_desc,
            "resource_id": resource_id,
        }
        if not any(value is not None for value in criteria.values()):
            raise ValueError("at least one selector is required")

        matches: list[UINode] = []
        for node in self.nodes:
            ok = True
            for field, wanted in criteria.items():
                if wanted is None:
                    continue
                current = getattr(node, field)
                if exact:
                    ok = ok and current == wanted
                else:
                    ok = ok and wanted.lower() in current.lower()
            if ok:
                matches.append(node)
        return tuple(matches)
