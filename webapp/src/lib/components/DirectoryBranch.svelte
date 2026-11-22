<script lang="ts">
  import DirectoryPagination from "./DirectoryPagination.svelte";
  import type { DirectoryBranch } from "$lib/directory";

  let { branch }: { branch: DirectoryBranch } = $props();
</script>

<header class="directory-heading">
  <h1>{branch.organization.name}</h1>
  {#if branch.organization.description}
    <p>{branch.organization.description}</p>
  {/if}
</header>

<div class="directory-branch">
  <section class="directory-section" id="organizations" aria-labelledby="child-organizations">
    <h2 id="child-organizations">Sub-organizations</h2>
    {#if branch.children.length}
      <ul class="directory-list">
        {#each branch.children as child (child.id)}
          <li>
            <a href={`/directory/organizations/${child.id}`}>{child.name}</a>
            {#if child.description}<p>{child.description}</p>{/if}
          </li>
        {/each}
      </ul>
    {:else}
      <p class="directory-note">No sub-organizations listed on this page.</p>
    {/if}
    <DirectoryPagination
      label="Sub-organization pages"
      parameter="child_offset"
      nextOffset={branch.next_child_offset}
      anchor="organizations"
    />
  </section>

  <section class="directory-section" id="roster" aria-labelledby="branch-roster">
    <h2 id="branch-roster">Current appointments</h2>
    {#if branch.roster.length}
      <ul class="directory-list">
        {#each branch.roster as appointment (appointment.id)}
          <li>
            <a href={`/directory/people/${appointment.person.id}`}>{appointment.person.name}</a>
            <p>{appointment.position.title}</p>
          </li>
        {/each}
      </ul>
    {:else}
      <p class="directory-note">No current appointments listed on this page.</p>
    {/if}
    <DirectoryPagination
      label="Appointment pages"
      parameter="roster_offset"
      nextOffset={branch.next_roster_offset}
      anchor="roster"
    />
  </section>
</div>

<style>
  .directory-branch {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 21rem), 1fr));
    gap: 2rem;
  }
</style>
