// Panel için: zincirin anlık ücret çarpanını (nextFeeMultiplier) tek satır JSON olarak yazar.
import { connectFlopApi } from "@flop-labs/sdk";
const rpc = process.env.KFA_RPC || "wss://testnet.flop.network";
const timer = setTimeout(() => { console.log(JSON.stringify({ error: "timeout" })); process.exit(2); }, 75000);
try {
  const api = await connectFlopApi(rpc);
  const raw = BigInt((await api.query.transactionPayment.nextFeeMultiplier()).toString());
  console.log(JSON.stringify({ multiplier: Number(raw / 10n ** 14n) / 1e4 }));
  clearTimeout(timer);
  process.exit(0);
} catch (error) {
  console.log(JSON.stringify({ error: String(error?.message ?? error).split("\n")[0].slice(0, 160) }));
  process.exit(1);
}
