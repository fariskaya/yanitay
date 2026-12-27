"""Yanıtay'ın kendi yerel kaydı: kim ne zamandır bekliyor, hangi adresle ne zaman temas oldu.

Mesaj metni, konu ya da dosya burada yer almaz; temas yalnız dört alandır.
"""
from datetime import date, datetime, timedelta
import hashlib
import os
from pathlib import Path
import re
import sqlite3
import statistics
import sys
import time

from . import Hata
from .notlar import sade

GUN = 86400
EN_AZ_ORNEK = 3
TEMAS_ALANLARI = {'contact_ref', 'yon', 'zaman', 'event_id'}
SEMA = """
CREATE TABLE IF NOT EXISTS ayar(ad TEXT PRIMARY KEY, deger TEXT);
CREATE TABLE IF NOT EXISTS adres(ref TEXT PRIMARY KEY, kisi TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS temas(olay TEXT PRIMARY KEY, ref TEXT NOT NULL, yon TEXT NOT NULL, zaman INTEGER NOT NULL);
-- Bir işin bir tarafta geçirdiği dönem. kesinlik: 2 saniyesi belli, 1 günü belli, 0 "en az bu kadar".
-- surum: dönemin başladığı görev sürümü; son_surum: en son görülen. cevap: beklenen cevabın geldiği an.
CREATE TABLE IF NOT EXISTS donem(kasa TEXT, gorev TEXT, kimde TEXT, kisi TEXT, basla INTEGER, kesinlik INTEGER,
                                 surum INTEGER, son_surum INTEGER, bitti INTEGER, cevap INTEGER);
CREATE UNIQUE INDEX IF NOT EXISTS acik_donem ON donem(kasa, gorev) WHERE bitti IS NULL;
"""


def simdi():
    return int(time.time())


def veri_klasoru():
    if os.environ.get('YANITAY_VERI'):
        yol = Path(os.environ['YANITAY_VERI']).expanduser()
    elif os.name == 'nt':
        yol = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'yanitay'
    elif sys.platform == 'darwin':
        yol = Path.home() / 'Library/Application Support/yanitay'
    else:
        yol = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share') / 'yanitay'
    yol.mkdir(parents=True, exist_ok=True)
    yol.chmod(0o700)
    return yol


def adres_oku(deger):
    """Karşılaştırılan biçim: 'mailto:ad@ornek.com' ya da 'tel:+90...'. İkisi de değilse Hata."""
    deger = deger.strip() if isinstance(deger, str) else ''
    if deger[:7].lower() == 'mailto:':
        posta = deger[7:].lower()
        if len(posta) <= 254 and re.fullmatch(r'[^\s@<>?,;]+@[^\s@<>?,;]+', posta):
            return 'mailto:' + posta
    if deger[:4].lower() == 'tel:':
        telefon = re.sub(r'[\s().-]', '', deger[4:])
        if re.fullmatch(r'\+[1-9][0-9]{6,14}', telefon):
            return 'tel:' + telefon
    raise Hata('Adres mailto:ad@ornek.com ya da ülke koduyla tel:+90... biçiminde olmalı.')


def gun_oku(deger):
    """Nottaki tarih (2026-12-20, 2026/12/20, 20.12.2026 ya da zaman damgası) -> date; okunamazsa None."""
    metin = str(deger or '').strip()
    for bicim, uzunluk in (('%Y-%m-%d', 10), ('%Y/%m/%d', 10), ('%d.%m.%Y', 10), ('%d/%m/%Y', 10), ('%d-%m-%Y', 10)):
        try:
            return datetime.strptime(metin[:uzunluk], bicim).date()
        except ValueError:
            pass
    return None


def gun_basi(gun):
    return int(datetime(gun.year, gun.month, gun.day).timestamp())


def gecen_gun(an):
    """Yerel takvimle kaç gün oldu."""
    return max(0, (date.fromtimestamp(simdi()) - date.fromtimestamp(an)).days)


