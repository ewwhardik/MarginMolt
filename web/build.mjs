import {readFile, mkdir, writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {dirname, join} from 'node:path';

const root=dirname(fileURLToPath(import.meta.url));
const template=await readFile(join(root,'ui.html'),'utf8');
const css=await readFile(join(root,'studio.css'),'utf8');
const html=template.replace('/* MARGINMOLT_STUDIO_CSS */',()=>css);
const dist=join(root,'dist');
await mkdir(dist,{recursive:true});
for(const name of ['worker','gateway']){
  const source=await readFile(join(root,name+'.mjs'),'utf8');
  await writeFile(join(dist,name+'.mjs'),source.replace('import page from "./page.mjs";',()=> 'const page = '+JSON.stringify(html)+';'));
}
