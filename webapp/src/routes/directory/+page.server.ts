import { loadDirectoryBranch } from "$lib/server/directory";
import type { PageServerLoad } from "./$types";

export const load: PageServerLoad = async ({ url }) => ({
  branch: await loadDirectoryBranch("/root", url, "The directory root could not be found."),
});
