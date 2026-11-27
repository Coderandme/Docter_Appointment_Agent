import { useEffect, useMemo, useState } from "react";
import { usePipecatClientTransportState } from "@pipecat-ai/client-react";

import Appointments from "./components/Appointments.jsx";
import Availability from "./components/Availability.jsx";
import Phone from "./components/Phone.jsx";
import { dayKey, longToday } from "./format.js";
import { useClinicData } from "./useClinicData.js";

export default function App() {
  const { doctors, appointments, error, highlight, lastEvent } = useClinicData();
  const transportState = usePipecatClientTransportState();
  const onCall = !["disconnected", "initialized", "error"].includes(transportState);

  // Days that still have upcoming slots, e.g. ["2026-11-28", "2026-11-30", ...].
  // Once every slot today has passed, today drops out and the next working day is shown first.
  const days = useMemo(() => {
    const upcoming = doctors.flatMap((d) => d.slots.filter((s) => !s.past));
    return [...new Set(upcoming.map((s) => dayKey(s.start_time)))].sort();
  }, [doctors]);

  const [day, setDay] = useState(null);
  useEffect(() => {
    if (!day || !days.includes(day)) setDay(days[0] ?? null);
  }, [days, day]);

  // When a booking/cancellation lands, jump to its day so the change is visible.
  useEffect(() => {
    if (lastEvent) setDay(dayKey(lastEvent.appointment.start_time));
  }, [lastEvent]);

  return (
    <div className={onCall ? "app oncall" : "app"}>
      <header className="top">
        <div className="brand">
          <span className="mark" aria-hidden="true" />
          Sunrise Clinic
        </div>
        <div className={onCall ? "agent-state live" : "agent-state"}>
          <i />
          <span>{onCall ? "On a call" : "Agent ready"}</span>
        </div>
        <div className="date">{longToday()}</div>
      </header>

      <main className="wrap">
        <section className="content">
          <h1>Front desk</h1>
          <p className="sub">Call the agent to check, book or cancel. Everything below updates as it works.</p>
          {error && <p className="banner">{error}</p>}

          <Availability
            doctors={doctors}
            days={days}
            day={day}
            onDayChange={setDay}
            highlight={highlight}
          />
          <Appointments appointments={appointments} highlight={highlight} />
        </section>

        <aside className="side">
          <Phone lastEvent={lastEvent} />
        </aside>
      </main>
    </div>
  );
}
