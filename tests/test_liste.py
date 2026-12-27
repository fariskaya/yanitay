import json
import os
import sqlite3
import stat
import time
import unittest

from temel import Temel
from yanitay import notlar


class KlasorTest(Temel):
    def setUp(self):
        super().setUp()
        self.y('kur', str(self.notlar))

    def yaz(self, ad, metin):
        yol = self.notlar / ad
        yol.parent.mkdir(parents=True, exist_ok=True)
        yol.write_text(metin, encoding='utf-8')
        return yol

    def test_sira_iki_yone_gecer_ve_kapanir(self):
        self.y('ekle', 'Kumaş örneği', '--kisi', 'Derya')
        self.y('soz', 'Çizimi yolla', '--kisi', 'Kerem', '--tarih', '05.12.2026', '--adim', 'Ölçüyü al')
        self.ilerle(2)
        self.assertEqual((self.satir('Kumaş')['kimde'], self.satir('Kumaş')['gun']), ('sende', 2))
        self.y('bekliyorum', 'kumas ornegi')
        self.assertEqual((self.satir('Kumaş')['kimde'], self.satir('Kumaş')['gun']), ('onda', 0))
        self.ilerle(4)
        metin = self.y()
        self.assertIn('Sıra sende (1)\n- Kerem · Çizimi yolla · söz: 2 gün geçti · 6 gündür · Ölçüyü al [', metin)
        self.assertIn('Sıra onda (1)\n- Derya · Kumaş örneği · 4 gündür [', metin)
        self.y('geldi', 'Kumaş')
        self.y('kapat', 'Kumaş')
        self.y('kapat', 'Çizimi', '--iptal')
        self.assertEqual(self.y(), 'Sıra sende (0)\nSıra onda (0)\n')
        durumlar = sorted(notlar.baslik_oku(notlar.ayir(y.read_text('utf-8'))[0])['status'] for y in self.notlar.glob('*.md'))
        self.assertEqual(durumlar, ['cancelled', 'done'])

    def test_yeniden_beklemede_eski_gun_kalmaz(self):
        self.y('ekle', 'Vida siparişi', '--kisi', 'Selim', '--bekliyorum')
        self.ilerle(9)
        self.assertEqual(self.satir('Vida')['gun'], 9)
        self.y('geldi', 'Vida')
        self.ilerle(1)
        self.y('bekliyorum', 'Vida')
        self.assertEqual((self.satir('Vida')['gun'], self.satir('Vida')['en_az']), (0, False))

    def test_onceden_baslayan_bekleme(self):
        self.y('ekle', 'Kargo iadesi', '--kisi', 'Mağaza', '--bekliyorum', '--beri', '2026-11-25')
        self.assertEqual(self.satir('Kargo')['gun'], 6)
        self.y('bekliyorum', 'Kargo', '--beri', '2026-11-20')
        self.assertEqual(self.satir('Kargo')['gun'], 11)
        self.assertIn('gelecekte', self.y('bekliyorum', 'Kargo', '--beri', '2027-11-20', kod=1))

    def test_elle_yazilan_not_okunur_ve_yalniz_gereken_satiri_degisir(self):
        yol = self.yaz('is/tez.md', '---\nkind: task\nstatus: bekliyor  # hoca okuyor\nupdated: 27.11.2026\nfacts:\n'
                                    '  kişi: Tez danışmanı\ntags: [tez, "a, b"]\n---\n# Tez bölümü\n\nGövde ---\n')
        self.assertEqual((self.satir('Tez')['kisi'], self.satir('Tez')['gun']), ('Tez danışmanı', 4))
        self.y('geldi', 'Tez')
        metin = yol.read_text(encoding='utf-8')
        self.assertRegex(metin, r'\nstatus: active +# hoca okuyor\nupdated: \d')
        self.assertIn('facts:\n  kişi: Tez danışmanı\ntags: [tez, "a, b"]\n---\n# Tez bölümü\n\nGövde ---\n', metin)
        self.assertEqual(self.satir('Tez')['kimde'], 'sende')

    def test_ozel_ve_haric_notlar_gorunmez(self):
        gorev = '---\nkind: task\nstatus: waiting\nfacts:\n  kisi: Gorunmez\n%s---\n# x\n'
        for sira, ek in enumerate(('visibility: private\n', 'Visibility: Private\n', 'visibility: gizli\n', 'özel: evet\n',
                                   'trust: untrusted\n', 'tags: [is, private]\n', 'etiketler: "#ev #gizli/aile"\n',
                                   'generated: true\n', 'tags:\n  - özel\n')):
            self.yaz(f'g{sira}.md', gorev % ek)
        for yol in ('.gizli/a.md', 'Müşteriler/a.md', 'Şifre kasası/a.md', 'node_modules/a.md', 'receipts/a.md', 'AGENTS.md',
                    'setup-x.md', 'a (Ali conflicted copy 2026-10-06).md', 'baska/.git/x', 'baska/a.md'):
            self.yaz(yol, gorev % '')
        os.symlink(self.yaz('dis.txt', gorev % ''), self.notlar / 'bag.md')
        self.assertEqual(self.liste(), {'surum': 1, 'sende': [], 'onda': [], 'okunamayan': 0, 'dogrulanamayan': 0})
        self.yaz('kasaba/a.md', gorev % 'etiketler: ["özel gün", ev/gizli]\n')
        self.assertEqual(len(self.liste()['onda']), 1)

    def test_bozuk_tek_gorev_listeyi_ve_temasi_durdurmaz(self):
        self.y('ekle', 'Ayna', '--kisi', 'Derya', '--bekliyorum')
        self.y('adres', 'Derya', 'mailto:derya@cam.example')
        self.yaz('bozuk.md', '---\nkind: task\nstatus: waiting\nstatus: active\n---\n')
        self.yaz('bozuk2.md', '---\n{"kind": "task", \n---\n')
        (self.notlar / 'bozuk3.md').write_bytes(b'\xff\xfe---')
        self.ilerle(saat=1)
        self.assertIn('Temas yazıldı', self.temas('mailto:Derya@cam.example'))
        self.assertTrue(self.satir('Ayna')['yeni_temas'])
        metin = self.y()
        self.assertIn('2 görev notu okunamadı', metin)
        self.assertNotIn('bozuk', metin)

    def test_ayni_kimlik_iki_notta_secilmez(self):
        for ad in ('a.md', 'b.md'):
            self.yaz(ad, '---\n{"id": "x", "kind": "task", "status": "waiting"}\n---\n')
        self.assertEqual((self.liste()['onda'], self.liste()['okunamayan']), ([], 2))

    def test_belirsiz_ad_ve_yanlis_girdi(self):
        self.y('ekle', 'Masa ayağı', '--kisi', 'Kerem')
        self.y('ekle', 'Masa cilası', '--kisi', 'Kerem')
        self.assertRegex(self.y('kapat', 'masa', kod=1), r'masa-ayagi-\w{4}, masa-cilasi-\w{4}|masa-cilasi-\w{4}, masa-ayagi')
        self.assertIn('açık iş yok', self.y('kapat', 'dolap', kod=1))
        self.assertIn('Böyle bir klasör yok', self.y('kur', str(self.kok / 'yok'), kod=1))
        with self.assertRaises(SystemExit):
            self.y('soz', 'x', '--kisi', 'y', '--tarih', 'yarın')

    @unittest.skipIf(os.name == 'nt', 'POSIX izinleri')
    def test_veri_yalniz_sahibine_acik(self):
        self.y('ekle', 'Ayna', '--kisi', 'Derya')
        self.y('sayfa')
        self.assertEqual(stat.S_IMODE((self.kok / 'veri').stat().st_mode), 0o700)
        for yol in (self.kok / 'veri').iterdir():
            self.assertEqual(stat.S_IMODE(yol.stat().st_mode), 0o600, yol)

    def test_sayfa_tek_dosya_ve_kacisli(self):
        self.y('ekle', '<script>alert(1)</script>', '--kisi', 'A & B', '--bekliyorum')
        cikti = self.kok / 's.html'
        self.y('sayfa', '--cikti', str(cikti))
        metin = cikti.read_text(encoding='utf-8')
        self.assertIn('&lt;script&gt;', metin)
        self.assertIn('A &amp; B', metin)
        self.assertNotRegex(metin, r'<script|https?://|src=|url\(')
        self.assertIn("default-src 'none'", metin)


