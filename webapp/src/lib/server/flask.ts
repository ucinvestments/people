import { env } from "$env/dynamic/private";
import { env as publicEnv } from "$env/dynamic/public";

export function requestFlask(path: string, init?: RequestInit) {
  const baseUrl = env.API_BASE_URL || publicEnv.PUBLIC_API_BASE_URL || "http://localhost:5000";
  return fetch(`${baseUrl.replace(/\/$/, "")}${path}`, {
    ...init,
    signal: AbortSignal.timeout(10000),
    redirect: "error",
  });
}
