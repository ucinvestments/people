<script lang="ts">
  import { page } from "$app/state";
  import Container from "$lib/components/Container.svelte";
  import "./directory.css";

  let { children } = $props();
</script>

<Container maxWidth="1120px">
  <div class="directory">
    <div class="directory-bar">
      <a class="directory-home" href="/directory">UC Directory</a>
      <form method="get" action="/directory/search" role="search">
        <label for="directory-query">Find people, organizations, or roles</label>
        <div class="directory-search">
          <input
            id="directory-query"
            name="q"
            type="search"
            value={page.url.searchParams.get("q") ?? ""}
          />
          <button type="submit">Search</button>
        </div>
      </form>
    </div>
    {@render children()}
  </div>
</Container>
