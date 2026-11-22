import { fail } from "@sveltejs/kit";
import type { PersonProfile } from "$lib/directory";
import { directoryId, directoryOffset, readDirectory } from "$lib/server/directory";
import { requestFlask } from "$lib/server/flask";
import type { Actions, PageServerLoad } from "./$types";

export const load: PageServerLoad = async ({ params }) => {
  const missing = "This person could not be found in the directory.";
  const id = directoryId(params.id, missing);
  return { profile: await readDirectory<PersonProfile>(`/people/${id}`, missing) };
};

export const actions: Actions = {
  correctAppointment: async ({ request }) => {
    const form = await request.formData();
    const appointment = form.get("appointment_id");
    const appointmentId = directoryOffset(typeof appointment === "string" ? appointment : null);
    const date = form.get("end_date");
    const key = form.get("editor_key");

    if (!appointmentId || typeof date !== "string" || (date !== "" && !/^\d{4}-\d{2}-\d{2}$/.test(date))) {
      return fail(400, { appointmentId, saved: false, message: "Choose a valid end date." });
    }
    const draft = { appointmentId, saved: false, draftEndDate: date };
    if (typeof key !== "string" || !key.trim()) {
      return fail(400, { ...draft, message: "Enter the editor key." });
    }

    const response = await requestFlask(`/api/directory/appointments/${appointmentId}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${key.trim()}` },
      body: JSON.stringify({ end_date: date || null }),
    }).catch(() => null);

    if (!response || response.status >= 500) {
      return fail(503, {
        ...draft,
        message: "The appointment editor is temporarily unavailable. Try again.",
      });
    }
    if (!response.ok) {
      const body = await response.json().catch(() => null);
      const message = typeof body?.error === "string" ? body.error : "The change could not be saved.";
      return fail(response.status, { ...draft, message });
    }

    return { appointmentId, saved: true, message: "Appointment end date saved." };
  },
};
