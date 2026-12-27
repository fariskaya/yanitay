"""mail.py ve whatsapp.py'nin ortak parçası."""
import os
from pathlib import Path
import stat

from . import Hata


def olay(ref, yon, an, kimlik):
    """Temas olayı. `an` saat dilimli datetime."""
    return {'contact_ref': ref, 'yon': yon, 'zaman': an.isoformat(timespec='seconds'), 'event_id': kimlik[:200]}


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
