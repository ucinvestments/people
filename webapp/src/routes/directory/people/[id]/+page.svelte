<script lang="ts">
  import AppointmentCorrection from "./AppointmentCorrection.svelte";
  import type { PageProps } from "./$types";

  let { data, form }: PageProps = $props();

  const dateFormat = new Intl.DateTimeFormat("en-US", {
    dateStyle: "medium",
    timeZone: "UTC",
  });

  function formatDate(date: string): string {
    return dateFormat.format(new Date(`${date}T00:00:00Z`));
  }
</script>

<svelte:head><title>{data.profile.person.name} | UC Directory</title></svelte:head>

<header class="directory-heading">
  <h1>{data.profile.person.name}</h1>
</header>

<section class="directory-section" aria-labelledby="appointments">
  <h2 id="appointments">Appointments</h2>
  {#if data.profile.appointments.length}
    <ul class="directory-list">
      {#each data.profile.appointments as appointment (appointment.id)}
        <li>
          <div class="appointment-title">
            <h3>{appointment.position.title}</h3>
            {#if appointment.current}<span class="current">Current</span>{/if}
          </div>
          <a href={`/directory/organizations/${appointment.organization.id}`}>
            {appointment.organization.name}
          </a>
          {#if appointment.start_date || appointment.end_date}
            <p>
              {#if appointment.start_date && appointment.end_date}
                <time datetime={appointment.start_date}>{formatDate(appointment.start_date)}</time>
                –
                <time datetime={appointment.end_date}>{formatDate(appointment.end_date)}</time>
              {:else if appointment.start_date}
                From <time datetime={appointment.start_date}>{formatDate(appointment.start_date)}</time>
              {:else if appointment.end_date}
                Through <time datetime={appointment.end_date}>{formatDate(appointment.end_date)}</time>
              {/if}
            </p>
          {/if}
          <dl class="reports">
            <dt>Reports to</dt>
            {#if appointment.supervisor}
              {@const supervisor = appointment.supervisor}
              <dd>
                {supervisor.position.title},
                <a href={`/directory/organizations/${supervisor.organization.id}`}>
                  {supervisor.organization.name}
                </a>
              </dd>
              {#each supervisor.people as person (person.id)}
                <dd><a href={`/directory/people/${person.id}`}>{person.name}</a></dd>
              {/each}
            {:else}
              <dd>Reporting line unknown</dd>
            {/if}
          </dl>
          <AppointmentCorrection
            id={appointment.id}
            endDate={appointment.end_date}
            result={form?.appointmentId === appointment.id ? form : undefined}
          />
        </li>
      {/each}
    </ul>
  {:else}
    <p class="directory-note">No public appointments are listed.</p>
  {/if}
</section>

<style>
  .appointment-title {
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 0.375rem 0.75rem;
  }

  .current {
    padding: 0.125rem 0.5rem;
    background: var(--sather-gate);
    color: var(--text-primary);
    border-radius: var(--radius-sm);
    font-size: 0.875rem;
  }

  .reports {
    margin-top: 0.5rem;
    padding-left: 0.75rem;
    border-left: 2px solid var(--border);
  }

  dt {
    color: var(--text-secondary);
    font-weight: 600;
    font-size: 0.875rem;
  }
</style>
