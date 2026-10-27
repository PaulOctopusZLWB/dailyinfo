import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
const window = {};
vm.runInNewContext(readFileSync(new URL('../web/report-calendar.js', import.meta.url), 'utf8'), { window });
const calendar = window.RadarCalendar;

test('month choices deduplicate dates and sort across years', () => {
  const result = calendar.months([{ date: '2026-10-27' }, { date: '2025-12-31' }, { date: '2026-10-01' }, { date: '2026-01-01' }]);
  assert.equal(JSON.stringify(result), JSON.stringify(['2026-10', '2026-01', '2025-12']));
});
test('October 2026 starts on Thursday in a Monday-first calendar', () => {
  const cells = calendar.monthCells('2026-10', ['2026-10-27']);
  assert.equal(cells.length, 35);
  assert.equal(cells[0], null);
  assert.equal(cells[2], null);
  assert.equal(cells[3].date, '2026-10-01');
  assert.equal(cells.filter(Boolean).length, 31);
});
test('only published dates are enabled', () => {
  const cells = calendar.monthCells('2026-10', ['2026-10-25', '2026-10-27']);
  assert.equal(cells.find(cell => cell?.date === '2026-10-27').available, true);
  assert.equal(cells.find(cell => cell?.date === '2026-10-26').available, false);
  assert.equal(cells.find(cell => cell?.date === '2026-10-28').available, false);
});
test('February includes leap day only in leap years', () => {
  assert.equal(calendar.monthCells('2024-02', []).filter(Boolean).length, 29);
  assert.equal(calendar.monthCells('2026-02', []).filter(Boolean).length, 28);
});
test('keyboard movement skips gaps and stays inside the published range', () => {
  const dates = ['2026-10-01', '2026-10-03', '2026-10-09'];
  assert.equal(calendar.shiftDate('2026-10-01', 1, dates), '2026-10-03');
  assert.equal(calendar.shiftDate('2026-10-03', -1, dates), '2026-10-01');
  assert.equal(calendar.shiftDate('2026-10-03', 7, dates), '2026-10-09');
  assert.equal(calendar.shiftDate('2026-10-09', 1, dates), '2026-10-09');
  assert.equal(calendar.shiftDate('2026-10-01', -7, dates), '2026-10-01');
});
test('keyboard movement crosses month and year boundaries', () => {
  assert.equal(calendar.shiftDate('2026-01-01', -1, ['2025-12-31', '2026-01-01']), '2025-12-31');
  assert.equal(calendar.shiftDate('2026-01-01', 1, []), null);
});
