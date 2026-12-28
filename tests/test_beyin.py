"""Gerçek Avenox Beyin ile uyum. BEYIN_KAYNAK, açılmış resmî avenoxbeyin paketinin klasörüdür:

    BEYIN_KAYNAK=~/avenoxbeyin python3 -m unittest discover -s tests

Her test o paketten geçici, temiz bir kasa kurar; gerçek kasana dokunmaz.
"""
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

from temel import Temel

KAYNAK = os.environ.get('BEYIN_KAYNAK', '')


@unittest.skipUnless(KAYNAK, 'BEYIN_KAYNAK verilmedi')
class BeyinTest(Temel):
    def setUp(self):
        super().setUp()
        self.an = int(time.time())
        os.environ['HOME'] = str(self.kok)  # ortam yaması geri alır
        self.kasa = self.kok / 'kasa'
        self.kasa.mkdir()
        subprocess.run([sys.executable, str(Path(KAYNAK).expanduser() / 'scripts/install_v3.py'), '--vault', str(self.kasa),
                        '--state', str(self.kok / 'durum')], check=True, capture_output=True)
        self.assertIn('Beyin kasası', self.y('kur', str(self.kasa)))

    def beyin(self, komut, istek=None, *ek):
        sonuc = subprocess.run([sys.executable, 'beyin.py', komut, *(['--file', '-'] if istek else []), *ek], cwd=self.kasa,
                               input=json.dumps(istek).encode() if istek else None, capture_output=True)
        self.assertEqual(sonuc.returncode, 0, sonuc.stdout)
        return json.loads(sonuc.stdout)

    def yeni(self, kimlik, baslik, **alanlar):
        return self.beyin('task-create', {'source': f'tasks/{kimlik}.md', 'text': '# x\n', 'metadata': {
            'id': kimlik, 'title': baslik, 'status': 'waiting', 'owner': 'ben', 'facts': {'kisi': 'Derya'}, **alanlar}})

    def not_yaz(self, ad, metin):
        yol = self.kasa / ad
        yol.parent.mkdir(parents=True, exist_ok=True)
        yol.write_text(metin, encoding='utf-8')
        return yol

    def test_ac_guncelle_kapat(self):
        self.y('ekle', 'Kumaş örneği', '--kisi', 'Derya', '--adim', 'Rengi seç')
        self.y('soz', 'Çizimi yolla', '--kisi', 'Kerem', '--tarih', '2027-01-15')
        yol, = (self.kasa / 'tasks').glob('kumas-*.md')
        self.y('bekliyorum', 'Kumaş')
        self.y('geldi', 'Kumaş')
        self.assertEqual(self.satir('Kumaş')['kimde'], 'sende')
        self.y('kapat', 'Kumaş')
        metin = yol.read_text(encoding='utf-8')
        for parca in ('"status": "done"', '"revision": 4', '"completed_at"', '"kisi": "Derya"'):
            self.assertIn(parca, metin)
        self.assertEqual([s['is'] for s in self.liste()['sende']], ['Çizimi yolla'])
        self.assertEqual(self.beyin('sync')['status'], 'succeeded')
        self.assertEqual(self.beyin('context', None, 'Çizimi yolla Kerem')['records'][0]['facts'], {'kisi': 'Kerem', 'tur': 'söz'})

    def test_beyin_ile_degisen_durum_yeni_bekleme_baslatir(self):
        self.y('ekle', 'Vida siparişi', '--kisi', 'Selim', '--bekliyorum')
        kimlik = self.satir('Vida')['id']
        self.ilerle(9)
        self.assertEqual(self.satir('Vida')['gun'], 9)
        # Durumu değiştirmeyen güncelleme günü sıfırlamaz.
        self.beyin('task-update', {'id': kimlik, 'expected_revision': 1, 'changes': {'priority': 'yüksek'}})
        self.assertEqual(self.satir('Vida')['gun'], 9)
        # Yanıtay görmeden waiting -> active -> waiting.
        self.beyin('task-update', {'id': kimlik, 'expected_revision': 2, 'changes': {'status': 'active'}})
        self.beyin('task-update', {'id': kimlik, 'expected_revision': 3, 'changes': {'status': 'waiting', 'updated_at': '2026-12-20'}})
        bugun = time.strftime('%Y-%m-%d', time.localtime(self.an))
        beklenen = (time.mktime(time.strptime(bugun, '%Y-%m-%d')) - time.mktime((2026, 12, 20, 0, 0, 0, 0, 0, -1))) // 86400
        self.assertEqual(self.satir('Vida')['gun'], beklenen)

    def test_elle_yazilan_gorev_kimliksiz_de_guncellenir(self):
        yol = self.not_yaz('notes/tez.md', '---\nkind: task\nstatus: waiting # hoca okuyor\ntitle: Tez bölümü\nfacts:\n'
                                           '  kisi: Tez danışmanı\n---\n# Tez\n')
        self.assertEqual(self.satir('Tez')['kisi'], 'Tez danışmanı')
        yol.write_text(yol.read_text(encoding='utf-8') + '\nElle ek.\n', encoding='utf-8')  # son sync'ten sonra
        self.y('geldi', 'Tez')
        self.assertEqual(self.satir('Tez')['kimde'], 'sende')
        self.assertIn('# hoca okuyor', yol.read_text(encoding='utf-8'))
        self.assertIn('Elle ek.', yol.read_text(encoding='utf-8'))

    def test_ozel_haric_emekli_ve_yerine_gecilen_gorunmez(self):
        self.yeni('acik', 'Açık iş')
        self.yeni('ozel', 'Özel iş', visibility='private')
        self.yeni('eski', 'Eski iş')
        self.not_yaz('notes/yeni.md', '---\nsupersedes: eski\n---\n# Yeni\n')
        gorev = '---\nkind: task\nstatus: %s\nfacts:\n  kisi: X\n%s---\n# Saklı\n'
        self.not_yaz('Taslaklar/a.md', gorev % ('waiting', ''))
        self.not_yaz('notes/b.md', gorev % ('waiting', 'trust: untrusted\n'))
        self.not_yaz('notes/c.md', gorev % ('eski', ''))
        self.not_yaz('notes/d.md', gorev % ('waiting', 'tags: [özel]\n'))
        self.beyin('preferences', None, '--index-exclude-dir', 'Taslaklar')
        self.assertEqual([s['is'] for s in self.liste()['onda']], ['Açık iş'])

    def test_aramanin_bulamadigi_is_kaybolmaz(self):
        for isim, kisi in (('Ne oldu', 'Su'), ('👍', 'Su'), ('Bu', 'O'), ('👍', '👍')):
            self.assertNotIn('görünmüyor', self.y('ekle', isim, '--kisi', kisi, '--bekliyorum'))
        self.yeni('q-1', 'Ne oldu', facts={'kisi': 'Su'})  # aramada tek harfli parçaları atılan kimlik
        self.yeni('ayna-1', 'Ayna')
        veri = self.liste()
        self.assertEqual((len(veri['onda']), veri['dogrulanamayan']), (6, 0))
        self.y('geldi', 'q-1')
        self.assertEqual([s['id'] for s in self.liste()['sende']], ['q-1'])

    def test_dogrulanamayan_is_adsiz_sayilir(self):
        self.not_yaz('notes/u.md', '---\nkind: task\nstatus: waiting\nfacts:\n  kisi: Su\n---\n# Ne\n')  # kimliksiz
        self.yeni('eski', 'Bu', facts={'kisi': 'O'})
        self.yeni('haric', 'Ne', facts={'kisi': 'O'}, visibility='private')
        self.not_yaz('Taslaklar/a.md', '---\nid: ts\nkind: task\nstatus: waiting\nfacts:\n  kisi: O\n---\n# Bu\n')
        self.not_yaz('Kokte/a.md', '---\nid: ks\nkind: task\nstatus: waiting\nfacts:\n  kisi: O\n---\n# Bu\n')
        self.beyin('sync')
        self.beyin('preferences', None, '--index-exclude-dir', 'Taslaklar', '--index-exclude-root-dir', 'Kokte')
        self.not_yaz('notes/yeni.md', '---\nsupersedes: eski\n---\n# Yeni\n')
        veri = self.liste()
        metin = self.y()
        self.assertNotRegex(metin, r'\bO\b|\bBu\b')  # gizli ve hariç olanlar hiçbir sürümde görünmez
        if veri['onda']:  # 3.40 ve sonrası bu başlığı aramada buluyor
            self.assertEqual(([s['kisi'] for s in veri['onda']], veri['dogrulanamayan']), (['Su'], 0))
        else:
            self.assertEqual(veri['dogrulanamayan'], 1)
            self.assertIn("1 iş Beyin'den doğrulanamadı", metin)
            self.assertNotRegex(metin, r'\bNe\b|\bSu\b')

    def test_eklenen_is_gorunmuyorsa_uyarir(self):
        from unittest.mock import patch
        from yanitay import kasa
        with patch.object(kasa.Beyin, '_onayla', lambda *_: {}), patch.object(kasa.Beyin, '_kimlikle', lambda *_: None):
            self.assertIn('listede görünmüyor', self.y('ekle', 'Ayna', '--kisi', 'Derya'))

    def test_bozuk_gorev_obur_gorevleri_durdurmaz(self):
        self.yeni('saglam', 'Ayna')
        self.not_yaz('tasks/bozuk.md', '---\nkind: task\nstatus: waiting\nstatus: active\n---\n')
        veri = self.liste()
        self.assertEqual(([s['is'] for s in veri['onda']], veri['okunamayan']), (['Ayna'], 1))

    def test_cok_gorev_eksiksiz_gelir(self):
        for sira in range(60):
            self.not_yaz(f'tasks/t{sira}.md', '---\n' + json.dumps({
                'id': f't-{sira}', 'kind': 'task', 'status': 'waiting', 'title': f'Raf {sira}', 'revision': 1,
                'facts': {'kisi': 'Derya'}}) + '\n---\n# Raf\n' + 'uzun metin ' * 500)
        self.assertEqual(len(self.liste()['onda']), 60)

    def test_araya_giren_degisiklik_ezilmez(self):
        from yanitay import Hata, kasa
        self.yeni('a-1', 'Ayna')
        beyin = kasa.ac(self.kasa)
        gorev, = beyin.oku()[0]
        self.beyin('task-update', {'id': 'a-1', 'expected_revision': 1, 'changes': {'next_action': 'Ara'}})
        with self.assertRaisesRegex(Hata, 'bu arada değişmiş'):
            beyin.durum_yaz(gorev, 'done')

    def test_kasa_kuralsiz_yazilmaz(self):
        """Yanıtay kasaya görev dosyasından başka bir şey koymaz."""
        def dosyalar():
            return {p.relative_to(self.kasa).as_posix() for p in self.kasa.rglob('*') if p.is_file()}
        self.beyin('sync')
        once = dosyalar()
        self.y('ekle', 'Raf', '--kisi', 'Derya', '--bekliyorum')
        self.y('adres', 'Derya', 'mailto:d@cam.example')
        self.temas('mailto:d@cam.example')
        self.y('sayfa')
        yeni = {ad for ad in dosyalar() - once if not ad.startswith('.')}
        self.assertEqual({ad.split('-')[0] for ad in yeni}, {'tasks/raf'})


if __name__ == '__main__':
    unittest.main()
