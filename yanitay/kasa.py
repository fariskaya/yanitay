"""Görev notlarının durduğu yer: Avenox Beyin kasası (yalnız beyin.py komutlarıyla) ya da düz klasör."""
from datetime import date
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys

from . import Hata, notlar, ortak

PARCA = 50  # tek `context` sorgusunda aranan görev sayısı


def ac(yol):
    return Beyin(yol) if (Path(yol) / 'beyin.py').is_file() else Klasor(yol)


def yeni_kimlik(is_adi):
    taban = re.sub(r'[^a-z0-9]+', '-', notlar.sade(is_adi)).strip('-')[:40].strip('-')
    return f'{taban or "is"}-{secrets.token_hex(2)}'


def _json_degistir(baslik, yeni):
    """JSON başlığın yalnız verilen en üst alanlarını değiştirir; olmayan alanı durumun ardına ekler."""
    coz, bosluk = json.JSONDecoder().raw_decode, re.compile(r'\s*')
    sira, yerler = baslik.index('{') + 1, {}
    while True:
        bas = bosluk.match(baslik, sira).end()
        if baslik[bas] == '}':
            break
        ad, son = coz(baslik, bas)
        deger = bosluk.match(baslik, bosluk.match(baslik, son).end() + 1).end()
        _, bitis = coz(baslik, deger)
        yerler[ad] = (baslik[sira:bas], deger, bitis)
        sira = bosluk.match(baslik, bitis).end()
        sira += baslik[sira] == ','
    durum_adi = next(iter(yeni))
    ek = ''.join(f',{yerler[durum_adi][0]}{json.dumps(ad)}: {json.dumps(deger)}' for ad, deger in yeni.items() if ad not in yerler)
    for ad in sorted(yerler.keys() & yeni.keys(), key=lambda ad: -yerler[ad][1]):
        _, bas, bitis = yerler[ad]
        baslik = baslik[:bas] + json.dumps(yeni[ad]) + (ek if ad == durum_adi else '') + baslik[bitis:]
    return baslik


def _yaml_degistir(baslik, yeni):
    """Elle yazılmış başlığın yalnız verilen alanlarını değiştirir; alt satıra taşan eski değeri kaldırır."""
    sonuc, atla = [], False
    for satir in baslik.splitlines(keepends=True):
        parca = re.match(r"""("[^"]+"|'[^']+'|[^\s:#-][^:]*?)\s*:""", satir)
        if parca:
            ad = parca[1].strip('"\'')
            atla = ad in yeni
            if atla:
                govde = satir.rstrip('\r\n')
                aciklama = re.search(r'\s+#\s.*$', govde[parca.end():])
                satir = f"{parca[0]} {yeni[ad]}{aciklama[0] if aciklama else ''}{satir[len(govde):]}"
        elif atla and satir.strip() and not satir.strip().startswith('#'):
            continue
        sonuc.append(satir)
    return ''.join(sonuc)


