export interface DirectoryOrganization {
  id: number;
  name: string;
  description: string | null;
  type: string | null;
}

interface DirectoryPerson {
  id: number;
  name: string;
}

interface DirectoryPosition {
  id: number;
  title: string;
}

interface AppointmentDates {
  id: number;
  start_date: string | null;
  end_date: string | null;
  current: boolean;
}

export interface DirectoryBranch {
  organization: DirectoryOrganization;
  children: DirectoryOrganization[];
  roster: (AppointmentDates & { person: DirectoryPerson; position: DirectoryPosition })[];
  next_child_offset: number | null;
  next_roster_offset: number | null;
}

interface Supervisor {
  position: DirectoryPosition;
  organization: Pick<DirectoryOrganization, "id" | "name">;
  people: DirectoryPerson[];
}

export interface PersonProfile {
  person: DirectoryPerson;
  appointments: (AppointmentDates & {
    organization: Pick<DirectoryOrganization, "id" | "name">;
    position: DirectoryPosition;
    supervisor: Supervisor | null;
  })[];
}

export interface DirectorySearch {
  results: { kind: "person" | "organization"; id: number; name: string }[];
  next_offset: number | null;
}