class HizTest(Temel):
    def setUp(self):
        super().setUp()
        self.y('kur', str(self.notlar))

    def test_uc_ornekten_az_hiz_soylemez(self):
        self.bekle('bir', 'Derya', 2)
        self.bekle('iki', 'Derya', 2)
        self.y('ekle', 'yeni', '--kisi', 'Derya', '--bekliyorum')
        self.ilerle(6)
        self.assertEqual((self.satir('yeni')['hiz_gun'], self.satir('yeni')['gecikti']), (None, False))
        self.assertNotIn('genelde', self.y())

    def test_tatil_gibi_tek_aykiri_deger_ortancayi_bozmaz(self):
        for sira, gun in enumerate((2, 30, 2)):
            self.bekle(f'is{sira}', 'Derya', gun)
        self.y('ekle', 'yeni', '--kisi', 'DERYA', '--bekliyorum')
        self.ilerle(2)
        self.assertFalse(self.satir('yeni')['gecikti'])
        self.ilerle(4)
        self.assertEqual((self.satir('yeni')['hiz_gun'], self.satir('yeni')['gecikti']), (2, True))
        self.assertIn('genelde 2 günde döner, 6 gün oldu · gecikti', self.y())
        self.y('ekle', 'baska', '--kisi', 'Kerem', '--bekliyorum')
        self.assertIsNone(self.satir('baska')['hiz_gun'])

    def test_iptal_ve_gunu_belirsiz_bekleme_ornek_olmaz(self):
        for sira in range(2):
            self.bekle(f'is{sira}', 'Derya', 1)
        self.y('ekle', 'x', '--kisi', 'Derya', '--bekliyorum')
        self.ilerle(1)
        self.y('kapat', 'x')
        self.y('ekle', 'z', '--kisi', 'Derya', '--bekliyorum', '--beri', '2026-11-01')
        self.y('geldi', 'z')
        self.y('ekle', 'yeni', '--kisi', 'Derya', '--bekliyorum')
        self.assertIsNone(self.satir('yeni')['hiz_gun'])

    def test_ayni_olay_iki_kez_gelince_bir_sayilir(self):
        self.y('adres', 'Derya', 'tel:+90 (555) 000-00-01')
        self.assertIn('Temas yazıldı', self.temas('tel:+905550000001', kimlik='m1'))
        self.ilerle(1)
        self.assertIn('Yazılmadı', self.temas('tel:+905550000001', kimlik='m1'))
        self.y('ekle', 'a', '--kisi', 'Derya', '--bekliyorum')
        self.assertFalse(self.satir('a')['yeni_temas'])
        self.y('geldi', 'a')
        self.assertIn('zaten sende', self.y('geldi', 'a'))
        self.y('kapat', 'a')
        self.bekle('b', 'Derya', 0)
        self.y('ekle', 'c', '--kisi', 'Derya', '--bekliyorum')
        self.assertIsNone(self.satir('c')['hiz_gun'])  # ikinci `geldi` üçüncü örnek olmadı

    def test_cevap_ani_gec_isaretlense_de_temastan_alinir(self):
        self.y('adres', 'Derya', 'mailto:d@cam.example')
        for sira in range(3):
            self.y('ekle', f'is{sira}', '--kisi', 'Derya', '--bekliyorum')
            self.ilerle(1)
            self.temas('mailto:d@cam.example')
            self.ilerle(5)
            self.y('geldi', f'is{sira}')
        self.y('ekle', 'yeni', '--kisi', 'Derya', '--bekliyorum')
        self.assertEqual(self.satir('yeni')['hiz_gun'], 1)

    @unittest.skipUnless(hasattr(time, 'tzset'), 'saat dilimi değiştirilemiyor')
    def test_saat_dilimi(self):
        self.y('adres', 'Derya', 'mailto:d@cam.example')
        self.y('ekle', 'a', '--kisi', 'Derya', '--bekliyorum')  # 1 Aralık 12:00 +03
        self.temas('mailto:d@cam.example', kimlik='once', an='2026-12-01T10:59:00+02:00')  # 11:59 +03
        self.assertFalse(self.satir('a')['yeni_temas'])
        self.ilerle(saat=1)
        self.temas('mailto:d@cam.example', kimlik='sonra', an='2026-12-01T09:30:00Z')  # 12:30 +03
        self.assertTrue(self.satir('a')['yeni_temas'])
        self.ilerle(saat=11)  # yerel gece yarısı: takvim günü değişti
        self.assertEqual(self.satir('a')['gun'], 1)
        self.dilim('America/New_York')
        self.assertEqual(self.satir('a')['gun'], 0)
        self.assertIn('saat dilimli', self.temas_hata('2026-12-01T09:30:00'))

    def temas_hata(self, an):
        olay = self.kok / 'o.json'
        olay.write_text(json.dumps({'contact_ref': 'mailto:d@cam.example', 'yon': 'gelen', 'zaman': an, 'event_id': 'q'}))
        return self.y('temas', '--dosya', str(olay), kod=1)

    def test_ileri_saatli_temas_simdiye_cekilir(self):
        self.y('adres', 'Derya', 'mailto:d@cam.example')
        self.temas('mailto:d@cam.example', an='2027-06-01T00:00:00+03:00')
        self.ilerle(1)
        self.y('ekle', 'a', '--kisi', 'Derya', '--bekliyorum')
        self.assertFalse(self.satir('a')['yeni_temas'])

    def test_metin_tasiyan_temas_reddedilir_ve_deger_yazilmaz(self):
        olay = self.kok / 'o.json'
        olay.write_text(json.dumps({'contact_ref': 'mailto:d@cam.example', 'yon': 'gelen', 'zaman': 'x', 'event_id': 'q',
                                    'konu': 'gizli-konu'}))
        metin = self.y('temas', '--dosya', str(olay), kod=1)
        self.assertNotRegex(metin, 'gizli-konu|cam.example')

    def test_adres_silinince_temas_da_silinir(self):
        self.y('adres', 'Derya', 'mailto:d@cam.example')
        self.temas('mailto:d@cam.example')
        self.y('adres', 'derya', '--sil')
        self.assertIn('Yazılmadı', self.temas('mailto:d@cam.example', kimlik='yeni'))
        db = sqlite3.connect(self.kok / 'veri/yanitay.db')
        self.addCleanup(db.close)
        self.assertNotIn('cam.example', ''.join(db.iterdump()))


if __name__ == '__main__':
    unittest.main()
