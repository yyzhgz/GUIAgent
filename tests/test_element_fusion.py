from mobile_agent.core.schema import OCRText, UIElement
from mobile_agent.ui_state.element_fusion import ElementFusion


def test_tree_elements_are_kept_and_ocr_source_is_added_on_match():
    tree = [
        UIElement(
            id="e1",
            text="Search",
            role="input_box",
            bbox=[40, 100, 300, 160],
            clickable=True,
            editable=True,
            source=["accessibility"],
            confidence=1.0,
        )
    ]
    ocr = [OCRText(text="Search", bbox=[45, 105, 295, 155], confidence=0.86)]

    fused = ElementFusion().fuse(tree, ocr)

    assert len(fused) == 1
    assert fused[0].text == "Search"
    assert fused[0].source == ["accessibility", "ocr"]
    assert fused[0].role == "input_box"


def test_ocr_only_text_becomes_virtual_element():
    tree = [
        UIElement(
            id="e1",
            text="Search",
            role="input_box",
            bbox=[40, 100, 300, 160],
            source=["accessibility"],
        )
    ]
    ocr = [OCRText(text="OCR Only", bbox=[500, 500, 650, 550], confidence=0.72)]

    fused = ElementFusion().fuse(tree, ocr)

    assert len(fused) == 2
    assert fused[0].source == ["accessibility"]
    assert fused[1].id == "e2"
    assert fused[1].text == "OCR Only"
    assert fused[1].role == "virtual_text"
    assert fused[1].source == ["ocr"]
    assert fused[1].confidence == 0.72

