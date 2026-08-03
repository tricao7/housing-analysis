/**
 * Site-wide behavior that isn't specific to one blueprint's page.
 * Chart rendering lives in charts.js and is invoked from individual page templates,
 * since each page knows which data it needs to plot.
 */

document.addEventListener('DOMContentLoaded', () => {
  const navigationToggle = document.querySelector('[data-nav-toggle]');
  const primaryNavigation = document.querySelector('#primary-navigation');
  if (navigationToggle && primaryNavigation) {
    navigationToggle.addEventListener('click', () => {
      const expanded = navigationToggle.getAttribute('aria-expanded') === 'true';
      navigationToggle.setAttribute('aria-expanded', String(!expanded));
      primaryNavigation.classList.toggle('is-open', !expanded);
    });
    primaryNavigation.querySelectorAll('a').forEach((link) => {
      link.addEventListener('click', () => {
        navigationToggle.setAttribute('aria-expanded', 'false');
        primaryNavigation.classList.remove('is-open');
      });
    });
  }

  // Keep feedback visible until the user dismisses it; timed disappearance is unfriendly to
  // keyboard and assistive-technology users who may still be reading the message.
  document.querySelectorAll('[data-dismiss-flash]').forEach((button) => {
    button.addEventListener('click', () => {
      button.closest('.flash')?.remove();
    });
  });
});
