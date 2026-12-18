// Copie les fichiers utiles des bibliothèques installées par npm dans static/vendor.
// Lancé par le Dockerfile après « npm ci --ignore-scripts » (versions et empreintes du package-lock.json).
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";

const out = "static/vendor";
const files = {
  "d3/dist/d3.min.js": "d3.min.js",
  "@observablehq/plot/dist/plot.umd.min.js": "plot.umd.min.js",
  "maplibre-gl/dist/maplibre-gl.mjs": "maplibre-gl.mjs",
  "maplibre-gl/dist/maplibre-gl-worker.mjs": "maplibre-gl-worker.mjs",
  "maplibre-gl/dist/maplibre-gl.css": "maplibre-gl.css",
  "@fontsource-variable/instrument-sans/files/instrument-sans-latin-wdth-normal.woff2": "fonts/instrument-sans-latin.woff2",
  "@fontsource-variable/instrument-sans/files/instrument-sans-latin-ext-wdth-normal.woff2": "fonts/instrument-sans-latin-ext.woff2",
};
for (const [from, to] of Object.entries(files)) {
  const target = join(out, to);
  mkdirSync(dirname(target), { recursive: true });
  copyFileSync(join("node_modules", from), target);
}
const licences = [
  ["d3", "d3/LICENSE"],
  ["@observablehq/plot", "@observablehq/plot/LICENSE"],
  ["maplibre-gl", "maplibre-gl/LICENSE.txt"],
  ["Instrument Sans (@fontsource-variable/instrument-sans)", "@fontsource-variable/instrument-sans/LICENSE"],
];
writeFileSync(
  join(out, "LICENCES.txt"),
  licences.map(([name, path]) => `${name}\n${"=".repeat(name.length)}\n\n${readFileSync(join("node_modules", path), "utf8")}`).join("\n\n"),
);
console.log(`${Object.keys(files).length} fichiers copiés dans ${out}`);
