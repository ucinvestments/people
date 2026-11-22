import type { DirectorySearch } from "$lib/directory";
import { directoryOffset, readDirectory, unavailableMessage } from "$lib/server/directory";
import type { PageServerLoad } from "./$types";

export const load: PageServerLoad = async ({ url }) => {
  const query = url.searchParams.get("q")?.trim() ?? "";
  if (!query) return { query, results: [], next_offset: null };

  const offset = directoryOffset(url.searchParams.get("offset"));
  const params = new URLSearchParams({ q: query, offset: String(offset) });
  const results = await readDirectory<DirectorySearch>(`/search?${params}`, unavailableMessage);
  return { query, ...results };
};
