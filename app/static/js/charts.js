/**
 * Thin wrapper around Chart.js so every template renders time-series charts the same way
 * instead of hand-rolling Chart.js config in inline <script> blocks per page.
 *
 * Usage (see templates/markets/region_detail.html):
 *   renderTimeSeriesChart('zhvi-chart', {
 *     labels: [...dates...],
 *     datasets: [{ label: 'ZHVI', data: [...values...] }],
 *   });
 */
function renderTimeSeriesChart(canvasId, { labels, datasets, yFormat }) {
  const canvas = document.getElementById(canvasId);
  if (!canvas) return null;

  const palette = ['#2b6cb0', '#b23b3b', '#1a7f4f', '#a56a11', '#6b46c1'];
  const styledDatasets = datasets.map((ds, i) => ({
    borderColor: palette[i % palette.length],
    backgroundColor: palette[i % palette.length],
    borderWidth: 2,
    pointRadius: 0,
    tension: 0.15,
    fill: false,
    ...ds,
  }));

  return new Chart(canvas.getContext('2d'), {
    type: 'line',
    data: { labels, datasets: styledDatasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: 'index', intersect: false },
      scales: {
        y: {
          ticks: {
            callback: (value) => {
              const number = Number(value);
              if (yFormat === 'currency') return '$' + number.toLocaleString();
              if (yFormat === 'percent') return number.toLocaleString() + '%';
              return number.toLocaleString();
            },
          },
        },
      },
      plugins: {
        legend: { display: styledDatasets.length > 1 },
      },
    },
  });
}
