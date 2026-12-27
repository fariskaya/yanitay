"""Markdown not başlığını okur: MARKDOWN.md sözleşmesinin görev için gereken kısmı."""
import json
import os
from pathlib import Path
import re
import unicodedata

from . import Hata

EN_BUYUK = 16 << 20
ATLANAN_KLASOR = {'node_modules', '__pycache__', 'receipts'}
ATLANAN_DOSYA = {'agents.md', 'claude.md', 'gemini.md', 'skill.md', 'config.md', 'settings.md', 'setup.md', 'install.md'}
GIZLI_KLASOR = re.compile(r'(kasa|sifre|parola|kimli[kg]|finans|finansal|musteri|vergi|fatura|maas|ozel|gizli|private|secret'
                          r'|password|credential)(l[ae]r)?(s|i|si|m|n|im|in|imiz|iniz|miz|niz)?')
CAKISMA_KOPYASI = re.compile(r'conflicted copy|cakisan kopya|cakisma kopyasi|sync-conflict-\d{8}|_conflict-\d{8}')
GIZLI_ETIKET = {'private', 'gizli', 'ozel'}


def sade(metin):
    """Karşılaştırma biçimi: küçük harf, aksansız, tek boşluklu ('ÖZEL' ve 'özel' aynı)."""
    metin = unicodedata.normalize('NFKD', str(metin)).replace('ı', 'i').lower()
    return ' '.join(''.join(h for h in unicodedata.normalize('NFKD', metin) if not unicodedata.combining(h)).split())


def _tekil(ciftler):
    sonuc = dict(ciftler)
    if len(sonuc) != len(ciftler):
        raise ValueError('iki kez yazılan alan')
    return sonuc


def _deger(metin):
    metin = metin.strip()
    if metin[:1] in ('"', "'"):
        parca = re.fullmatch(r'''("(?:\\.|[^"\\])*"|'(?:''|[^'])*')\s*(?:#.*)?''', metin)
        if not parca:
            raise ValueError('kapanmayan tırnak')
        ic = parca[1]
        return json.loads(ic) if ic[0] == '"' else ic[1:-1].replace("''", "'")
    metin = re.sub(r'\s+#\s.*$', '', metin)
    if metin.startswith('[') and not metin.startswith('[['):
        if not metin.endswith(']'):
            raise ValueError('kapanmayan liste')
        return [_deger(p) for p in re.findall(r'''\s*"(?:\\.|[^"\\])*"|\s*'[^']*'|[^,]+''', metin[1:-1]) if p.strip()]
    if metin.startswith('{') and not metin.startswith('{{'):
        raise ValueError('iç içe yapı')
    if re.fullmatch(r'\d{1,18}', metin):
        return int(metin)
    return {'': None, 'null': None, '~': None, 'true': True, 'false': False}.get(metin.lower(), metin)


def _yaml(satirlar):
    sonuc, sira = {}, 0
    while sira < len(satirlar):
        satir = satirlar[sira]
        sira += 1
        if not satir.strip() or satir.startswith('#'):
            continue
        parca = re.fullmatch(r'''("[^"]+"|'[^']+'|[^\s:#-][^:]*?)\s*:(?:\s+(.*))?''', satir)
        if not parca:
            raise ValueError('okunamayan satır')
        ad, deger = parca[1].strip('"\''), (parca[2] or '').strip()
        if ad in sonuc:
            raise ValueError('iki kez yazılan alan')
        blok = []
        while sira < len(satirlar) and (not satirlar[sira].strip() or re.match(r'\s|- |-$', satirlar[sira])):
            blok.append(satirlar[sira])
            sira += 1
        dolu = [s.strip() for s in blok if s.strip() and not s.strip().startswith('#')]
        if re.fullmatch(r'[|>][+-]?', deger):
            sonuc[ad] = '\n'.join(s.strip() for s in blok).strip()
        elif not dolu:
            sonuc[ad] = _deger(deger)
        elif deger:
            raise ValueError('alt satıra taşan değer')
        elif all(s.startswith('-') for s in dolu):
            sonuc[ad] = [_deger(s[1:]) for s in dolu]
        elif len({len(s) - len(s.lstrip()) for s in blok if s.strip() and not s.strip().startswith('#')}) == 1:
            sonuc[ad] = _tekil([(k.strip().strip('"\''), _deger(v)) for k, _, v in (s.partition(':') for s in dolu)])
        else:
            raise ValueError('derin yapı')
    return sonuc


def ayir(metin):
    """(başlık metni, gövde); başlık yoksa ('', metin)."""
    parca = re.match(r'\ufeff?---[ \t]*\r?\n(.*?)^---[ \t]*(?:\r?\n|\Z)', metin, re.S | re.M)
    return (parca[1], metin[parca.end():]) if parca else ('', metin)


