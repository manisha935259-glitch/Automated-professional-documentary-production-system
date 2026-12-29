import React from "react";
import {
  AbsoluteFill, Audio, Easing, Img, Sequence, Video, interpolate, spring, staticFile,
  useCurrentFrame, useVideoConfig,
} from "remotion";
import { editorial, editorialShadow } from "./editorial";

export type ChartPoint = { label: string; value: number };
export type RouteMapPoint = { id: string; label: string; lat: number; lon: number };
export type DocumentaryScene = {
  id: string; chapter: string; title: string; caption?: string; duration_seconds: number;
  visual_src?: string; video_src?: string; audio_src?: string;
  visual_style?: {
    archetype?: string; motion_preset?: string; mask_preset?: string;
    grade_preset?: string; layout?: string; transition_in?: string; transition_out?: string;
  };
  chart?: { title: string; unit?: string; points: ChartPoint[] };
  diagram?: { title: string; nodes: { id: string; label: string }[] };
  callouts?: { label: string; detail?: string; x: number; y: number }[];
  route_map?: { title: string; points: RouteMapPoint[] };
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
    // Each scene is rendered as its own frame-aligned Sequence below.
    // Sum the same per-scene frame allocation here; ceil(total seconds) can
    // truncate the final scenes when several individual scenes round upward.
    durationInFrames: Math.max(1, props.scenes.reduce(
      (sum, scene) => sum + Math.max(1, Math.ceil(Math.max(0.5, scene.duration_seconds) * fps)),
      0,
    )),
  };
};

