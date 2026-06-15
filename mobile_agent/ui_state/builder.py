"""Build UI State objects from Android observations."""

from __future__ import annotations

from pathlib import Path
from xml.etree.ElementTree import Element

from mobile_agent.core.schema import OCRText, UIElement, UIState
from mobile_agent.ui_state.element_fusion import ElementFusion
from mobile_agent.ui_state.page_semantics import infer_page_semantics
from mobile_agent.ui_state.role_classifier import classify_role
from mobile_agent.ui_state.screen_signature import build_screen_id
from mobile_agent.utils.xml import attr_bool, parse_bounds, parse_xml


class UIStateBuilder:
    def __init__(self, element_fusion: ElementFusion | None = None) -> None:
        self.element_fusion = element_fusion or ElementFusion()

    def from_uiautomator_xml(
        self,
        xml_source: str | Path,
        *,
        activity: str | None = None,
        app_package: str | None = None,
        screenshot_path: str | None = None,
        ocr_texts: list[OCRText] | None = None,
    ) -> UIState:
        root = parse_xml(xml_source)
        tree_elements = self._extract_elements(root)
        elements = self.element_fusion.fuse(tree_elements, ocr_texts)
        if app_package is None:
            app_package = self._infer_package(root)
        screen_id = build_screen_id(activity, elements)
        return UIState(
            screen_id=screen_id,
            app_package=app_package,
            activity=activity,
            screenshot_path=screenshot_path,
            elements=elements,
            page_semantics=infer_page_semantics(elements),
        )

    def _extract_elements(self, root: Element) -> list[UIElement]:
        elements: list[UIElement] = []
        for index, node in enumerate(root.iter("node"), start=1):
            bounds = parse_bounds(node.attrib.get("bounds"))
            if bounds == [0, 0, 0, 0]:
                continue

            text = node.attrib.get("text") or node.attrib.get("content-desc") or ""
            class_name = node.attrib.get("class", "")
            clickable = attr_bool(node.attrib.get("clickable"))
            editable = "edittext" in class_name.lower()
            scrollable = attr_bool(node.attrib.get("scrollable"))
            enabled = attr_bool(node.attrib.get("enabled"), default=True)
            role = classify_role(
                class_name,
                text=node.attrib.get("text", ""),
                content_desc=node.attrib.get("content-desc", ""),
                clickable=clickable,
            )

            if not text and role == "unknown" and not clickable and not scrollable:
                continue

            elements.append(
                UIElement(
                    id=f"e{len(elements) + 1}",
                    text=text,
                    role=role,
                    bbox=bounds,
                    clickable=clickable,
                    editable=editable,
                    scrollable=scrollable,
                    enabled=enabled,
                    source=["accessibility"],
                    confidence=1.0,
                )
            )
        return elements

    def _infer_package(self, root: Element) -> str | None:
        for node in root.iter("node"):
            package = node.attrib.get("package")
            if package:
                return package
        return None
