"""IMAP: yalnız posta başlığı okur, tanınan adresle teması yerel kayda yazar.

Konu ve gövde hiç istenmez. Klasörler salt okunur açılır (EXAMINE); okundu işareti değişmez.
"""
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.parser import BytesHeaderParser
from email.utils import getaddresses, parsedate_to_datetime
import hashlib
import imaplib
import json
import re
import sqlite3
import ssl
import sys
import time

from . import Hata, ortak

ISTEK = '(UID INTERNALDATE BODY.PEEK[HEADER.FIELDS (FROM TO CC DATE MESSAGE-ID AUTO-SUBMITTED PRECEDENCE LIST-ID)])'
ILK_GUN = 30  # ilk çalıştırmada ve sunucu numaraları yenilediğinde geriye bakılan süre
EN_ESKI = datetime(2000, 1, 1, tzinfo=timezone.utc)
AYLAR = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split()  # IMAP tarihi yerel dile bağlı değildir
ADRES = re.compile(r'[^@\s<>()\[\]\\,;:?"\']+@[^@\s<>()\[\]\\,;:?"\']+\.[^@\s<>()\[\]\\,;:?"\']+')
MAKINE = re.compile(r'(no|do[-_.]?not)[-_.]?reply|^(mailer-daemon|postmaster)$|^bounces?([+.-]|$)')


def _ozet(metin):
    return hashlib.sha256(metin.encode('utf-8', 'surrogateescape')).hexdigest()


def adresler(basliklar, ad):
    bulunan = []
    for deger in basliklar.get_all(ad, []):  # ayrı ayrı: bozuk bir başlık diğerini düşürmesin
        for _, adres in getaddresses([str(deger)]):
            if len(adres) <= 254 and ADRES.fullmatch(adres):
                bulunan.append(adres.lower())
    return list(dict.fromkeys(bulunan))


def olaylar(basliklar, gelen, ben, varis, yedek_kimlik):
    """Bir mesajın olayları. `varis`: sunucudaki saat (Date bozuk, ileri ya da saçma eski ise kullanılır)."""
    if str(basliklar.get('auto-submitted', 'no')).strip().lower() != 'no' or basliklar.get('list-id') \
            or str(basliklar.get('precedence', '')).strip().lower() in ('bulk', 'list', 'junk', 'auto_reply'):
        return []
    if gelen:
        kisiler = adresler(basliklar, 'from')
        if len(kisiler) != 1:  # birden çok gönderen: kimle temas olduğu belli değil
            return []
    else:
        kisiler = adresler(basliklar, 'to') + adresler(basliklar, 'cc')
    try:
        an = parsedate_to_datetime(str(basliklar['date']))
        if an.tzinfo is None or not EN_ESKI <= an <= datetime.now(timezone.utc) + timedelta(minutes=5):
            an = varis
    except (TypeError, ValueError, OverflowError):
        an = varis
    kimlik = str(basliklar.get('message-id', '')).strip() or yedek_kimlik
    return [ortak.olay('mailto:' + adres, 'gelen' if gelen else 'giden', an, _ozet(kimlik + '\0' + adres))
            for adres in dict.fromkeys(kisiler) if adres != ben and not MAKINE.search(adres.partition('@')[0])]


def gonderilmis(imap):
    """`\\Sent` özellikli klasörün adı (select'e verilecek haliyle); yoksa None. Ada bakılmaz."""
    durum, satirlar = imap.list()
    for satir in satirlar if durum == 'OK' else []:
        satir, sabit = satir if isinstance(satir, tuple) else (satir, None)
        parca = re.match(rb'\(([^)]*)\) (?:"(?:\\.|[^"\\])*"|NIL) (.+)', satir or b'')
        if parca and b'\\sent' in parca[1].lower().split():
            ad = parca[2] if sabit is None else sabit
            if sabit is None and ad.startswith(b'"'):
                return ad
            return b'"' + ad.replace(b'\\', b'\\\\').replace(b'"', b'\\"') + b'"'
    return None


def tamam(cevap):
    durum, veri = cevap
    if durum != 'OK':
        raise imaplib.IMAP4.error('sunucu komutu reddetti')
    return veri