class Beyin:
    def __init__(self, yol):
        self.yol = Path(yol)

    def _komut(self, *secenek, istek=None):
        try:
            sonuc = subprocess.run([sys.executable, str(self.yol / 'beyin.py'), *secenek], cwd=self.yol, timeout=120,
                                   input=None if istek is None else json.dumps(istek).encode(), capture_output=True)
            veri = json.loads(sonuc.stdout or sonuc.stderr)
        except (OSError, subprocess.TimeoutExpired, ValueError):
            sonuc = veri = None
        if sonuc is None or sonuc.returncode or isinstance(veri, dict) and 'error' in veri:
            if isinstance(veri, dict) and veri.get('error') == 'RevisionConflict':
                raise Hata('Görev bu arada değişmiş; hiçbir şey yazılmadı. Komutu yeniden çalıştır.')
            raise Hata(f'Beyin `{secenek[0]}` komutunu tamamlamadı. Kasada `python3 beyin.py doctor --human` çalıştır; '
                       'sıkı tamamlamalı görev kanıtsız kapanmaz, onu Beyin ile kapat.')
        return veri

    def _onayla(self, adaylar):
        """Beyin'in bağlamda gösterdiği adaylar, güncel `id` ve `revision` ile."""
        bulunan = {}
        for bas in range(0, len(adaylar), PARCA):
            parca = adaylar[bas:bas + PARCA]
            veri = self._komut('context', '--file', '-', istek={
                'query': ' '.join(f"{a['title']} {notlar.kisi(a) or ''} {Path(a['kaynak']).stem}" for a in parca),
                'limit': 100000, 'budget_chars': 10 ** 8})
            kaynaklar = {a['kaynak'] for a in parca}
            for kayit in veri.get('records', []):
                if kayit.get('source') in kaynaklar:
                    bulunan[kayit['source']] = kayit
        return bulunan

    def _kimlikle(self, gorev):
        """Aramanın bulamadığı görevi kimliğiyle sorar. `history` özel ve güvenilmeyen notta boş döner."""
        try:
            gecmis = self._komut('history', gorev['id']) if gorev['id'] != gorev['kaynak'] else []
        except Hata:
            return None
        kayit = gecmis[-1].get('record') if gecmis and gecmis[-1].get('event_type') != 'delete' else None
        return kayit if isinstance(kayit, dict) and kayit.get('source') == gorev['kaynak'] else None

    def _haric_mi(self):
        """Kullanıcının indeks dışı bıraktığı klasördeki notu tanıyan işlev."""
        haric = self._komut('preferences').get('index_exclusions') or {}
        her_yerde, kokte = ({notlar.sade(k) for k in haric.get(ad) or []} for ad in ('excluded_dirs', 'root_excluded_dirs'))

        def bak(gorev):
            klasorler = [notlar.sade(k) for k in gorev['kaynak'].split('/')[:-1]]
            return bool(her_yerde & set(klasorler) or kokte & set(klasorler[:1]))
        return bak

    def oku(self):
        """(açık görevler, kapalı kimlikler, okunamayan sayısı, Beyin'in doğrulamadığı görev sayısı)"""
        gorevler, bozuk, yerine = notlar.tara(self.yol)
        adaylar = [g for g in gorevler if notlar.kimde(g)]
        bulunan = self._onayla(adaylar)
        eksik = [a for a in adaylar if a['kaynak'] not in bulunan
                 and not yerine & {notlar.hedef(a['id']), notlar.hedef(a['kaynak'])}]
        if eksik:
            haric = self._haric_mi()
            eksik = [a for a in eksik if not haric(a)]
        for gorev in eksik:
            # Yalnız dosya adıyla yazılmış `supersedes` belirsizdir: kararı Beyin'in araması verir.
            yol = '/' + notlar.hedef(gorev['kaynak'])
            kayit = None if any(yol.endswith('/' + h) for h in yerine) else self._kimlikle(gorev)
            if kayit:
                bulunan[gorev['kaynak']] = kayit
        acik = [{**a, **bulunan[a['kaynak']]} for a in adaylar if a['kaynak'] in bulunan]
        return acik, [g['id'] for g in gorevler if not notlar.kimde(g)], bozuk, \
            sum(a['kaynak'] not in bulunan for a in eksik)

    def ekle(self, alanlar):
        kimlik = yeni_kimlik(alanlar['title'])
        kayit = self._komut('task-create', '--file', '-', istek={
            'source': f'tasks/{kimlik}.md', 'text': f"# {alanlar['title']}\n",
            'metadata': {'id': kimlik, 'owner': 'ben', **alanlar}})
        return kayit['id'], kayit['revision']

    def durum_yaz(self, gorev, durum):
        return self._komut('task-update', '--file', '-', istek={
            'id': gorev['id'], 'expected_revision': gorev['revision'], 'changes': {'status': durum}})['revision']

    def donem(self, gorev):
        """Şimdiki durumun başladığı (sürüm, gün, kesin mi). Geçmişin başı silinmişse kesin değildir."""
        if gorev['revision'] == 1:
            return 1, gorev.get('updated_at'), True
        try:
            gecmis = self._komut('history', gorev['id'])
        except Hata:  # tek görevin geçmişi okunamadı diye liste durmasın
            gecmis = []
        gecmis = [olay['record'] for olay in gecmis if isinstance(olay.get('record'), dict)]
        simdiki, bas = notlar.kimde(gorev), len(gecmis)
        while bas and notlar.kimde(gecmis[bas - 1]) == simdiki:
            bas -= 1
        if bas == len(gecmis):
            return None, gorev.get('updated_at'), False
        ilk = gecmis[bas]
        return ilk['revision'], ilk.get('updated_at'), bas > 0 or ilk['revision'] == 1


