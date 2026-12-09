<!-- A stand-in for HealthDashboard.svelte in VERGUARD.10: it shows the props that it gets. -->
<p class="fake-dash">{env} {seasonStart}</p>

<script lang="ts">
  let { env, seasonStart }: { env: string; seasonStart: string | null } = $props()
</script>
