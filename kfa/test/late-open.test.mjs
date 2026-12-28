// Local change (flop-agent): an open that finalizes after the SDK's 120 s watch is found on chain and used.
import test from "node:test";
import assert from "node:assert/strict";
import { deps, lateSendResult, localPatientSubmitter } from "../kfa.mjs";
import { blake2AsHex } from "@polkadot/util-crypto";

const BYTES = "0x010203";
const TX = blake2AsHex(BYTES);
const hashOf = (n) => ({ n, toHex: () => `0x${n.toString(16).padStart(64, "0")}` });

function world({ landsAt = null, ok = true, head = 105 } = {}) {
  const w = { ms: 0, head, sends: 0 };
  const event = (method) => ({ phase: { isApplyExtrinsic: true, asApplyExtrinsic: 1 }, event: { section: "system", method } });
  w.api = {
    rpc: { chain: {
      getFinalizedHead: async () => hashOf(w.head),
      getHeader: async (h) => ({ number: h.n }),
      getBlockHash: async (n) => hashOf(Number(n)),
      getBlock: { raw: async (h) => ({ block: { header: { number: h.n }, extrinsics: h.n === landsAt ? ["0xff", BYTES] : ["0xff"] } }) },
    } },
    at: async () => ({ query: { system: { events: async () => [
      { phase: { isApplyExtrinsic: true, asApplyExtrinsic: 0 }, event: { section: "other", method: "Other" } },
      event(ok ? "ExtrinsicSuccess" : "ExtrinsicFailed"),
    ] } } }),
  };
  w.prepared = { txHash: TX, eraBirth: 100n, eraPeriod: 64n };
  return w;
}

async function withDeps(w, run) {
  const saved = { now: deps.now, sleep: deps.sleep, sdk: deps.sdk };
  deps.now = () => w.ms;
  deps.sleep = async (ms) => { w.ms += ms; w.head += 2; };
  deps.sdk = { computeChannel: { mapChainEvents: (r) => r.map(({ event }) => ({ section: event.section, method: event.method, data: {} })) } };
  try { return await run(); } finally { Object.assign(deps, saved); }
}
const mapEvents = (r) => r.map(({ event }) => event.method);
const timeout = () => Object.assign(new Error("Transaction outcome unconfirmed (Timeout, 0x)"), { code: "TRANSACTION_UNCONFIRMED" });

test("a late open is found in its block, with its own events only", async () => {
  const w = world({ landsAt: 130 });
  const r = await withDeps(w, () => lateSendResult(w.api, w.prepared, { mapEvents }));
  assert.deepEqual(r, { txHash: TX, events: ["ExtrinsicSuccess"], blockHash: hashOf(130).toHex() });
});

test("never included, included with an error, or out of time: null", async () => {
  for (const [w, opts] of [[world(), {}], [world({ landsAt: 104, ok: false }), {}], [world({ landsAt: 150 }), { maxWaitMs: 12000 }]]) {
    assert.equal(await withDeps(w, () => lateSendResult(w.api, w.prepared, { mapEvents, ...opts })), null);
  }
});

test("the submitter sends once and keeps the SDK's error when the chain has nothing", async () => {
  for (const [landsAt, found] of [[130, true], [null, false]]) {
    const w = world({ landsAt });
    await withDeps(w, async () => {
      const notes = [];
      const s = localPatientSubmitter({ prepare: async () => ({ ...w.prepared, send: async () => { w.sends++; throw timeout(); } }) }, w.api, (k) => notes.push(k));
      const p = await s.prepare();
      if (found) assert.equal((await p.send()).txHash, TX);
      else await assert.rejects(p.send(), /unconfirmed/);
      assert.equal(w.sends, 1);
      assert.equal(notes.length, found ? 2 : 1);
    });
  }
});

test("any other error passes through without a look", async () => {
  const w = world({ landsAt: 130 });
  await withDeps(w, async () => {
    const s = localPatientSubmitter({ prepare: async () => ({ ...w.prepared, send: async () => { throw new Error("no"); } }) }, w.api, () => assert.fail("looked"));
    await assert.rejects((await s.prepare()).send(), /^Error: no$/);
  });
});
