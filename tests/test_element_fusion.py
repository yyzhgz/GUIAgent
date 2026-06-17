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


def test_ocr_search_text_becomes_clickable_virtual_button():
    fused = ElementFusion().fuse([], [OCRText(text="Search", bbox=[1000, 1800, 1160, 1880], confidence=0.81)])

    assert fused[0].text == "Search"
    assert fused[0].role == "text_button"
    assert fused[0].clickable is True
    assert fused[0].source == ["ocr"]


def test_infers_ime_search_button_between_clear_text_and_switch_ime():
    ocr = [
        OCRText(text="Clear", bbox=[393, 1793, 451, 1812], confidence=0.96),
        OCRText(text="Text", bbox=[457, 1794, 506, 1812], confidence=0.96),
        OCRText(text="Switch", bbox=[992, 1793, 1065, 1812], confidence=0.96),
        OCRText(text="IME", bbox=[1074, 1794, 1115, 1812], confidence=0.96),
    ]

    fused = ElementFusion().fuse([], ocr)
    search = next(element for element in fused if element.text == "Search")

    assert search.role == "text_button"
    assert search.clickable is True
    assert search.source == ["ocr", "inferred"]
    assert 650 <= (search.bbox[0] + search.bbox[2]) // 2 <= 850


def test_infers_ime_search_button_when_page_also_has_search_text():
    tree = [
        UIElement(
            id="e1",
            text="虎牙微凉",
            role="input_box",
            bbox=[98, 58, 1158, 114],
            clickable=True,
            editable=True,
            source=["accessibility"],
        ),
        UIElement(
            id="e2",
            text="历史搜索",
            role="text",
            bbox=[28, 138, 1172, 176],
            clickable=False,
            source=["accessibility"],
        ),
        UIElement(
            id="e3",
            text="",
            role="keyboard",
            bbox=[0, 1400, 1200, 1878],
            clickable=False,
            source=["accessibility"],
        ),
    ]
    ocr = [
        OCRText(text="搜索", bbox=[86, 146, 127, 170], confidence=0.96),
        OCRText(text="Clear", bbox=[393, 1793, 451, 1812], confidence=0.96),
        OCRText(text="Text", bbox=[457, 1794, 506, 1812], confidence=0.96),
        OCRText(text="Switch", bbox=[992, 1793, 1065, 1812], confidence=0.96),
        OCRText(text="IME", bbox=[1074, 1794, 1115, 1812], confidence=0.96),
    ]

    fused = ElementFusion().fuse(tree, ocr)
    inferred = [element for element in fused if element.text == "Search" and "inferred" in element.source]

    assert len(inferred) == 1
    assert inferred[0].clickable is True
    assert inferred[0].bbox[1] >= 1700
