"""yanitay komutu."""
import argparse
from datetime import date
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import unicodedata

from . import Hata, __version__, kasa as kasalar, liste, ortak, sayfa
from .kayit import EN_ESKI_YIL, Kayit, gun_oku, simdi, veri_klasoru

YANSI_SURESI = 5  # saniye
# --girdi dosyasındaki alanlar; SIRALI olanlar seçeneksiz yazılır.
SIRALI = ('is', 'kisi', 'adres')
ISARETLER = ('bekliyorum', 'iptal', 'sil')  # değer almayan seçenekler
GIRDI = {'ekle': ('is', 'kisi', 'tarih', 'adim', 'bekliyorum', 'beri'), 'soz': ('is', 'kisi', 'tarih', 'adim'),
         'geldi': ('is',), 'bekliyorum': ('is', 'beri'), 'kapat': ('is', 'iptal'), 'hatirlat': ('is',),
         'adres': ('kisi', 'adres', 'sil')}


def soyle(metin, akis=None):
    """Tek satırlık bütün çıktı buradan geçer: nottan gelen denetim karakteri uçbirime ulaşmaz."""
    print(ortak.temiz(metin), file=akis or sys.stdout)


def soyle_json(veri):
    metin = json.dumps(veri, ensure_ascii=False, indent=2)
    print(''.join(json.dumps(h)[1:-1] if h != '\n' and unicodedata.category(h) in ('Cc', 'Cf') else h for h in metin))


def girdiyi_ac(argv):
    """`<komut> --girdi dosya.json` -> eşdeğer seçenekler. Ajan, metni kabuk komutuna yazmak zorunda kalmaz."""
    if '--girdi' not in argv[1:2]:
        return argv
    izinli = GIRDI.get(argv[0])
    if not izinli or len(argv) != 3:
        raise Hata('Kullanım: yanitay <komut> --girdi <dosya>. --girdi alan komutlar: ' + ', '.join(GIRDI))
    try:
        veri = json.loads(Path(argv[2]).read_text(encoding='utf-8-sig'))
    except (OSError, ValueError, RecursionError):
        raise Hata('Girdi dosyası okunamadı; tek bir JSON nesnesi olmalı.') from None
    if not isinstance(veri, dict) or set(veri) - set(izinli):
        raise Hata('Bu komutun girdi alanları: ' + ', '.join(izinli))
    for ad, deger in veri.items():
        if not isinstance(deger, bool if ad in ISARETLER else str):
            raise Hata(f'{ad} true ya da false olmalı.' if ad in ISARETLER else f'{ad} metin olmalı, true ya da false değil.')
    sirali = SIRALI if argv[0] == 'adres' else SIRALI[:1]
    secenek = [f'--{ad}' if deger is True else f'--{ad}={deger}' for ad, deger in veri.items()
               if ad not in sirali and deger is not False]
    return [argv[0], *secenek, '--', *(str(veri[ad]) for ad in sirali if ad in veri)]


def kasa_ac(kayit):
    yol = os.environ.get('YANITAY_KASA') or kayit.ayar('kasa')
    if not yol:
        raise Hata('Önce notlarının klasörünü göster: yanitay kur <klasör>')
    return kasalar.ac(Path(yol).expanduser().resolve())


def tarih(metin):
    gun = gun_oku(metin) if len(metin) == 10 else None
    if gun is None:
        raise argparse.ArgumentTypeError(f'tarih {EN_ESKI_YIL} ya da sonrası, 2027-01-15 ya da 15.01.2027 biçiminde olmalı')
    return gun


def gecerli(metin):
    try:
        metin.encode()
    except UnicodeEncodeError:
        raise argparse.ArgumentTypeError('UTF-8 olmayan karakter içeriyor') from None
    return metin


def dolu(metin):
    if not ortak.temiz(gecerli(metin)):
        raise argparse.ArgumentTypeError('boş olamaz')
    return ortak.temiz(metin)


def port(metin):
    if not (metin.isascii() and metin.isdigit() and len(metin) < 6 and int(metin) < 65536):
        raise argparse.ArgumentTypeError('port 0-65535 arasında bir sayı olmalı')
    return int(metin)


