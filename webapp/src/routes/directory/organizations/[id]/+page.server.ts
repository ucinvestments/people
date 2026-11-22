import { directoryId, loadDirectoryBranch } from "$lib/server/directory";
import type { PageServerLoad } from "./$types";

export const load: PageServerLoad = async ({ params, url }) => {
  const missing = "This organization could not be found in the directory.";
  const id = directoryId(params.id, missing);
  return { branch: await loadDirectoryBranch(`/organizations/${id}`, url, missing) };
};
