import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { setTimeout as delay } from 'node:timers/promises';
import test from 'node:test';

import edge, { Workspace, plan } from './worker.mjs';

const notebook = 'We rely on the study for our conclusion. [Source](https://doi.org/10.1126/science.1256151)';
const records = JSON.parse(await readFile(new URL('../examples/crossref.json', import.meta.url)));

// Isolate storage exactly as a real Durable Object would: a returned value is
// a snapshot, so mutating it never silently persists changes.
function context() {
  const data = new Map();
  const pending = [];
  let alarm = null;
  return {
    storage: {
      kv: {
        get(key) { return structuredClone(data.get(key)); },
        put(key, value) { data.set(key, structuredClone(value)); },
        delete(key) { return data.delete(key); },
      },
      async setAlarm(value) { alarm = Number(value); },
      async getAlarm() { return alarm; },
      async deleteAlarm() { alarm = null; },
    },
    waitUntil(work) { pending.push(work); },
    async drain() {
      while (pending.length) await Promise.all(pending.splice(0));
    },
  };
}

function send(workspace, path, body) {
  const origin = 'https://marginmolt.example';
  return workspace.fetch(new Request(origin + '/api/' + path, body === undefined ? {} : {
    method: 'POST',
    headers: { 'content-type': 'application/json', origin },
    body: JSON.stringify(body),
  }));
}

async function state(workspace) {
  const response = await send(workspace, 'state');
  assert.equal(response.status, 200);
  return response.json();
}

async function command(workspace, path, body = {}) {
  const response = await send(workspace, path, body);
  assert.ok(response.ok, path + ' failed: ' + response.status + ' ' + await response.text());
}

function tools(t, intercept) {
  let count = 0;
  t.mock.method(globalThis, 'fetch', async (input, init = {}) => {
    count++;
    const request = new Request(input, init);
    const url = new URL(request.url);
    if (url.hostname === 'api.crossref.org') {
      const doi = decodeURIComponent(url.pathname.slice('/works/'.length)).toLowerCase();
      assert.ok(records[doi], 'Unexpected DOI: ' + doi);
      if (intercept) await intercept(request);
      return Response.json({ status: 'ok', message: records[doi] });
    }
    if (url.hostname === 'api.cloudflare.com') {
      return Response.json({ success: true, result: { response: 'dependent' } });
    }
    throw new Error('Unexpected tool host: ' + url.hostname);
  });
  return () => count;
}

function actor(ctx, ai = { async run() { return { response: 'dependent' }; } }) {
  return new Workspace(ctx, {
    CLOUDFLARE_ACCOUNT_ID: 'f'.repeat(32),
    CLOUDFLARE_API_TOKEN: 'ephemeral-test-value',
    AI: ai,
  });
}

async function until(predicate) {
  const deadline = performance.now() + 3000;
  while (!predicate()) {
    assert.ok(performance.now() < deadline, 'Timed out waiting for the live tool call');
    await delay(5);
  }
}

test('one stop aborts live transport and persists a latch until explicitly rearmed', async t => {
  const ctx = context();
  const workspace = actor(ctx);
  let signal;
  const count = tools(t, request => new Promise((_, reject) => {
    signal = request.signal;
    signal.addEventListener('abort', () => reject(signal.reason), { once: true });
  }));
  await command(workspace, 'start', { text: notebook });
  const activeAlarm = workspace.alarm();
  await until(() => signal);
  assert.equal(signal.aborted, false);
  await command(workspace, 'stop');
  assert.equal(signal.aborted, true, 'Stop must abort the pending transport');
  await activeAlarm;
  await ctx.drain();
  const stopped = await state(workspace);
  assert.equal(stopped.status, 'stopped');
  assert.equal(stopped.watch, false);
  assert.equal(await ctx.storage.getAlarm(), null);
  const total = count();
  await workspace.alarm(); // A previously queued alarm can still arrive.
  assert.equal(count(), total);
  assert.equal((await state(workspace)).status, 'stopped');
  const restarted = actor(ctx);
  assert.equal((await state(restarted)).status, 'stopped', 'Latch survives object restart');
  assert.equal((await send(restarted, 'start', { text: notebook })).ok, false);
  await command(restarted, 'reset');
  assert.equal((await state(restarted)).status, 'idle');
  assert.equal(count(), total, 'Rearming alone must never start tool calls');
});

