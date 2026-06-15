# UI State Schema

The agent should reason over structured UI State instead of raw screenshots alone.

```json
{
  "screen_id": "home_001",
  "app_package": "com.example.app",
  "activity": "MainActivity",
  "timestamp": "2026-06-13T14:00:00+00:00",
  "screenshot_path": "runs/task_001/screens/step_001.png",
  "elements": [
    {
      "id": "e1",
      "text": "Search",
      "role": "input_box",
      "bbox": [42, 120, 980, 188],
      "clickable": true,
      "editable": true,
      "scrollable": false,
      "enabled": true,
      "source": ["accessibility", "ocr"],
      "confidence": 0.91
    }
  ],
  "page_semantics": {
    "page_type": "search_page",
    "has_popup": false
  }
}
```

Phase 2 writes the latest parsed state to:

```text
states/current_ui_state.json
```

The file is generated from `uiautomator dump` XML and optional OCR results. It includes `elements`, `bbox`, `text`, `role`, `clickable`, `editable`, `scrollable`, `enabled`, `source`, and `confidence`.

Phase 3 fusion behavior:

- Accessibility Tree elements are kept as normal UI elements.
- OCR detections overlapping tree elements add `"ocr"` to the element `source`.
- OCR detections that do not match any tree element become `role: "virtual_text"` elements.
