(() => {
  const select = document.getElementById('measurement-project');
  if (!select) return;

  const projects = [...document.querySelectorAll('[data-measurement-project]')];
  select.closest('.measurement-actions').hidden = false;
  const apply = () => {
    for (const project of projects) {
      const selected = project.dataset.measurementProject === select.value;
      project.hidden = Boolean(select.value) && !selected;
      if (selected) project.open = true;
    }
  };
  select.addEventListener('change', apply);
  apply();
})();