def baslik_oku(baslik):
    """Başlığın alanları. Okunamıyorsa ValueError: not kısmen alınmaz."""
    if baslik.lstrip().startswith('{'):
        alanlar = json.loads(baslik, object_pairs_hook=_tekil)
        if not isinstance(alanlar, dict):
            raise ValueError('başlık nesne değil')
        return alanlar
    return _yaml(baslik.splitlines())


def gizli(alanlar):
    """Özel, güvenilmeyen ya da görünürlüğü anlaşılmayan not. Kuşkuda gizli sayılır."""
    for ad, deger in alanlar.items():
        ad = sade(ad)
        if ad == 'visibility' and sade(deger) not in ('public', 'internal'):
            return True
        if ad == 'trust' and deger is not None and sade(deger) != 'trusted':
            return True
        if ad in GIZLI_ETIKET and sade(deger) not in ('none', 'false', 'hayir', '0', ''):
            return True
        if ad in ('tag', 'tags', 'etiket', 'etiketler'):
            for oge in deger if isinstance(deger, list) else [deger]:
                oge = sade(oge)
                for etiket in oge.split() if '#' in oge else oge.split(','):
                    if etiket.strip().lstrip('#').split('/')[0] in GIZLI_ETIKET:
                        return True
    return False


def durum(alanlar):
    deger = alanlar.get('status') or alanlar.get('durum') or ''
    if isinstance(deger, list):
        deger = deger[0] if len(deger) == 1 else ''
    return (re.findall(r'\w+', sade(deger)) or [''])[0]


def kisi(alanlar):
    olgular = alanlar.get('facts')
    for ad, deger in (olgular.items() if isinstance(olgular, dict) else ()):
        if sade(ad) == 'kisi' and isinstance(deger, (str, int)) and str(deger).strip():
            return ' '.join(str(deger).split())
    return None


def kimde(alanlar):
    """'onda' (cevap bekliyorum), 'sende' (ben döneceğim) ya da None (listede yeri yok)."""
    kelime = durum(alanlar)
    if kelime in ('waiting', 'bekliyor', 'beklemede'):
        return 'onda'
    return 'sende' if kelime in ('active', 'aktif') and kisi(alanlar) else None


def hedef(deger):
    """`supersedes` değerinin ya da not yolunun karşılaştırılan biçimi."""
    return re.sub(r'^(\.{1,2}/)+|\.md$', '', sade(deger).strip('[]').split('|')[0])


def tara(kok):
    """(görevler, okunamayan sayısı, `supersedes` hedefleri). Göreve 'kaynak' (kasa içi yol) eklenir."""
    kok, gorevler, bozuk, yerine = Path(kok), [], 0, set()
    if not kok.is_dir():
        raise Hata('Not klasörü bulunamadı. Yeniden göster: yanitay kur <klasör>')
    for klasor, altlar, dosyalar in os.walk(kok):
        if Path(klasor) != kok and ('.git' in altlar or '.git' in dosyalar):
            altlar.clear()
            continue
        altlar[:] = [a for a in altlar if not a.startswith('.') and a.lower() not in ATLANAN_KLASOR
                     and not any(GIZLI_KLASOR.fullmatch(k) for k in re.findall(r'[^\W\d_]+', sade(a)))]
        for ad in sorted(dosyalar):
            kucuk, yol = sade(ad), Path(klasor, ad)
            if ad.startswith('.') or not kucuk.endswith('.md') or kucuk in ATLANAN_DOSYA or kucuk.startswith('setup-') \
                    or CAKISMA_KOPYASI.search(kucuk) or yol.is_symlink():
                continue
            baslik = ''
            try:
                if yol.stat().st_size > EN_BUYUK:
                    continue
                baslik, govde = ayir(yol.read_bytes().decode('utf-8'))
                if 'task' not in baslik and 'supersedes' not in baslik:
                    continue
                alanlar = baslik_oku(baslik)
                json.dumps(alanlar, ensure_ascii=False).encode()  # yarım emoji gibi yazılamayan metin
                surum = alanlar.get('revision', 1)
                if sade(alanlar.get('kind')) == 'task' and not (type(surum) is int and 0 < surum < 2 ** 53):
                    raise ValueError('geçersiz revision')
            except (OSError, ValueError, RecursionError):
                bozuk += 1 if 'task' in baslik else 0
                continue
            if sade(alanlar.get('trust')) != 'untrusted':
                hedefler = alanlar.get('supersedes') or []
                yerine.update(hedef(h) for h in (hedefler if isinstance(hedefler, list) else [hedefler]))
            if sade(alanlar.get('kind')) != 'task' or alanlar.get('generated') is True or gizli(alanlar):
                continue
            ilk = re.search(r'^#\s+(.+)$', govde, re.M)
            alanlar['title'] = str(alanlar.get('title') or (ilk[1] if ilk else yol.stem))
            alanlar['kaynak'] = yol.relative_to(kok).as_posix()
            alanlar['id'] = str(alanlar.get('id') or alanlar['kaynak'])
            gorevler.append(alanlar)
    return gorevler, bozuk, yerine
