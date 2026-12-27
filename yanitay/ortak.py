"""Birkaç modülün paylaştığı küçük parçalar: çıktı, güvenli dosya yazma, sır okuma."""
import os
from pathlib import Path
import stat
import tempfile
import unicodedata

from . import Hata


def temiz(metin):
    """Tek satır, denetim ve yön karakterleri süzülmüş."""
    return ' '.join(''.join(' ' if unicodedata.category(h) == 'Cc' else h for h in str(metin)
                            if unicodedata.category(h) != 'Cf').split())


def dosya_yaz(yol, veri, izin=0o600):
    """Önce yanına geçici dosya yazar, sonra yerine koyar: yarıda kalırsa eskisi durur."""
    gecici = tempfile.NamedTemporaryFile('wb', dir=yol.parent, prefix='.yanitay-', delete=False)
    try:
        with gecici:
            gecici.write(veri)
        os.chmod(gecici.name, izin)
        os.replace(gecici.name, yol)
    except OSError:
        os.unlink(gecici.name)
        raise


def olay(ref, yon, an, kimlik):
    """Temas olayı. `an` saat dilimli datetime."""
    return {'contact_ref': ref, 'yon': yon, 'zaman': an.isoformat(timespec='seconds'), 'event_id': kimlik[:200]}


def temas_ozeti(yeni, yabanci, dene):
    return f"{yeni} temas {'yazılacak' if dene else 'yazıldı'}, {yabanci} temasın adresi tanınmıyor" + \
        ('. Hiçbir şey yazılmadı.' if dene else '.')


def gizli_deger(ortam, dosya):
    """Sır: verildiyse yalnız sahibinin okuyabildiği dosyadan, yoksa ortam değişkeninden. Yoksa ''."""
    if not dosya:
        return os.environ.get(ortam, '').strip()
    try:
        with open(Path(dosya).expanduser(), 'rb') as akis:
            bilgi = os.fstat(akis.fileno())
            # Windows'ta bu bitler anlamsızdır; orada kullanıcı klasörünün izinleri geçerli.
            if os.name != 'nt' and (bilgi.st_uid != os.geteuid() or stat.S_IMODE(bilgi.st_mode) & 0o077):
                raise Hata('Sır dosyasını başka hesaplar da okuyabiliyor. Önce şunu çalıştır: chmod 600 <dosya>')
            return akis.read(4096).decode('utf-8-sig').strip()
    except (OSError, UnicodeDecodeError):
        raise Hata('Sır dosyası okunamadı. Yolu ve izinleri denetle.') from None
