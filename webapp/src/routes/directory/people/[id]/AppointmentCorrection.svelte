<script lang="ts">
  import { enhance } from "$app/forms";
  import type { SubmitFunction } from "@sveltejs/kit";

  let { id, endDate, result }: {
    id: number;
    endDate: string | null;
    result?: { saved: boolean; message: string; draftEndDate?: string };
  } = $props();

  let saving = $state(false);
  const submit: SubmitFunction = () => {
    saving = true;
    return async ({ update }) => {
      try {
        await update();
      } finally {
        saving = false;
      }
    };
  };
</script>

<details open={result !== undefined}>
  <summary>Correct end date</summary>
  <form method="post" action="?/correctAppointment" use:enhance={submit}>
    <input type="hidden" name="appointment_id" value={id} />
    <label>
      End date
      <input
        type="date"
        name="end_date"
        value={result?.draftEndDate ?? endDate ?? ""}
        aria-describedby={`end-date-help-${id}`}
      />
    </label>
    <p id={`end-date-help-${id}`}>Leave the date blank to clear it.</p>
    <label>
      Editor key
      <input type="password" name="editor_key" autocomplete="off" required />
    </label>
    <button type="submit" disabled={saving}>
      {saving ? "Saving…" : "Save end date"}
    </button>
    {#if result}
      <p role={result.saved ? "status" : "alert"}>{result.message}</p>
    {/if}
  </form>
</details>

<style>
  details {
    margin-top: 0.5rem;
  }

  summary {
    width: fit-content;
    color: var(--pri);
    cursor: pointer;
  }

  summary:focus-visible {
    outline: 2px solid var(--pri);
    outline-offset: 3px;
  }

  form {
    display: grid;
    justify-items: start;
    gap: 0.75rem;
    margin-top: 0.75rem;
  }

  label {
    display: grid;
    gap: 0.25rem;
    font-size: 0.875rem;
  }

  input:not([type="hidden"]) {
    border: 1px solid var(--pacific);
    border-radius: var(--radius-md);
    padding: 0.375rem 0.625rem;
    background: var(--bg);
  }

  button {
    border-radius: var(--radius-md);
    padding: 0.5rem 0.875rem;
    background: var(--pri);
    color: var(--bg);
    font-weight: 600;
    cursor: pointer;
  }
</style>
