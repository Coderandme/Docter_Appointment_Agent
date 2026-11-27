import { useEffect } from "react";
import { shortDate, time12 } from "../format.js";

/** All appointments, newest first. No patient details: a slot is just "taken". */
export default function Appointments({ appointments, highlight }) {
  const upcoming = appointments.filter((a) => a.status === "booked").length;

  // When a booking/cancellation lands, gently bring its row into view
  // ("nearest" = don't move the page at all if the row is already visible).
  useEffect(() => {
    if (!highlight) return;
    document
      .getElementById(`appt-${highlight.appointmentId}`)
      ?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [highlight]);

  return (
    <section className="block">
      <div className="section-head">
        <h2>Appointments</h2>
        <span className="muted">{upcoming} upcoming</span>
      </div>

      <div className="card table-wrap">
        {appointments.length === 0 ? (
          <p className="empty">No appointments yet. Book one by calling the agent.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Ref</th>
                <th>Doctor</th>
                <th>When</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {appointments.map((a) => {
                const cancelled = a.status === "cancelled";
                const flash =
                  highlight?.appointmentId === a.appointment_id ? `flash-${highlight.kind}` : "";
                return (
                  <tr
                    key={a.appointment_id}
                    id={`appt-${a.appointment_id}`}
                    className={`${cancelled ? "cancelled" : ""} ${flash}`}
                  >
                    <td className="ref">#{String(a.appointment_id).padStart(3, "0")}</td>
                    <td>
                      {a.doctor_name}
                      <div className="muted">{a.specialty}</div>
                    </td>
                    <td>
                      {shortDate(a.start_time)}
                      <div className="muted">
                        {time12(a.start_time)} · {a.duration_minutes} min
                      </div>
                    </td>
                    <td>
                      <span className={cancelled ? "pill x" : "pill ok"}>
                        {cancelled ? "Cancelled" : "Booked"}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>
    </section>
  );
}