test('stop disarms a scheduled recurring watch and rejects queued delivery', async t => {
  const ctx = context();
  const workspace = actor(ctx);
  const calls = tools(t);
  await command(workspace, 'start', { text: notebook });
  await workspace.alarm();
  await ctx.drain();
  await command(workspace, 'watch', { enabled: true });
  const watching = await state(workspace);
  assert.equal(watching.watch, true);
  assert.ok(await ctx.storage.getAlarm(), 'A watch must arm a future alarm');
  await command(workspace, 'stop');
  const stopped = await state(workspace);
  assert.equal(stopped.watch, false);
  assert.equal(stopped.status, 'stopped');
  assert.equal(await ctx.storage.getAlarm(), null);
  const blockedReview=await send(workspace,'review',{id:stopped.findings[0].id,done:true});
  assert.equal(blockedReview.status,409);
  const before = calls();
  await workspace.alarm();
  assert.equal(calls(), before);
});

test('late response from a non-cooperative provider cannot publish after rearm', async t => {
  let release;
  const ctx = context();
  const workspace = actor(ctx);
  const count = tools(t, async () => {
    await new Promise(resolve => { release = resolve; });
  });
  await command(workspace, 'start', { text: notebook });
  const activeAlarm = workspace.alarm();
  await until(() => release);
  await command(workspace, 'stop');
  await command(workspace, 'reset');
  const before = await state(workspace);
  const total = count();
  release();
  await activeAlarm;
  await ctx.drain();
  const after = await state(workspace);
  assert.deepEqual(after.findings, before.findings);
  assert.equal(after.status, 'idle');
  assert.equal(count(), total, 'A late tool result must not dispatch another tool call');
});

test('reconciling identical input retains one task and its review decision', async t => {
  const ctx = context();
  const workspace = actor(ctx);
  tools(t);
  await command(workspace, 'start', { text: notebook });
  await workspace.alarm();
  await ctx.drain();
  const first = await state(workspace);
  assert.equal(first.status, 'complete');
  assert.equal(first.findings.length, 1);
  const id = first.findings[0].id;
  await command(workspace, 'review', { id, done: true });
  await command(workspace, 'start', { text: notebook });
  await workspace.alarm();
  await ctx.drain();
  const second = await state(workspace);
  assert.equal(second.status, 'complete');
  assert.deepEqual(second.findings.map(f => f.id), [id]);
  assert.equal(second.findings[0].done, true);
});

test('stop during inference preserves the last complete review queue', async t => {
  const ctx = context();
  let pendingInference;
  let hold = false;
  const workspace = actor(ctx, {
    async run() {
      if (hold) await new Promise(resolve => { pendingInference = resolve; });
      return { response: 'dependent' };
    },
  });
  tools(t);
  await command(workspace, 'start', { text: notebook });
  await workspace.alarm();
  await ctx.drain();
  const baseline = (await state(workspace)).findings;
  assert.equal(baseline.length, 1);

  hold = true;
  await command(workspace, 'start', { text: 'Updated evidence claim. ' + notebook });
  const active = workspace.alarm();
  await until(() => pendingInference);
  await command(workspace, 'stop');
  pendingInference();
  await active;
  await ctx.drain();
  const stopped = await state(workspace);
  assert.equal(stopped.status, 'stopped');
  assert.deepEqual(stopped.findings, baseline, 'Only a completed run may replace the queue');
});