const SceneCard: React.FC<{ scene: DocumentaryScene; index: number; total: number }> = ({ scene, index, total }) => {
  const frame = useCurrentFrame();
  const { fps, width, height, durationInFrames } = useVideoConfig();
  const entrance = spring({ frame, fps, config: { damping: 24, stiffness: 82, mass: 0.9 } });
  const titleY = interpolate(entrance, [0, 1], [30, 0]);
  const titleOpacity = interpolate(frame, [0, 14], [0, 1], { extrapolateRight: "clamp" });
  const reveal = interpolate(frame, [0, editorial.motion.revealFrames], [0, 100], {
    extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic),
  });
  const progress = interpolate(frame, [0, Math.max(1, durationInFrames)], [0, 1], {
    extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.quad),
  });
  const motionPreset = scene.visual_style?.motion_preset ?? "subtle_dolly";
  const sceneFrames = Math.max(1, Math.ceil(Math.max(0.5, scene.duration_seconds) * fps));
  const zoomOut = motionPreset === "measured_camera_drift";
  const detailPush = motionPreset === "slow_detail_push";
  const imageScale = interpolate(frame, [0, sceneFrames], zoomOut
    ? [1.07, 1.015]
    : detailPush ? [1.12, 1.22] : [1.015, 1.075],
    { extrapolateRight: "clamp" });
  const panX = interpolate(frame, [0, sceneFrames], motionPreset === "measured_camera_drift"
    ? [1.2, -1.2] : motionPreset === "slow_detail_push" ? [-1.4, 1.4] : [0, 0.6],
    { extrapolateRight: "clamp" });
  const panY = interpolate(frame, [0, sceneFrames], motionPreset === "slow_detail_push"
    ? [0.8, -0.8] : [0, 0], { extrapolateRight: "clamp" });
  const transitionFrames = sceneFrames >= 3
    ? Math.min(Math.round(fps * 0.35), Math.floor(sceneFrames / 3)) : 0;
  const fadeIn = scene.visual_style?.transition_in === "dissolve";
  const fadeOut = scene.visual_style?.transition_out === "dissolve";
  // The current sequential renderer fades through the background; it does not
  // claim a true overlapping cross-dissolve between two footage clips.
  const transitionOpacity = transitionFrames > 0 ? interpolate(frame,
    [0, transitionFrames, sceneFrames - transitionFrames, sceneFrames],
    [fadeIn ? 0 : 1, 1, 1, fadeOut ? 0 : 1],
    { extrapolateLeft: "clamp", extrapolateRight: "clamp" }) : 1;
  const gradePreset = scene.visual_style?.grade_preset ?? "neutral_documentary";
  const photoFilter = gradePreset === "warm_neutral"
    ? "saturate(.82) sepia(.08) contrast(1.06) brightness(.8)"
    : gradePreset === "cool_neutral"
      ? "saturate(.72) hue-rotate(5deg) contrast(1.1) brightness(.76)"
      : "saturate(.78) contrast(1.08) brightness(.78)";
  const maskPreset = scene.visual_style?.mask_preset ?? "soft_directional_reveal";
  const photoClip = maskPreset === "soft_directional_reveal"
    ? "inset(0 " + (100 - reveal) + "% 0 0)"
    : "inset(" + (100 - reveal) + "% 0 0 0)";
  const chartValues = scene.chart ? scene.chart.points.map((point) => point.value) : [];
  const max = Math.max(1, ...chartValues);
  const sidePanel = Boolean(scene.chart || scene.diagram || scene.route_map);
  const titleWidth = sidePanel ? "58%" : "78%";
  const titleSize = Math.min(width * (sidePanel ? 0.054 : 0.062), height * 0.105);

  return (
    <AbsoluteFill style={{ backgroundColor: editorial.color.ink, color: editorial.color.paper, fontFamily: editorial.font.body, opacity: transitionOpacity }}>
      {scene.audio_src ? <Audio src={staticFile(scene.audio_src)} /> : null}
      {scene.video_src || scene.visual_src ? (
        <AbsoluteFill style={{ overflow: "hidden" }}>
          {scene.video_src ? (
            <Video src={staticFile(scene.video_src)} muted volume={0} style={{
              width, height, objectFit: "cover", transform: "scale(" + imageScale + ") translate(" + panX + "%," + panY + "%)",
              filter: photoFilter, clipPath: photoClip,
            }} />
          ) : scene.visual_src ? (
            <Img src={staticFile(scene.visual_src)} style={{
              width, height, objectFit: "cover", transform: "scale(" + imageScale + ")",
              filter: photoFilter, clipPath: photoClip,
            }} />
          ) : null}
          <AbsoluteFill style={{
            background: "linear-gradient(90deg, rgba(5,12,19,.92) 0%, rgba(5,12,19,.58) 48%, rgba(5,12,19,.18) 100%), linear-gradient(0deg, rgba(5,12,19,.82) 0%, transparent 58%)",
          }} />
        </AbsoluteFill>
      ) : (
        <AbsoluteFill style={{ background: "radial-gradient(ellipse at 76% 36%, #203847 0%, #142633 38%, #080F18 78%)" }} />
      )}

      {scene.callouts?.map((callout, calloutIndex) => {
        const calloutEntrance = spring({
          frame: Math.max(0, frame - calloutIndex * 8), fps,
          config: { damping: 26, stiffness: 76, mass: 0.9 },
        });
        const calloutOpacity = interpolate(calloutEntrance, [0, 1], [0, 1]);
        const calloutShift = interpolate(calloutEntrance, [0, 1], [10, 0]);
        return (
          <div key={callout.label + calloutIndex} style={{
            position: "absolute", left: callout.x + "%", top: callout.y + "%",
            maxWidth: width * 0.24, minWidth: width * 0.13,
            opacity: calloutOpacity, transform: "translateY(" + calloutShift + "px)",
            pointerEvents: "none",
          }}>
            <div style={{
              width: 9, height: 9, borderRadius: "50%",
              background: editorial.color.amber, border: "2px solid #F1EEE6",
              boxShadow: "0 0 0 5px rgba(205,166,108,.18)",
              marginBottom: 9,
            }} />
            <div style={{
              borderLeft: "2px solid " + editorial.color.amber,
              padding: "7px 11px", background: "rgba(7,15,22,.88)",
              boxShadow: "0 8px 26px rgba(0,0,0,.22)",
            }}>
              <div style={{
                color: editorial.color.paper, fontSize: Math.max(12, width * 0.013),
                fontWeight: 700, lineHeight: 1.25, overflowWrap: "anywhere",
              }}>{callout.label}</div>
              {callout.detail ? <div style={{
                marginTop: 5, color: "#C5D0D2", fontSize: Math.max(10, width * 0.010),
                lineHeight: 1.35, overflowWrap: "anywhere",
              }}>{callout.detail}</div> : null}
            </div>
          </div>
        );
      }) : null}

      <AbsoluteFill style={{
        padding: (height * 0.075) + "px " + (width * 0.075) + "px",
        justifyContent: "space-between", boxSizing: "border-box",
      }}>
        <div style={{
          display: "flex", justifyContent: "space-between", alignItems: "center",
          fontSize: Math.max(11, width * 0.012), letterSpacing: editorial.type.chapterTracking,
          color: editorial.color.muted, textTransform: "uppercase",
        }}>
          <span>{scene.chapter}</span>
          <span style={{ fontFamily: editorial.font.mono, letterSpacing: 3 }}>
            {String(index + 1).padStart(2, "0")} / {String(total).padStart(2, "0")}
          </span>
        </div>

        <div style={{
          display: "flex", alignItems: "center", justifyContent: "space-between",
          gap: width * 0.045, width: "100%", minHeight: height * 0.58,
        }}>
          <div style={{
            flex: "0 1 " + titleWidth, minWidth: 0, maxWidth: titleWidth,
            transform: "translateY(" + titleY + "px)", opacity: titleOpacity,
          }}>
            <div style={{
              width: 54, height: 3, backgroundColor: editorial.color.teal,
              marginBottom: Math.max(18, height * 0.035),
            }} />
            <div style={{
              fontSize: titleSize, fontWeight: 700, lineHeight: editorial.type.titleLineHeight,
              letterSpacing: -1.1, textShadow: "0 4px 28px rgba(0,0,0,.38)",
              overflowWrap: "break-word", wordBreak: "normal",
            }}>{scene.title}</div>
            {scene.caption ? (
              <div style={{
                marginTop: height * 0.032, paddingLeft: 16,
                borderLeft: "2px solid " + editorial.color.amber,
                fontSize: Math.min(width * 0.019, height * 0.034),
                lineHeight: editorial.type.bodyLineHeight, color: "#D0D7D9",
                maxWidth: "96%", overflowWrap: "break-word",
              }}>{scene.caption}</div>
            ) : null}
          </div>

          {scene.chart ? (
            <div style={{
              flex: "0 0 32%", minWidth: 0, boxSizing: "border-box",
              padding: width * 0.022, border: "1px solid " + editorial.color.line,
              borderRadius: 12, background: "rgba(10,20,29,.88)", boxShadow: editorialShadow,
            }}>
              <div style={{
                fontSize: width * 0.017, fontWeight: 700, marginBottom: 20,
                color: editorial.color.paper, overflowWrap: "break-word",
              }}>{scene.chart.title}</div>
              <div style={{ display: "flex", alignItems: "end", gap: width * 0.012, height: height * 0.23 }}>
                {scene.chart.points.map((point, pointIndex) => {
                  const barEntrance = spring({
                    frame: Math.max(0, frame - pointIndex * 5), fps,
                    config: { damping: 24, stiffness: 88, mass: 0.82 },
                  });
                  const barProgress = interpolate(barEntrance, [0, 1], [0, 1]);
                  const barHeight = Math.max(2, (point.value / max) * 82 * progress * barProgress);
                  return (
                    <div key={point.label} style={{
                      flex: 1, minWidth: 0, height: "100%", display: "flex",
                      flexDirection: "column", justifyContent: "end", alignItems: "center", gap: 9,
                      opacity: interpolate(barEntrance, [0, 1], [0.35, 1]),
                    }}>
                      <div style={{
                        width: "100%", height: barHeight + "%", minHeight: 2,
                        background: "linear-gradient(180deg,#A7C9C2 0%,#477D7A 100%)",
                        borderTop: "1px solid rgba(241,238,230,.55)",
                        borderRadius: "2px 2px 0 0",
                        boxShadow: "0 0 18px rgba(119,183,176,.10)",
                      }} />
                      <div style={{
                        fontSize: width * 0.011, color: editorial.color.muted,
                        fontFamily: editorial.font.mono, fontVariantNumeric: "tabular-nums",
                      }}>{point.label}</div>
                    </div>
                  );
                })}
              </div>
              {scene.chart.unit ? <div style={{
                marginTop: 14, fontSize: width * 0.01, color: editorial.color.mutedDark,
                letterSpacing: 1.2, textTransform: "uppercase",
              }}>{scene.chart.unit}</div> : null}
            </div>
          ) : null}


          {scene.route_map ? (() => {
            const points = scene.route_map!.points;
            const lons = points.map((point) => point.lon), lats = points.map((point) => point.lat);
            const minLon = Math.min(...lons), maxLon = Math.max(...lons);
            const minLat = Math.min(...lats), maxLat = Math.max(...lats);
            const lonSpan = Math.max(0.0001, maxLon - minLon), latSpan = Math.max(0.0001, maxLat - minLat);
            const projected = points.map((point) => ({
              x: 34 + ((point.lon - minLon) / lonSpan) * 332,
              y: 28 + (1 - (point.lat - minLat) / latSpan) * 214,
            }));
            const path = projected.map((point, i) => (i ? "L " : "M ") + point.x + " " + point.y).join(" ");
            return (
              <div style={{ flex: "0 0 36%", minWidth: 0, boxSizing: "border-box",
                padding: width * 0.018, borderRadius: 12, background: "rgba(10,20,29,.92)",
                border: "1px solid " + editorial.color.line, boxShadow: editorialShadow }}>
                <div style={{ fontSize: width * 0.016, marginBottom: 10, fontWeight: 700,
                  color: editorial.color.paper }}>{scene.route_map!.title}</div>
                <svg viewBox="0 0 400 270" width="100%" role="img" aria-label={scene.route_map!.title}>
                  {[0,1,2,3].map((line) => <g key={line} stroke="rgba(153,180,185,.13)" strokeWidth="1">
                    <path d={"M 20 " + (35 + line * 65) + " H 380"} />
                    <path d={"M " + (40 + line * 105) + " 15 V 255"} />
                  </g>)}
                  <path d={path} fill="none" stroke="#D1A66C" strokeWidth="3.5"
                    strokeLinecap="round" strokeLinejoin="round" strokeDasharray="520"
                    strokeDashoffset={interpolate(frame, [8,38], [520,0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })} />
                  {projected.map((point, i) => {
                    const entrance = spring({ frame: Math.max(0, frame - 12 - i * 9), fps,
                      config: { damping: 24, stiffness: 105, mass: 0.75 } });
                    return <g key={points[i].id} opacity={interpolate(entrance,[0,1],[0,1])}>
                      <circle cx={point.x} cy={point.y} r="10" fill="#183D43" stroke="#A7C9C2" strokeWidth="2" />
                      <text x={point.x} y={point.y+4} textAnchor="middle" fill="#F1EEE6" fontSize="11">{i+1}</text>
                      <text x={point.x} y={point.y-16} textAnchor="middle" fill="#E5E9E7" fontSize="11">{points[i].label}</text>
                    </g>;
                  })}
                </svg>
                <div style={{ display: "flex", flexWrap: "wrap", gap: 8, marginTop: 4,
                  color: editorial.color.muted, fontSize: width * 0.0095 }}>
                  {points.map((point,i) => <span key={point.id}>{i+1}. {point.label}</span>)}
                </div>
              </div>
            );
          })() : null}

          {scene.diagram ? (
            <div style={{
              flex: "0 0 32%", minWidth: 0, boxSizing: "border-box",
              padding: width * 0.022, borderRadius: 12,
              background: "rgba(10,20,29,.88)", border: "1px solid " + editorial.color.line,
              boxShadow: editorialShadow,
            }}>
              <div style={{
                fontSize: width * 0.017, marginBottom: 20, fontWeight: 700,
                color: editorial.color.paper, overflowWrap: "break-word",
              }}>{scene.diagram.title}</div>
              {scene.diagram.nodes.map((node, nodeIndex) => {
                const nodeFrame = Math.max(0, frame - nodeIndex * 7);
                const nodeEntrance = spring({
                  frame: nodeFrame, fps,
                  config: { damping: 22, stiffness: 110, mass: 0.72 },
                });
                const nodeOpacity = interpolate(nodeEntrance, [0, 1], [0, 1]);
                const nodeShift = interpolate(nodeEntrance, [0, 1], [12, 0]);
                const connectorProgress = nodeIndex < scene.diagram!.nodes.length - 1
                  ? interpolate(frame, [nodeIndex * 7 + 5, nodeIndex * 7 + 15], [0, 1], {
                    extrapolateLeft: "clamp", extrapolateRight: "clamp",
                  })
                  : 0;
                return (
                  <div key={node.id} style={{ position: "relative", minWidth: 0 }}>
                    <div style={{
                      display: "flex", alignItems: "center", gap: 12, minWidth: 0,
                      opacity: nodeOpacity, transform: "translateY(" + nodeShift + "px)",
                    }}>
                      <div style={{
                        flex: "0 0 30px", height: 30, display: "grid", placeItems: "center",
                        borderRadius: 15, background: editorial.color.tealDeep,
                        border: "1px solid " + editorial.color.teal,
                        color: editorial.color.paper, fontFamily: editorial.font.mono, fontSize: 13,
                      }}>{nodeIndex + 1}</div>
                      <div style={{
                        minWidth: 0, fontSize: width * 0.013, lineHeight: 1.35,
                        color: "#DCE3E4", overflowWrap: "anywhere",
                      }}>{node.label}</div>
                    </div>
                    {nodeIndex < scene.diagram!.nodes.length - 1 ? (
                      <div style={{
                        position: "relative", marginLeft: 14, height: 13, width: 2,
                        background: "rgba(119,183,176,.18)", overflow: "hidden",
                      }}>
                        <div style={{
                          width: 2, height: (connectorProgress * 100) + "%",
                          background: editorial.color.teal,
                        }} />
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </div>
          ) : null}
        </div>

        <div style={{ height: 2, background: "rgba(220,232,237,.2)", width: "100%" }}>
          <div style={{ width: (progress * 100) + "%", height: 2, background: editorial.color.teal }} />
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const DocumentaryPreview: React.FC<DocumentaryProps> = ({ scenes }) => {
  const { fps } = useVideoConfig();
  let offset = 0;
  const sequences = scenes.map((scene, index) => {
    const duration = Math.max(1, Math.ceil(Math.max(0.5, scene.duration_seconds) * fps));
    const from = offset;
    offset += duration;
    return (
      <Sequence key={scene.id} from={from} durationInFrames={duration}>
        <SceneCard scene={scene} index={index} total={scenes.length} />
      </Sequence>
    );
  });
  return <AbsoluteFill>{sequences}</AbsoluteFill>;
};
