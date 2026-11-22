<script lang="ts">
  import { page } from "$app/state";

  let { label, parameter, nextOffset, anchor }: {
    label: string;
    parameter: string;
    nextOffset: number | null;
    anchor: string;
  } = $props();

  const beyondFirstPage = $derived(Number(page.url.searchParams.get(parameter)) > 0);

  function href(offset: number): string {
    const query = new URLSearchParams(page.url.searchParams);
    if (offset > 0) query.set(parameter, String(offset));
    else query.delete(parameter);
    return `${page.url.pathname}${query.size ? `?${query}` : ""}#${anchor}`;
  }
</script>

{#if beyondFirstPage || nextOffset !== null}
  <nav aria-label={label}>
    {#if beyondFirstPage}<a href={href(0)}>First page</a>{/if}
    {#if nextOffset !== null}<a href={href(nextOffset)}>Next page</a>{/if}
  </nav>
{/if}

<style>
  nav {
    display: flex;
    flex-wrap: wrap;
    gap: 0.5rem 1rem;
  }
</style>
