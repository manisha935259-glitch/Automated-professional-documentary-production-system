import React from "react";
import { Composition } from "remotion";
import { DocumentaryPreview, calculateDocumentaryMetadata, defaultDocumentaryProps } from "./video";

export const RemotionRoot: React.FC = () => (
  <Composition id="DocumentaryPreview" component={DocumentaryPreview}
    width={1920} height={1080} fps={30} durationInFrames={300}
    defaultProps={defaultDocumentaryProps} calculateMetadata={calculateDocumentaryMetadata} />
);
