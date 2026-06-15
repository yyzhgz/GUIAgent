"""Rule-based role classification for Android UI nodes."""

from __future__ import annotations


def classify_role(class_name: str, text: str = "", content_desc: str = "", clickable: bool = False) -> str:
    normalized = class_name.lower()
    label = f"{text} {content_desc}".lower()

    if "edittext" in normalized:
        return "input_box"
    if "button" in normalized:
        return "button"
    if "checkbox" in normalized:
        return "checkbox"
    if "switch" in normalized:
        return "switch"
    if "imagebutton" in normalized:
        return "image_button"
    if "imageview" in normalized:
        return "image"
    if "textview" in normalized:
        if clickable:
            return "text_button"
        return "text"
    if "recyclerview" in normalized or "listview" in normalized:
        return "list"
    if "scrollview" in normalized:
        return "scroll_container"
    if "tab" in label:
        return "tab"
    if clickable:
        return "clickable"
    return "unknown"

