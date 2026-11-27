// Call sounds. The ring tone is generated with the Web Audio API. The hang-up
// sound is a recording (public/sounds/hang-up.mp3, "Phone Hang Up" from the
// freesound_community collection on Pixabay), with a generated fallback.

const hangUpSound = new Audio("/sounds/hang-up.mp3");
hangUpSound.preload = "auto";
hangUpSound.volume = 0.8;

let ctx;
let ringTimer;
let enabled = true;

const audio = () => (ctx ??= new (window.AudioContext || window.webkitAudioContext)());

function beep(freqs, duration, gain = 0.05) {
  if (!enabled) return;
  try {
    const c = audio();
    const g = c.createGain();
    const t = c.currentTime;
    g.gain.setValueAtTime(0, t);
    g.gain.linearRampToValueAtTime(gain, t + 0.02);
    g.gain.setValueAtTime(gain, t + duration - 0.05);
    g.gain.linearRampToValueAtTime(0, t + duration);
    g.connect(c.destination);
    for (const f of freqs) {
      const o = c.createOscillator();
      o.frequency.value = f;
      o.connect(g);
      o.start(t);
      o.stop(t + duration);
    }
  } catch {
    /* audio not available */
  }
}

/** A short burst of filtered noise: sounds like a plastic "clack". */
function clack(c, at, { freq = 2500, duration = 0.035, gain = 0.6 } = {}) {
  const length = Math.floor(c.sampleRate * duration);
  const buffer = c.createBuffer(1, length, c.sampleRate);
  const data = buffer.getChannelData(0);
  for (let i = 0; i < length; i++) data[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / length, 3);
  const source = c.createBufferSource();
  const filter = c.createBiquadFilter();
  const g = c.createGain();
  filter.type = "bandpass";
  filter.frequency.value = freq;
  filter.Q.value = 1.2;
  g.gain.value = gain;
  source.buffer = buffer;
  source.connect(filter).connect(g).connect(c.destination);
  source.start(at);
}

/** A low "thud": a sine wave that drops in pitch and dies away quickly. */
function thud(c, at) {
  const o = c.createOscillator();
  const g = c.createGain();
  o.frequency.setValueAtTime(140, at);
  o.frequency.exponentialRampToValueAtTime(55, at + 0.12);
  g.gain.setValueAtTime(0.35, at);
  g.gain.exponentialRampToValueAtTime(0.001, at + 0.14);
  o.connect(g).connect(c.destination);
  o.start(at);
  o.stop(at + 0.15);
}

/** A landline receiver being put back in its cradle: thud + clack, then the hook-switch click. */
function receiverDown() {
  if (!enabled) return;
  try {
    const c = audio();
    const t = c.currentTime + 0.01;
    thud(c, t);                                                   // handset lands
    clack(c, t, { freq: 1800, duration: 0.045, gain: 0.7 });      // plastic on plastic
    clack(c, t + 0.022, { freq: 3200, duration: 0.02, gain: 0.25 }); // tiny rattle
    clack(c, t + 0.11, { freq: 2600, duration: 0.025, gain: 0.45 }); // hook switch clicks down
  } catch {
    /* audio not available */
  }
}

export const Tones = {
  ring(on) {
    clearInterval(ringTimer);
    if (!on) return;
    const burst = () => {
      beep([400, 450], 0.4);
      setTimeout(() => beep([400, 450], 0.4), 600);
    };
    burst();
    ringTimer = setInterval(burst, 2000);
  },
  /** Hang-up: a recorded landline receiver being put down (falls back to the generated one). */
  hangUp() {
    if (!enabled) return;
    hangUpSound.currentTime = 0;
    hangUpSound.play().catch(receiverDown);
  },
  setEnabled(on) {
    enabled = on;
    if (!on) clearInterval(ringTimer);
  },
};
