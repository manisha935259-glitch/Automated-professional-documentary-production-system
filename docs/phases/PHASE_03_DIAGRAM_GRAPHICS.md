# Phase 3 — Structured Diagram Graphics

## Supported JSON input

A beat may optionally include a linear process diagram inside its existing `show.data` object:

```json
{
  "show": {
    "type": "diagram",
    "scene": "Show how light becomes an image",
    "data": {
      "diagram": {
        "title": "How light becomes an image",
        "nodes": [
          {"id": "mirror", "label": "Mirror"},
          {"id": "sensor", "label": "Sensor"},
          {"id": "data", "label": "Image data"}
        ],
        "edges": [
          {"from": "mirror", "to": "sensor", "label": "focused light"},
          {"from": "sensor", "to": "data", "label": "signals"}
        ]
      }
    }
  }
}
```

## Implemented

- Scene assembly preserves the supplied `show.data`.
- Pillow draws a structured diagram panel with 2–5 labelled nodes and arrows connecting each node to the next.
- Optional edge labels are rendered below their connector.
- FFmpeg composites the diagram panel into the actual preview MP4.
- Diagram title and count are recorded in the render manifest.
- Invalid node IDs, missing labels, unsupported edge order or malformed diagrams fail clearly rather than silently changing the diagram.

## Current limits

- Only a linear left-to-right process diagram is supported.
- No branching graphs, anatomical/scientific illustration, orbital geometry, maps, 3D models or animated diagram transitions yet.
- A scene can contain one data panel: either a chart or a diagram, not both.
- Diagram correctness depends on the structure supplied in the JSON; the renderer does not independently validate scientific meaning.