def gecmis_gun(gun):
    if gun and gun > date.fromtimestamp(simdi()):
        raise Hata('--beri gelecekte olamaz.')
    return gun


def ekle(kayit, args, onda=False, soz=False):
    kasa, gun = kasa_ac(kayit), gecmis_gun(getattr(args, 'beri', None))
    olgular = {'kisi': args.kisi, **({'tur': 'söz'} if soz else {})}
    alanlar = {'title': args.isim, 'status': 'waiting' if onda else 'active', 'facts': olgular}
    if args.tarih:
        alanlar['due_at'] = args.tarih.isoformat()
    if args.adim:
        alanlar['next_action'] = args.adim
    kimlik, surum = kasa.ekle(alanlar)
    kayit.donem_ac(str(kasa.yol), kimlik, 'onda' if onda else 'sende', args.kisi, surum, surum, gun, 1 if gun else 2)
    soyle(f"Eklendi, sıra {'onda' if onda else 'sende'}: {args.isim} [{kimlik}]")
    satirlar = liste.oku(kayit, kasa)
    if kimlik not in [s['id'] for s in satirlar['sende'] + satirlar['onda']]:
        soyle('Dikkat: iş nota yazıldı ama listede görünmüyor. Kasada `python3 beyin.py sync` çalıştır, uyarı varsa düzelt.',
              sys.stderr)


def cevir(kayit, args, kimde):
    """Sırayı karşıya ya da kullanıcıya geçirir."""
    kasa, gun = kasa_ac(kayit), gecmis_gun(getattr(args, 'beri', None))
    satir = liste.bul(liste.oku(kayit, kasa), args.isim)
    if satir['kimde'] == kimde and not gun:
        soyle(f"Sıra zaten {kimde}: {satir['is']}")
        return
    kasa_adi, gorev, surum = str(kasa.yol), satir['_gorev'], satir['_gorev'].get('revision')
    if kimde == 'sende' and not satir['kisi']:
        raise Hata('Bu görevde kişi yazmıyor. Nota facts altında kisi ekle, sonra yeniden dene.')
    if satir['kimde'] != kimde:
        surum = kasa.durum_yaz(gorev, 'waiting' if kimde == 'onda' else 'active')
        if kimde == 'sende':
            kayit.donem_bitir(kasa_adi, gorev['id'], kayit.cevap_ani(kasa_adi, gorev['id'], satir['kisi']))
    kayit.donem_ac(kasa_adi, gorev['id'], kimde, satir['kisi'], surum, surum, gun, 1 if gun else 2)
    soyle(f"Sıra {kimde}: {satir['is']}")


def kapat(kayit, args):
    kasa = kasa_ac(kayit)
    satir = liste.bul(liste.oku(kayit, kasa), args.isim)
    kasa.durum_yaz(satir['_gorev'], 'cancelled' if args.iptal else 'done')
    kayit.donem_bitir(str(kasa.yol), satir['id'])
    soyle(f"{'İptal edildi' if args.iptal else 'Kapandı'}: {satir['is']}")


def yansi(kisi):
    """Yansı kuruluysa kişinin üslup paketi; yoksa, hata verirse ya da gecikirse None."""
    komut = shutil.which('yansi')
    if not komut or not kisi or komut.lower().endswith(('.bat', '.cmd')):  # bunları Windows kabuğa yorumlatır
        return None
    try:
        sonuc = subprocess.run([komut, 'hazirla', '--kisi', kisi, '--amac', 'hatirlatma', '--json'],
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=YANSI_SURESI)
        paket = json.loads(sonuc.stdout)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    return paket if sonuc.returncode == 0 and isinstance(paket, dict) and paket.get('surum') == 1 else None


def hatirlat(kayit, args):
    satir = liste.bul(liste.oku(kayit, kasa_ac(kayit)), args.isim)
    if satir['kimde'] != 'onda':
        raise Hata('Bu işte sıra sende; hatırlatma karşıdan cevap beklerken yazılır.')
    alanlar = ('id', 'is', 'kisi', 'gun', 'en_az', 'hiz_gun', 'gecikti', 'yeni_temas', 'tarih', 'sonraki_adim')
    paket = {'surum': 1, **{ad: satir[ad] for ad in alanlar}, 'sure': liste.sure(satir), 'uslup': yansi(satir['kisi'])}
    soyle_json(paket)


