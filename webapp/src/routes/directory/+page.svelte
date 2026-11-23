<script lang="ts">
  import DirectoryBranch from "$lib/components/DirectoryBranch.svelte";
  import type { PageProps } from "./$types";

  let { data }: PageProps = $props();
</script>

<svelte:head><title>UC Directory | UC Organisations</title></svelte:head>

<DirectoryBranch branch={data.branch} />

<p><a href="/directory/review">Review source changes</a></p>
