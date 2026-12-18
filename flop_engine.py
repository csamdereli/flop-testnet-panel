import json
import time
from pathlib import Path
from typing import Dict, Any, Tuple

PENDING_STATUSES = {"prepared", "failed", "settling", "starting"}

class FlopIndependentEngine:
    """kfa CLI'a bagimli kalmadan kanal durumlarini, fee payini ve settle-sonrasi-claim akisini yonetir."""

    def __init__(self, base_dir: Path, kfa_home: Path):
        self.base_dir = base_dir
        self.kfa_home = kfa_home

    def load_journal(self, wallet: str) -> Dict[str, Any]:
        direct = self.kfa_home / f"journal-{wallet}.json"
        if direct.exists():
            return json.loads(direct.read_text(encoding="utf-8"))
        cands = list(self.kfa_home.glob("journal-*.json"))
        if cands:
            return json.loads(cands[0].read_text(encoding="utf-8"))
        return {"channels": []}

    def inspect_pending_channels(self, wallet: str) -> Tuple[int, float]:
        """Bekleyen/kesinlesmemis kanal sayisini ve kilitli/bekleyen escrow toplamini (FLOP) dondurur."""
        data = self.load_journal(wallet)
        chans = data.get("channels") or []
        pending_count = 0
        pending_planck = 0
        for c in chans:
            st = str(c.get("status") or "").lower()
            if st in PENDING_STATUSES:
                pending_count += 1
                try:
                    pending_planck += int(str(c.get("escrow") or "0"))
                except ValueError:
                    pass
        return pending_count, round(pending_planck / 1e18, 4)

    def can_claim_faucet(
        self,
        wallet: str,
        balance_flop: float,
        last_claim_ts: int,
        retry_min: int,
        faucet_online: bool,
        fee_reserve: float = 0.25,
        claim_threshold_flop: float = 9.5,
    ) -> Tuple[bool, str]:
        if not faucet_online:
            return False, "faucet_offline"
        now = int(time.time())
        if now - int(last_claim_ts or 0) < max(60, int(retry_min) * 60):
            return False, "retry_cooldown"
        pending_count, pending_flop = self.inspect_pending_channels(wallet)
        if pending_count > 0:
            return False, f"pending_channels:{pending_count}({pending_flop} FLOP)"
        if balance_flop - fee_reserve >= claim_threshold_flop:
            return False, "balance_above_threshold"
        return True, "ready"

    def compute_session_budget(
        self,
        balance_flop: float,
        per_session: float,
        max_per_session: float,
        max_sessions: int,
        fee_reserve: float = 0.25,
    ) -> Tuple[float, float, float, int]:
        spendable = max(0.0, balance_flop - fee_reserve)
        eff_per = max(0.1, min(per_session, max_per_session))
        eff_max = max(eff_per, max_per_session)
        budget = round(min(spendable, eff_max * max(1, max_sessions)), 4)
        sessions = max(1, min(max_sessions, int(budget // eff_per))) if budget >= eff_per else 0
        return spendable, budget, eff_per, sessions
