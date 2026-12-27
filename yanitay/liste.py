"""Notlarla yerel kaydı birleştirir: sıra kimde, kaç gün oldu, şimdi neye bakmalı."""
import sys
from datetime import date

from . import Hata, notlar
from .kayit import GUN, gecen_gun, gun_oku, simdi
from .ortak import temiz


def _guncel(acik, gorev):
    return acik and acik[0] == notlar.kimde(gorev) and acik[4] == gorev.get('revision')


def _donemi_esitle(kayit, kasa, gorev):
    """Açık dönemi notun şimdiki durumuna getirir; durum Yanıtay dışında değişmiş olabilir."""
    kasa_adi, kimlik, kimde, surum = str(kasa.yol), gorev['id'], notlar.kimde(gorev), gorev.get('revision')
    acik = kayit.donem(kasa_adi, kimlik)
    if _guncel(acik, gorev):
        return acik
    bas_surum, gun, kesin = kasa.donem(gorev)
    if acik and acik[0] == kimde and (not kesin or bas_surum == acik[3]):
        kayit.surum_goruldu(kasa_adi, kimlik, surum)
        return acik
    gun = gun_oku(gun)
    if gun:
        gun = min(gun, date.fromtimestamp(simdi()))
    kayit.donem_ac(kasa_adi, kimlik, kimde, notlar.kisi(gorev), bas_surum, surum, gun, 1 if gun and kesin else 0)
    return kayit.donem(kasa_adi, kimlik)


def gecikti_mi(gecen, hiz, kesinlik):
    """Olağan sürenin belirgin üstü: hem bir buçuk katını hem bir gün fazlasını geçmiş."""
    if kesinlik < 2:  # başladığı saat bilinmiyor: en geç gün sonu
        gecen -= GUN
    return hiz is not None and gecen > max(hiz * 1.5, hiz + GUN)


def oku(kayit, kasa):
    """{'sende': [...], 'onda': [...], 'okunamayan': n, 'dogrulanamayan': n}"""
    gorevler, kapali, bozuk, dogrulanamayan = kasa.oku()
    for kimlik in kapali:
        if kayit.donem(str(kasa.yol), kimlik):
            kayit.donem_bitir(str(kasa.yol), kimlik)
    sonuc = {'sende': [], 'onda': [], 'okunamayan': bozuk, 'dogrulanamayan': dogrulanamayan}
    okunacak = sum(g.get('revision') != 1 and not _guncel(kayit.donem(str(kasa.yol), g['id']), g) for g in gorevler)
    if okunacak >= 20:
        print(f'{okunacak} iş ilk kez okunuyor; büyük kasada birkaç dakika sürebilir. Yarıda kesersen kaldığı yerden sürer.',
              file=sys.stderr, flush=True)
    for gorev in gorevler:
        kimde, basla, kesinlik, *_ = _donemi_esitle(kayit, kasa, gorev)
        kisi, tarih = notlar.kisi(gorev), gun_oku(gorev.get('due_at'))
        olgular = gorev.get('facts') if isinstance(gorev.get('facts'), dict) else {}
        temas = kayit.son_temas(kisi, 'gelen' if kimde == 'onda' else 'giden')
        gun, hiz = gecen_gun(basla), kayit.hiz(str(kasa.yol), kisi) if kimde == 'onda' else None
        adim = gorev.get('next_action')
        sonuc[kimde].append({
            'id': gorev['id'], 'is': gorev['title'], 'kisi': kisi, 'kimde': kimde,
            'gun': gun, 'en_az': kesinlik == 0, 'hiz_gun': None if hiz is None else int(hiz / GUN + 0.5),
            'gecikti': gecikti_mi(simdi() - basla, hiz, kesinlik),
            'yeni_temas': temas is not None and temas > basla,
            'soz': olgular.get('tur') == 'söz', 'tarih': tarih.isoformat() if tarih else None,
            'kalan_gun': (tarih - date.fromtimestamp(simdi())).days if tarih else None,
            'sonraki_adim': adim if isinstance(adim, str) else None, '_gorev': gorev})
    sonuc['onda'].sort(key=lambda s: (not s['yeni_temas'], not s['gecikti'], -s['gun'], s['id']))
    sonuc['sende'].sort(key=lambda s: (s['kalan_gun'] is None, s['kalan_gun'] or 0, -s['gun'], s['id']))
    return sonuc


def bul(liste, aranan):
    """Kimliği, adı ya da kişisi uyan tek iş."""
    satirlar, anahtar = liste['sende'] + liste['onda'], notlar.sade(aranan)
    uyan = [s for s in satirlar if s['id'] == aranan] or \
           [s for s in satirlar if anahtar and anahtar in notlar.sade(f"{s['is']} {s['kisi'] or ''} {s['id']}")]
    if not uyan:
        raise Hata('Bu ada uyan açık iş yok. Listeye bak: yanitay')
    if len(uyan) > 1:
        raise Hata('Birden çok iş uyuyor; köşeli ayraçtaki kimliği yaz: ' + ', '.join(s['id'] for s in uyan[:8]))
    return uyan[0]


def sure(satir):
    gun, hiz = satir['gun'], satir['hiz_gun']
    if hiz is not None:
        return f"genelde {f'{hiz} günde' if hiz else 'aynı gün'} döner, " + (f'{gun} gün oldu' if gun else 'bugün sordun')
    if not gun:
        return 'bugün' if not satir['en_az'] else 'ne zamandır belli değil'
    return ('en az ' if satir['en_az'] else '') + f'{gun} gündür'


def vade(satir):
    kalan = satir['kalan_gun']
    if kalan is None:
        return None
    ad = 'söz' if satir['soz'] else 'son gün'
    return f'{ad} bugün' if not kalan else f'{ad}: {kalan} gün kaldı' if kalan > 0 else f'{ad}: {-kalan} gün geçti'


def temas_notu(satir):
    return 'yeni temas var' if satir['yeni_temas'] else None


def yazi(liste):
    satirlar = []
    for kimde, baslik in (('sende', 'Sıra sende'), ('onda', 'Sıra onda')):
        satirlar.append(f'{baslik} ({len(liste[kimde])})')
        for s in liste[kimde]:
            parcalar = (s['kisi'] or 'kişi yazılmamış', s['is'], vade(s), sure(s), temas_notu(s),
                        'gecikti' if s['gecikti'] else None, s['sonraki_adim'])
            satirlar.append('- ' + ' · '.join(temiz(p) for p in parcalar if p) + f" [{temiz(s['id'])}]")
    return '\n'.join(satirlar + eksikler(liste))


def eksikler(liste):
    """Listeye giremeyen notların adsız sayısı ve ne yapılacağı."""
    satirlar = []
    if liste['okunamayan']:
        satirlar.append(f"{liste['okunamayan']} görev notu okunamadı ve atlandı; not başlıklarını denetle.")
    if liste['dogrulanamayan']:
        satirlar.append(f"{liste['dogrulanamayan']} iş Beyin'den doğrulanamadı ve gösterilmedi. Kasada `python3 beyin.py sync` "
                        'çalıştır; sürerse görev notuna `id` ekle, aynı `id` iki notta varsa birini değiştir.')
    return satirlar
