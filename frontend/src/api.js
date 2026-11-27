// Talks to the Python API (server.py). In development, Vite forwards /api to :8000.

async function getJson(path) {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${path} failed: ${res.status}`);
  return res.json();
}

export const getDoctors = async () => (await getJson("/api/doctors")).doctors;
export const getAppointments = async () => (await getJson("/api/appointments")).appointments;

/**
 * Listen to the live feed (Server-Sent Events). Calls onEvent with
 * { type: "appointment_booked" | "appointment_cancelled", appointment }.
 * Returns a function that closes the connection.
 */
export function subscribeToChanges(onEvent) {
  const source = new EventSource("/api/events");
  const handle = (e) => onEvent(JSON.parse(e.data));
  source.addEventListener("appointment_booked", handle);
  source.addEventListener("appointment_cancelled", handle);
  return () => source.close();
}
