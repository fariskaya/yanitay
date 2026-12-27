"""Listeyi tek dosyalık yerel HTML'e döker: betik yok, dış istek yok."""
from datetime import datetime
from html import escape

from .kayit import simdi
from .liste import eksikler, sure, temas_notu, vade
from .ortak import temiz

IZ = '<meta name="generator" content="yanitay">'  # yalnız bu izi taşıyan dosyanın üstüne yazılır
BASI = """<!doctype html>
<html lang="tr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Yanıtay</title>
""" + IZ + """
<style>
:root{color-scheme:light dark;--zemin:#f6f5f1;--kart:#fff;--yazi:#1f2421;--soluk:#5d655f;--cizgi:#dedcd3;--vurgu:#0b6b50;--uyari:#a23a12}
@media(prefers-color-scheme:dark){:root{--zemin:#151816;--kart:#1f2320;--yazi:#eceee9;--soluk:#a4ada6;--cizgi:#363c38;--vurgu:#6fd0ae;--uyari:#ff9d73}}
*{box-sizing:border-box}
body{margin:0;background:var(--zemin);color:var(--yazi);font:16px/1.5 system-ui,sans-serif}
main{max-width:62rem;margin:auto;padding:1.5rem 1rem 3rem}
h1{font-size:1.5rem;margin:0}h2{font-size:1.1rem;margin:0 0 .75rem}
header p,.bos,.alt{color:var(--soluk);margin:.15rem 0 0;font-size:.9rem}
.iki{display:grid;gap:2rem;margin-top:1.5rem}
@media(min-width:48rem){.iki{grid-template-columns:1fr 1fr}}
section{min-width:0}ul{list-style:none;margin:0;padding:0;display:grid;gap:.6rem}
li{background:var(--kart);border:1px solid var(--cizgi);border-radius:.6rem;padding:.75rem .9rem;overflow-wrap:anywhere;min-width:0}
.kisi{font-weight:650}.is{margin:.1rem 0}
.etiket{display:inline-block;font-size:.82rem;font-weight:600;margin:.35rem .8rem 0 0;color:var(--vurgu)}
.uyari{color:var(--uyari)}
</style></head><body><main>
"""


def _kart(s):
    etiketler = [(vade(s), s['kalan_gun'] is not None and s['kalan_gun'] < 0), (temas_notu(s), False),
                 ('gecikti' if s['gecikti'] else None, True)]
    return ('<li><div class="kisi">%s</div><div class="is">%s</div><div class="alt">%s</div>%s%s</li>' % (
        escape(temiz(s['kisi'] or 'Kişi yazılmamış')), escape(temiz(s['is'])), escape(sure(s)),
        f'<div class="alt">Sonraki adım: {escape(temiz(s["sonraki_adim"]))}</div>' if s['sonraki_adim'] else '',
        ''.join(f'<span class="etiket{" uyari" if kotu else ""}">{escape(ad)}</span>' for ad, kotu in etiketler if ad)))


def html(liste):
    bolumler = ''
    for kimde, baslik, bos in (('sende', 'Sıra sende', 'Kimseye dönmen gerekmiyor.'),
                               ('onda', 'Sıra onda', 'Kimseden cevap beklemiyorsun.')):
        kartlar = ''.join(map(_kart, liste[kimde]))
        bolumler += f'<section><h2>{baslik} ({len(liste[kimde])})</h2>' + \
                    (f'<ul>{kartlar}</ul>' if kartlar else f'<p class="bos">{bos}</p>') + '</section>'
    an = datetime.fromtimestamp(simdi()).strftime('%d.%m.%Y %H:%M')
    eksik = ''.join(f'<p>{escape(satir)}</p>' for satir in eksikler(liste))
    return f'{BASI}<header><h1>Yanıtay</h1><p>{an} itibarıyla. Yenilemek için: yanitay sayfa</p>{eksik}</header>' \
           f'<div class="iki">{bolumler}</div></main></body></html>\n'
