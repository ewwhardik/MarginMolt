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
