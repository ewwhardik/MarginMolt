import {readFile, mkdir, writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {dirname, join} from 'node:path';

const root=dirname(fileURLToPath(import.meta.url));
const html=await readFile(join(root,'ui.html'),'utf8');
const worker=await readFile(join(root,'worker.mjs'),'utf8');
const dist=join(root,'dist');
await mkdir(dist,{recursive:true});
await writeFile(join(dist,'worker.mjs'),worker.replace('import page from "./page.mjs";',()=> 'const page = '+JSON.stringify(html)+';'));
