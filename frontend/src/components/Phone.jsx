import { useEffect, useRef, useState } from "react";
import { RTVIEvent } from "@pipecat-ai/client-js";
import {
  usePipecatClient,
  usePipecatClientMicControl,
  usePipecatConversation,
  useRTVIClientEvent,
} from "@pipecat-ai/client-react";

import { clock, shortDate, time12 } from "../format.js";
import { Tones } from "../tones.js";
import AgentAvatar from "./AgentAvatar.jsx";
import Waveform from "./Waveform.jsx";

const ENDED_SCREEN_MS = 2500;

/**
 * Phone-style call screen.
 *   idle -> ringing (connecting to the bot) -> connected -> ended -> idle
 */
export default function Phone({ lastEvent }) {
  const client = usePipecatClient();
  const { isMicEnabled, enableMic } = usePipecatClientMicControl();
  const { messages } = usePipecatConversation();

  const [phase, setPhase] = useState("idle");
  const [seconds, setSeconds] = useState(0);
  const [callStartedAt, setCallStartedAt] = useState(null);
  const [cards, setCards] = useState([]);
  const [error, setError] = useState(null);
  const [sounds, setSounds] = useState(true);
  const [agentState, setAgentState] = useState("listening"); // listening | thinking | speaking
  const phaseRef = useRef(phase);
  phaseRef.current = phase;
  const goodbyeRef = useRef(null); // null | "requested" | "speaking"  (agent-initiated hang-up)

  // ---------------------------------------------------------------- call lifecycle
  async function startCall() {
    goodbyeRef.current = null;
    setError(null);
    setCards([]);
    setSeconds(0);
    setCallStartedAt(new Date().toISOString());
    setPhase("ringing");
    Tones.ring(true);
    try {
      await client.connect(); // resolves once the bot is ready
      if (!isMicEnabled) enableMic(true);
    } catch (e) {
      console.error("Call failed to connect:", e);
      Tones.ring(false);
      setPhase("idle");
      setError(`Couldn't connect: ${e?.message || e}. Check that server.py is running and the microphone is allowed.`);
    }
  }

  const endCall = () => client.disconnect();

  useRTVIClientEvent(RTVIEvent.BotReady, () => {
    Tones.ring(false);
    setPhase("connected");
    setAgentState("listening");
  });

  // The agent hung up (after the caller said they need nothing else).
  useRTVIClientEvent(RTVIEvent.BotDisconnected, () => {
    if (phaseRef.current === "connected") client.disconnect();
  });

  // ---------------------------------------------------------------- who's talking
  // listening -> (caller stops) thinking -> (agent's voice starts) speaking -> listening
  useRTVIClientEvent(RTVIEvent.UserStartedSpeaking, () => setAgentState("listening"));
  useRTVIClientEvent(RTVIEvent.UserStoppedSpeaking, () => setAgentState("thinking"));
  useRTVIClientEvent(RTVIEvent.LLMFunctionCallStarted, (data) => {
    setAgentState("thinking");
    // The agent decided to hang up: wait for its goodbye, then end the call.
    if (data?.function_name === "end_call") goodbyeRef.current = "requested";
  });
  useRTVIClientEvent(RTVIEvent.BotStartedSpeaking, () => {
    setAgentState("speaking");
    if (goodbyeRef.current === "requested") goodbyeRef.current = "speaking";
  });
  useRTVIClientEvent(RTVIEvent.BotStoppedSpeaking, () => {
    setAgentState("listening");
    if (goodbyeRef.current === "speaking") {
      goodbyeRef.current = null;
      // The browser plays audio slightly behind the server (a jitter buffer), so give
      // the last word time to finish before hanging up.
      setTimeout(() => client.disconnect(), 1000);
    }
  });

  // Only show the "…" bubble if thinking lasts a moment; a flash would look glitchy.
  const [showDots, setShowDots] = useState(false);
  useEffect(() => {
    if (agentState !== "thinking" || phase !== "connected") return setShowDots(false);
    const id = setTimeout(() => setShowDots(true), 500);
    return () => clearTimeout(id);
  }, [agentState, phase]);

  useRTVIClientEvent(RTVIEvent.Disconnected, () => {
    if (phaseRef.current === "idle" || phaseRef.current === "ended") return;
    Tones.ring(false);
    Tones.hangUp();
    setPhase("ended");
    setTimeout(() => setPhase("idle"), ENDED_SCREEN_MS);
  });

  // Call timer
  useEffect(() => {
    if (phase !== "connected") return;
    const id = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(id);
  }, [phase]);

  // A booking/cancellation during the call shows up as a card in the phone.
  useEffect(() => {
    if (lastEvent && phaseRef.current === "connected") {
      setCards((c) => [...c, { ...lastEvent, createdAt: lastEvent.receivedAt }]);
    }
  }, [lastEvent]);

  // ---------------------------------------------------------------- transcript
  // Messages and booking cards in one list, ordered by time. Items wrap the original
  // objects rather than spreading them, so their fields can't collide with `kind`/`at`.
  const transcript = [
    ...messages
      .filter((m) => (m.role === "user" || m.role === "assistant") && m.createdAt >= callStartedAt)
      .map((m) => ({ kind: "message", at: m.createdAt, message: m })),
    ...cards.map((c) => ({ kind: "card", at: c.createdAt, event: c })),
  ].sort((a, b) => a.at.localeCompare(b.at));

  const scrollRef = useRef(null);
  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [messages, cards, showDots]);

  const STATE_LABEL = { listening: "Listening", thinking: "Thinking", speaking: "Speaking" };
  const status =
    phase === "ringing"
      ? "Ringing…"
      : phase === "ended"
        ? "Call ended"
        : `${clock(seconds)} · ${STATE_LABEL[agentState]}`;

  return (
    <div className="phone" data-phase={phase}>
      <div className="screen">
        <div className="notch" />
        <div className="statusbar">
          <span>{new Date().toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}</span>
          <span>5G</span>
        </div>

        {/* Idle: invitation to call */}
        <div className="idle">
          <div className="big-icon">
            <AgentAvatar size={56} />
          </div>
          <h3>Sunrise front desk</h3>
          <p>Check, book or cancel an appointment. Aria will ask for your phone number.</p>
          {error && <p className="call-error">{error}</p>}
          <div className="try">
            <button className="callbtn go" onClick={startCall} aria-label="Try call">
              <PhoneIcon />
            </button>
            Try call
          </div>
        </div>

        {/* Ringing / connected / ended */}
        <div className="call">
          <div className="call-head">
            <div className={`head-avatar ${phase === "connected" ? agentState : ""}`}>
              <AgentAvatar size={34} />
            </div>
            <div className="who">Aria · Sunrise front desk</div>
            <div className="status">{status}</div>
          </div>

          {phase === "ringing" ? (
            <div className="ringing-dots">
              <i />
              <i />
              <i />
            </div>
          ) : (
            <Waveform active={phase === "connected"} muted={!isMicEnabled} />
          )}

          <div className="transcript" ref={scrollRef} aria-live="polite">
            {transcript.map((item) =>
              item.kind === "card" ? (
                <BookingCard key={`card-${item.at}`} event={item.event} />
              ) : (
                <Message key={`${item.message.role}-${item.at}`} message={item.message} />
              ),
            )}
            {showDots && (
              <div className="msg agent thinking" aria-label="Aria is thinking">
                <div className="who">Aria</div>
                <div className="bub">
                  <span className="dots">
                    <i />
                    <i />
                    <i />
                  </span>
                </div>
              </div>
            )}
          </div>

          <div className="controls">
            <button
              className="ctl"
              aria-pressed={!isMicEnabled}
              onClick={() => enableMic(!isMicEnabled)}
              disabled={phase !== "connected"}
            >
              <span className="round">
                <MicIcon size={22} off={!isMicEnabled} />
              </span>
              {isMicEnabled ? "Mute" : "Unmute"}
            </button>
            <button className="callbtn stop" onClick={endCall} aria-label="End call">
              <PhoneIcon hangUp />
            </button>
            <button
              className="ctl"
              aria-pressed={sounds}
              onClick={() => {
                Tones.setEnabled(!sounds);
                setSounds(!sounds);
              }}
            >
              <span className="round">
                <BellIcon off={!sounds} />
              </span>
              Tones
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- pieces

function messageText(message) {
  // Agent messages arrive as { spoken, unspoken } so we can show what has been
  // said so far, with the rest of the sentence fading in as the voice catches up.
  let spoken = "";
  let unspoken = "";
  message.parts.forEach((part, i) => {
    const sep = i > 0 && part.needsSeparator ? " " : "";
    if (part.text && typeof part.text === "object" && "spoken" in part.text) {
      spoken += sep + part.text.spoken;
      unspoken += part.text.unspoken;
    } else {
      spoken += sep + String(part.text ?? "");
    }
  });
  return { spoken, unspoken };
}

function Message({ message }) {
  const { spoken, unspoken } = messageText(message);
  if (!spoken.trim() && !unspoken.trim()) return null;
  const caller = message.role === "user";
  return (
    <div className={`msg ${caller ? "caller" : "agent"} ${message.final ? "final" : ""}`}>
      <div className="who">{caller ? "You" : "Aria"}</div>
      <div className="bub">
        {spoken}
        {unspoken && <span className="unspoken">{unspoken}</span>}
      </div>
    </div>
  );
}

function BookingCard({ event }) {
  const a = event.appointment;
  const cancelled = event.kind === "cancelled";
  return (
    <div className={cancelled ? "confirm x" : "confirm"}>
      <div className="t">{cancelled ? "Appointment cancelled" : "Appointment booked"}</div>
      <div className="d">{a.doctor_name}</div>
      <div className="m">
        {shortDate(a.start_time)}, {time12(a.start_time)} · {a.specialty}
      </div>
    </div>
  );
}

const PhoneIcon = ({ hangUp }) => (
  <svg width="26" height="26" viewBox="0 0 24 24" fill="currentColor" style={hangUp ? { transform: "rotate(135deg)" } : undefined}>
    <path d="M6.6 10.8a15.1 15.1 0 0 0 6.6 6.6l2.2-2.2c.3-.3.7-.4 1-.2 1.1.4 2.3.6 3.6.6.6 0 1 .4 1 1V20c0 .6-.4 1-1 1A17 17 0 0 1 3 4c0-.6.4-1 1-1h3.5c.6 0 1 .4 1 1 0 1.3.2 2.5.6 3.6.1.3 0 .7-.2 1z" />
  </svg>
);

const MicIcon = ({ size, off }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
    <path d="M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3z" />
    <path d="M19 11a7 7 0 0 1-14 0M12 18v3" />
    {off && <path d="M4 4l16 16" />}
  </svg>
);

// Ring / hang-up tones on or off (not the agent's voice).
const BellIcon = ({ off }) => (
  <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
    <path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15z" />
    <path d="M10 20.5a2 2 0 0 0 4 0" />
    {off && <path d="M4 4l16 16" />}
  </svg>
);
