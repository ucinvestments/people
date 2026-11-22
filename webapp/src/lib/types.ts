export interface Organization {
  id: string;
  name: string;
  description?: string | null;
  type?: "department" | "team" | "committee" | "office" | "position" | null;
  children?: Organization[];
  metadata?: Record<string, unknown>;
}
