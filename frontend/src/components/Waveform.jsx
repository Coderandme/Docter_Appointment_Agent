import { useEffect, useRef } from "react";
import { usePipecatClientMediaTrack } from "@pipecat-ai/client-react";

const BARS = 36;
const AGENT = "#1B6B5D";
const CALLER = "#12282A";

/**
 * Live waveform driven by the actual audio of the call.
 * Each audio track (the agent's voice and the caller's mic) goes into a Web Audio
 * AnalyserNode, which gives us its frequency spectrum ~60 times a second.
 * We draw whoever is louder: green bars for the agent, dark bars for the caller.
 */
export default function Waveform({ active, muted }) {
  const canvasRef = useRef(null);
  const botTrack = usePipecatClientMediaTrack("audio", "bot");
  const micTrack = usePipecatClientMediaTrack("audio", "local");

  useEffect(() => {
    if (!active) return;
    const canvas = canvasRef.current;
    const g = canvas.getContext("2d");
    const audio = new AudioContext();
    audio.resume();

    const analyse = (track) => {
      if (!track) return null;
      const source = audio.createMediaStreamSource(new MediaStream([track]));
      const analyser = audio.createAnalyser();
      analyser.fftSize = 256;
      analyser.smoothingTimeConstant = 0.7;
      source.connect(analyser);
      return analyser;
    };
    const bot = analyse(botTrack);
    const mic = analyse(micTrack);
    const botBins = new Uint8Array(128);
    const micBins = new Uint8Array(128);
    const heights = new Array(BARS).fill(0.04);
    const half = BARS / 2;

    // Mean loudness of the speech frequencies (0..1)
    const loudness = (bins) => bins.slice(2, 40).reduce((a, b) => a + b, 0) / (38 * 255);

    let raf;
    const draw = () => {
      const { width, height } = canvas.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      if (canvas.width !== Math.round(width * dpr)) {
        canvas.width = Math.round(width * dpr);
        canvas.height = Math.round(height * dpr);
      }
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      g.clearRect(0, 0, width, height);

      bot?.getByteFrequencyData(botBins);
      mic?.getByteFrequencyData(micBins);
      if (muted) micBins.fill(0);
      const agentLouder = loudness(botBins) >= loudness(micBins);
      const bins = agentLouder ? botBins : micBins;

      // Low frequencies in the middle, higher ones towards both edges (mirrored).
      const gap = 3;
      const barW = (width - gap * (BARS - 1)) / BARS;
      g.fillStyle = agentLouder ? AGENT : CALLER;
      for (let j = 0; j < half; j++) {
        const value = (bins[2 + j * 2] + bins[3 + j * 2]) / 510; // 0..1
        const target = 0.04 + Math.min(1, value * 1.3) * 0.96;
        for (const i of [half - 1 - j, half + j]) {
          heights[i] += (target - heights[i]) * 0.35;
          const h = Math.max(3, heights[i] * height);
          const x = i * (barW + gap);
          g.beginPath();
          g.roundRect(x, (height - h) / 2, barW, h, Math.min(2, barW / 2));
          g.fill();
        }
      }
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);

    return () => {
      cancelAnimationFrame(raf);
      audio.close();
    };
  }, [active, botTrack, micTrack, muted]);

  return <canvas ref={canvasRef} className="wave" aria-hidden="true" />;
}
