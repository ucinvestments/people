import { error } from "@sveltejs/kit";
import { requestFlask } from "$lib/server/flask";
import type { Organization } from "$lib/types";
import type { PageServerLoad } from "./$types";

export const load: PageServerLoad = async ({ setHeaders }) => {
  setHeaders({ "cache-control": "no-store" });
  const response = await requestFlask("/api/organizations/chart").catch(() => null);
  if (!response?.ok) {
    error(503, "The UC organization chart is temporarily unavailable.");
  }
  const chart: Organization = await response.json();
  return { chart };
};
