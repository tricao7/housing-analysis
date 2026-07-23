/**
 * Site-wide behavior that isn't specific to one blueprint's page.
 * Chart rendering lives in charts.js and is invoked from individual page templates,
 * since each page knows which data it needs to plot.
 */

document.addEventListener('DOMContentLoaded', () => {
  // Auto-dismiss flash messages after a few seconds so they don't linger on the page.
  document.querySelectorAll('.flash').forEach((el) => {
    setTimeout(() => el.classList.add('flash-dismissed'), 5000);
  });
});