test('an outstanding revoked model call cannot strand a newly armed run', async t => {
  const ctx = context();
  let finishFirst;
  let modelCalls = 0;
  const workspace = actor(ctx, {
    async run() {
      modelCalls++;
      if (modelCalls === 1) await new Promise(resolve => { finishFirst = resolve; });
      return { response: 'dependent' };
    },
  });
  tools(t);
  await command(workspace, 'start', { text: notebook });
  const firstAlarm = workspace.alarm();
  await until(() => finishFirst);
  await command(workspace, 'stop');
  const revokedEpoch = (await state(workspace)).epoch;
  await command(workspace, 'reset');
  await command(workspace, 'start', { text: 'Replacement notebook. ' + notebook });
  // An old hard-reset dispatch can arrive after the user rearmed.
  const lateTerminate = await workspace.fetch(new Request('https://workspace/internal/terminate', {
    method: 'POST', body: JSON.stringify({ epoch: revokedEpoch }),
  }));
  assert.ok(lateTerminate.ok);
  const secondAlarm = workspace.alarm();
  try {
    await secondAlarm;
    assert.equal((await state(workspace)).status, 'complete', 'Fresh epoch must have its own controller');
  } finally {
    finishFirst();
    await firstAlarm;
  }
  const finalState = await state(workspace);
  assert.equal(finalState.findings.length, 1);
  assert.match(finalState.findings[0].quote, /Replacement notebook/);
  assert.equal(modelCalls, 2);
});

test('duplicate alarm delivery after completion waits until the next watch deadline', async t => {
  const ctx = context();
  const workspace = actor(ctx);
  const calls = tools(t);
  await command(workspace, 'start', { text: notebook });
  await workspace.alarm();
  await command(workspace, 'watch', { enabled: true });
  const before = await state(workspace);
  assert.ok(before.nextAt > Date.now());
  const previousCalls = calls();
  await workspace.alarm();
  const after = await state(workspace);
  assert.equal(after.run, before.run);
  assert.equal(calls(), previousCalls);
  assert.equal(after.nextAt, before.nextAt);
});

test('the public stop route durably latches before requesting a hard isolate reset', async () => {
  const ctx = context();
  let reset;
  ctx.abort = (reason, options) => {
    reset = { reason, options, persisted: ctx.storage.kv.get('state') };
    throw new Error('Durable Object reset');
  };
  const instance = actor(ctx);
  const stub = { fetch(url, init) { return instance.fetch(new Request(url, init)); } };
  const env = { WORKSPACES: { idFromName(name) { return name; }, get() { return stub; } } };
  const origin = 'https://marginmolt.example';
  const session = await edge.fetch(new Request(origin + '/api/state'), env);
  const cookie = session.headers.get('set-cookie').split(';')[0];
  const post = site => new Request(origin + '/api/stop', { method: 'POST',
    headers: { origin: site, cookie, 'content-type': 'application/json' }, body: '{}' });
  assert.equal((await edge.fetch(post('https://other.example'), env)).status, 403);
  assert.equal(reset, undefined);
  const stopped = await edge.fetch(post(origin), env);
  assert.equal(stopped.status, 200);
  const result = await stopped.json();
  assert.equal(result.status, 'stopped');
  assert.equal(reset.persisted.epoch, result.epoch);
  assert.equal(reset.persisted.status, 'stopped');
  assert.equal(reset.options.retryAlarm, false, 'A hard reset must suppress alarm retries');
});

test('editing a heading keeps a review; editing its supporting claim reopens it', async t => {
  const w=actor(context());tools(t);
  async function scan(text){await command(w,'start',{text});await w.alarm();return (await state(w)).findings;}
  const [first]=await scan(notebook);
  await command(w,'review',{id:first.id,done:true});
  const [moved]=await scan('# Notes\n\n'+notebook);
  assert.equal(moved.id,first.id);assert.equal(moved.done,true);
  const [edited]=await scan('Qualified conclusion. '+notebook);
  assert.notEqual(edited.id,first.id);assert.equal(edited.done,false);
  await command(w,'review',{id:edited.id,done:true});
  const copies=await scan([edited.quote,edited.quote].join('\n\n'));
  assert.equal(new Set(copies.map(f=>f.id)).size,2);
  assert.ok(copies.every(f=>!f.done));
});

