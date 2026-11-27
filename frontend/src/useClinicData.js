import { useCallback, useEffect, useRef, useState } from "react";
import { getAppointments, getDoctors, subscribeToChanges } from "./api.js";

const HIGHLIGHT_MS = 4000;

/**
 * Loads doctors + appointments, and keeps them fresh using the live feed:
 * when an event arrives we re-fetch both lists and briefly highlight
 * the appointment row and the slot that changed.
 */
export function useClinicData() {
  const [doctors, setDoctors] = useState([]);
  const [appointments, setAppointments] = useState([]);
  const [error, setError] = useState(null);
  const [highlight, setHighlight] = useState(null); // { kind, appointmentId, slotId }
  const [lastEvent, setLastEvent] = useState(null);
  const timer = useRef();

  const refresh = useCallback(async () => {
    try {
      const [d, a] = await Promise.all([getDoctors(), getAppointments()]);
      setDoctors(d);
      setAppointments(a);
      setError(null);
    } catch {
      setError("Can't reach the clinic server. Is server.py running?");
    }
  }, []);

  useEffect(() => {
    refresh();
    return subscribeToChanges(async (event) => {
      await refresh();
      const { appointment } = event;
      const kind = event.type === "appointment_booked" ? "booked" : "cancelled";
      setHighlight({ kind, appointmentId: appointment.appointment_id, slotId: appointment.slot_id });
      setLastEvent({ ...event, kind, receivedAt: new Date().toISOString() });
      clearTimeout(timer.current);
      timer.current = setTimeout(() => setHighlight(null), HIGHLIGHT_MS);
    });
  }, [refresh]);

  return { doctors, appointments, error, highlight, lastEvent };
}
