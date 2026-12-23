// Вкладки результата, масштаб синтаксического дерева и состояние отправки формы.
document.addEventListener('DOMContentLoaded', () => {
  const tabs = [...document.querySelectorAll('[data-tab]')];
  const showTab = (name, updateHash = false) => {
    tabs.forEach(button => {
      const selected = button.dataset.tab === name;
      button.setAttribute('aria-selected', String(selected));
      button.tabIndex = selected ? 0 : -1;
    });
    document.querySelectorAll('[data-panel]').forEach(panel => { panel.hidden = panel.dataset.panel !== name; });
    if (updateHash) history.replaceState(null, '', '#' + name);
  };
  if (tabs.length) {
    showTab(location.hash === '#tree' ? 'tree' : 'words');
    tabs.forEach((button, index) => {
      button.addEventListener('click', () => showTab(button.dataset.tab, true));
      button.addEventListener('keydown', event => {
        if (!['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) return;
        event.preventDefault();
        const next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 : (index + (event.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
        showTab(tabs[next].dataset.tab, true); tabs[next].focus();
      });
    });
  }
  document.querySelector('[data-zoom]')?.addEventListener('input', event => {
    const svg = document.querySelector('.tree');
    svg.style.width = Number(svg.dataset.width) * Number(event.target.value) / 100 + 'px';
  });
  document.querySelectorAll('[data-print]').forEach(button => button.addEventListener('click', () => window.print()));
  document.querySelectorAll('[data-processing]').forEach(form => form.addEventListener('submit', () => {
    const button = form.querySelector('button[type=submit], button:not([type])');
    if (button) { button.disabled = true; button.textContent = 'Обработка…'; }
  }));
});
