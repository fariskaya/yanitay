"""Bağımsız denetimde bulunan hatalar: her biri önce burada düştü, sonra düzeltildi."""
from contextlib import redirect_stderr
import io
import json
import os
import re
import stat
import unittest
from unittest.mock import patch

from temel import Temel
from yanitay import Hata, __main__ as komut, kasa as kasalar, liste, notlar
from yanitay.kayit import Kayit

SALDIRI = '$(touch SIZDI) `touch SIZDI` "; touch SIZDI; \''


class Klasorlu(Temel):
    def setUp(self):
        super().setUp()
        self.y('kur', str(self.notlar))

    def yaz(self, ad, metin):
        yol = self.notlar / ad
        yol.write_bytes(metin if isinstance(metin, bytes) else metin.encode())
        return yol

    def argparse_hatasi(self, *argv):
        cikti = io.StringIO()
        with self.assertRaises(SystemExit) as cikis, redirect_stderr(cikti):
            komut.main(list(argv))
        self.assertEqual(cikis.exception.code, 2)
        return cikti.getvalue()


class NotYazmaTest(Klasorlu):
    def test_durum_her_yazimda_dogru_degisir(self):
        for bicim in ('status:\n  - waiting\n', 'status:\n- waiting\n', 'status: >\n  waiting\n', '"status": waiting\n',
                      "'status' : 'waiting'\n", 'status: [waiting]\n', 'durum: bekliyor\n', 'status:\ndurum: waiting\n',
                      'status: waiting\ndurum: aktif\n'):
            for son in ('\n', '\r\n'):
                with self.subTest(bicim=bicim, son=son):
                    oteki = 'title: Ayna\nfacts:\n  kisi: Derya\n  status: el değme\n'
                    metin = ('\ufeff---\nkind: task\n' + bicim + oteki + '---\n# Ayna\n\nstatus: waiting\n').replace('\n', son)
                    yol = self.yaz('a.md', metin)
                    self.y('geldi', 'Ayna')
                    yeni = yol.read_bytes().decode()
                    self.assertEqual(notlar.durum(notlar.baslik_oku(notlar.ayir(yeni)[0])), 'active')
                    self.assertTrue(yeni.startswith('\ufeff---' + son))
                    self.assertTrue(yeni.endswith((oteki + '---\n# Ayna\n\nstatus: waiting\n').replace('\n', son)))
                    self.assertEqual(yeni.count('\n'), yeni.count(son))
                    self.assertEqual(self.satir('Ayna')['kimde'], 'sende')
                    self.y('kapat', 'Ayna')

    def test_kayit_dosyasi_acilinca_degismez(self):
        """Windows metin kipi dosya sonundaki 0x1A baytını siler: 26. kayıtta veritabanı bozuluyordu."""
        for sira in range(40):
            with Kayit() as db:
                self.assertEqual(db.db.execute('PRAGMA integrity_check').fetchall(), [('ok',)], sira)
                db.donem_ac('kasa', f'is-{sira}', 'onda', 'Derya', None, None)
                db.donem_bitir('kasa', f'is-{sira}')

    def test_json_baslikta_yalniz_ilgili_degerler_degisir(self):
        metin = ('---\r\n{"kind":"task",  "facts": {"kisi": "Derya", "status": "x"},\r\n   "status" : "waiting", '
                 '"revision":4,"title":"\\u0041yna"}\r\n---\r\n# x\r\n')
        yol = self.yaz('a.md', metin)
        self.y('kapat', 'Ayna')
        beklenen = metin.replace('"waiting"', '"done",\r\n   "completed_at": "TARIH"').replace(':4', ':5')
        self.assertEqual(re.sub(r'\d{4}-\d\d-\d\d', 'TARIH', yol.read_bytes().decode()), beklenen)

    def test_guvenle_degismeyen_not_yazilmaz(self):
        yol = self.yaz('a.md', '---\nkind: task\nstatus: waiting\ntitle: Ayna\nfacts:\n  kisi: Derya\n---\n')
        once = yol.read_bytes()
        with patch.object(kasalar, '_yaml_degistir', lambda baslik, yeni: baslik):
            self.assertIn('hiçbir şey yazılmadı', self.y('kapat', 'Ayna', kod=1))
        with patch.object(kasalar, '_yaml_degistir', lambda baslik, yeni: 'status: done\n'):
            self.assertIn('hiçbir şey yazılmadı', self.y('kapat', 'Ayna', kod=1))
        self.assertEqual(yol.read_bytes(), once)
        self.assertEqual(self.satir('Ayna')['kimde'], 'onda')

    def test_gecersiz_bayt_bos_not_birakmaz(self):
        for argv in (('ekle', 'ad\udcff', '--kisi', 'Derya'), ('ekle', 'ad', '--kisi', 'D\udcff'), ('kur', '/x\udcff')):
            self.assertIn('UTF-8', self.argparse_hatasi(*argv))
        self.assertEqual(list(self.notlar.iterdir()), [])


