// Info Radar / Blackhole flow study.
// Mathematical and visual reference: "Blackhole", Xor, https://fragcoord.xyz/s/bdf4dchf
// Independently expanded implementation of the five mapping stages, with local
// palette, bounded arithmetic and WebGL 1 compatibility. No external shader load.
// Attribution and license investigation: THIRD_PARTY_NOTICES.md.
#ifdef GL_FRAGMENT_PRECISION_HIGH
precision highp float;
#else
precision mediump float;
#endif
uniform vec2 u_resolution;
uniform vec2 u_position;
uniform float u_time;
uniform float u_scale;
uniform float u_intensity;
uniform vec3 u_warm;
uniform vec3 u_cool;
uniform vec3 u_background;
uniform float u_lightTheme;

void main() {
  // 1. View coordinates: keep the field isotropic, including portrait screens.
  vec2 screen = max(u_resolution, vec2(1.0));
  vec2 point = (gl_FragCoord.xy - screen * u_position) / screen.y;
  point *= 2.0 / max(0.7 * u_scale, 0.035);
  point = clamp(point, vec2(-16.0), vec2(16.0));

  // 2. Rational lens: a displaced, regularized pole stretches the diagonal.
  // This creates the flowing throat; an ellipse with radial stripes cannot.
  vec2 toPole = point - vec2(-0.2, 0.2);
  float poleDistance2 = max(dot(toPole, toPole), 0.0001);
  float lensGain = poleDistance2 / (0.2 + 0.1 * poleDistance2);
  vec2 lens = vec2(point.x + point.y, (point.y - point.x) * lensGain);
  lens = clamp(lens, vec2(-32.0), vec2(32.0));

  // 3. Logarithmic twist: differential angular velocity winds the field inward.
  float phase = log(max(length(lens), 0.0001)) + u_time * 0.2;
  float cs = cos(phase);
  float sn = sin(phase);
  vec2 field = vec2(lens.x * cs - lens.y * sn, lens.x * sn + lens.y * cs) * 5.0;

  // 4. Layered advection: feedback in the swapped coordinates folds the streams.
  // Accumulate after each update. Every value and loop index is initialized.
  vec2 energy = vec2(0.0);
  for (int layer = 1; layer <= 9; layer++) {
    float frequency = float(layer);
    vec2 displacement = sin(field.yx * frequency + vec2(u_time));
    field += displacement * (0.7 / frequency) + vec2(0.5);
    energy += sin(field) + vec2(1.0);
  }

  // 5. Optical transfer: turbulent density, central extinction, photon band,
  // then an exponential exposure. The dark center emerges from extinction.
  vec2 densityPoint = sin(field / 0.3) * 0.2 + lens * vec2(1.0, 2.0);
  float densityDistance = length(densityPoint) - 1.0;
  float density = 0.1 + 0.1 * densityDistance * densityDistance;
  float extinction = 1.0 + 7.0 * exp(clamp(0.3 * lens.y - dot(lens, lens), -16.0, 1.0));
  float photonBand = 0.03 + abs(length(point) - 0.7);
  // Log-domain transfer also remains finite on mediump-only fragment hardware.
  vec2 opticalDepth = lens.x * vec2(0.6, -1.0) - log(max(energy, vec2(0.0001)));
  opticalDepth -= log(max(density, 0.0001)) + log(extinction) + log(photonBand);
  opticalDepth += log(0.2);
  vec2 exposure = exp(clamp(opticalDepth, vec2(-16.0), vec2(8.0)));
  vec2 light = vec2(1.0) - exp(-max(exposure, vec2(0.0)));
  float warmShare = light.x / max(light.x + light.y, 0.0001);
  vec3 tint = mix(u_cool, u_warm, smoothstep(0.25, 0.75, warmShare));
  vec3 radiance = tint * max(light.x, light.y);
  float fade = 1.0 - smoothstep(2.6, 6.0, length(point));
  vec3 rgb = vec3(1.0) - exp(-radiance * max(u_intensity, 0.0) * 1.8);
  vec3 darkColor = u_background + rgb * fade;
  // Light uses translucent blue/copper ink on a cool paper ground. It has
  // its own transfer curve; the center remains paper, never a black canvas.
  float ink = (1.0 - exp(-max(light.x, light.y) * max(u_intensity, 0.0))) * 0.64;
  vec3 lightColor = mix(u_background, tint, ink * fade);
  gl_FragColor = vec4(mix(darkColor, lightColor, u_lightTheme), 1.0);
}
