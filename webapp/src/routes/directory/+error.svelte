<script lang="ts">
  import { page } from "$app/state";
</script>

<div class="directory-heading">
  <h1>{page.status === 404 ? "Directory record not found" : "Directory unavailable"}</h1>
  <p>{page.error?.message}</p>
  <p>
    {#if page.status !== 404}
      <a href={page.url.pathname + page.url.search} data-sveltekit-reload>Try again</a>
    {:else}
      <a href="/directory">Browse the directory</a>
    {/if}
  </p>
</div>
