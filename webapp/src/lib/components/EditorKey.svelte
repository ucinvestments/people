<script lang="ts">
  let { value = $bindable("") }: { value: string } = $props();
</script>

<label>
  Editor key
  <input type="password" bind:value autocomplete="off" />
</label>

<style>
  label {
    display: grid;
    gap: 0.375rem;
    width: min(100%, 22rem);
    margin-bottom: 1rem;
    color: var(--pri);
    font-weight: 600;
  }

  input {
    border: 1px solid var(--border);
    border-radius: 0.75rem;
    padding: 0.5rem 0.75rem;
    background: white;
    color: var(--text-primary);
  }
</style>