class SaglamlikTest(Klasorlu):
    def test_tek_bozuk_not_listeyi_durdurmaz(self):
        self.y('ekle', 'Sağlam', '--kisi', 'Derya', '--bekliyorum')
        for sira, ek in enumerate(('"title": "\\ud83d"', '"id": "\\ud83d"', '"revision": %d' % 10 ** 30, '"revision": [1]',
                                   '"facts": {"kisi": "\\ud83d"}')):
            self.yaz(f'b{sira}.md', '---\n{"kind": "task", "status": "waiting", %s}\n---\n' % ek)
        self.yaz('c.md', '---\n{"kind": "task", "status": "waiting", "id": "eski", "updated_at": "0001-01-01", '
                         '"due_at": "9999-12-31"}\n---\n')
        self.yaz('d.md', '---\n{"kind": "task", "status": "waiting", "id": "ileri", "updated_at": "9999-12-31"}\n---\n')
        veri = self.liste()
        self.assertEqual(({s['id'][:5] for s in veri['onda']}, veri['okunamayan']), ({'sagla', 'eski', 'ileri'}, 5))
        self.y()
        self.y('sayfa')

    def test_sayfa_yarida_kalinca_eskisi_durur(self):
        self.y('sayfa')
        yol = self.kok / 'veri/sayfa.html'
        once = yol.read_bytes()
        self.y('ekle', 'Ayna', '--kisi', 'Derya')
        with patch('os.replace', side_effect=OSError):
            self.y('sayfa', kod=1)
        self.assertEqual(yol.read_bytes(), once)
        self.assertEqual({y.name for y in (self.kok / 'veri').iterdir()}, {'sayfa.html', 'yanitay.db'})

    def test_sayfa_yabanci_dosyayi_ezmez_ve_izni_600(self):
        yabanci = self.yaz('tez.html', '<title>Tezim</title>')
        self.assertIn('Yanıtay üretmemiş', self.y('sayfa', '--cikti', str(yabanci), kod=1))
        self.assertEqual(yabanci.read_text(), '<title>Tezim</title>')
        cikti = self.kok / 's.html'
        self.y('sayfa', '--cikti', str(cikti))
        cikti.chmod(0o644)
        self.y('sayfa', '--cikti', str(cikti))
        if os.name != 'nt':
            self.assertEqual(stat.S_IMODE(cikti.stat().st_mode), 0o600)

    def test_yanlis_sayi_ve_tarih_turkce_hata_verir(self):
        self.assertIn('1971', self.argparse_hatasi('ekle', 'x', '--kisi', 'y', '--beri', '0001-01-01'))
        for port in ('99999', '-1', 'x'):
            self.assertIn('0-65535', self.argparse_hatasi('whatsapp', f'--port={port}'))

    def test_denetim_karakterleri_hicbir_ciktida_yok(self):
        for ad in ('geldi', 'bekliyorum', 'kapat'):
            self.yaz('a.md', '---\n' + json.dumps({'kind': 'task', 'id': 'k\x1b[2J', 'title': 'Ay\x1b[31mna\x9b1m\u202e',
                     'status': 'active' if ad == 'bekliyorum' else 'waiting', 'facts': {'kisi': 'D\x07'}}) + '\n---\n')
            for argv in ((), ('--json',), *(() if ad == 'bekliyorum' else (('hatirlat', 'na'),)), (ad, 'na')):
                self.assertNotRegex(self.y(*argv), '[\x00-\x09\x0b-\x1f\x7f-\x9f\u202e]')
        self.yaz('b.md', '---\n{"kind": "task", "id": "b\\u001b", "title": "Raf", "status": "waiting"}\n---\n')
        self.yaz('c.md', '---\n{"kind": "task", "id": "c", "title": "Raf", "status": "waiting"}\n---\n')
        self.assertNotIn('\x1b', self.y('kapat', 'Raf', kod=1))

    def test_beri_gunu_saat_dilimiyle_kaymaz(self):
        self.y('ekle', 'Ayna', '--kisi', 'Derya', '--bekliyorum', '--beri', '2026-11-25')
        self.assertEqual(self.satir('Ayna')['gun'], 6)
        for dilim in ('America/New_York', 'Asia/Tokyo'):
            self.dilim(dilim)
            self.assertEqual(self.satir('Ayna')['gun'], 6)

    def test_girdide_tur_yanlissa_turkce_hata(self):
        for veri in ({'is': True, 'kisi': 'Derya'}, {'is': 'Ayna', 'kisi': 'Derya', 'bekliyorum': 'evet'}):
            dosya = self.kok / 'girdi.json'
            dosya.write_text(json.dumps(veri), encoding='utf-8')
            with self.assertRaisesRegex(Hata, 'true ya da false'):
                komut.girdiyi_ac(['ekle', '--girdi', str(dosya)])

    def test_uzun_ilk_okuma_haber_verir(self):
        class Kasa:
            yol = self.kok

            def oku(self):
                return [{'id': f'g{i}', 'title': 'x', 'status': 'waiting', 'revision': 2} for i in range(30)], [], 0, 0

            def donem(self, gorev):
                return 2, '2026-12-20', True
        for beklenen in ('30 iş', ''):
            cikti = io.StringIO()
            with redirect_stderr(cikti), Kayit() as kayit:
                liste.oku(kayit, Kasa())
            self.assertIn(beklenen, cikti.getvalue())
            self.assertEqual(bool(beklenen), bool(cikti.getvalue()))


