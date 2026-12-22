// Panel için: zincirin anlık ücret çarpanını ve (adres verilirse) kanal açma / iade ücretlerini tek satır JSON yazar.
import { connectFlopApi } from "@flop-labs/sdk";
import { channelFeesNow } from "./kfa.mjs";
const rpc = process.env.KFA_RPC || "wss://testnet.flop.network";
const address = process.env.KFA_ADDRESS || "";
const timer = setTimeout(() => { console.log(JSON.stringify({ error: "timeout" })); process.exit(2); }, 75000);
const flop = (v) => Number(v / 10n ** 14n) / 1e4;
try {
  const api = await connectFlopApi(rpc);
  const raw = BigInt((await api.query.transactionPayment.nextFeeMultiplier()).toString());
  const out = { multiplier: Number(raw / 10n ** 14n) / 1e4 };
  if (address) {
    const fees = await channelFeesNow(api, address).catch(() => null);
    if (fees) { out.open = flop(fees.open); out.refund = flop(fees.refund); }
  }
  console.log(JSON.stringify(out));
  clearTimeout(timer);
  process.exit(0);
} catch (error) {
  console.log(JSON.stringify({ error: String(error?.message ?? error).split("\n")[0].slice(0, 160) }));
  process.exit(1);
}
