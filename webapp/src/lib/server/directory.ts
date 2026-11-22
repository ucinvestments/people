import { error } from "@sveltejs/kit";
import type { DirectoryBranch } from "$lib/directory";
import { requestFlask } from "./flask";

export const unavailableMessage = "The UC directory is temporarily unavailable.";

export async function readDirectory<T>(path: string, missingRecord: string): Promise<T> {
  const response = await requestFlask(`/api/directory${path}`).catch(() => null);
  if (response?.status === 404) error(404, missingRecord);
  if (!response?.ok) error(503, unavailableMessage);
  return response.json().catch(() => error(503, unavailableMessage));
}

export function directoryOffset(value: string | null): number {
  if (value === null || !/^\d+$/.test(value)) return 0;
  const number = Number(value);
  return number <= 2_147_483_647 ? number : 0;
}

export function directoryId(value: string, missingRecord: string): number {
  const id = directoryOffset(value);
  if (id === 0) error(404, missingRecord);
  return id;
}

export function loadDirectoryBranch(path: string, url: URL, missingRecord: string) {
  const childOffset = directoryOffset(url.searchParams.get("child_offset"));
  const rosterOffset = directoryOffset(url.searchParams.get("roster_offset"));
  const query = new URLSearchParams({
    child_offset: String(childOffset),
    roster_offset: String(rosterOffset),
  });
  return readDirectory<DirectoryBranch>(`${path}?${query}`, missingRecord);
}
