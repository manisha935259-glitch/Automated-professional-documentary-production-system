# Phase 3 — Data-Driven Chart Graphics

## Supported JSON input

The original top-level documentary JSON schema is unchanged. A beat may optionally include chart data inside its existing `show.data` object:

```json
{
  "show": {
    "type": "chart",
    "scene": "Compare the two measured values",
    "data": {
      "chart": {
        "type": "bar",
        "title": "Measured distance",
        "unit": "km",
        "points": [
          {"label": "A", "value": 12},
          {"label": "B", "value": 18},
          {"label": "C", "value": 9}
        ]
      }
    }
  }
}
```

- Supported chart types: `bar` and `line`.
- Each chart requires a title and 2–6 points.
- Every point requires a unique short label and a finite, non-negative numeric value.
- `unit` is optional.
- The renderer uses only the values explicitly supplied in the JSON. It does not research, estimate, interpolate, or invent scientific measurements.

## Implemented

- Scene assembly preserves the original `show.data` object in the visual direction metadata.
- The Pillow graphics layer validates chart structure and draws a chart panel into the transparent scene overlay.
- The FFmpeg compositor burns that panel into the MP4 alongside the chapter/title lower-third.
- Render output records how many scenes contained a chart.

## Structured process diagrams

A separate scene may use `show.data.diagram` for a linear process diagram. It requires a title, 2–5 unique node IDs/labels, and one explicit edge connecting each node to the next. Full schema: `docs/phases/PHASE_03_DIAGRAM_GRAPHICS.md`.

## Current limits

- No pie charts, scatter plots, dual axes, uncertainty bands, logarithmic axes or animated data transitions.
- The current chart is a static panel for a whole beat.
- A chart that is malformed or uses an unsupported type fails the graphics stage instead of silently rendering misleading content.
- Scientific accuracy and source attribution for chart values remain dependent on the supplied JSON and research/evidence workflow.
