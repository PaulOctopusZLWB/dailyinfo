/* Shared, local-only appearance preferences. No network or reading analytics. */
(() => {
  const read = (key, fallback) => {
    try { return localStorage.getItem(key) ?? fallback; } catch { return fallback; }
  };
  const write = (key, value) => {
    try { localStorage.setItem(key, value); } catch { /* Private storage is optional. */ }
  };
  const root = document.documentElement;
  const media = window.matchMedia('(prefers-reduced-motion: reduce)');
  let motion = read('inforadar-motion', 'on') !== 'off';
  root.dataset.theme = read('inforadar-theme', 'dark') === 'light' ? 'light' : 'dark';
  function sync() {
    root.dataset.motion = motion && !media.matches ? 'on' : 'off';
    document.querySelectorAll('[data-theme-toggle]').forEach(button => {
      button.textContent = root.dataset.theme === 'light' ? '深色' : '浅色';
      button.setAttribute('aria-label', `切换为${button.textContent}主题`);
    });
    document.querySelectorAll('[data-motion-toggle]').forEach(button => {
      button.textContent = media.matches ? '静态背景' : motion ? '动态背景' : '静态背景';
      button.setAttribute('aria-pressed', String(motion && !media.matches));
      button.setAttribute('aria-label', media.matches ? '背景已暂停：遵循系统减少动态效果' : motion ? '暂停动态背景' : '继续动态背景');
      button.disabled = media.matches;
      button.title = media.matches ? '已遵循系统的减少动态效果设置' : '记住此浏览器的背景偏好';
    });
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = root.dataset.theme === 'light' ? '#f2f4f6' : '#0b0f14';
    window.dispatchEvent(new CustomEvent('radar:appearance'));
  }
  window.RadarAppearance = {
    sync,
    get enabled() { return motion && !media.matches; },
    toggleTheme() {
      root.dataset.theme = root.dataset.theme === 'light' ? 'dark' : 'light';
      write('inforadar-theme', root.dataset.theme); sync();
    },
    toggleMotion() { motion = !motion; write('inforadar-motion', motion ? 'on' : 'off'); sync(); },
  };
  document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('[data-theme-toggle]').forEach(button => button.addEventListener('click', window.RadarAppearance.toggleTheme));
    document.querySelectorAll('[data-motion-toggle]').forEach(button => button.addEventListener('click', window.RadarAppearance.toggleMotion));
    sync();
  });
  if (media.addEventListener) media.addEventListener('change', sync);
  else media.addListener(sync);
})();
