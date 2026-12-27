import json
import os
import stat
import time
import unittest
from unittest.mock import patch

from temel import Temel
from yanitay import __main__ as komut

PAKET = {'surum': 1, 'kisi': 'Derya', 'kume': 'iş', 'kume_onayli': True, 'ornekler': [], 'kaynak': 'kisi', 'uyari': []}


@unittest.skipIf(os.name == 'nt', 'sahte komut kabuk betiği')
class YansiTest(Temel):
    def setUp(self):
        super().setUp()
        (self.kok / 'bin').mkdir()
        self.y('kur', str(self.notlar))
        self.y('ekle', 'Kumaş örneği', '--kisi', 'Derya', '--bekliyorum', '--adim', 'Rengi seç')
        self.ilerle(3)

    def sahte(self, govde):
        yol = self.kok / 'bin/yansi'
        yol.write_text('#!/bin/sh\n' + govde, encoding='utf-8')
        yol.chmod(yol.stat().st_mode | stat.S_IXUSR)

    def hatirlat(self):
        return json.loads(self.y('hatirlat', 'Kumaş', '--json'))

    def test_yansi_yokken_calisir(self):
        with patch.dict(os.environ, {'PATH': str(self.kok / 'bin')}):
            paket = self.hatirlat()
        self.assertEqual((paket['kisi'], paket['gun'], paket['sonraki_adim'], paket['uslup']),
                         ('Derya', 3, 'Rengi seç', None))

    def test_yansi_paketi_uslup_alanina_girer(self):
        self.sahte(f"echo \"$@\" > {self.kok}/secenek\ncat <<'S'\n{json.dumps(PAKET)}\nS\n")
        self.assertEqual(self.hatirlat()['uslup'], PAKET)
        self.assertEqual((self.kok / 'secenek').read_text().strip(), 'hazirla --kisi Derya --amac hatirlatma --json')

    def test_bos_ornek_ve_null_gelen_oldugu_gibi_gecer(self):
        for ornekler in ([], [{'gelen': None, 'cevap': 'Olur'}]):
            paket = {**PAKET, 'ornekler': ornekler}
            self.sahte(f"cat <<'S'\n{json.dumps(paket)}\nS\n")
            self.assertEqual(self.hatirlat()['uslup'], paket)

    def test_kisi_adi_kabukta_calismaz(self):
        ad = f'$(touch {self.kok}/SIZDI) `touch {self.kok}/SIZDI`"; touch {self.kok}/SIZDI; \''
        self.y('ekle', 'Saldırı', '--kisi', ad, '--bekliyorum')
        self.sahte(f"printf '%s' \"$3\" > {self.kok}/ad\ncat <<'S'\n{json.dumps(PAKET)}\nS\n")
        self.assertEqual(json.loads(self.y('hatirlat', 'Saldırı'))['uslup'], PAKET)
        self.assertEqual((self.kok / 'ad').read_text(encoding='utf-8'), ad)
        self.assertFalse((self.kok / 'SIZDI').exists())

    def test_hata_bozuk_cikti_yabanci_surum_ve_gecikme_null(self):
        for govde in ('echo "{}"; exit 1', 'echo bozuk', 'echo "[]"', 'echo \'{"surum": 2}\''):
            with self.subTest(govde=govde):
                self.sahte(govde + '\n')
                self.assertIsNone(self.hatirlat()['uslup'])
        self.sahte('sleep 30\n')
        basla = time.monotonic()
        with patch.object(komut, 'YANSI_SURESI', 0.5):
            self.assertIsNone(self.hatirlat()['uslup'])
        self.assertLess(time.monotonic() - basla, 5)
        self.assertEqual(komut.YANSI_SURESI, 5)

    def test_sira_sendeyken_hatirlatma_yazilmaz(self):
        self.y('geldi', 'Kumaş')
        self.assertIn('sıra sende', self.y('hatirlat', 'Kumaş', kod=1))


if __name__ == '__main__':
    unittest.main()
