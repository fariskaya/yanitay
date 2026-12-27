"""WhatsApp: yerel webhook alıcısı (Meta Cloud API, OpenWA); tanınan numarayla teması yerel kayda yazar.

Metin, ad ve dosya alanları okunmaz, hiçbir yere yazılmaz. Günlükte adres ya da numara yoktur.

Biçim kaynakları (yalnız buralarda geçen alanlar kullanılır):
  Meta imzası ve doğrulama isteği:
    https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/create-webhook-endpoint
  Meta gelen mesaj, grup (group_id), telefondan giden (smb_message_echoes):
    .../whatsapp/webhooks/reference/messages/text  .../reference/messages/group  .../reference/smb_message_echoes
  OpenWA (commit 78c0b4b) imza başlığı, zarf ve mesaj alanları:
    https://github.com/rmyndharis/OpenWA/blob/main/src/modules/webhook/utils/deliver-once.ts
    https://github.com/rmyndharis/OpenWA/blob/main/src/modules/webhook/webhook-delivery.service.ts  (WebhookPayload)
    https://github.com/rmyndharis/OpenWA/blob/main/src/engine/interfaces/whatsapp-engine.interface.ts  (IncomingMessage)
"""
from datetime import datetime, timezone
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import socket
import sqlite3
import sys
import threading
import time
from urllib.parse import parse_qs, urlsplit

from . import Hata, ortak
from .kayit import Kayit

GOVDE_SINIRI = 4 << 20  # Meta 3 MB'a kadar gönderir; OpenWA küçük medyayı gövdeye koyar
ISTEK_SURESI = 30  # saniye: isteğin tamamı (başlık ve gövde) bu sürede gelmeli
ESZAMANLI = 16  # aynı anda açık istek; aşan 503 alır (imza gövde okunmadan denetlenemez)


def telefon(rakamlar):
    rakamlar = str(rakamlar).removeprefix('+')
    return 'tel:+' + rakamlar if re.fullmatch(r'[1-9][0-9]{6,14}', rakamlar) else None


def _olay(ref, yon, saniye, kimlik):
    if not ref or not kimlik or not isinstance(kimlik, str):
        return []
    an = datetime.fromtimestamp(min(int(saniye), int(time.time())), timezone.utc)
    return [ortak.olay(ref, yon, an, hashlib.sha256(kimlik.encode('utf-8', 'surrogatepass')).hexdigest())]


def meta_olaylari(veri):
    sonuc = []
    if veri.get('object') != 'whatsapp_business_account':
        return sonuc
    for giris in veri.get('entry', []):
        for degisim in giris.get('changes', []):
            alan = degisim.get('field')
            if alan == 'messages':
                liste, yon, karsi = 'messages', 'gelen', 'from'
            elif alan == 'smb_message_echoes':
                liste, yon, karsi = 'message_echoes', 'giden', 'to'
            else:  # durum bildirimleri, geçmiş eşitleme, hesap olayları
                continue
            for mesaj in degisim.get('value', {}).get(liste, []):
                if 'group_id' in mesaj or mesaj.get('type') in (
                        'system', 'unsupported', 'errors', 'revoke', 'edit', 'reaction'):
                    continue
                # Numara bildirilmediyse (yalnız kullanıcı kimliği) eşleme yapılmaz.
                sonuc += _olay(telefon(mesaj.get(karsi, '')), yon, mesaj.get('timestamp'), mesaj.get('id'))
    return sonuc


def openwa_olaylari(veri):
    yon = {'message.received': 'gelen', 'message.sent': 'giden'}.get(veri.get('event'))
    if not yon:
        return []
    mesaj = veri.get('data', {})
    if mesaj.get('fromMe') is not (yon == 'giden') or mesaj.get('isGroup') or mesaj.get('isStatusBroadcast') \
            or mesaj.get('kind', 'individual') != 'individual' or mesaj.get('type') in ('revoked', 'unknown'):
        return []
    sohbet = str(mesaj.get('chatId', ''))
    if mesaj.get('from') == mesaj.get('to'):  # kendine not
        return []
    if sohbet.endswith('@c.us'):
        ref = telefon(sohbet.removesuffix('@c.us'))
    elif sohbet.endswith('@lid') and yon == 'gelen' and mesaj.get('senderPhone'):
        ref = telefon(mesaj['senderPhone'])  # OpenWA'nın kendisinin çözdüğü numara
    else:
        ref = None
    return _olay(ref, yon, mesaj.get('timestamp'), mesaj.get('id'))


# yol -> (imza başlığı, ayrıştırıcı)
YOLLAR = {'/meta': ('X-Hub-Signature-256', meta_olaylari), '/openwa': ('X-OpenWA-Signature', openwa_olaylari)}