test('lost metadata retains prior evidence and commits independent work',async t=>{
  const w=actor(context());let missing=false;
  t.mock.method(globalThis,'fetch',async input=>{
    const doi=decodeURIComponent(new URL(input).pathname.split('/works/')[1]);
    if(doi==='10.9999/missing')return new Response('',{status:404});
    let record=records[doi];
    if(missing && record?.['updated-by'])record={DOI:doi};
    return Response.json({message:record});
  });
  await command(w,'start',{text:notebook});await w.alarm();
  missing=true;
  await command(w,'start',{text:notebook+'\n\n10.9999/missing'});await w.alarm();
  const s=await state(w);
  assert.equal(s.stage,'Partially verified');assert.equal(s.findings[0].change,'unverified');
  assert.equal(s.report.unresolved.length,2);assert.equal(s.report.retained,1);
});

test('separate Markdown list items keep independent citations and source lines',()=>{
  const items=plan('# Notebook\n\n- First claim 10.1234/one\n  with context\n- Next claim 10.1234/two');
  assert.deepEqual(items.map(x=>[x.line,x.doi,x.mixed]),[[3,'10.1234/one',false],[5,'10.1234/two',false]]);
  assert.match(items[0].quote,/with context/);
  assert.equal(plan('#fieldnotes 10.1234/one').length,1);
});

test('deep investigation budgets shared references and verifies the full citation path',async t=>{
  const w=actor(context()), calls=new Map();
  const source='10.1126/science.1256151', root='10.9999/parent', missing='10.9999/missing';
  const bibliography=[{unstructured:'no DOI'},{DOI:missing},...Array.from({length:8},(_,i)=>({DOI:'10.9999/r'+i})),{DOI:source},{DOI:source}];
  t.mock.method(globalThis,'fetch',async url=>{
    const doi=decodeURIComponent(new URL(url).pathname.slice(7));
    calls.set(doi,(calls.get(doi)||0)+1);
    if(doi===missing)return new Response(null,{status:404});
    const paper=doi===root?{DOI:root,reference:bibliography}:records[doi]||{DOI:doi};
    return Response.json({message:paper});
  });
  await command(w,'start',{text:notebook+'\n\nRead '+root,depth:'deep'});
  await w.alarm();
  const s=await state(w), trace=s.report.trace;
  assert.equal(s.status,'complete');
  assert.equal(trace.sources.length,6);
  assert.equal(trace.eligible,10);
  const target=trace.sources.find(r=>r.doi===source);
  assert.deepEqual(target.via,[root]);
  assert.deepEqual(target.notices,['10.1126/science.aac6638']);
  assert.match(trace.sources.find(r=>r.doi===missing).error,/could not verify/);
  assert.equal(trace.parents.find(p=>p.doi===root).withoutDoi,1);
  assert.equal(trace.parents.find(p=>p.doi===source).available,false);
  assert.equal(calls.get(source),1);
  assert.equal(s.findings.length,1);
});

test('a stop during bibliography traversal preserves the last completed report',async t=>{
  const w=actor(context());
  let release;
  t.mock.method(globalThis,'fetch',async url=>{
    const doi=decodeURIComponent(new URL(url).pathname.slice(7));
    if(doi==='10.9999/child')await new Promise(resolve=>release=resolve);
    return Response.json({message:{DOI:doi,reference:[{DOI:'10.9999/child'}]}});
  });
  const text='Paper 10.9999/root';
  await command(w,'start',{text});await w.alarm();
  const last=(await state(w)).report;
  await command(w,'start',{text,depth:'deep'});const scan=w.alarm();
  await until(()=>release);await command(w,'stop');release();await scan;
  assert.deepEqual((await state(w)).report,last);
});

