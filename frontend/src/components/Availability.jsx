import { dayKey, dayLabel, initials, time12 } from "../format.js";

/** Doctors with their slots for the selected day, as time chips. */
export default function Availability({ doctors, days, day, onDayChange, highlight }) {
  return (
    <section className="block">
      <div className="section-head">
        <h2>Availability</h2>
        <div className="days" role="group" aria-label="Day">
          {days.map((key) => {
            const label = dayLabel(key);
            return (
              <button key={key} aria-pressed={key === day} onClick={() => onDayChange(key)}>
                <b>{label.top}</b>
                <span>{label.bottom}</span>
              </button>
            );
          })}
        </div>
      </div>

      <div className="card doctors">
        {doctors.map((doctor) => {
          const slots = doctor.slots.filter((s) => dayKey(s.start_time) === day);
          const open = slots.filter((s) => s.available).length;
          const minutes = doctor.slots[0]?.duration_minutes;
          return (
            <div className="doctor-row" key={doctor.id}>
              <div className="doctor">
                <span className="avatar">{initials(doctor.name)}</span>
                <div>
                  <div className="name">{doctor.name}</div>
                  <div className="meta">
                    {doctor.specialty}
                    {minutes ? ` · ${minutes} min` : ""}
                  </div>
                </div>
              </div>

              <div className="chips">
                {/* No slots at all that day = the doctor's day off (or Sunday). */}
                {slots.length === 0 && <span className="off">Not in clinic</span>}
                {slots.map((slot) => {
                  const state = slot.available ? "open" : slot.booked ? "taken" : "past";
                  const flash = highlight?.slotId === slot.slot_id ? `flash-${highlight.kind}` : "";
                  return (
                    <span
                      key={slot.slot_id}
                      className={`chip ${state} ${flash}`}
                      title={{ open: "Open", taken: "Booked", past: "Time has passed" }[state]}
                    >
                      {time12(slot.start_time)}
                    </span>
                  );
                })}
              </div>

              <div className="count">
                {slots.length > 0 &&
                  (open > 0 || slots.some((s) => !s.past) ? (
                    <>
                      <b>{open}</b> open
                    </>
                  ) : (
                    <span className="done">Done for today</span>
                  ))}
              </div>
            </div>
          );
        })}
      </div>
    </section>
  );
}
