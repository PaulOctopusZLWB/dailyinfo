/* UTC date arithmetic for the published-report picker; no browser dependencies. */
(() => {
  const valid = value => /^\d{4}-\d{2}-\d{2}$/.test(value);
  const months = reports => [...new Set(reports.map(item => item.date).filter(valid).map(date => date.slice(0, 7)))].sort().reverse();
  function monthCells(month, availableDates) {
    const [year, number] = month.split('-').map(Number);
    const available = new Set(availableDates);
    const first = new Date(Date.UTC(year, number - 1, 1));
    const offset = (first.getUTCDay() + 6) % 7;
    const days = new Date(Date.UTC(year, number, 0)).getUTCDate();
    return Array.from({ length: Math.ceil((offset + days) / 7) * 7 }, (_, index) => {
      const day = index - offset + 1;
      if (day < 1 || day > days) return null;
      const date = month + '-' + String(day).padStart(2, '0');
      return { date, day, available: available.has(date) };
    });
  }
  function shiftDate(date, days, availableDates) {
    const available = [...new Set(availableDates)].filter(valid).sort();
    if (!valid(date) || !available.length) return null;
    const [year, month, day] = date.split('-').map(Number);
    const target = new Date(Date.UTC(year, month - 1, day + days)).toISOString().slice(0, 10);
    if (days < 0) return available.filter(value => value <= target).pop() || available[0];
    return available.find(value => value >= target) || available[available.length - 1];
  }
  window.RadarCalendar = Object.freeze({ months, monthCells, shiftDate });
})();
