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
EN_ESKI_YIL = 1971
TEMAS_ALANLARI = {'contact_ref', 'yon', 'zaman', 'event_id'}
SEMA = """
CREATE TABLE IF NOT EXISTS ayar(ad TEXT PRIMARY KEY, deger TEXT);
CREATE TABLE IF NOT EXISTS adres(ref TEXT PRIMARY KEY, kisi TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS temas(olay TEXT PRIMARY KEY, ref TEXT NOT NULL, yon TEXT NOT NULL, zaman INTEGER NOT NULL);
-- Bir işin bir tarafta geçirdiği dönem. kesinlik: 2 saniyesi belli, 1 günü belli, 0 "en az bu kadar".
-- gun: yalnız günü bilinen başlangıç (basla yerine geçer; saat dilimi değişince kaymaz).
-- surum: dönemin başladığı görev sürümü; son_surum: en son görülen. cevap: beklenen cevabın geldiği an.
CREATE TABLE IF NOT EXISTS donem(kasa TEXT, gorev TEXT, kimde TEXT, kisi TEXT, basla INTEGER, kesinlik INTEGER,
                                 surum INTEGER, son_surum INTEGER, bitti INTEGER, cevap INTEGER, gun TEXT);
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
            gun = datetime.strptime(metin[:uzunluk], bicim).date()
            return gun if gun.year >= EN_ESKI_YIL else None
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
        if 'gun' not in [sutun[1] for sutun in self.db.execute('PRAGMA table_info(donem)')]:
            self.db.execute('ALTER TABLE donem ADD COLUMN gun TEXT')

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

    def temas(self, olay, dene=False):
        """Bir teması yazar ('yeni'); olay tekrarsa 'tekrar', adres tanınmıyorsa 'yabanci' döner. `dene` ise yazmaz."""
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
        if not self.db.execute('SELECT 1 FROM adres WHERE ref=?', (ref,)).fetchone():
            return 'yabanci'
        if self.db.execute('SELECT 1 FROM temas WHERE olay=?', (ozet,)).fetchone():
            return 'tekrar'
        if not dene:
            with self.db:
                self.db.execute('INSERT OR IGNORE INTO temas VALUES (?, ?, ?, ?)', (ozet, ref, olay['yon'], an))
        return 'yeni'

    def son_temas(self, kisi, yon):
        return self.db.execute('SELECT max(zaman) FROM temas JOIN adres USING(ref) WHERE kisi=? AND yon=?',
                               (sade(kisi or ''), yon)).fetchone()[0]

    # --- dönemler

    def donem(self, kasa, gorev):
        """Açık dönem: (kimde, basla, kesinlik, surum, son_surum) ya da None."""
        satir = self.db.execute('SELECT kimde, basla, kesinlik, surum, son_surum, gun FROM donem '
                                'WHERE kasa=? AND gorev=? AND bitti IS NULL', (kasa, gorev)).fetchone()
        if satir and satir[5]:
            satir = (satir[0], gun_basi(date.fromisoformat(satir[5])), *satir[2:])
        return satir and satir[:5]

    def donem_bitir(self, kasa, gorev, cevap=None):
        with self.db:
            self.db.execute('UPDATE donem SET bitti=?, cevap=? WHERE kasa=? AND gorev=? AND bitti IS NULL',
                            (simdi(), cevap, kasa, gorev))

    def donem_ac(self, kasa, gorev, kimde, kisi, surum, son_surum, gun=None, kesinlik=2):
        """Yeni dönem: `gun` verilmezse şimdi başlar."""
        with self.db:
            self.db.execute('UPDATE donem SET bitti=? WHERE kasa=? AND gorev=? AND bitti IS NULL', (simdi(), kasa, gorev))
            self.db.execute('INSERT INTO donem VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, NULL, ?)',
                            (kasa, gorev, kimde, sade(kisi or ''), gun_basi(gun) if gun else simdi(), kesinlik, surum, son_surum,
                             gun and gun.isoformat()))

    def surum_goruldu(self, kasa, gorev, son_surum):
        with self.db:
            self.db.execute('UPDATE donem SET son_surum=? WHERE kasa=? AND gorev=? AND bitti IS NULL',
                            (son_surum, kasa, gorev))

    def cevap_ani(self, kasa, gorev, kisi):
        """`geldi` denince: bekleme başladıktan sonraki ilk gelen temas, yoksa şimdi.

        O sırada kişinin başka açık bekleyişi de varsa temasın hangi işe ait olduğu bilinmez: şimdi."""
        donem, anahtar = self.donem(kasa, gorev), sade(kisi or '')
        temas = donem and self.db.execute("SELECT min(zaman) FROM temas JOIN adres USING(ref) WHERE kisi=? AND yon='gelen' "
                                          'AND zaman>?', (anahtar, donem[1])).fetchone()[0]
        if not temas or self.db.execute(
                "SELECT 1 FROM donem WHERE kisi=? AND kimde='onda' AND NOT (kasa=? AND gorev=?) AND basla<=? "
                'AND (bitti IS NULL OR bitti>=?)', (anahtar, kasa, gorev, temas, temas)).fetchone():
            return simdi()
        return temas

    def hiz(self, kasa, kisi):
        """Kişinin olağan cevap süresi (saniye): saati belli en az 3 tamamlanmış beklemenin ortancası, yoksa None."""
        sureler = [s for s, in self.db.execute(
            "SELECT cevap - basla FROM donem WHERE kasa=? AND kisi=? AND kimde='onda' AND kesinlik=2 "
            'AND cevap IS NOT NULL', (kasa, sade(kisi or '')))]
        return statistics.median(sureler) if kisi and len(sureler) >= EN_AZ_ORNEK else None
