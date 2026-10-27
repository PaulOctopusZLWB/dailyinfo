// Lifecycle tests complement the real-browser GLSL and rendering checks.
// Run: node --test tests/test_blackhole.mjs
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

const source = readFileSync(new URL('../web/blackhole.js', import.meta.url), 'utf8');
const fragment = readFileSync(new URL('../web/blackhole.frag', import.meta.url), 'utf8');
class Events {
  listeners = new Map();
  addEventListener(name, fn) { if (!this.listeners.has(name)) this.listeners.set(name, new Set()); this.listeners.get(name).add(fn); }
  removeEventListener(name, fn) { this.listeners.get(name)?.delete(fn); }
  emit(name, event = {}) { this.listeners.get(name)?.forEach(fn => fn(event)); }
  get listenerCount() { return [...this.listeners.values()].reduce((sum, values) => sum + values.size, 0); }
}
function environment({ reduced = false, enabled = true, unavailable = false, compileFails = false, theme = 'dark', fetchFails = false, cores = 8 } = {}) {
  const window = new Events(), document = new Events(), canvas = new Events();
  const counts = { contexts: 0, programs: 0, buffers: 0, shaders: 0, lost: 0, draws: 0 };
  const uniforms = {};
  const gl = {
    VERTEX_SHADER: 1, FRAGMENT_SHADER: 2, COMPILE_STATUS: 3, LINK_STATUS: 4, ARRAY_BUFFER: 5, STATIC_DRAW: 6, FLOAT: 7, TRIANGLES: 8,
    createShader: () => { counts.shaders++; return {}; }, shaderSource() {}, compileShader() {},
    getShaderParameter: () => !compileFails, deleteShader: () => counts.shaders--,
    createProgram: () => { counts.programs++; return {}; }, attachShader() {}, detachShader() {}, linkProgram() {},
    getProgramParameter: () => true, useProgram() {}, deleteProgram: () => counts.programs--,
    createBuffer: () => { counts.buffers++; return {}; }, bindBuffer() {}, bufferData() {}, deleteBuffer: () => counts.buffers--,
    getAttribLocation: () => 0, enableVertexAttribArray() {}, vertexAttribPointer() {},
    getUniformLocation: (_, name) => name, uniform1f: (name, value) => uniforms[name] = value,
    uniform2f: (name, ...value) => uniforms[name] = value, uniform3fv: (name, value) => uniforms[name] = value,
    viewport() {}, drawArrays: () => counts.draws++,
    getExtension: () => ({ loseContext: () => counts.lost++ }),
  };
  canvas.getContext = () => { counts.contexts++; return unavailable ? null : gl; };
  const host = { dataset: {}, clientHeight: 2160, querySelector: () => canvas, getBoundingClientRect: () => ({ width: 3840, height: 2160 }) };
  const media = new Events(); media.matches = reduced;
  const small = new Events(); small.matches = false;
  document.documentElement = { dataset: { theme } }; document.hidden = false;
  window.RadarAppearance = { enabled }; window.devicePixelRatio = 3; window.scrollY = 0;
  let id = 0, time = 100;
  const timers = new Map(), frames = new Map();
  const styles = { '--bg': '#0b0f14', '--gold': '#c5a56a', '--blue': '#6e9fc7', '--fx-entry-warm': '#f6a12f', '--fx-entry-cool': '#247cff' };
  const sandbox = {
    window, document, navigator: { hardwareConcurrency: cores, deviceMemory: 8 }, Float32Array, AbortController,
    performance: { now: () => time++ }, getComputedStyle: () => ({ getPropertyValue: key => styles[key] }),
    matchMedia: query => query.includes('reduced') ? media : small,
    ResizeObserver: class { observe() {} disconnect() { this.disconnected = true; } },
    requestAnimationFrame: fn => { const next = ++id; frames.set(next, fn); return next; },
    cancelAnimationFrame: key => frames.delete(key), clearTimeout: key => timers.delete(key),
    fetch: async () => { if (fetchFails) throw new Error('offline'); return { ok: true, text: async () => fragment }; },
  };
  window.setTimeout = fn => { const next = ++id; timers.set(next, fn); return next; };
  vm.runInNewContext(source, sandbox);
  const fx = new window.BlackholeBackground(host);
  return { fx, host, window, document, canvas, gl, counts, uniforms, timers, frames, media, Class: window.BlackholeBackground };
}
const ready = async () => new Promise(resolve => setImmediate(resolve));

