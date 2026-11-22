<script lang="ts">
  import DirectoryBranch from "$lib/components/DirectoryBranch.svelte";
  import type { PageProps } from "./$types";

  let { data }: PageProps = $props();
</script>

<svelte:head><title>{data.branch.organization.name} | UC Directory</title></svelte:head>

<DirectoryBranch branch={data.branch} />