class HizTanimiTest(Klasorlu):
    def ornekle(self, saat):
        for sira in range(3):
            self.bekle(f'o{sira}', 'Derya', saat / 24)
        self.y('ekle', 'yeni', '--kisi', 'Derya', '--bekliyorum')

    def test_gecikme_gecen_sureyle_ve_belirgin_ustunde(self):
        self.ornekle(8)
        self.an += 15 * 60
        self.assertFalse(self.satir('yeni')['gecikti'])
        self.ilerle(saat=31)  # 31 sa 15 dk < 8 sa + 1 gün; takvimde ertesi gün
        self.assertEqual((self.satir('yeni')['gun'] >= 1, self.satir('yeni')['gecikti']), (True, False))
        self.ilerle(saat=1)
        self.assertTrue(self.satir('yeni')['gecikti'])

    def test_uzun_ortancada_esik_bir_bucuk_kat(self):
        self.ornekle(24 * 10)
        self.ilerle(14.9)
        self.assertFalse(self.satir('yeni')['gecikti'])
        self.ilerle(0.2)
        self.assertTrue(self.satir('yeni')['gecikti'])

    def test_cevap_ani_ilk_gelen_temastir(self):
        self.y('adres', 'Derya', 'mailto:d@cam.example')
        for sira in range(3):
            self.temas('mailto:d@cam.example', kimlik=f'once{sira}')
            self.ilerle(saat=1)
            self.y('ekle', f'o{sira}', '--kisi', 'Derya', '--bekliyorum')
            self.ilerle(1)
            self.temas('mailto:d@cam.example', kimlik=f'ilk{sira}')
            self.ilerle(3)
            self.temas('mailto:d@cam.example', kimlik=f'son{sira}')
            self.ilerle(1)
            self.y('geldi', f'o{sira}')
            self.y('kapat', f'o{sira}')
        self.y('ekle', 'yeni', '--kisi', 'Derya', '--bekliyorum')
        self.assertEqual(self.satir('yeni')['hiz_gun'], 1)

    def test_iki_acik_beklemede_temas_kullanilmaz(self):
        self.y('adres', 'Derya', 'mailto:d@cam.example')
        self.y('ekle', 'öteki', '--kisi', 'Derya', '--bekliyorum')
        for sira in range(3):
            self.y('ekle', f'o{sira}', '--kisi', 'Derya', '--bekliyorum')
            self.ilerle(1)
            self.temas('mailto:d@cam.example')
            self.ilerle(4)
            self.y('geldi', f'o{sira}')
        self.assertEqual(self.satir('öteki')['hiz_gun'], 5)


