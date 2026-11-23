import { fail } from "@sveltejs/kit";
import { requestFlask } from "$lib/server/flask";
import type { Actions } from "./$types";

type ReviewItem = {
  id: number;
  revision: number;
  issue: "source_conflict" | "missing_appointment" | "possible_duplicate";
  source_key: string;
  record_kind: string;
  external_id: string;
  canonical_id: number | null;
  evidence_url: string | null;
  observed_on: string;
  details: Record<string, unknown>;
};

type ReviewPage = { items: ReviewItem[]; next_offset: number | null };

export const actions: Actions = {
  default: async ({ request }) => {
    const form = await request.formData();
    const key = form.get("editor_key");
    if (typeof key !== "string" || !key.trim()) {
      return fail(400, { message: "Enter a directory admin key." });
    }
    const headers = { Authorization: `Bearer ${key.trim()}` };
    const acknowledgement = form.get("acknowledge");
    let message: string | undefined;
    if (acknowledgement !== null) {
      const match = typeof acknowledgement === "string" && /^(\d{1,10}):(\d{1,10})$/.exec(acknowledgement);
      if (!match) return fail(400, { message: "Choose a valid review item." });
      const response = await requestFlask(`/api/directory/reviews/${match[1]}`, {
        method: "PUT",
        headers: { ...headers, "Content-Type": "application/json" },
        body: JSON.stringify({ revision: Number(match[2]) }),
      }).catch(() => null);
      if (!response?.ok) return operationFailure(response);
      message = "Review item acknowledged.";
    }

    const requested = form.get("page") ?? form.get("offset");
    let offset = typeof requested === "string" && /^\d{1,10}$/.test(requested) ? Number(requested) : 0;
    const readPage = async (index: number) => {
      const response = await requestFlask(`/api/directory/reviews?offset=${index}`, { headers }).catch(() => null);
      return response?.ok ? (await response.json()) as ReviewPage : operationFailure(response);
    };
    let result = await readPage(offset);
    if ("items" in result && result.items.length === 0 && offset > 0 && acknowledgement !== null) {
      offset = Math.max(0, offset - 25);
      result = await readPage(offset);
    }
    return "items" in result ? { ...result, offset, message } : result;
  },
};

function operationFailure(response: Response | null) {
  if (response?.status === 401 || response?.status === 403) {
    return fail(response.status, { message: "Enter a valid directory admin key." });
  }
  if (response?.status === 409) {
    return fail(409, { message: "The item changed. Reload the queue to review its current details." });
  }
  return fail(503, { message: "The review queue is temporarily unavailable." });
}
