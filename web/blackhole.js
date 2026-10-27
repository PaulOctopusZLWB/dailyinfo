/* Native WebGL 1, no textures or third-party runtime. See THIRD_PARTY_NOTICES.md. */
(() => {
  const instances = new WeakMap();
  const MODES = Object.freeze({
    entrance: { speed: .55, intensity: 2.1, position: [.73, .5], scale: 1.16, resolution: .72, maxFPS: 30 },
    reading: { speed: .12, intensity: .5, position: [.84, .65], scale: .53, resolution: .55, maxFPS: 18 },
  });
  const vertexSource = 'attribute vec2 a_position; void main(){ gl_Position=vec4(a_position,0.0,1.0); }';
  const clamp = (value, min, max) => Math.max(min, Math.min(max, Number(value) || min));
  const color = hex => /^#[0-9a-f]{6}$/i.test(hex) ? [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255) : [0, 0, 0];

  class BlackholeBackground {
    constructor(host, options = {}) {
      if (instances.has(host)) return instances.get(host);
      instances.set(host, this);
      this.host = host;
      this.canvas = host.querySelector('canvas');
      this.options = { mode: 'reading', pixelRatio: 1.5, paused: false, ...options };
      this.gl = null; this.program = null; this.buffer = null; this.shaders = [];
      this.destroyed = false; this.failed = false; this.loading = false;
      this.raf = 0; this.timer = 0; this.elapsed = 0; this.frames = 0; this.lastTime = 0;
      this.sampleTime = 0; this.slowFrames = 0; this.quality = 1;
      this.needsRender = true; this.hasFrame = false;
      this.abort = new AbortController();
      this.reduced = matchMedia('(prefers-reduced-motion: reduce)');
      this.small = matchMedia('(max-width: 640px)');
      this.lowPower = (navigator.hardwareConcurrency || 4) <= 4 || (navigator.deviceMemory || 8) <= 4;
      this.onVisibility = () => this.sync();
      this.onResize = () => { this.resize(); this.sync(); };
      this.onAppearance = () => {
        // A motion toggle freezes the existing frame. A theme change redraws
        // the same simulation time in the new palette.
        const theme = document.documentElement.dataset.theme;
        if (theme !== this.theme) { this.theme = theme; this.needsRender = true; }
        this.sync();
      };
      this.theme = document.documentElement.dataset.theme;
      this.onScroll = () => {
        const offscreen = this.options.mode === 'reading' && window.scrollY > this.host.clientHeight;
        if (offscreen !== this.offscreen) { this.offscreen = offscreen; this.sync(); }
      };
      this.onLost = event => {
        event.preventDefault(); this.failed = true; this.stop(); this.release(false);
        this.host.dataset.renderer = 'static'; this.host.dataset.reason = 'context-lost';
      };
      this.onRestored = () => {
        if (this.destroyed) return;
        this.failed = false;
        try { this.build(); this.resize(); this.sync(); } catch { this.fallback('restore-failed'); }
      };
      this.onPageHide = event => { if (event.persisted) this.stop(); else this.destroy(); };
      document.addEventListener('visibilitychange', this.onVisibility);
      window.addEventListener('radar:appearance', this.onAppearance);
      window.addEventListener('resize', this.onResize, { passive: true });
      window.addEventListener('scroll', this.onScroll, { passive: true });
      window.addEventListener('pagehide', this.onPageHide);
      window.addEventListener('pageshow', this.onVisibility);
      if (this.reduced.addEventListener) this.reduced.addEventListener('change', this.onVisibility);
      else this.reduced.addListener(this.onVisibility);
      this.canvas.addEventListener('webglcontextlost', this.onLost);
      this.canvas.addEventListener('webglcontextrestored', this.onRestored);
      this.observer = new ResizeObserver(this.onResize);
      this.observer.observe(host);
      this.host.dataset.renderer = 'static';
      this.sync();
    }

    config() {
      const mode = MODES[this.options.mode] || MODES.reading;
      const result = { ...mode, ...Object.fromEntries(Object.entries(this.options).filter(([, value]) => value !== undefined)) };
      if (this.small.matches && this.options.mode === 'entrance') {
        if (!this.options.position) result.position = [.5, .5];
        if (!this.options.scale) result.scale = 1.3;
      }
      return result;
    }

    update(options = {}) {
      if (this.destroyed) return;
      this.options = { ...this.options, ...options };
      this.offscreen = this.options.mode === 'reading' && window.scrollY > this.host.clientHeight;
      this.needsRender = true;
      this.lastTime = 0; this.resize(); this.sync();
    }

    staticReason() {
      if (this.reduced.matches) return 'reduced-motion';
      if (this.options.enabled === false) return 'disabled';
      if (window.RadarAppearance && !window.RadarAppearance.enabled) return 'disabled';
      return '';
    }

    async initialize() {
      if (this.destroyed || this.loading || this.failed) return;
      this.loading = true;
      try {
        const response = await fetch('/assets/blackhole.frag?v=20261027-visual-2', { signal: this.abort.signal, cache: 'no-cache' });
        if (!response.ok) throw new Error('shader-resource');
        this.fragmentSource = await response.text();
        if (this.destroyed) return;
        this.gl = this.canvas.getContext('webgl', {
          alpha: false, antialias: false, depth: false, stencil: false,
          powerPreference: 'low-power', preserveDrawingBuffer: false,
        });
        if (!this.gl) throw new Error('webgl-unavailable');
        this.build(); this.resize();
      } catch (error) {
        if (!this.destroyed && error.name !== 'AbortError') this.fallback(error.message === 'webgl-unavailable' ? error.message : 'shader-failed');
      } finally {
        this.loading = false;
        if (!this.destroyed && !this.failed) this.sync();
      }
    }

    build() {
      const gl = this.gl;
      const compile = (type, source) => {
        const shader = gl.createShader(type);
        if (!shader) throw new Error('shader-allocation');
        this.shaders.push(shader);
        gl.shaderSource(shader, source); gl.compileShader(shader);
        if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error('shader-compile');
        return shader;
      };
      const vertex = compile(gl.VERTEX_SHADER, vertexSource);
      const fragment = compile(gl.FRAGMENT_SHADER, this.fragmentSource);
      this.program = gl.createProgram();
      if (!this.program) throw new Error('program-allocation');
      gl.attachShader(this.program, vertex); gl.attachShader(this.program, fragment); gl.linkProgram(this.program);
      if (!gl.getProgramParameter(this.program, gl.LINK_STATUS)) throw new Error('shader-link');
      gl.useProgram(this.program);
      this.buffer = gl.createBuffer();
      if (!this.buffer) throw new Error('buffer-allocation');
      gl.bindBuffer(gl.ARRAY_BUFFER, this.buffer);
      gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 3, -1, -1, 3]), gl.STATIC_DRAW);
      const attribute = gl.getAttribLocation(this.program, 'a_position');
      gl.enableVertexAttribArray(attribute); gl.vertexAttribPointer(attribute, 2, gl.FLOAT, false, 0, 0);
      this.uniforms = {};
      ['resolution', 'position', 'time', 'scale', 'intensity', 'warm', 'cool', 'background', 'lightTheme'].forEach(name => {
        this.uniforms[name] = gl.getUniformLocation(this.program, `u_${name}`);
      });
      this.shaders.forEach(shader => { gl.detachShader(this.program, shader); gl.deleteShader(shader); });
      this.shaders = [];
      this.needsRender = true; this.hasFrame = false;
    }

    resize() {
      if (!this.gl || !this.program || this.destroyed) return;
      const cfg = this.config();
      const rect = this.host.getBoundingClientRect();
      const ratio = Math.min(window.devicePixelRatio || 1, clamp(cfg.pixelRatio, .5, 1.5));
      let factor = ratio * clamp(cfg.resolution, .25, 1) * this.quality * (this.lowPower ? .75 : 1);
      const budget = this.lowPower || this.small.matches ? 300000 : 720000;
      factor = Math.min(factor, Math.sqrt(budget / Math.max(1, rect.width * rect.height)));
      const width = Math.max(1, Math.floor(rect.width * factor));
      const height = Math.max(1, Math.floor(rect.height * factor));
      if (this.canvas.width !== width || this.canvas.height !== height) {
        this.canvas.width = width; this.canvas.height = height;
        this.needsRender = true;
      }
      this.gl.viewport(0, 0, width, height);
      this.host.dataset.resolution = `${width}×${height}`;
    }

    sync() {
      if (this.destroyed) return;
      this.stop();
      const reason = this.staticReason();
      if (this.failed) {
        this.host.dataset.renderer = 'static';
        return;
      }
      if (document.hidden) {
        this.host.dataset.reason = 'hidden';
        return;
      }
      if (!this.program) { this.initialize(); return; }
      this.host.dataset.renderer = 'webgl';
      if (reason || this.options.paused || this.offscreen) {
        this.host.dataset.reason = reason || (this.offscreen ? 'offscreen' : 'paused');
        if (!this.hasFrame || this.needsRender) this.renderFrame(performance.now(), false);
        return;
      }
      this.host.dataset.reason = 'running';
      this.lastTime = 0;
      this.draw(performance.now());
    }

    draw(now) {
      if (this.destroyed || this.failed || document.hidden || this.options.paused || this.staticReason() || this.offscreen) return;
      const cost = this.renderFrame(now);
      const cfg = this.config();
      const limit = Math.min(clamp(cfg.maxFPS, 1, 30), this.lowPower ? 15 : 30);
      this.timer = window.setTimeout(() => {
        this.timer = 0; this.raf = requestAnimationFrame(time => { this.raf = 0; this.draw(time); });
      }, Math.max(0, 1000 / limit - cost));
    }

    renderFrame(now, advance = true) {
      const cfg = this.config();
      const gl = this.gl; const u = this.uniforms;
      if (!gl || !this.program) return 0;
      if (advance && this.lastTime) this.elapsed += Math.min((now - this.lastTime) / 1000, .15) * clamp(cfg.speed, 0, 3);
      this.lastTime = advance ? now : 0;
      const begin = performance.now();
      const style = getComputedStyle(document.documentElement);
      const base = style.getPropertyValue('--bg').trim();
      const warm = cfg.warm || style.getPropertyValue(cfg.mode === 'entrance' ? '--fx-entry-warm' : '--gold').trim();
      const cool = cfg.cool || style.getPropertyValue(cfg.mode === 'entrance' ? '--fx-entry-cool' : '--blue').trim();
      gl.useProgram(this.program);
      gl.uniform2f(u.resolution, this.canvas.width, this.canvas.height);
      gl.uniform2f(u.position, clamp(cfg.position[0], 0, 1), clamp(cfg.position[1], 0, 1));
      gl.uniform1f(u.time, this.elapsed % 10000);
      gl.uniform1f(u.scale, clamp(cfg.scale, .05, 4));
      gl.uniform1f(u.intensity, clamp(cfg.intensity, 0, 4));
      gl.uniform1f(u.lightTheme, document.documentElement.dataset.theme === 'light' ? 1 : 0);
      gl.uniform3fv(u.warm, color(warm)); gl.uniform3fv(u.cool, color(cool));
      gl.uniform3fv(u.background, color(base));
      gl.drawArrays(gl.TRIANGLES, 0, 3);
      this.frames++;
      this.hasFrame = true; this.needsRender = false;
      const cost = performance.now() - begin;
      this.slowFrames = cost > 8 ? this.slowFrames + 1 : Math.max(0, this.slowFrames - 1);
      if (this.slowFrames > 12 && this.quality > .5) {
        this.quality = Math.max(.5, this.quality - .15); this.slowFrames = 0; this.resize();
      }
      if (!advance || this.frames === 1 || now - this.sampleTime > 1000) {
        this.sampleTime = now;
        this.host.dataset.frames = String(this.frames);
        this.host.dataset.mode = cfg.mode;
        this.host.dataset.frameLimit = String(Math.min(clamp(cfg.maxFPS, 1, 30), this.lowPower ? 15 : 30));
      }
      return cost;
    }

    stop() {
      cancelAnimationFrame(this.raf); clearTimeout(this.timer);
      this.raf = 0; this.timer = 0; this.lastTime = 0;
      this.host.dataset.frames = String(this.frames);
    }

    release(deleteResources = true) {
      if (this.gl && deleteResources) {
        this.shaders.forEach(shader => this.gl.deleteShader(shader));
        if (this.buffer) this.gl.deleteBuffer(this.buffer);
        if (this.program) this.gl.deleteProgram(this.program);
      }
      this.buffer = null; this.program = null; this.shaders = [];
    }

    fallback(reason) {
      this.failed = true; this.stop(); this.release();
      this.host.dataset.renderer = 'static'; this.host.dataset.reason = reason;
    }

    destroy() {
      if (this.destroyed) return;
      this.destroyed = true; this.abort.abort(); this.stop(); this.release();
      this.observer.disconnect();
      document.removeEventListener('visibilitychange', this.onVisibility);
      window.removeEventListener('radar:appearance', this.onAppearance);
      window.removeEventListener('resize', this.onResize);
      window.removeEventListener('scroll', this.onScroll);
      window.removeEventListener('pagehide', this.onPageHide);
      window.removeEventListener('pageshow', this.onVisibility);
      if (this.reduced.removeEventListener) this.reduced.removeEventListener('change', this.onVisibility);
      else this.reduced.removeListener(this.onVisibility);
      this.canvas.removeEventListener('webglcontextlost', this.onLost);
      this.canvas.removeEventListener('webglcontextrestored', this.onRestored);
      const extension = this.gl?.getExtension('WEBGL_lose_context');
      if (extension) extension.loseContext();
      this.gl = null;
      instances.delete(this.host);
      this.host.dataset.renderer = 'static'; this.host.dataset.reason = 'destroyed';
    }
  }
  window.BlackholeBackground = BlackholeBackground;
})();
