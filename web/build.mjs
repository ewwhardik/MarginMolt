import {readFile, mkdir, writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {dirname, join} from 'node:path';

const root=dirname(fileURLToPath(import.meta.url));
const template=await readFile(join(root,'ui.html'),'utf8');
const css=await readFile(join(root,'studio.css'),'utf8');
const section=async name=>readFile(join(root,name),'utf8');
const engine=await section('worker.mjs');
const sample=engine.match(/const SAMPLE = `([\s\S]*?)`;/)[1];
const optic=await readFile(join(root,'optic.webp'));
const intro=(await section('intro.html')).replace('MARGINMOLT_OPTIC_ASSET','data:image/webp;base64,'+optic.toString('base64'));
const guide=await section('guide.html');
const edition=await section('edition.css');
const brief=await section('brief.js');
const html=template.replace('/* RESEARCH_BRIEF */',()=>brief).replace('/* MARGINMOLT_STUDIO_CSS */',()=>css+'\n'+edition)
  .replace('<!-- COVER -->',()=>intro).replace('<!-- GUIDE -->',()=>guide)
  .replace('/* SAMPLE_NOTEBOOK */',()=>JSON.stringify(sample));
const dist=join(root,'dist');
await mkdir(dist,{recursive:true});
for(const name of ['references.mjs','citations.mjs','research.mjs','delivery.mjs'])await writeFile(join(dist,name),await section(name));
await writeFile(join(dist,'worker.mjs'),engine.replace('import page from "./page.mjs";',()=> 'const page = '+JSON.stringify(html)+';'));