test('quota fallback sends the cited passage, records its model and respects user settings',async t=>{
  const w=actor(context(),{async run(){throw Error('3036 daily free allocation');}});
  w.env.GROQ_API_KEY='mock-only';
  let attempts=0;
  t.mock.method(globalThis,'fetch',async (url,init)=>{
    if(new URL(url).hostname==='api.groq.com'){
      attempts++;
      assert.equal(init.headers.Authorization,'Bearer mock-only');
      const body=JSON.parse(init.body);
      assert.equal(body.model,'openai/gpt-oss-120b');
      assert.equal(body.messages[1].content,notebook);
      return Response.json({choices:[{message:{content:'dependent'}}],usage:{prompt_tokens:30,completion_tokens:12}});
    }
    return Response.json({message:records[decodeURIComponent(new URL(url).pathname.slice(7))]});
  });
  await command(w,'start',{text:notebook});await w.alarm();
  assert.equal((await state(w)).status,'error');assert.equal(attempts,0);
  await command(w,'start',{text:notebook,allowGroq:true});await w.alarm();
  const s=await state(w);
  assert.equal(s.findings[0].model,'openai/gpt-oss-120b');
  assert.equal(s.estimatedUsd,null);assert.equal(attempts,1);
  w.env.AI.run=async()=>{throw Error('invalid model')};
  await command(w,'start',{text:'Changed. '+notebook,allowGroq:true});await w.alarm();
  assert.equal((await state(w)).status,'error');assert.equal(attempts,1);
});

test('reference definitions resolve to the original claim line and skip fenced examples',()=>{
  const text=['Claim [^study].','', 'Both [@one; @two].','','[^study]: 10.1234/a','[@one]: 10.1234/a','[@two]: 10.1234/b','~~~','[^study]: 10.1234/fake','~~~'].join('\n');
  assert.deepEqual(plan(text).map(p=>[p.line,p.doi,p.mixed]),[[1,'10.1234/a',false],[3,'10.1234/a',true],[3,'10.1234/b',true]]);
  assert.throws(()=>plan(text+'\n[^study]: 10.1234/c'),/Ambiguous/);
});

test('the GitHub watch retains its revision on 304 and rechecks paper metadata',async t=>{
  const w=actor(context()),sourceUrl='https://raw.githubusercontent.com/author/vault/main/notes.md';
  let gets=0,papers=0;
  t.mock.method(globalThis,'fetch',async (url,init)=>{
    if(url===sourceUrl){
      assert.equal(init.redirect,'manual');
      if(++gets===1)return new Response(notebook,{headers:{etag:'"v1"'}});
      assert.equal(init.headers['If-None-Match'],'"v1"');
      return new Response(null,{status:304});
    }
    papers++;
    return Response.json({message:records[decodeURIComponent(new URL(url).pathname.slice(7))]});
  });
  assert.equal((await send(w,'start',{sourceUrl:'https://example.org/x.md'})).status,400);
  await command(w,'start',{sourceUrl});await w.alarm();
  assert.equal((await state(w)).text,notebook);
  await command(w,'watch',{enabled:true});w.s.nextAt=Date.now()-1;await w.alarm();
  const s=await state(w);assert.equal(s.report.trigger,'timer');assert.equal(s.status,'complete');
  assert.equal(gets,2);assert.equal(papers,4);assert.equal(s.findings.length,1);
});

test('active reliance keeps a model-labelled historical passage in open review',async t=>{
  const w=actor(context(),{async run(){return {response:'historical'};}});tools(t);
  await command(w,'start',{text:'We used the retracted result. '+notebook});await w.alarm();
  assert.equal((await state(w)).findings[0].label,'ambiguous');
});

test('a workspace exhausted its own scan budget without consuming another reservation',async()=>{
  const w=actor(context());let reservations=0;
  w.env.BUDGET={idFromName:id=>id,get:()=>({fetch:async()=>{reservations++;return Response.json({ok:true})}})};
  w.kv.put('usage:scan',{day:new Date().toISOString().slice(0,10),count:24});
  await command(w,'start',{text:'No citations'});await w.alarm();
  assert.equal((await state(w)).status,'error');assert.equal(reservations,0);
  const other=actor(context());other.env.BUDGET=w.env.BUDGET;
  await command(other,'start',{text:'No citations'});await other.alarm();
  assert.equal((await state(other)).status,'complete');assert.equal(reservations,1);
});
