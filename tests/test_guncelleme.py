"""Otomatik güncelleme ve bakiye koruması testleri. Ağ, kfa ve npm çağrılmaz; durum geçici dosyada tutulur."""
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import flop_server as fs  # noqa: E402

CFG = {
    "KFA_PER_SESSION": "0.5", "KFA_MAX_PER_SESSION": "2", "KFA_REFUND_RESERVE": "8", "KFA_FEE_WORST": "2.4",
    "KFA_MAX_SESSIONS": "4", "KFA_MAX_TOKENS": "4096", "KFA_MODEL": "m", "FEE_MULTIPLIER_LIMIT": "100",
    "KFA_TURNS": "24", "KFA_PARALLEL": "2", "AUTO_SPEND_ENABLED": "0", "NIGHT_LOSS_LIMIT": "14",
    "KFA_CLAIM_RETRY_MIN": "240", "FLOP_RPC_TIMEOUT_MS": "1", "FLOP_RPC": "x", "WALLET_ADDRESS": "x",
}
INCOMPAT = "Hata: FLOP ağı yeni runtime sürümüne (1014099) geçti"


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.p(fs, "STATE_PATH", Path(self.dir.name) / "state.json")
        self.p(fs, "BALANCE_RETRY_SEC", 0)
        self.p(fs, "get_cfg", lambda: dict(CFG))
        self.tg = self.p(fs, "send_telegram", mock.Mock())
        self.p(fs, "send_windows_notification", mock.Mock())
        self.sdk = self.p(fs, "kfa_sdk_version", mock.Mock(return_value="0.19.0"))
        self.get = self.p(fs.requests, "get", mock.Mock(side_effect=RuntimeError("ağ yok")))
        self.p(fs.subprocess, "run", mock.Mock(side_effect=AssertionError("gerçek süreç açılmamalı")))

    def p(self, obj, name, val):
        patcher = mock.patch.object(obj, name, val)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def cli(self, *results):
        return self.p(fs, "run_flop_cli", mock.Mock(side_effect=list(results)))


class Bakiye(Base):
    def test_okunan_bakiye(self):
        self.cli((True, '{"free": "44000000000000000000"}'))
        self.assertTrue(fs.refresh_balance())
        self.assertEqual(fs.load_state()["last_balance"], "44000000000000000000")

    def test_basarili_cikis_ama_bakiye_yok(self):
        self.cli((True, "beklenmeyen cikti"))
        self.assertFalse(fs.check_testnet_and_balance()["balance_ok"])

    def test_eski_cli_guncellenir(self):
        self.cli((False, "x"), (False, "x"), (True, "0.13.0"), (True, '{"free": "5"}'))
        upd = self.p(fs, "update_flop_cli", mock.Mock())
        self.get.side_effect = lambda url, **k: mock.Mock(ok=False, json=lambda: {"version": "0.15.1"})
        self.assertTrue(fs.refresh_balance())
        upd.assert_called_once()

    def test_guncel_cli_yeniden_kurulmaz(self):
        self.cli((False, "x"), (False, "x"), (True, "0.15.1"))
        upd = self.p(fs, "update_flop_cli", mock.Mock())
        self.get.side_effect = lambda url, **k: mock.Mock(ok=False, json=lambda: {"version": "0.15.1"})
        self.assertFalse(fs.refresh_balance())
        upd.assert_not_called()


class Harcama(Base):
    def setUp(self):
        super().setUp()
        for n in ("refresh_fee_multiplier", "periodic_faucet_try", "claim_if_due"):
            self.p(fs, n, mock.Mock())
        self.p(fs, "night_spend_reason", lambda c, s: "gece")
        st = fs.load_state(); st["last_balance"] = str(34 * 10**18); fs.save_state(st)

    def test_bakiye_okunamazsa_harcama_yok_tek_uyari(self):
        self.p(fs, "check_testnet_and_balance", mock.Mock(return_value={"balance_ok": False}))
        self.p(fs, "maybe_update_flop_cli", mock.Mock(return_value=False))
        run = self.p(fs, "run_flop_inference", mock.Mock())
        fs.kfa_job(); fs.kfa_job()
        run.assert_not_called()
        self.tg.assert_called_once()
        self.assertNotIn("night_key", fs.load_state())
        self.assertFalse(fs.KFA_JOB_LOCK.locked())

    def test_bakiye_okununca_harcar(self):
        self.p(fs, "check_testnet_and_balance", mock.Mock(return_value={"balance_ok": True}))
        run = self.p(fs, "run_flop_inference", mock.Mock(return_value={"sessions": 0}))
        fs.kfa_job()
        run.assert_called_once_with(max_sessions=3)

    def test_elle_harcama_da_korunur(self):
        self.p(fs, "check_testnet_and_balance", mock.Mock(return_value={"balance_ok": False}))
        once = self.p(fs, "_run_kfa_once", mock.Mock())
        with self.assertRaises(RuntimeError):
            fs.run_flop_inference()
        once.assert_not_called()
        self.assertFalse(fs.INFERENCE_LOCK.locked())


class Sdk(Base):
    def test_faucet_hatasi_sdk_kurar_ve_yeniden_ister(self):
        once = self.p(fs, "_run_kfa_once", mock.Mock(side_effect=[(False, INCOMPAT), (True, "Faucet kabul etti: 10")]))
        self.p(fs, "maybe_update_kfa_sdk", mock.Mock(return_value=True))
        self.assertTrue(fs.request_testnet_faucet()["ok"])
        self.assertEqual(once.call_count, 2)
        self.assertEqual(fs.load_state()["sdk_incompat_version"], "")

    def test_hibe_kabul_edildiyse_ikinci_talep_yok(self):
        once = self.p(fs, "_run_kfa_once", mock.Mock(return_value=(False, "Faucet kabul etti: 10 FLOP\n" + INCOMPAT)))
        self.p(fs, "maybe_update_kfa_sdk", mock.Mock(return_value=True))
        fs.request_testnet_faucet()
        once.assert_called_once()

    def test_sdk_sonradan_yayinlanirsa_yine_bakilir(self):
        self.p(fs, "_run_kfa_once", mock.Mock(return_value=(False, INCOMPAT)))
        upd = self.p(fs, "maybe_update_kfa_sdk", mock.Mock(return_value=False))
        fs.request_testnet_faucet()
        fs.retry_sdk_update_if_needed()
        self.assertEqual(upd.call_count, 2)
        self.sdk.return_value = "0.20.0"      # elle ya da otomatik kuruldu
        fs.retry_sdk_update_if_needed()
        self.assertEqual(upd.call_count, 2)
        self.assertFalse(fs.INFERENCE_LOCK.locked())


if __name__ == "__main__":
    unittest.main()