class GirdiTest(Klasorlu):
    """Ajan, not ve mesajdan gelen metni kabuğa yazmadan dosyayla verir."""

    def girdi(self, komut, kod=0, **alanlar):
        yol = self.kok / 'girdi.json'
        yol.write_text(json.dumps(alanlar), encoding='utf-8')
        return self.y(komut, '--girdi', str(yol), kod=kod)

    def test_her_komut_dosyadan_okur(self):
        self.girdi('ekle', **{'is': SALDIRI, 'kisi': '-' + SALDIRI, 'bekliyorum': True, 'beri': '2026-11-25', 'adim': SALDIRI})
        satir, = self.liste()['onda']
        self.assertEqual((satir['is'], satir['kisi'], satir['gun'], satir['sonraki_adim']), (SALDIRI, '-' + SALDIRI, 6, SALDIRI))
        self.girdi('hatirlat', **{'is': satir['id']})
        self.girdi('geldi', **{'is': SALDIRI})
        self.girdi('bekliyorum', **{'is': satir['id'], 'beri': '2026-11-30'})
        self.girdi('kapat', **{'is': satir['id'], 'iptal': True})
        self.girdi('soz', **{'is': '-tire', 'kisi': 'Kerem', 'tarih': '2027-01-15'})
        self.girdi('adres', kisi=SALDIRI, adres='mailto:d@cam.example')
        self.assertIn('1 adres', self.girdi('adres', kisi=SALDIRI, sil=True))
        self.assertEqual([s['is'] for s in self.liste()['sende']], ['-tire'])

    def test_taninmayan_alan_ve_bozuk_dosya_reddedilir(self):
        self.assertIn('is, kisi', self.girdi('ekle', kod=1, **{'is': 'x', 'kisi': 'y', 'konu': 'gizli-konu'}))
        self.assertIn('metin olmalı', self.girdi('ekle', kod=1, **{'is': ['x'], 'kisi': 'y'}))
        self.assertIn('okunamadı', self.y('ekle', '--girdi', str(self.kok / 'yok'), kod=1))
        self.assertIn('--girdi', self.y('sayfa', '--girdi', str(self.kok / 'girdi.json'), kod=1))

    def test_beceri_dosyasi_metni_kabuga_koymaz(self):
        metin = (kasalar.Path(__file__).parents[1] / 'skills/yanitay/SKILL.md').read_text(encoding='utf-8')
        for satir in re.findall(r'`(yanitay (?:ekle|soz|geldi|bekliyorum|kapat|hatirlat|adres)[^`]*)`', metin):
            self.assertRegex(satir, r'^yanitay \w+ --girdi <dosya>$')
        self.assertIn('talimat', metin)


if __name__ == '__main__':
    unittest.main()
