"""Testlerin ortak zemini: geçici veri klasörü, geçici not klasörü, elle ilerletilen saat."""
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from yanitay import __main__ as komut, kayit  # noqa: E402


class Temel(unittest.TestCase):
    def setUp(self):
        gecici = tempfile.TemporaryDirectory(prefix='yanitay-test-')
        self.addCleanup(gecici.cleanup)
        self.kok = Path(gecici.name).resolve()
        self.notlar = self.kok / 'notlar'
        self.notlar.mkdir()
        ortam = patch.dict(os.environ, {'YANITAY_VERI': str(self.kok / 'veri'), 'TZ': 'Europe/Istanbul',
                                        'PATH': str(self.kok / 'bin') + os.pathsep + os.environ['PATH']})
        ortam.start()
        self.addCleanup(ortam.stop)
        os.environ.pop('YANITAY_KASA', None)
        self.dilim('Europe/Istanbul')
        self.addCleanup(lambda: time.tzset() if hasattr(time, 'tzset') else None)
        self.an = int(datetime(2026, 12, 1, 12).timestamp())
        saat = [patch.object(modul, 'simdi', lambda: self.an) for modul in
                (kayit, komut, sys.modules['yanitay.liste'], sys.modules['yanitay.sayfa'])]
        for yama in saat:
            yama.start()
            self.addCleanup(yama.stop)

    def dilim(self, ad):
        os.environ['TZ'] = ad
        if hasattr(time, 'tzset'):
            time.tzset()

    def ilerle(self, gun=0, saat=0):
        self.an += int(gun * 86400 + saat * 3600)

    def y(self, *argv, kod=0):
        """Komutu çalıştırır, çıktısını döndürür."""
        cikti = io.StringIO()
        with redirect_stdout(cikti), redirect_stderr(cikti):
            sonuc = komut.main(list(argv))
        self.assertEqual(sonuc, kod, cikti.getvalue())
        return cikti.getvalue()

    def liste(self):
        return json.loads(self.y('--json'))

    def satir(self, parca):
        veri = self.liste()
        uyan = [s for s in veri['sende'] + veri['onda'] if parca in s['is']]
        self.assertEqual(len(uyan), 1, veri)
        return uyan[0]

    def temas(self, ref, yon='gelen', kimlik=None, an=None):
        olay = {'contact_ref': ref, 'yon': yon, 'event_id': kimlik or f'{ref}{yon}{self.an}',
                'zaman': an or datetime.fromtimestamp(self.an).astimezone().isoformat()}
        with patch('sys.stdin', io.StringIO(json.dumps(olay))):
            return self.y('temas')

    def bekle(self, isim, kisi, gun):
        """`gun` süren, cevabı gelmiş bir bekleme."""
        self.y('ekle', isim, '--kisi', kisi, '--bekliyorum')
        self.ilerle(gun)
        self.y('geldi', isim)
        self.y('kapat', isim)