def mesajlar(imap, uidler):
    """(uid, varış saati, başlıklar) sırayla."""
    for bas in range(0, len(uidler), 100):
        veri = tamam(imap.uid('FETCH', ','.join(map(str, uidler[bas:bas + 100])), ISTEK))
        sonuc = {}
        for sira, parca in enumerate(veri):
            if not isinstance(parca, tuple):
                continue
            # Sunucu UID'yi başlık bloğundan önce de sonra da yazabilir.
            ust = parca[0] + (veri[sira + 1] if sira + 1 < len(veri) and isinstance(veri[sira + 1], bytes) else b'')
            uid = re.search(rb'\bUID (\d+)', ust)
            saat = imaplib.Internaldate2tuple(ust)
            if uid:
                varis = datetime.fromtimestamp(time.mktime(saat) if saat else time.time(), timezone.utc)
                sonuc[int(uid[1])] = (varis, BytesHeaderParser().parsebytes(parca[1]))
        for uid in sorted(sonuc):
            yield (uid, *sonuc[uid])


def klasor(imap, ad, gelen, ben, yer, isle, sakla, sayim):
    """`yer`den sonraki mesajları işler; `yer` her mesajda ilerler ve saklanır."""
    tamam(imap.select(ad, readonly=True))
    gecerlilik = int(imap.response('UIDVALIDITY')[1][0])
    if yer.get('uidvalidity') != gecerlilik:
        yer.clear()
        yer.update(uidvalidity=gecerlilik, uid=0)
    son = yer['uid']
    if son:
        kosul = f'UID {son + 1}:*'
    else:
        gun = datetime.now() - timedelta(days=ILK_GUN)
        kosul = f'SINCE {gun.day}-{AYLAR[gun.month - 1]}-{gun.year}'
    # "n:*" hiç yeni mesaj yokken son mesajı yine döndürür.
    uidler = sorted(uid for uid in map(int, (tamam(imap.uid('SEARCH', kosul))[0] or b'').split()) if uid > son)
    for uid, varis, basliklar in mesajlar(imap, uidler):
        for olay in olaylar(basliklar, gelen, ben, varis, f'{gecerlilik}:{uid}:{gelen}'):
            sayim[isle(olay)] += 1
        sayim['mesaj'] += 1
        yer['uid'] = uid
        sakla()


def calistir(kayit, sunucu, port, kullanici, parola_dosyasi=None, dene=False):
    """Yeni başlıkları okur. 'mesaj', 'yeni', 'tekrar', 'yabanci' sayılarını döndürür; --dene'de hiçbir şey yazmaz."""
    parola = ortak.gizli_deger('YANITAY_PAROLA', parola_dosyasi)
    if not parola:
        raise Hata('Parola yok: --parola-dosyasi ver ya da YANITAY_PAROLA ortam değişkenini tanımla.')
    if not (parola + kullanici).isascii():
        raise Hata('Parolada ya da kullanıcı adında Türkçe harf (ğ, ş, ı...) var; IMAP girişi bunları taşıyamıyor. '
                   'Sağlayıcından uygulama parolası al ya da parolayı yalnız İngilizce harf ve rakamla değiştir.')
    ben, sayim = kullanici.lower(), Counter()
    try:
        imap = imaplib.IMAP4_SSL(sunucu, port, ssl_context=ssl.create_default_context(), timeout=60)
        try:
            imap.login(kullanici, parola)
            giden = gonderilmis(imap)
            if giden is None:
                print('Sunucu gönderilmiş klasörünü (\\Sent) bildirmiyor; yalnız gelen kutusu okunuyor.', file=sys.stderr)
            for yon, ad in (('gelen', 'INBOX'), ('giden', giden)):
                if ad is None:
                    continue
                anahtar = 'mail:' + _ozet(f'{sunucu}:{ben}:{yon}')
                yer = json.loads(kayit.ayar(anahtar) or '{}')
                sakla = (lambda: None) if dene else (lambda: kayit.ayar(anahtar, json.dumps(yer)))
                klasor(imap, ad, yon == 'gelen', ben, yer, lambda olay: kayit.temas(olay, dene), sakla, sayim)
        finally:
            try:
                imap.logout()
            except (OSError, imaplib.IMAP4.error):
                pass
    except (OSError, imaplib.IMAP4.error, ValueError, TypeError, IndexError, sqlite3.Error) as exc:
        # Sunucunun iletisi parolayı ya da adresi taşıyabilir: yazılmaz.
        raise Hata(f'Posta okunamadı ({type(exc).__name__}). Sunucu, kullanıcı adı ve parolayı denetleyip yeniden '
                   'çalıştır; kaldığı yerden sürer.') from None
    return sayim