class Klasor:
    """Aynı not biçimi, Beyin'siz. Yeni not klasörün köküne yazılır."""

    def __init__(self, yol):
        self.yol = Path(yol)

    def oku(self):
        gorevler, bozuk, _ = notlar.tara(self.yol)
        kimlikler = [g['id'] for g in gorevler]
        tekil = [g for g in gorevler if kimlikler.count(g['id']) == 1]
        bozuk += len(gorevler) - len(tekil)
        return [g for g in tekil if notlar.kimde(g)], [g['id'] for g in tekil if not notlar.kimde(g)], bozuk, 0

    def ekle(self, alanlar):
        kimlik, bugun = yeni_kimlik(alanlar['title']), date.today().isoformat()
        baslik = {'id': kimlik, **alanlar, 'kind': 'task', 'owner': 'ben', 'revision': 1,
                  'created_at': bugun, 'updated_at': bugun}
        metin = f"---\n{json.dumps(baslik, ensure_ascii=False, indent=2)}\n---\n# {alanlar['title']}\n".encode()
        with open(self.yol / f'{kimlik}.md', 'xb') as akis:
            akis.write(metin)
        return kimlik, None

    def durum_yaz(self, gorev, durum):
        yol = self.yol / gorev['kaynak']
        ham = yol.read_bytes()
        metin = ham.decode('utf-8')
        baslik, govde = notlar.ayir(metin)
        alanlar = notlar.baslik_oku(baslik)
        if notlar.kimde(alanlar) != notlar.kimde(gorev):
            raise Hata('Görev bu arada değişmiş; hiçbir şey yazılmadı. Komutu yeniden çalıştır.')
        bugun, json_mu = date.today().isoformat(), baslik.lstrip().startswith('{')
        yeni = {'status' if alanlar.get('status') else 'durum': durum}
        yeni.update({ad: bugun for ad in ('updated_at', 'updated') if ad in alanlar})
        if 'revision' in alanlar:
            yeni['revision'] = alanlar['revision'] + 1
        if durum == 'done' and (json_mu or 'completed_at' in alanlar):
            yeni['completed_at'] = bugun
        bas = metin.index('\n') + 1
        sonuc = metin[:bas] + (_json_degistir if json_mu else _yaml_degistir)(baslik, yeni) + metin[bas + len(baslik):]
        try:  # yazmadan önce geri oku: yalnız istenen alanlar değişmiş olmalı
            yeni_baslik, yeni_govde = notlar.ayir(sonuc)
            dogru = notlar.baslik_oku(yeni_baslik) == {**alanlar, **yeni} and yeni_govde == govde
        except ValueError:
            dogru = False
        if not dogru:
            raise Hata(f'Bu notun başlığı güvenle değiştirilemedi; hiçbir şey yazılmadı. Notu aç, durumu `status: {durum}` yap.')
        if yol.read_bytes() != ham:
            raise Hata('Görev bu arada değişmiş; hiçbir şey yazılmadı. Komutu yeniden çalıştır.')
        ortak.dosya_yaz(yol, sonuc.encode(), yol.stat().st_mode & 0o777)

    def donem(self, gorev):
        return None, gorev.get('updated_at') or gorev.get('updated'), True