def yaz_listeyi(kayit, args):
    sonuc = liste.oku(kayit, kasa_ac(kayit))
    if args.json:
        for satir in sonuc['sende'] + sonuc['onda']:
            del satir['_gorev']
        soyle_json({'surum': 1, **sonuc})
    else:
        print(liste.yazi(sonuc))


def yaz_sayfayi(kayit, args):
    yol = Path(args.cikti).expanduser().resolve() if args.cikti else veri_klasoru() / 'sayfa.html'
    if yol.exists() and (not yol.is_file() or sayfa.IZ.encode() not in yol.read_bytes()[:2000]):
        raise Hata('Bu dosyayı Yanıtay üretmemiş; üstüne yazılmadı. --cikti ile başka bir ad ver.')
    ortak.dosya_yaz(yol, sayfa.html(liste.oku(kayit, kasa_ac(kayit))).encode())
    soyle(f'Sayfa hazır, tarayıcıda aç: {yol}')


def kur(kayit, args):
    yol = Path(args.klasor).expanduser().resolve()
    if not yol.is_dir():
        raise Hata('Böyle bir klasör yok. Önce oluştur ya da yolu düzelt.')
    kayit.ayar('kasa', str(yol))
    soyle('Hazır: ' + ('Avenox Beyin kasası; görevler beyin.py ile yazılır.' if (yol / 'beyin.py').is_file()
                       else 'düz klasör; notları Yanıtay kendisi yazar.'))


def adres(kayit, args):
    if args.sil:
        soyle(f'{kayit.adres_sil(args.kisi)} adres ve temas kayıtları silindi.')
    elif args.adres:
        kayit.adres_ekle(args.kisi, args.adres)
        soyle('Adres eklendi.')
    else:
        raise Hata('Adresi yaz (mailto:ad@ornek.com ya da tel:+90...) ya da --sil ver.')


def temas(kayit, args):
    try:
        metin = sys.stdin.read() if args.dosya == '-' else Path(args.dosya).read_text(encoding='utf-8')
        olay = json.loads(metin)
    except (OSError, ValueError):
        raise Hata('Temas dosyası okunamadı; tek bir JSON nesnesi olmalı.') from None
    soyle({'yeni': 'Temas yazıldı.', 'tekrar': 'Yazılmadı: bu olay daha önce geldi.',
           'yabanci': 'Yazılmadı: adres tanınmıyor. Önce: yanitay adres <kişi> <adres>'}[kayit.temas(olay)])


def posta(kayit, args):
    from . import mail
    sayim = mail.calistir(kayit, args.sunucu, args.port, args.kullanici, args.parola_dosyasi, args.dene)
    soyle(f"{sayim['mesaj']} başlık okundu, " + ortak.temas_ozeti(sayim['yeni'], sayim['yabanci'], args.dene))


def whatsapp(kayit, args):
    from . import whatsapp as alici
    alici.calistir(args.dinle, args.port, args.meta_secret_dosyasi, args.meta_verify_dosyasi,
                   args.openwa_secret_dosyasi, args.dene)


