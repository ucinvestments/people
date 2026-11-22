import type { PersonProfile } from "$lib/directory";
import { directoryId, readDirectory } from "$lib/server/directory";
import type { PageServerLoad } from "./$types";

export const load: PageServerLoad = async ({ params }) => {
  const missing = "This person could not be found in the directory.";
  const id = directoryId(params.id, missing);
  return { profile: await readDirectory<PersonProfile>(`/people/${id}`, missing) };
};
