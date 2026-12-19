<script>
  export let report;
  export let prices;
  export let cheapest;

  const pesos = value => '₱' + Number(value).toFixed(2);
</script>

<!-- Keep the external URL out of Evidence's Markdown base-path rewriting. -->
<p class="markdown">
  <strong>Week of {report.week_label}</strong> · ₱/L
  <a class="markdown" href={report.source_url}>DOE report (PDF)</a>
</p>

<dl aria-label="Fuel prices this week">
  {#each prices as row}
    <div>
      <dt>Cebu City · {row.product === 'DIESEL' ? 'Diesel' : row.product}</dt>
      {#if row.common_price != null}
        <dd>{pesos(row.common_price)}</dd>
        <dd class="detail">
          Common price
          {#if row.change != null}
            · {row.change === 0 ? 'Unchanged' : (row.change > 0 ? '+' : '−') + pesos(Math.abs(row.change))}
            vs {row.comparison_week}
          {/if}
        </dd>
      {:else if row.overall_min != null && row.overall_max != null}
        {#if row.overall_min === row.overall_max}
          <dd>{pesos(row.overall_min)}</dd>
          <dd class="detail">Single price reported</dd>
        {:else}
          <dd>{pesos(row.overall_min)}&thinsp;–&thinsp;{pesos(row.overall_max)}</dd>
          <dd class="detail">Price range · No common price</dd>
        {/if}
      {:else}
        <dd>Not reported</dd>
      {/if}
    </div>
  {/each}
  <div>
    <dt>Lowest RON 91 in Cebu</dt>
    {#if cheapest?.price != null}
      <dd>{pesos(cheapest.price)}</dd>
      <dd class="detail">{cheapest.places}</dd>
    {:else}
      <dd>Not reported</dd>
    {/if}
  </div>
</dl>

<style>
  a { white-space: nowrap; margin-left: 0.5rem; }
  dl {
    container-type: inline-size;
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(min(100%, 14rem), 1fr));
    gap: 0.75rem;
    margin: 1.25rem 0;
  }
  @container (width < 43.5rem) {
    div:last-child { grid-column: 1 / -1; }
  }
  div {
    padding: 1rem;
    border: 1px solid color-mix(in srgb, currentColor 16%, transparent);
    border-radius: 0.65rem;
    background: color-mix(in srgb, currentColor 3%, transparent);
  }
  dt { font-size: 0.9rem; font-weight: 500; }
  dd {
    margin: 0.35rem 0 0;
    font-size: 1.3rem;
    font-weight: 600;
    font-variant-numeric: tabular-nums;
    line-height: 1.3;
  }
  .detail { font-size: 0.8rem; font-weight: 400; opacity: 0.8; }
</style>
