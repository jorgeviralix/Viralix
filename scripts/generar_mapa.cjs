/* VIRALIX — Mapa del crimen de la portada.
 *
 * Uso:   node scripts/generar_mapa.cjs   (requiere npm ci en scripts/)
 * Lee:   contenido/casos-espana.json  (casos españoles publicados, con coordenadas)
 * Crea:  contenido/mapa-portada.json  (contornos y puntos; scripts/construir.py lo inserta en index.html)
 *
 * Contornos: es-atlas → © Instituto Geográfico Nacional de España (CC BY 4.0).
 */
'use strict';
const fs = require('fs'); const path = require('path');
const d3 = require('d3-geo'); const topo = require('topojson-client');
const ROOT = path.resolve(__dirname, '..');
const es = require('es-atlas/es/provinces.json');
const casos = JSON.parse(fs.readFileSync(path.join(ROOT, 'contenido/casos-espana.json'), 'utf8'));
const W = 900, H = 640, MIN = 1.6; // MIN: distancia mínima (px) entre vértices, para aligerar el trazado

const CANARIAS = ['Las Palmas', 'Santa Cruz de Tenerife'];
const geoms = es.objects.provinces.geometries;
const pen = { type: 'GeometryCollection', geometries: geoms.filter((g) => !CANARIAS.includes(g.properties.name)) };
const can = { type: 'GeometryCollection', geometries: geoms.filter((g) => CANARIAS.includes(g.properties.name)) };

const proj = d3.geoConicConformal().rotate([3.5, 0]).parallels([37, 43]).fitExtent([[16, 16], [W - 16, H - 16]], topo.merge(es, pen.geometries));
const projCan = d3.geoMercator().fitExtent([[24, H - 104], [224, H - 22]], topo.merge(es, can.geometries));

function linea(coords, pr, cerrar) {
  let out = '', px = null, py = null, n = 0;
  coords.forEach((c, i) => {
    const p = pr(c); const x = Math.round(p[0]), y = Math.round(p[1]);
    const ultimo = i === coords.length - 1;
    if (px !== null && Math.hypot(p[0] - px, p[1] - py) < MIN && !ultimo) return;
    if (px !== null && x === Math.round(px) && y === Math.round(py)) return;
    out += (n ? 'L' : 'M') + x + ',' + y; px = p[0]; py = p[1]; n++;
  });
  return n > 2 || !cerrar ? out + (cerrar ? 'Z' : '') : '';
}
const area = (g, pr) => g.coordinates.map((pol) => pol.map((r) => linea(r, pr, true)).join('')).join('');
const malla = (m, pr) => m.coordinates.map((l) => linea(l, pr, false)).filter((s) => (s.match(/[ML]/g) || []).length > 1).join('');

// Puntos: posición real y, donde se amontonan (Madrid, Barcelona), separación mínima para poder tocarlos
const pts = casos.map((c) => { const p = proj([c.lon, c.lat]); return { slug: c.slug, x: p[0], y: p[1], x0: p[0], y0: p[1] }; });
const D = 27;
for (let k = 0; k < 400; k++) {
  for (let i = 0; i < pts.length; i++) for (let j = i + 1; j < pts.length; j++) {
    const a = pts[i], b = pts[j]; let dx = b.x - a.x, dy = b.y - a.y; let d = Math.hypot(dx, dy);
    if (d >= D) continue;
    if (d < 0.01) { dx = Math.cos(i + j); dy = Math.sin(i + j); d = 1; }
    const m = (D - Math.hypot(b.x - a.x, b.y - a.y)) / 2; a.x -= dx / d * m; a.y -= dy / d * m; b.x += dx / d * m; b.y += dy / d * m;
  }
  pts.forEach((p) => { p.x += (p.x0 - p.x) * 0.02; p.y += (p.y0 - p.y) * 0.02; });
}
const out = {
  w: W, h: H,
  tierra: area(topo.merge(es, pen.geometries), proj),
  provincias: malla(topo.mesh(es, pen, (a, b) => a !== b), proj),
  canarias: area(topo.merge(es, can.geometries), projCan),
  puntos: pts.map((p) => ({ slug: p.slug, x: Math.round(p.x), y: Math.round(p.y) })),
};
fs.writeFileSync(path.join(ROOT, 'contenido/mapa-portada.json'), JSON.stringify(out, null, 1) + '\n');
console.log(`mapa: ${out.puntos.length} puntos, trazados ${Math.round((out.tierra.length + out.provincias.length + out.canarias.length) / 1024)} KB`);
const lejos = pts.map((p) => [p.slug, Math.round(Math.hypot(p.x - p.x0, p.y - p.y0))]).filter((x) => x[1] > 12); console.log('desplazados más de 12 px:', JSON.stringify(lejos));
