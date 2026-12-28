import React from "react";
import {
  AbsoluteFill, Audio, Easing, Img, Sequence, interpolate, spring, staticFile, useCurrentFrame, useVideoConfig,
} from "remotion";

export type ChartPoint = { label: string; value: number };
export type DocumentaryScene = {
  id: string; chapter: string; title: string; caption?: string; duration_seconds: number;
  visual_src?: string;
  audio_src?: string;
  chart?: { title: string; unit?: string; points: ChartPoint[] };
  diagram?: { title: string; nodes: { id: string; label: string }[] };
};
export type DocumentaryProps = { title: string; scenes: DocumentaryScene[]; fps?: number };

export const defaultDocumentaryProps: DocumentaryProps = {
  title: "Documentary preview",
  scenes: [{
    id: "opening", chapter: "INTRODUCTION", title: "A question worth exploring",
    caption: "A cinematic motion-graphics preview.", duration_seconds: 6,
    chart: { title: "Illustrative values", unit: "index",
      points: [{ label: "A", value: 4 }, { label: "B", value: 7 }, { label: "C", value: 5 }] },
  }],
};

export const calculateDocumentaryMetadata = ({ props }: { props: DocumentaryProps }) => {
  const fps = props.fps ?? 30;
  return {
    fps,
    durationInFrames: Math.max(1, Math.ceil(
      props.scenes.reduce((sum, scene) => sum + Math.max(0.5, scene.duration_seconds), 0) * fps,
    )),
  };
};

const SceneCard: React.FC<{ scene: DocumentaryScene; index: number; total: number }> = ({ scene, index, total }) => {
  const frame = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  const intro = spring({ frame, fps, config: { damping: 20, stiffness: 90, mass: 0.8 } });
  const titleY = interpolate(intro, [0, 1], [55, 0], { extrapolateRight: "clamp" });
  const titleOpacity = interpolate(frame, [0, 12], [0, 1], { extrapolateRight: "clamp" });
  const progress = interpolate(frame, [0, Math.max(1, scene.duration_seconds * fps)], [0, 1], {
    extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.quad),
  });
  const chartValues = scene.chart ? scene.chart.points.map((point) => point.value) : [];
  const max = Math.max(1, ...chartValues);

  return (
    <AbsoluteFill style={{ backgroundColor: "#07111d", color: "#f4f7fb", fontFamily: "Arial, sans-serif" }}>
      {scene.audio_src ? <Audio src={staticFile(scene.audio_src)} /> : null}
      {scene.visual_src ? (
        <AbsoluteFill>
          <Img src={staticFile(scene.visual_src)} style={{ width, height, objectFit: "cover", opacity: 0.72 }} />
          <AbsoluteFill style={{ background: "linear-gradient(90deg, rgba(3,9,17,.92), rgba(3,9,17,.28)), linear-gradient(0deg, rgba(3,9,17,.78), transparent 55%)" }} />
        </AbsoluteFill>
      ) : (
        <AbsoluteFill style={{ background: "radial-gradient(ellipse at 76% 35%, #17405a 0%, #0b2032 35%, #07111d 75%)" }} />
      )}
      <AbsoluteFill style={{ padding: (height * 0.075) + "px " + (width * 0.075) + "px", justifyContent: "space-between", boxSizing: "border-box" }}>
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", fontSize: width * 0.014, letterSpacing: 4, color: "#a9c2d2" }}>
          <span>{scene.chapter.toUpperCase()}</span>
          <span>{String(index + 1).padStart(2, "0")} / {String(total).padStart(2, "0")}</span>
        </div>
        {/* Text and visual panel use separate flex columns: no title can sit underneath a chart. */}
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: width * 0.045, width: "100%", minHeight: height * 0.58 }}>
          <div style={{ flex: scene.chart || scene.diagram ? "0 1 59%" : "0 1 82%", minWidth: 0, maxWidth: scene.chart || scene.diagram ? "59%" : "82%", transform: "translateY(" + titleY + "px)", opacity: titleOpacity, overflowWrap: "anywhere" }}>
            <div style={{ width: 72, height: 5, backgroundColor: "#5bd0e6", marginBottom: 30 }} />
            <div style={{ fontSize: Math.min(width * 0.056, height * 0.105), fontWeight: 700, lineHeight: 1.08, textShadow: "0 4px 28px rgba(0,0,0,.4)", overflowWrap: "break-word" }}>{scene.title}</div>
            {scene.caption ? <div style={{ marginTop: 26, fontSize: Math.min(width * 0.022, height * 0.038), lineHeight: 1.4, color: "#c5d4df", maxWidth: "100%", overflowWrap: "break-word" }}>{scene.caption}</div> : null}
          </div>
        {scene.chart ? (
          <div style={{ flex: "0 0 32%", minWidth: 0, boxSizing: "border-box", padding: width * 0.022, border: "1px solid rgba(255,255,255,.2)", borderRadius: 18, background: "rgba(4,13,22,.82)" }}>
            <div style={{ fontSize: width * 0.018, fontWeight: 700, marginBottom: 20 }}>{scene.chart.title}</div>
            <div style={{ display: "flex", alignItems: "end", gap: 18, height: height * 0.25 }}>
              {scene.chart.points.map((point) => (
                <div key={point.label} style={{ flex: 1, height: "100%", display: "flex", flexDirection: "column", justifyContent: "end", alignItems: "center", gap: 10 }}>
                  <div style={{ width: "100%", height: Math.max(2, (point.value / max) * 82 * progress) + "%", background: "linear-gradient(180deg,#5bd0e6,#287da0)", borderRadius: "8px 8px 2px 2px" }} />
                  <div style={{ fontSize: width * 0.011, color: "#c5d4df" }}>{point.label}</div>
                </div>
              ))}
            </div>
            {scene.chart.unit ? <div style={{ marginTop: 14, fontSize: width * 0.01, color: "#9eb4c3" }}>{scene.chart.unit}</div> : null}
          </div>
        ) : null}
        {scene.diagram ? (
          <div style={{ position: "absolute", right: width * 0.075, top: height * 0.3, width: width * 0.3, padding: 26, borderRadius: 18, background: "rgba(4,13,22,.82)", border: "1px solid rgba(255,255,255,.2)" }}>
            <div style={{ fontSize: width * 0.018, marginBottom: 22, fontWeight: 700 }}>{scene.diagram.title}</div>
            {scene.diagram.nodes.map((node, nodeIndex) => (
              <div key={node.id} style={{ display: "flex", alignItems: "center", gap: 12, marginBottom: 12 }}>
                <div style={{ width: 34, height: 34, display: "grid", placeItems: "center", borderRadius: 20, background: "#1c6078", color: "white" }}>{nodeIndex + 1}</div>
                <div style={{ fontSize: width * 0.013, color: "#e5edf2" }}>{node.label}</div>
              </div>
            ))}
          </div>
        ) : null}
        <div style={{ height: 3, background: "rgba(255,255,255,.18)", width: "100%" }}>
          <div style={{ width: (progress * 100) + "%", height: 3, background: "#5bd0e6" }} />
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const DocumentaryPreview: React.FC<DocumentaryProps> = ({ scenes }) => {
  const { fps } = useVideoConfig();
  let offset = 0;
  const sequences = scenes.map((scene, index) => {
    const duration = Math.max(1, Math.ceil(scene.duration_seconds * fps));
    const from = offset;
    offset += duration;
    return <Sequence key={scene.id} from={from} durationInFrames={duration}>
      <SceneCard scene={scene} index={index} total={scenes.length} />
    </Sequence>;
  });
  return <AbsoluteFill>{sequences}</AbsoluteFill>;
};
