<script lang="ts">
  import type { PageProps } from "./$types";

  let { form }: PageProps = $props();

  const labels = {
    source_conflict: "Source conflict",
    missing_appointment: "Appointment missing from source",
    possible_duplicate: "Possible duplicate person",
  };
</script>

<svelte:head>
  <title>Source review | UC Directory</title>
</svelte:head>

<section class="directory-heading">
  <h1>Source review</h1>
  <p>Inspect import changes and acknowledge items after review. Acknowledging an item leaves the directory unchanged.</p>
</section>

<form method="post" class="review-form">
  <div class="access">
    <label for="review-key">Directory admin key</label>
    <input id="review-key" name="editor_key" type="password" autocomplete="off" required />
    <button type="submit" name="page" value="0">Load queue</button>
  </div>
  {#if form?.message}
    <p role={"items" in form ? "status" : "alert"}>{form.message}</p>
  {/if}

  {#if form && "items" in form}
    <input type="hidden" name="offset" value={form.offset} />
    {#each form.items as item (item.id)}
      <article class="review-item">
        <h2>{labels[item.issue]}</h2>
        <p>{item.source_key} · {item.record_kind} · {item.external_id}</p>
        <p>Observed <time datetime={item.observed_on}>{item.observed_on}</time></p>
        {#if item.canonical_id !== null}
          <p>Directory record {item.canonical_id}</p>
        {/if}
        {#if item.evidence_url}
          <a href={item.evidence_url}>Source evidence</a>
        {/if}
        <details>
          <summary>Record details</summary>
          <pre>{JSON.stringify(item.details, null, 2)}</pre>
        </details>
        <button type="submit" name="acknowledge" value={`${item.id}:${item.revision}`}>Acknowledge</button>
      </article>
    {:else}
      <p>No open items on this page.</p>
    {/each}

    {#if form.offset !== undefined && form.offset > 0}
      <button type="submit" name="page" value={Math.max(0, form.offset - 25)}>Previous page</button>
    {/if}
    {#if typeof form.next_offset === "number"}
      <button type="submit" name="page" value={form.next_offset}>Next page</button>
    {/if}
  {/if}
</form>

<style>
  .review-form,
  .review-item {
    display: grid;
    gap: 0.75rem;
    justify-items: start;
  }

  .access {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.75rem;
  }

  input,
  button {
    border-radius: var(--radius-md);
    padding: 0.375rem 0.625rem;
  }

  input {
    border: 1px solid var(--pacific);
  }

  button {
    background: var(--pri);
    color: var(--bg);
    font-weight: 600;
    cursor: pointer;
  }

  .review-item {
    width: 100%;
    border: 1px solid var(--pacific);
    border-radius: var(--radius-md);
    padding: 1rem;
    overflow-wrap: anywhere;
  }

  pre {
    white-space: pre-wrap;
  }
</style>