def secenekler():
    ana = argparse.ArgumentParser(prog='yanitay', description='Kimden cevap bekliyorum, kime dönmeliyim? '
                                  'Komutsuz çalışınca listeyi yazar.',
                                  epilog='Ajanlar için: yanitay <komut> --girdi <dosya.json>')
    ana.add_argument('--version', action='version', version=__version__)
    ana.add_argument('--json', action='store_true', help='listeyi JSON olarak yaz')
    ana.set_defaults(calis=yaz_listeyi)
    alt = ana.add_subparsers(metavar='komut')

    def komut(ad, calis, yardim, isim=None):
        parca = alt.add_parser(ad, help=yardim, description=yardim)
        parca.set_defaults(calis=calis)
        if isim:
            parca.add_argument('isim', metavar='iş', type=dolu, help=isim)
        return parca

    komut('kur', kur, 'not klasörünü göster (Beyin kasası ya da düz klasör)').add_argument(
        'klasor', metavar='klasör', type=gecerli)
    for ad, yardim in (('ekle', 'yeni iş ekle; sıra sende başlar'), ('soz', 'verdiğin sözü tarihiyle ekle')):
        p = komut(ad, None, yardim, 'işin adı')
        p.add_argument('--kisi', required=True, type=dolu, help='karşındaki kişi')
        p.add_argument('--tarih', type=tarih, required=ad == 'soz', help='son gün, örneğin 2027-01-15')
        p.add_argument('--adim', type=dolu, help='sonraki adım')
        if ad == 'ekle':
            p.add_argument('--bekliyorum', action='store_true', help='sıra onda başlasın')
            p.add_argument('--beri', type=tarih, help='sıra hangi günden beri böyle')
            p.set_defaults(calis=lambda kayit, args: ekle(kayit, args, onda=args.bekliyorum))
        else:
            p.set_defaults(calis=lambda kayit, args: ekle(kayit, args, soz=True))
    hangi = 'kimliği ya da adından bir parça'
    komut('geldi', lambda k, a: cevir(k, a, 'sende'), 'cevap geldi, sıra sende', hangi)
    komut('bekliyorum', lambda k, a: cevir(k, a, 'onda'), 'cevap bekliyorsun, sıra onda', hangi).add_argument(
        '--beri', type=tarih, help='hangi günden beri')
    komut('kapat', kapat, 'iş bitti', hangi).add_argument('--iptal', action='store_true', help='bitmedi, vazgeçildi')
    komut('hatirlat', hatirlat, 'ajan için hatırlatma bağlamı (JSON)', hangi).add_argument(
        '--json', action='store_true', help='çıktı zaten JSON; uyum için')
    komut('sayfa', yaz_sayfayi, 'listeyi yerel HTML sayfası yap').add_argument('--cikti', type=gecerli, help='yazılacak dosya')
    p = komut('adres', adres, 'kişinin mail adresini ya da telefonunu tanıt')
    p.add_argument('kisi', type=dolu)
    p.add_argument('adres', nargs='?', type=gecerli)
    p.add_argument('--sil', action='store_true', help='kişinin adreslerini ve temas kayıtlarını sil')
    komut('temas', temas, 'tek temas olayı yaz (JSON)').add_argument('--dosya', default='-', help='yoksa standart girdi')
    p = komut('mail', posta, 'IMAP başlıklarından temasları al')
    p.add_argument('--sunucu', required=True)
    p.add_argument('--port', type=port, default=993)
    p.add_argument('--kullanici', required=True, help='posta adresin')
    p.add_argument('--parola-dosyasi', help='yoksa YANITAY_PAROLA')
    p.add_argument('--dene', action='store_true', help='hiçbir şey yazmaz, yalnız sayar')
    p = komut('whatsapp', whatsapp, 'WhatsApp webhook alıcısını başlat')
    p.add_argument('--dinle', default='127.0.0.1')
    p.add_argument('--port', type=port, default=8485)
    p.add_argument('--meta-secret-dosyasi', help='yoksa YANITAY_META_SECRET')
    p.add_argument('--meta-verify-dosyasi', help='yoksa YANITAY_META_VERIFY')
    p.add_argument('--openwa-secret-dosyasi', help='yoksa YANITAY_OPENWA_SECRET')
    p.add_argument('--dene', action='store_true', help='hiçbir şey yazmaz, yalnız sayar')
    return ana


def main(argv=None):
    for akis in (sys.stdout, sys.stderr):  # Windows konsolu ı, ş, ğ yazarken durmasın
        if hasattr(akis, 'reconfigure'):
            akis.reconfigure(encoding='utf-8', errors='replace')
    try:
        args = secenekler().parse_args(girdiyi_ac(sys.argv[1:] if argv is None else argv))
        with Kayit() as kayit:
            args.calis(kayit, args)
    except Hata as exc:
        soyle(f'yanitay: {exc}', sys.stderr)
        return 1
    except (OSError, sqlite3.Error) as exc:  # iletisi dosya yolu taşıyabilir
        print(f'yanitay: dosyaya erişilemedi ({type(exc).__name__}). Not klasörünün ve veri klasörünün iznini denetle.',
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
