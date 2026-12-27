"""Görev notlarının durduğu yer: Avenox Beyin kasası (yalnız beyin.py komutlarıyla) ya da düz klasör."""
from datetime import date
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile

from . import Hata, notlar

PARCA = 50  # tek `context` sorgusunda aranan görev sayısı


def ac(yol):
    return Beyin(yol) if (Path(yol) / 'beyin.py').is_file() else Klasor(yol)


def yeni_kimlik(is_adi):
    taban = re.sub(r'[^a-z0-9]+', '-', notlar.sade(is_adi)).strip('-')[:40].strip('-')
    return f'{taban or "is"}-{secrets.token_hex(2)}'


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
                'query': ' '.join(f"{a['title']} {notlar.kisi(a) or ''}" for a in parca),
                'limit': 100000, 'budget_chars': 10 ** 8})
            kaynaklar = {a['kaynak'] for a in parca}
            for kayit in veri.get('records', []):
                if kayit.get('source') in kaynaklar:
                    bulunan[kayit['source']] = kayit
        return bulunan

    def oku(self):
        gorevler, bozuk = notlar.tara(self.yol)
        adaylar = [g for g in gorevler if notlar.kimde(g)]
        bulunan = self._onayla(adaylar)
        eksik = [a for a in adaylar if a['kaynak'] not in bulunan]
        if eksik and bulunan:  # kalabalık sorguda geride kalmış olabilir
            bulunan.update(self._onayla(eksik))
        acik = [{**a, **bulunan[a['kaynak']]} for a in adaylar if a['kaynak'] in bulunan]
        return acik, [g['id'] for g in gorevler if not notlar.kimde(g)], bozuk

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
        gorevler, bozuk = notlar.tara(self.yol)
        kimlikler = [g['id'] for g in gorevler]
        tekil = [g for g in gorevler if kimlikler.count(g['id']) == 1]
        bozuk += len(gorevler) - len(tekil)
        return [g for g in tekil if notlar.kimde(g)], [g['id'] for g in tekil if not notlar.kimde(g)], bozuk

    def ekle(self, alanlar):
        kimlik, bugun = yeni_kimlik(alanlar['title']), date.today().isoformat()
        baslik = {'id': kimlik, **alanlar, 'kind': 'task', 'owner': 'ben', 'revision': 1,
                  'created_at': bugun, 'updated_at': bugun}
        with open(self.yol / f'{kimlik}.md', 'x', encoding='utf-8', newline='\n') as akis:
            akis.write(f"---\n{json.dumps(baslik, ensure_ascii=False, indent=2)}\n---\n# {alanlar['title']}\n")
        return kimlik, None

    def durum_yaz(self, gorev, durum):
        yol = self.yol / gorev['kaynak']
        metin = yol.read_bytes().decode('utf-8')
        baslik, govde = notlar.ayir(metin)
        alanlar = notlar.baslik_oku(baslik)
        if notlar.kimde(alanlar) != notlar.kimde(gorev):
            raise Hata('Görev bu arada değişmiş; hiçbir şey yazılmadı. Komutu yeniden çalıştır.')
        bugun = date.today().isoformat()
        if baslik.lstrip().startswith('{'):
            alanlar.pop('durum', None)
            alanlar.update(status=durum, updated_at=bugun)
            if isinstance(alanlar.get('revision'), int):
                alanlar['revision'] += 1
            if durum == 'done':
                alanlar['completed_at'] = bugun
            yeni = json.dumps(alanlar, ensure_ascii=False, indent=2) + '\n'
        else:  # elle yazılmış başlık: yalnız durum ve tarih satırı değişir
            yeni = re.sub(r'^(status|durum)([ \t]*:).*?((?:\s#.*)?\r?)$', rf'\1\2 {durum}\3', baslik, flags=re.M)
            yeni = re.sub(r'^(updated_at|updated)([ \t]*:).*?(\r?)$', rf'\1\2 {bugun}\3', yeni, flags=re.M)
        gecici = tempfile.NamedTemporaryFile('wb', dir=yol.parent, prefix='.yanitay-', delete=False)
        try:
            with gecici:
                gecici.write(f'---\n{yeni}---\n{govde}'.encode())
            os.chmod(gecici.name, yol.stat().st_mode & 0o777)
            os.replace(gecici.name, yol)
        except OSError:
            os.unlink(gecici.name)
            raise

    def donem(self, gorev):
        return None, gorev.get('updated_at') or gorev.get('updated'), True
