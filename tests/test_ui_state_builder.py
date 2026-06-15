from mobile_agent.core.schema import OCRText
from mobile_agent.ui_state.builder import UIStateBuilder


SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<hierarchy rotation="0">
  <node index="0" text="" resource-id="" class="android.widget.FrameLayout" package="com.example.app" content-desc="" clickable="false" enabled="true" bounds="[0,0][1080,1920]">
    <node index="0" text="Search" resource-id="com.example.app:id/search" class="android.widget.EditText" package="com.example.app" content-desc="" clickable="true" enabled="true" scrollable="false" bounds="[42,120][980,188]" />
    <node index="1" text="Submit" resource-id="com.example.app:id/submit" class="android.widget.Button" package="com.example.app" content-desc="" clickable="true" enabled="true" scrollable="false" bounds="[800,1700][1030,1800]" />
    <node index="2" text="Results" resource-id="com.example.app:id/list" class="androidx.recyclerview.widget.RecyclerView" package="com.example.app" content-desc="" clickable="false" enabled="true" scrollable="true" bounds="[0,220][1080,1600]" />
  </node>
</hierarchy>
"""


def test_builder_extracts_elements_from_uiautomator_xml():
    state = UIStateBuilder().from_uiautomator_xml(
        SAMPLE_XML,
        activity="com.example.app/.MainActivity",
        screenshot_path="runs/demo/screenshot.png",
    )

    assert state.app_package == "com.example.app"
    assert state.activity == "com.example.app/.MainActivity"
    assert state.screenshot_path == "runs/demo/screenshot.png"
    assert len(state.elements) == 3

    search = state.elements[0]
    assert search.id == "e1"
    assert search.text == "Search"
    assert search.role == "input_box"
    assert search.bbox == [42, 120, 980, 188]
    assert search.clickable is True
    assert search.editable is True
    assert search.source == ["accessibility"]

    submit = state.elements[1]
    assert submit.role == "button"
    assert submit.clickable is True

    results = state.elements[2]
    assert results.role == "list"
    assert results.scrollable is True


def test_builder_serializes_ui_state_dict():
    state = UIStateBuilder().from_uiautomator_xml(SAMPLE_XML)
    data = state.to_dict()

    assert data["elements"][0]["bbox"] == [42, 120, 980, 188]
    assert "page_semantics" in data
    assert data["page_semantics"]["element_count"] == 3


def test_builder_fuses_ocr_virtual_elements():
    state = UIStateBuilder().from_uiautomator_xml(
        SAMPLE_XML,
        ocr_texts=[OCRText(text="OCR Only", bbox=[500, 500, 650, 550], confidence=0.78)],
    )

    assert len(state.elements) == 4
    assert state.elements[-1].text == "OCR Only"
    assert state.elements[-1].role == "virtual_text"
    assert state.elements[-1].source == ["ocr"]
