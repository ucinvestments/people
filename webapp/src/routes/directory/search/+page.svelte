<script lang="ts">
  import DirectoryPagination from "$lib/components/DirectoryPagination.svelte";
  import type { PageProps } from "./$types";

  let { data }: PageProps = $props();
</script>

<svelte:head><title>Search | UC Directory</title></svelte:head>

<section class="directory-section" id="search-results" aria-labelledby="result-title">
  <div class="directory-heading">
    <h1 id="result-title">Search results</h1>
    {#if data.query}<p>Results for “{data.query}”</p>{/if}
  </div>
  {#if data.results.length}
    <ul class="directory-list">
      {#each data.results as result (`${result.kind}:${result.id}`)}
        <li>
          {#if result.kind === "person"}
            <a href={`/directory/people/${result.id}`}>{result.name}</a>
            <p>Person</p>
          {:else}
            <a href={`/directory/organizations/${result.id}`}>{result.name}</a>
            <p>Organization</p>
          {/if}
        </li>
      {/each}
    </ul>
  {:else if data.query}
    <p class="directory-note">No matches on this page. Try a different name or title.</p>
  {:else}
    <p class="directory-note">Enter a person’s name, job title, or organization.</p>
  {/if}
  {#if data.query}
    <DirectoryPagination
      label="Search result pages"
      parameter="offset"
      nextOffset={data.next_offset}
      anchor="search-results"
    />
  {/if}
</section>
