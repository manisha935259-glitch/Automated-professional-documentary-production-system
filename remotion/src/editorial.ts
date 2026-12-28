/**
 * Restrained editorial design system for science documentaries.
 * Palette is intentionally low-saturation; accent colours are semantic, not decorative.
 */
export const editorial = {
  color: {
    ink: "#080F18",
    panel: "#101D29",
    panelRaised: "#162635",
    paper: "#F1EEE6",
    muted: "#A8B4BE",
    mutedDark: "#71818D",
    teal: "#77B7B0",
    tealDeep: "#376F70",
    amber: "#C69A62",
    line: "rgba(220,232,237,0.18)",
    shadow: "rgba(0,0,0,0.42)",
  },
  font: {
    display: "'Arial', 'Helvetica Neue', sans-serif",
    body: "'Arial', 'Helvetica Neue', sans-serif",
    mono: "'Courier New', monospace",
  },
  type: {
    chapterTracking: 4.2,
    titleLineHeight: 1.06,
    bodyLineHeight: 1.48,
  },
  motion: {
    revealFrames: 22,
    imageScaleFrom: 1.075,
    imageScaleTo: 1.015,
  },
} as const;

export const editorialShadow = "0 18px 60px " + editorial.color.shadow;