class Kayit:
    def __init__(self):
        yol = veri_klasoru() / 'yanitay.db'
        os.close(os.open(yol, os.O_CREAT | os.O_RDWR, 0o600))
        self.db = sqlite3.connect(yol, timeout=15)
        self.db.execute('PRAGMA secure_delete=ON')  # silinen adres dosyada da kalmasın
        self.db.executescript(SEMA)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    def ayar(self, ad, deger=None):
        if deger is not None:
            with self.db:
                self.db.execute('REPLACE INTO ayar VALUES (?, ?)', (ad, deger))
        satir = self.db.execute('SELECT deger FROM ayar WHERE ad=?', (ad,)).fetchone()
        return satir and satir[0]

    # --- temas

    def adres_ekle(self, kisi, ref):
        with self.db:
            self.db.execute('REPLACE INTO adres VALUES (?, ?)', (adres_oku(ref), sade(kisi)))
            # Posta bir sonraki çalıştırmada son 30 güne yeniden baksın; eski olay iki kez sayılmaz.
            self.db.execute("DELETE FROM ayar WHERE ad LIKE 'mail:%'")

    def adres_sil(self, kisi):
        with self.db:
            self.db.execute('DELETE FROM temas WHERE ref IN (SELECT ref FROM adres WHERE kisi=?)', (sade(kisi),))
            return self.db.execute('DELETE FROM adres WHERE kisi=?', (sade(kisi),)).rowcount

    def temas(self, olay):
        """Bir teması yazar. Yeni yazıldıysa True; adres tanınmıyorsa ya da olay tekrarsa False."""
        if not isinstance(olay, dict) or set(olay) != TEMAS_ALANLARI:
            raise Hata('Temas tam olarak şu dört alanı alır: contact_ref, yon, zaman, event_id. Metin ya da konu gönderme.')
        ref, kimlik = adres_oku(olay['contact_ref']), olay['event_id']
        if olay['yon'] not in ('gelen', 'giden'):
            raise Hata('yon "gelen" ya da "giden" olmalı.')
        if not isinstance(kimlik, str) or not 0 < len(kimlik.strip()) <= 200:
            raise Hata('event_id 1-200 karakterlik metin olmalı.')
        try:
            an = datetime.fromisoformat(re.sub(r'[zZ]$', '+00:00', olay['zaman']))
            if an.tzinfo is None:
                raise ValueError
            an = min(int(an.timestamp()), simdi())  # ileri giden bir saat sonraki temasları gölgelemesin
        except (TypeError, ValueError, OverflowError):
            raise Hata('zaman saat dilimli ISO 8601 olmalı: 2026-12-27T14:30:00+03:00') from None
        ozet = hashlib.sha256(kimlik.strip().encode('utf-8', 'surrogatepass')).hexdigest()
        with self.db:
            return self.db.execute('INSERT OR IGNORE INTO temas SELECT ?, ref, ?, ? FROM adres WHERE ref=?',
                                   (ozet, olay['yon'], an, ref)).rowcount == 1

    def son_temas(self, kisi, yon):
        return self.db.execute('SELECT max(zaman) FROM temas JOIN adres USING(ref) WHERE kisi=? AND yon=?',
                               (sade(kisi or ''), yon)).fetchone()[0]

    # --- dönemler

    def donem(self, kasa, gorev):
        """Açık dönem: (kimde, basla, kesinlik, surum, son_surum) ya da None."""
        return self.db.execute('SELECT kimde, basla, kesinlik, surum, son_surum FROM donem '
                               'WHERE kasa=? AND gorev=? AND bitti IS NULL', (kasa, gorev)).fetchone()

    def donem_bitir(self, kasa, gorev, cevap=None):
        with self.db:
            self.db.execute('UPDATE donem SET bitti=?, cevap=? WHERE kasa=? AND gorev=? AND bitti IS NULL',
                            (simdi(), cevap, kasa, gorev))

    def donem_ac(self, kasa, gorev, kimde, kisi, basla, kesinlik, surum, son_surum):
        with self.db:
            self.db.execute('UPDATE donem SET bitti=? WHERE kasa=? AND gorev=? AND bitti IS NULL', (simdi(), kasa, gorev))
            self.db.execute('INSERT INTO donem VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL)',
                            (kasa, gorev, kimde, sade(kisi or ''), basla, kesinlik, surum, son_surum))

    def surum_goruldu(self, kasa, gorev, son_surum):
        with self.db:
            self.db.execute('UPDATE donem SET son_surum=? WHERE kasa=? AND gorev=? AND bitti IS NULL',
                            (son_surum, kasa, gorev))

    def cevap_ani(self, kasa, gorev, kisi):
        """`geldi` denince: bekleme sırasında kişiden gelen son temas, yoksa şimdi."""
        donem = self.donem(kasa, gorev)
        temas = self.son_temas(kisi, 'gelen')
        return temas if donem and temas and temas > donem[1] else simdi()

    def hiz_gun(self, kasa, kisi):
        """Kişinin genelde kaç günde döndüğü: baştan sona izlenen en az 3 beklemenin ortancası, yoksa None."""
        sureler = [s for s, in self.db.execute(
            "SELECT cevap - basla FROM donem WHERE kasa=? AND kisi=? AND kimde='onda' AND kesinlik=2 "
            'AND cevap IS NOT NULL', (kasa, sade(kisi or '')))]
        return int(statistics.median(sureler) / GUN + 0.5) if kisi and len(sureler) >= EN_AZ_ORNEK else None
