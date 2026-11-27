import React from "react";
import ReactDOM from "react-dom/client";
import { PipecatClient } from "@pipecat-ai/client-js";
import { PipecatClientAudio, PipecatClientProvider } from "@pipecat-ai/client-react";
import { SmallWebRTCTransport } from "@pipecat-ai/small-webrtc-transport";

import App from "./App.jsx";
import ErrorBoundary from "./components/ErrorBoundary.jsx";
import "./styles.css";

// One Pipecat client for the whole page. When a call starts it sends the
// WebRTC offer to our server's /api/offer, which starts a bot for this call.
const client = new PipecatClient({
  transport: new SmallWebRTCTransport({
    webrtcRequestParams: { endpoint: "/api/offer" },
  }),
  enableMic: true,
  enableCam: false,
});

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <PipecatClientProvider client={client}>
      <ErrorBoundary>
        <App />
      </ErrorBoundary>
      {/* Plays the agent's voice */}
      <PipecatClientAudio />
    </PipecatClientProvider>
  </React.StrictMode>,
);
