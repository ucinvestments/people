import { json } from "@sveltejs/kit";
import { requestFlask } from "$lib/server/flask";
import type { RequestHandler } from "./$types";

const writeRecord: RequestHandler = async ({ params, request }) => {
  if (params.resource !== "people" && params.resource !== "organizations") {
    return json({ error: "Resource not found." }, { status: 404 });
  }

  const headers = new Headers({
    "Content-Type": request.headers.get("Content-Type") || "application/json",
  });
  const authorization = request.headers.get("Authorization");
  if (authorization) headers.set("Authorization", authorization);

  const body = await request.text();
  const response = await requestFlask(`/api/${params.resource}`, {
    method: request.method,
    headers,
    body,
  }).catch(() => null);
  if (!response?.headers.get("Content-Type")?.includes("application/json")) {
    return json({ error: "The editor API is temporarily unavailable." }, { status: 503 });
  }
  return new Response(response.body, {
    status: response.status,
    headers: { "Content-Type": "application/json", "Cache-Control": "no-store" },
  });
};

export const POST = writeRecord;
export const PUT = writeRecord;
