<script>
  import '@evidence-dev/tailwind/fonts.css';
  import '../app.css';
  import { EvidenceDefaultLayout } from '@evidence-dev/core-components';
  import { page } from '$app/stores';

  export let data;
  const site = 'https://zenthiccc.github.io/Cebu-Fuel-Prices/';
  const image = site + 'preview.png';
  const alt = 'Cebu Fuel Prices — weekly gasoline and diesel prices by city';
  // SvelteKit route IDs exclude the deployment base path and query string.
  $: route = $page.route.id?.slice(1);
  $: canonical = route ? site + route + '/' : site;
</script>

<svelte:head>
  <link rel="canonical" href={canonical} />
  <meta property="og:url" content={canonical} />
  <meta property="og:type" content="website" />
  <meta property="og:site_name" content="Cebu Fuel Prices" />
  <meta property="og:locale" content="en_PH" />
  <meta property="og:image" content={image} />
  <meta property="og:image:type" content="image/png" />
  <meta property="og:image:width" content="1200" />
  <meta property="og:image:height" content="630" />
  <meta property="og:image:alt" content={alt} />
  <meta name="twitter:image" content={image} />
  <meta name="twitter:image:alt" content={alt} />
</svelte:head>

<EvidenceDefaultLayout {data} title="Cebu Fuel Prices">
  <slot slot="content" />
</EvidenceDefaultLayout>
