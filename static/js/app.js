document.querySelectorAll('[data-sync-form]').forEach((form) => {
  form.addEventListener('submit', () => {
    const button = form.querySelector('button');
    button.disabled = true;
    button.textContent = 'Собираем вакансии…';
    const hint = document.querySelector('[data-sync-hint]');
    if (hint) hint.textContent = 'Дождитесь обновления страницы';
  });
});
// Back/forward cache can restore the page with the submit button disabled.
window.addEventListener('pageshow', (event) => {
  if (event.persisted) window.location.reload();
});
