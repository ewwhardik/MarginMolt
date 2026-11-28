import { readFile, mkdir, writeFile, readdir, copyFile } from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const root = dirname(fileURLToPath(import.meta.url));
const template = await readFile(join(root, 'ui.html'), 'utf8');
const css = await readFile(join(root, 'studio.css'), 'utf8');
const section = async name => readFile(join(root, name), 'utf8');
const registry=await readFile(join(root,'../marginmolt/registry.mjs'),'utf8');
const forBundle=source=>source.replaceAll('../marginmolt/registry.mjs','./registry.mjs');
const engine = forBundle(await section('worker.mjs'));
const sample = engine.match(/const SAMPLE = `([\s\S]*?)`;/)[1];
const optic = await readFile(join(root, 'optic.webp'));
const intro = (await section('intro.html')).replace('MARGINMOLT_OPTIC_ASSET', 'data:image/webp;base64,' + optic.toString('base64'));
const guide = await section('guide.html');
const edition = await section('edition.css');
const brief = await section('brief.js');

const html = template.replace("/* REGISTRY_EXPORT */",()=>registry.slice(registry.indexOf("export function interchange")).replace("export function","function"))
  .replace('/* RESEARCH_BRIEF */', () => brief)
  .replace('/* MARGINMOLT_STUDIO_CSS */', () => css + '\n' + edition)
  .replace('<!-- COVER -->', () => intro)
  .replace('<!-- GUIDE -->', () => guide)
  .replace('/* SAMPLE_NOTEBOOK */', () => JSON.stringify(sample));

// 1. Cloudflare Worker bundle (web/dist/)
const dist = join(root, 'dist');
await mkdir(dist, { recursive: true });
await writeFile(join(dist,"registry.mjs"),registry);
for (const name of ['references.mjs', 'citations.mjs', 'research.mjs', 'delivery.mjs']) {
  await writeFile(join(dist, name), forBundle(await section(name)));
}
await writeFile(join(dist, 'worker.mjs'), engine.replace('import page from "./page.mjs";', () => 'const page = ' + JSON.stringify(html) + ';'));

// 2. GitHub Pages standalone static site (docs/ and web/pages/)
for (const pages of [join(root, 'pages'), join(root, '..', 'docs')]) {
  const pagesData = join(pages, 'data');
  await mkdir(pagesData, { recursive: true });
  await writeFile(join(pages,"registry.mjs"),registry);
  await writeFile(join(pages, 'index.html'), html);
  await writeFile(join(pages, '.nojekyll'), '');
  for (const name of ['references.mjs', 'citations.mjs', 'research.mjs', 'client.mjs']) {
    await writeFile(join(pages, name), forBundle(await section(name)));
  }
  const rawDataDir = join(root, '..', 'marginmolt', 'data');
  for (const entry of await readdir(rawDataDir)) {
    if (entry.endsWith('.bin')) await copyFile(join(rawDataDir, entry), join(pagesData, entry));
  }
}