test('reuses one context across mode changes and respects the pixel budget', async () => {
  const env = environment(); await ready();
  assert.equal(env.host.dataset.renderer, 'webgl');
  assert.ok(env.canvas.width * env.canvas.height <= 720000);
  for (let i = 0; i < 20; i++) env.fx.update({ mode: i % 2 ? 'entrance' : 'reading' });
  assert.equal(env.counts.contexts, 1);
  assert.equal(new env.Class(env.host), env.fx);
  assert.equal(env.counts.programs, 1); assert.equal(env.counts.buffers, 1); assert.equal(env.counts.shaders, 0);
  env.fx.destroy();
  assert.equal(env.counts.programs, 0); assert.equal(env.counts.buffers, 0);
  assert.equal(env.counts.lost, 1); assert.equal(env.window.listenerCount, 0); assert.equal(env.document.listenerCount, 0);
  assert.equal(env.timers.size + env.frames.size, 0);
});
test('motion off freezes the exact frame and resumes without a time jump', async () => {
  const env = environment(); await ready(); env.fx.renderFrame(1000);
  const elapsed = env.fx.elapsed, draws = env.counts.draws;
  env.window.RadarAppearance.enabled = false; env.window.emit('radar:appearance');
  assert.equal(env.host.dataset.renderer, 'webgl');
  assert.equal(env.host.dataset.reason, 'disabled');
  assert.equal(env.counts.draws, draws); assert.equal(env.fx.elapsed, elapsed);
  assert.equal(env.timers.size + env.frames.size, 0);
  env.fx.draw(90000); assert.equal(env.counts.draws, draws);
  env.window.RadarAppearance.enabled = true; env.window.emit('radar:appearance');
  assert.equal(env.fx.elapsed, elapsed);
  assert.equal(env.counts.contexts, 1); env.fx.destroy();
});
test('reduced motion renders one frame and schedules no animation', async () => {
  const env = environment({ reduced: true }); await ready();
  assert.equal(env.counts.draws, 1); assert.equal(env.host.dataset.reason, 'reduced-motion');
  assert.equal(env.timers.size + env.frames.size, 0); env.fx.destroy();
});
test('theme changes redraw the same paused time using the light transfer', async () => {
  const env = environment({ enabled: false }); await ready();
  const elapsed = env.fx.elapsed;
  env.document.documentElement.dataset.theme = 'light'; env.window.emit('radar:appearance');
  assert.equal(env.uniforms.u_lightTheme, 1); assert.equal(env.fx.elapsed, elapsed);
  assert.equal(env.host.dataset.renderer, 'webgl');
  assert.equal(env.timers.size, 0); assert.equal(env.counts.contexts, 1); env.fx.destroy();
});
test('hidden pages and focused reading cancel all scheduled GPU work', async () => {
  const env = environment(); await ready();
  env.document.hidden = true; env.document.emit('visibilitychange');
  assert.equal(env.host.dataset.reason, 'hidden'); assert.equal(env.timers.size + env.frames.size, 0);
  env.document.hidden = false; env.document.emit('visibilitychange');
  assert.equal(env.host.dataset.reason, 'running');
  env.fx.update({ paused: true }); assert.equal(env.host.dataset.reason, 'paused');
  assert.equal(env.timers.size + env.frames.size, 0); env.fx.destroy();
});
test('WebGL absence and resource failure keep a static fallback', async () => {
  for (const options of [{ unavailable: true }, { fetchFails: true }]) {
    const env = environment(options); await ready();
    assert.equal(env.host.dataset.renderer, 'static'); assert.equal(env.timers.size + env.frames.size, 0);
    env.fx.destroy();
  }
});
test('compile failure releases every allocated shader', async () => {
  const env = environment({ compileFails: true }); await ready();
  assert.equal(env.host.dataset.reason, 'shader-failed');
  assert.equal(env.counts.shaders, 0); assert.equal(env.counts.programs, 0);
  assert.equal(env.timers.size + env.frames.size, 0); env.fx.destroy();
});
test('context loss falls back and restoration reuses the existing canvas context', async () => {
  const env = environment(); await ready();
  let prevented = false;
  env.canvas.emit('webglcontextlost', { preventDefault: () => prevented = true });
  // The browser releases all GPU allocations when a context is lost.
  env.counts.programs = 0; env.counts.buffers = 0;
  assert.equal(prevented, true); assert.equal(env.host.dataset.reason, 'context-lost');
  assert.equal(env.timers.size + env.frames.size, 0);
  env.canvas.emit('webglcontextrestored');
  assert.equal(env.host.dataset.renderer, 'webgl'); assert.equal(env.counts.contexts, 1);
  env.fx.destroy();
});
test('low power devices use a smaller framebuffer and a 15 FPS ceiling', async () => {
  const env = environment({ cores: 4 }); await ready();
  assert.ok(env.canvas.width * env.canvas.height <= 300000);
  env.fx.renderFrame(2000);
  assert.equal(env.host.dataset.frameLimit, '15'); env.fx.destroy();
});