class Alici(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, adres, sirlar, dogrulama, dene=False):
        self.sirlar, self.dogrulama, self.dene = sirlar, dogrulama, dene
        self.kilit = threading.Lock()
        self.yer = threading.BoundedSemaphore(ESZAMANLI)
        if ':' in adres[0]:
            self.address_family = socket.AF_INET6
        super().__init__(adres, Istek)

    def process_request(self, request, client_address):
        if self.yer.acquire(blocking=False):
            return super().process_request(request, client_address)
        try:
            request.sendall(b'HTTP/1.0 503 Service Unavailable\r\nContent-Length: 0\r\n\r\n')
        except OSError:
            pass
        self.shutdown_request(request)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.yer.release()

    def isle(self, olaylar):
        """Olaylar yazıldıysa True; kayıt meşgulse False (gönderen yeniden dener). --dene'de yalnız sayar."""
        try:
            with self.kilit:
                if self.dene:
                    yeni = len(olaylar)
                else:
                    with Kayit() as kayit:
                        yeni = sum(kayit.temas(olay) for olay in olaylar)
        except (OSError, sqlite3.Error):
            print('Yerel kayda yazılamadı; gönderene 503 döndü, yeniden deneyecek.', file=sys.stderr, flush=True)
            return False
        if yeni:
            print(f'{yeni} temas ' + ('bulundu (yazılmadı).' if self.dene else 'yazıldı.'), flush=True)
        return True

    def handle_error(self, request, client_address):
        print('Bir bağlantı yarıda kaldı.', file=sys.stderr, flush=True)  # iz dökümü istek içeriği taşıyabilir


class Istek(BaseHTTPRequestHandler):
    timeout = 10

    def handle(self):
        # Soket süresi her baytta yenilenir; damla damla gönderen için toplam süre ayrıca sınırlanır.
        self.sayac = threading.Timer(ISTEK_SURESI, self.kes)
        self.sayac.daemon = True
        self.sayac.start()
        try:
            super().handle()
        finally:
            self.sayac.cancel()

    def kes(self):
        try:
            self.connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def log_message(self, *args):  # istek satırı doğrulama token'ını taşır
        pass

    def cevap(self, kod, govde=b''):
        self.send_response(kod)
        self.send_header('Content-Type', 'text/plain; charset=utf-8')
        self.send_header('Content-Length', str(len(govde)))
        self.end_headers()
        self.wfile.write(govde)

    def do_GET(self):  # Meta'nın adres doğrulaması
        adres = urlsplit(self.path)
        soru = {ad: degerler[0] for ad, degerler in parse_qs(adres.query).items()}
        beklenen = self.server.dogrulama
        if adres.path == '/meta' and beklenen and soru.get('hub.mode') == 'subscribe' \
                and hmac.compare_digest(soru.get('hub.verify_token', '').encode(), beklenen.encode()):
            self.cevap(200, soru.get('hub.challenge', '').encode())
        else:
            self.cevap(404)

    def do_POST(self):
        yol = urlsplit(self.path).path
        sir = self.server.sirlar.get(yol)
        if not sir:
            return self.cevap(404)
        uzunluk = self.headers.get('Content-Length', '')
        if not re.fullmatch(r'[0-9]{1,10}', uzunluk):
            return self.cevap(411)
        if int(uzunluk) > GOVDE_SINIRI:
            return self.cevap(413)
        govde = self.rfile.read(int(uzunluk))
        self.sayac.cancel()  # istek geldi; yazma süresi bundan sayılmaz
        if len(govde) != int(uzunluk):
            return self.cevap(400)
        baslik, ayristir = YOLLAR[yol]
        imza = 'sha256=' + hmac.new(sir.encode(), govde, hashlib.sha256).hexdigest()
        if not hmac.compare_digest(self.headers.get(baslik, '').encode('latin-1'), imza.encode()):
            return self.cevap(401)
        try:
            olaylar = ayristir(json.loads(govde))
        except (ValueError, TypeError, AttributeError, OverflowError, OSError, RecursionError):
            return self.cevap(400)
        self.cevap(200 if self.server.isle(olaylar) else 503)


def calistir(dinle, port, meta_secret=None, meta_verify=None, openwa_secret=None, dene=False):
    sirlar = {'/meta': ortak.gizli_deger('YANITAY_META_SECRET', meta_secret),
              '/openwa': ortak.gizli_deger('YANITAY_OPENWA_SECRET', openwa_secret)}
    if not any(sirlar.values()):
        raise Hata('İmza sırrı ver: Meta ya da OpenWA. İmzasız istek kabul edilmez.')
    try:
        sunucu = Alici((dinle, port), sirlar, ortak.gizli_deger('YANITAY_META_VERIFY', meta_verify), dene)
    except OSError:
        raise Hata('Bu adres ve portta dinlenemiyor. Başka bir --port dene.') from None
    print('Dinleniyor: port %d, yol %s. Durdurmak için Ctrl+C.' % (
        sunucu.server_port, ' '.join(yol for yol, sir in sirlar.items() if sir)), flush=True)
    try:
        sunucu.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        sunucu.server_close()
