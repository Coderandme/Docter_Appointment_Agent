/** Aria, the receptionist: head and shoulders with a headset. Purely decorative. */
export default function AgentAvatar({ size = 44 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" aria-hidden="true">
      {/* shoulders */}
      <path d="M9 44c0-8.5 6.7-14 15-14s15 5.5 15 14" fill="currentColor" opacity="0.9" />
      {/* head */}
      <circle cx="24" cy="18" r="8.5" fill="currentColor" />
      {/* headset band + ear pieces */}
      <path d="M14 19a10 10 0 0 1 20 0" fill="none" stroke="#fff" strokeWidth="2" strokeLinecap="round" />
      <rect x="12" y="17" width="4" height="7" rx="2" fill="#fff" />
      <rect x="32" y="17" width="4" height="7" rx="2" fill="#fff" />
      {/* microphone boom */}
      <path d="M34 23v1.5a4.5 4.5 0 0 1-4.5 4.5H27" fill="none" stroke="#fff" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}
