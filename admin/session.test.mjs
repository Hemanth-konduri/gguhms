import { strict as assert } from 'node:assert';
import { test } from 'node:test';
import { readFileSync } from 'node:fs';
import ts from 'typescript';

const source = readFileSync(new URL('./src/api.ts',import.meta.url),'utf8');
const js = ts.transpileModule(source, { compilerOptions: {
  target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ESNext
}}).outputText.replaceAll('import.meta.env','({PROD:false})');
const {api,setSession,getSession,signOut,renew} =
  await import('data:text/javascript;base64,'+Buffer.from(js).toString('base64'));
const original = {access_token:'old',user_id:'1',role:'warden',name:'Warden'};
const replacement = {...original,access_token:'new'};

for (const status of [200,401]) {
  test('discard late responses after a fresh login, status '+status, async t => {
    setSession(original);
    let calls = 0;
    t.mock.method(globalThis,'fetch',async (_url, options) => {
      calls++;
      assert.equal(options.redirect,'error');
      assert.equal(options.cache,'no-store');
      assert.equal(options.referrerPolicy,'no-referrer');
      return Response.json({private:true},{status});
    });
    const late = api('/students',{method:'POST',body:'{}'});
    setSession(null);
    setSession(replacement);
    await assert.rejects(late,{code:'SESSION_CHANGED'});
    assert.equal(calls,1);
    assert.equal(getSession(),replacement);
  });
}

test('expired concurrent requests share one renewal and logout clears memory', async t => {
  let refreshes = 0;
  setSession(original);
  t.mock.method(globalThis,'fetch',async (url, options) => {
    assert.equal(options.credentials,'include');
    assert.equal(options.headers.get('X-Hostel-Client'),'admin');
    if (url.endsWith('/auth/refresh')) {
      refreshes++;
      assert.equal(options.body,'{}');
      return Response.json(replacement);
    }
    if (url.endsWith('/auth/logout')) {
      assert.equal(options.body,'{}');
      return Response.json({ok:true});
    }
    return options.headers.get('Authorization') === 'Bearer new'
      ? Response.json('success') : Response.json({}, {status:401});
  });
  assert.deepEqual(await Promise.all([api('/students'),api('/hostels')]),['success','success']);
  assert.equal(refreshes,1);
  assert.equal(getSession().access_token,'new');
  await signOut();
  assert.equal(getSession(),null);
});

test('never retry a previous user action under another account',async t => {
  setSession(original);
  t.mock.method(globalThis,'fetch', async () => Response.json({...replacement,user_id:'2'}));
  assert.equal(await renew(),false);
  assert.equal(getSession(),original);
});

test('failed server logout stays visible for retry',async t => {
  setSession(original);
  t.mock.method(globalThis,'fetch', async () => Response.json({}, {status:503}));
  await assert.rejects(signOut);
  assert.equal(getSession(),original);
});

test('do not retry a write after a role change', async t => {
  setSession(original);
  t.mock.method(globalThis,'fetch',async () => Response.json({...replacement,role:'chief_warden'}));
  assert.equal(await renew(),false);
  assert.equal(getSession(),original);
});
