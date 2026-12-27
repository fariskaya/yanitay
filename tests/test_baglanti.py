"""Mail ve WhatsApp bağlantıları: gerçek yerel soketlerde sahte IMAP sunucusu ve gerçek HTTP istekleri.

Adresler ve numaralar uydurmadır.
"""
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import hmac
import http.client
import imaplib
import io
import json
import os
import re
import socket
import socketserver
import sqlite3
import ssl
import threading
import time
import unittest
from unittest.mock import patch

from temel import Temel
from yanitay import kayit, mail, whatsapp

PAROLA = 'uydurma-parola-7391'
BEN = 'ben@atolye.example'
SIMDI = '"06-Mar-2025 09:00:00 +0000"'


def ileti(**basliklar):
    basliklar.setdefault('Date', 'Wed, 05 Mar 2025 10:00:00 +0000')
    return ''.join(f'{ad.replace("_", "-")}: {deger}\r\n' for ad, deger in basliklar.items()).encode() + b'\r\n'


class SahteImap(socketserver.ThreadingTCPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(('127.0.0.1', 0), ImapOturumu)
        self.komutlar, self.hata, self.kopacak = [], None, None  # kopacak: bağlantının koptuğu FETCH sırası
        self.klasorler = {'INBOX': [7, {}], 'Yollanm&AUE-': [3, {}]}
        self.liste = [b'(\\HasNoChildren) "/" "INBOX"', b'(\\HasNoChildren) "/" "Sent"',
                      b'(\\HasNoChildren \\Sent) "/" "Yollanm&AUE-"']

    def ekle(self, klasor, uid, **basliklar):
        self.klasorler[klasor][1][uid] = ileti(**basliklar)


class ImapOturumu(socketserver.StreamRequestHandler):
    def yaz(self, *satirlar):
        self.wfile.write(b''.join(satir + b'\r\n' for satir in satirlar))

    def handle(self):
        sunucu, secili = self.server, None
        self.yaz(b'* OK hazir')
        for satir in self.rfile:
            satir = satir.decode().rstrip('\r\n')
            sunucu.komutlar.append(satir)
            etiket, komut, kalan = (satir.split(' ', 2) + [''])[:3]
            tamam = etiket.encode() + b' OK bitti'
            if komut == 'CAPABILITY':
                self.yaz(b'* CAPABILITY IMAP4rev1', tamam)
            elif komut == 'LOGIN' and sunucu.hata:
                self.yaz(f'{etiket} NO {sunucu.hata}'.encode())
            elif komut == 'LIST':
                self.yaz(*[b'* LIST ' + satir for satir in sunucu.liste], tamam)
            elif komut in ('EXAMINE', 'SELECT'):
                secili = sunucu.klasorler[kalan.strip('"')]
                self.yaz(b'* OK [UIDVALIDITY %d] ok' % secili[0], tamam)
            elif komut == 'UID' and kalan.startswith('SEARCH'):
                aralik = re.search(r'UID (\d+):\*', kalan)
                uidler = sorted(secili[1])
                if aralik:  # gerçek sunucu gibi: "n:*" en azından son mesajı döndürür
                    uidler = [u for u in uidler if u >= int(aralik[1])] or uidler[-1:]
                self.yaz(b'* SEARCH ' + ' '.join(map(str, uidler)).encode(), tamam)
            elif komut == 'UID' and kalan.startswith('FETCH'):
                if sum(' UID FETCH ' in k for k in sunucu.komutlar) == sunucu.kopacak:
                    return
                for sira, uid in enumerate(map(int, kalan.split()[1].split(',')), 1):
                    blok = secili[1][uid]
                    self.wfile.write(b'* %d FETCH (INTERNALDATE %s BODY[HEADER.FIELDS (FROM)] {%d}\r\n%s UID %d)\r\n'
                                     % (sira, SIMDI.encode(), len(blok), blok, uid))
                self.yaz(tamam)
            elif komut == 'LOGOUT':
                self.yaz(b'* BYE', tamam)
                return
            else:
                self.yaz(tamam)


class Baglanti(Temel):
    def setUp(self):
        super().setUp()
        self.an = int(time.time())
        self.db = sqlite3.connect(kayit.veri_klasoru() / 'yanitay.db')
        self.addCleanup(self.db.close)
        with kayit.Kayit():
            pass

    def tanit(self, *refler):
        for ref in refler:
            self.y('adres', ref.rpartition(':')[2], ref)

    def gelenler(self):
        """Yerel kayda yazılan temaslar: (adres, yön), geliş sırasıyla."""
        return self.db.execute('SELECT ref, yon FROM temas ORDER BY rowid').fetchall()

    def calistir(self, sunucu):
        threading.Thread(target=sunucu.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(sunucu.server_close)
        self.addCleanup(sunucu.shutdown)
        return sunucu


class PostaTest(Baglanti):
    def setUp(self):
        super().setUp()
        self.imap = self.calistir(SahteImap())
        self.parola = self.kok / 'parola'
        self.parola.write_text(PAROLA + '\n', encoding='utf-8')
        os.chmod(self.parola, 0o600)
        self.baglantilar = []

        def sifresiz(host, port, ssl_context, timeout):  # sahte sunucu TLS konuşmaz; bağlam ayrıca denetlenir
            self.baglantilar.append(ssl_context)
            return imaplib.IMAP4(host, port, timeout=timeout)
        yama = patch.object(mail.imaplib, 'IMAP4_SSL', sifresiz)
        yama.start()
        self.addCleanup(yama.stop)

    def posta(self, *ek, kod=0):
        return self.y('mail', '--sunucu', '127.0.0.1', '--port', str(self.imap.server_address[1]), '--kullanici', BEN,
                      '--parola-dosyasi', str(self.parola), *ek, kod=kod)

    def test_yalniz_baslik_istenir_ve_iki_yon_de_gelir(self):
        self.tanit('mailto:sule@kagit.example', 'mailto:deniz@ahsap.example')
        self.imap.ekle('INBOX', 4, From='=?utf-8?b?xZ51bGU=?= <Sule@Kagit.example>', To=BEN, Message_ID='<a@x>')
        self.imap.ekle('INBOX', 5, From='yabanci@x.example', To=BEN, Message_ID='<c@x>')
        self.imap.ekle('Yollanm&AUE-', 9, From=BEN, To='"Ak, Deniz" <deniz@ahsap.example>, ' + BEN, Message_ID='<b@x>')
        cikti = self.posta()
        self.assertIn('3 başlık okundu, 2 temas yazıldı', cikti)
        self.assertEqual(self.gelenler(), [('mailto:sule@kagit.example', 'gelen'), ('mailto:deniz@ahsap.example', 'giden')])
        komutlar = [k.split(' ', 1)[1] for k in self.imap.komutlar]
        self.assertFalse([k for k in komutlar if k.startswith(('SELECT', 'STORE', 'UID STORE'))])
        istekler = [k for k in komutlar if k.startswith('UID FETCH')]
        self.assertEqual({k.split(' ', 3)[3] for k in istekler}, {mail.ISTEK})
        self.assertNotRegex(mail.ISTEK, r'SUBJECT|TEXT|RFC822|BODY(?!\.PEEK\[HEADER)')
        self.assertEqual(self.baglantilar[0].verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(self.baglantilar[0].check_hostname)
        self.assertNotIn('@', cikti)
        self.assertNotIn('yabanci', ''.join(self.db.iterdump()))

    def test_makine_postasi_ve_belirsiz_gonderen_atlanir(self):
        self.tanit(*(f'mailto:{ad}@x.example' for ad in 'abcde'), 'mailto:' + BEN, 'mailto:no-reply@x.example')
        atlanan = [dict(From='a@x.example', Auto_Submitted='auto-replied'), dict(From='a@x.example', Precedence='bulk'),
                   dict(From='a@x.example', List_Id='<liste.x.example>'), dict(From='no-reply@x.example'),
                   dict(From='donotreply@x.example'), dict(From='MAILER-DAEMON@x.example'),
                   dict(From='a@x.example, b@x.example'), dict(From='bozuk <<>> @@'), dict(From=BEN),
                   dict(Subject='gonderensiz')]
        for uid, basliklar in enumerate(atlanan, 1):
            self.imap.ekle('INBOX', uid, **basliklar)
        iki = b'From: a@x.example\r\nFrom: b@x.example\r\n\r\n'
        self.imap.klasorler['INBOX'][1][len(atlanan) + 1] = iki
        self.imap.klasorler['INBOX'][1][len(atlanan) + 2] = b'From: \xff\xfe <c@x.example>\r\nDate: dun\r\n\r\n'
        self.imap.ekle('INBOX', 50, From='d@x.example', Auto_Submitted='no', Date='Fri, 05 Mar 2999 10:00:00 +0000')
        self.imap.ekle('INBOX', 51, From='e@x.example', Date='Fri, 01 Jan 1971 00:00:00 +0000')
        self.imap.ekle('INBOX', 52, From='soru?@x.example')
        self.posta()
        self.assertEqual(self.gelenler(), [('mailto:c@x.example', 'gelen'), ('mailto:d@x.example', 'gelen'),
                                         ('mailto:e@x.example', 'gelen')])
        # Bozuk, ileri ya da saçma eski tarih yerine sunucunun varış saati.
        self.assertEqual(self.db.execute('SELECT DISTINCT zaman FROM temas').fetchall(), [(1741251600,)])

    def test_yalniz_yeni_posta_ve_numaralar_yenilenince_bastan(self):
        self.tanit('mailto:a@x.example', 'mailto:b@x.example', 'mailto:c@x.example')
        self.imap.ekle('INBOX', 4, From='a@x.example', Message_ID='<a@x>')
        self.posta()
        self.assertRegex(' '.join(self.imap.komutlar), r'UID SEARCH SINCE \d+-[A-Z][a-z]{2}-\d{4}')
        self.imap.ekle('INBOX', 5, From='b@x.example', Message_ID='<b@x>')
        self.assertIn('1 başlık okundu, 1 temas', self.posta())
        self.imap.klasorler['INBOX'] = [8, {}]
        self.imap.ekle('INBOX', 1, From='c@x.example', Message_ID='<c@x>')
        self.imap.ekle('INBOX', 2, From='a@x.example', Message_ID='<a@x>')  # aynı posta, yeni numara
        self.assertIn('2 başlık okundu, 1 temas', self.posta())
        self.assertEqual(len(self.gelenler()), 3)

    def test_kopan_baglanti_kaldigi_yerden_surer(self):
        self.tanit(*(f'mailto:a{uid}@x.example' for uid in (1, 150, 250)))
        for uid in range(1, 251):
            self.imap.ekle('INBOX', uid, From=f'a{uid}@x.example')
        self.imap.kopacak = 3
        self.assertIn('kaldığı yerden sürer', self.posta(kod=1))
        self.assertEqual(len(self.gelenler()), 2)
        self.assertIn('50 başlık okundu, 1 temas', self.posta())
        self.assertEqual(len(self.gelenler()), 3)

    def test_sonradan_tanitilan_adresin_postasi_kacmaz(self):
        self.imap.ekle('INBOX', 4, From='a@x.example', Message_ID='<a@x>')
        self.assertIn('0 temas', self.posta())
        self.tanit('mailto:a@x.example')
        self.assertIn('1 temas', self.posta())

    def test_deneme_yazmaz(self):
        self.tanit('mailto:a@x.example')
        self.imap.ekle('INBOX', 4, From='a@x.example')
        self.imap.ekle('INBOX', 5, From='yabanci@x.example')
        self.imap.ekle('INBOX', 6, From='baska@x.example')
        self.assertIn('3 başlık okundu, 1 temas yazılacak, 2 temasın adresi tanınmıyor', self.posta('--dene'))
        self.assertEqual(self.gelenler(), [])
        self.assertIn('1 temas yazıldı', self.posta())

    def test_gonderilmis_isareti_yoksa_ad_tahmin_edilmez(self):
        self.imap.liste = self.imap.liste[:2]
        self.assertIn('\\Sent', self.posta())
        self.assertEqual(sum('EXAMINE' in k for k in self.imap.komutlar), 1)

    def test_parola_iletiye_girmez_ve_acik_dosya_reddedilir(self):
        self.imap.hata = 'parola yanlis: ' + PAROLA
        cikti = self.posta(kod=1)
        self.assertIn('Posta okunamadı', cikti)
        self.assertNotIn(PAROLA, cikti)
        if os.name != 'nt':
            os.chmod(self.parola, 0o644)
            self.assertIn('chmod 600', self.posta(kod=1))

    def test_turkce_harfli_parolanin_nedeni_yazilir(self):
        self.parola.write_text('şifreğ', encoding='utf-8')
        cikti = self.posta(kod=1)
        self.assertIn('Türkçe harf', cikti)
        self.assertNotIn('şifreğ', cikti)


SIR = 'uydurma-imza-sirri-123456'
NUMARA = '905550000001'


def openwa(event='message.received', **data):
    mesaj = {'id': 'false_1', 'from': NUMARA + '@c.us', 'to': '905550000009@c.us', 'chatId': NUMARA + '@c.us',
             'body': 'GIZLI-METIN', 'type': 'text', 'timestamp': 1700000000, 'fromMe': event == 'message.sent',
             'isGroup': False, 'kind': 'individual'}
    if event == 'message.sent':
        mesaj.update({'from': mesaj['to'], 'to': mesaj['from']})
    return {'event': event, 'sessionId': 's', 'data': {**mesaj, **data}}


def meta(*mesajlar, field='messages'):
    anahtar = 'messages' if field == 'messages' else 'message_echoes'
    return {'object': 'whatsapp_business_account', 'entry': [{'id': '1', 'changes': [{'field': field, 'value': {
        'contacts': [{'wa_id': NUMARA, 'profile': {'name': 'GIZLI-AD'}}], anahtar: list(mesajlar)}}]}]}


def mm(**ek):
    return {'from': NUMARA, 'id': 'wamid.1', 'timestamp': '1700000000', 'type': 'text', 'text': {'body': 'GIZLI'}, **ek}


class WhatsappTest(Baglanti):
    def setUp(self):
        super().setUp()
        self.tanit('tel:+' + NUMARA)
        self.alici = self.calistir(whatsapp.Alici(('127.0.0.1', 0), {'/meta': SIR, '/openwa': SIR}, 'dogrulama'))
        self.cikti = io.StringIO()
        for akis in (redirect_stdout(self.cikti), redirect_stderr(self.cikti)):
            akis.__enter__()
            self.addCleanup(akis.__exit__, None, None, None)

    def istek(self, yol, veri=None, imza=None, yontem='POST', basliklar=None):
        govde = veri if isinstance(veri, bytes) else json.dumps(veri).encode()
        if basliklar is None:
            ad = 'X-Hub-Signature-256' if yol == '/meta' else 'X-OpenWA-Signature'
            if imza is None:
                imza = 'sha256=' + hmac.new(SIR.encode(), govde, hashlib.sha256).hexdigest()
            basliklar = {ad: imza} if imza else {}
        baglanti = http.client.HTTPConnection('127.0.0.1', self.alici.server_port, timeout=60)
        self.addCleanup(baglanti.close)
        baglanti.request(yontem, yol, govde if yontem == 'POST' else None, basliklar)
        cevap = baglanti.getresponse()
        return cevap.status, cevap.read()

    def test_imzasiz_ve_sahte_istek_reddedilir(self):
        for yol, veri in (('/openwa', openwa()), ('/meta', meta(mm()))):
            for imza in ('', 'sha256=' + '0' * 64, 'sha256=ü', 'sha1=abc'):
                with self.subTest(yol=yol, imza=imza):
                    self.assertEqual(self.istek(yol, veri, imza)[0], 401)
        baskasi = 'sha256=' + hmac.new(SIR.encode(), b'{}', hashlib.sha256).hexdigest()
        self.assertEqual(self.istek('/openwa', openwa(), baskasi)[0], 401)
        self.assertEqual(self.gelenler(), [])

    def test_iki_bicimden_yalniz_temas_cikar(self):
        self.assertEqual(self.istek('/openwa', openwa())[0], 200)
        self.assertEqual(self.istek('/openwa', openwa('message.sent', id='true_2'))[0], 200)
        self.assertEqual(self.istek('/meta', meta(mm()))[0], 200)
        giden = {'from': '905550000009', 'to': '+' + NUMARA, 'id': 'wamid.2', 'timestamp': '1700000001', 'type': 'text'}
        self.assertEqual(self.istek('/meta', meta(giden, field='smb_message_echoes'))[0], 200)
        self.assertEqual(self.gelenler(), [('tel:+' + NUMARA, 'gelen'), ('tel:+' + NUMARA, 'giden')] * 2)
        self.assertEqual(self.db.execute('SELECT zaman FROM temas').fetchone(), (1700000000,))
        self.assertNotIn('GIZLI', ''.join(self.db.iterdump()))
        self.assertNotRegex(self.cikti.getvalue(), 'GIZLI|9055')

    def test_grup_durum_sistem_ve_bilinmeyen_kimlik_atlanir(self):
        grup = dict(isGroup=True, chatId='1203@g.us', author=NUMARA + '@c.us', kind='group')
        for veri in (openwa(**grup), openwa(senderPhone=NUMARA, **grup),
                     openwa(chatId='status@broadcast', isStatusBroadcast=True, kind='status'),
                     openwa(chatId='1@broadcast', kind='broadcast'), openwa(chatId='1@newsletter', kind='channel'),
                     openwa(chatId='998877665544@lid'), openwa('message.sent', chatId='998877665544@lid',
                                                              senderPhone=NUMARA),
                     openwa(type='revoked'), openwa(type='unknown'), openwa(id=''),
                     openwa(to=NUMARA + '@c.us'), {'event': 'session.status', 'data': {'status': 'ready'}}):
            with self.subTest(veri=veri['data']):
                self.assertEqual(self.istek('/openwa', veri)[0], 200)
        bsuid = mm(from_user_id='TR.1')
        del bsuid['from']
        for veri in (meta(mm(group_id='g1')), meta(mm(type='system')), meta(mm(type='reaction')), meta(bsuid),
                     meta({'to': NUMARA, 'id': 'w', 'timestamp': '1', 'type': 'revoke'}, field='smb_message_echoes'),
                     meta(mm(), field='history')):
            with self.subTest(veri=veri):
                self.assertEqual(self.istek('/meta', veri)[0], 200)
        self.assertEqual(self.gelenler(), [])
        # OpenWA numarayı kendisi çözdüyse (senderPhone) kullanılır.
        self.istek('/openwa', openwa(chatId='998877665544@lid', senderPhone=NUMARA))
        self.assertEqual(self.gelenler(), [('tel:+' + NUMARA, 'gelen')])

    def test_tekrar_bir_kez_yazilir_ve_mesgul_kayit_yeniden_ister(self):
        with patch.object(whatsapp, 'Kayit', side_effect=sqlite3.OperationalError('locked')):
            self.assertEqual(self.istek('/openwa', openwa())[0], 503)
        self.assertEqual([self.istek('/openwa', openwa())[0] for _ in range(3)], [200] * 3)
        self.assertEqual(len(self.gelenler()), 1)

    def test_cok_istek_503_alir(self):
        acik = [socket.create_connection(('127.0.0.1', self.alici.server_port), timeout=10)
                for _ in range(whatsapp.ESZAMANLI)]
        for soket in acik:
            self.addCleanup(soket.close)
            soket.sendall(b'POST /openwa HTTP/1.1\r\n')
        with socket.create_connection(('127.0.0.1', self.alici.server_port), timeout=10) as fazla:
            self.assertIn(b' 503 ', fazla.recv(100))
        for soket in acik:
            soket.close()
        son = time.monotonic() + 10
        kod = 503
        while kod == 503 and time.monotonic() < son:
            try:
                kod = self.istek('/openwa', openwa())[0]
            except OSError:  # 503'ten sonra kapanan bağlantı
                time.sleep(0.05)
        self.assertEqual(kod, 200)

    def test_bozuk_dev_ve_tanimsiz_istek(self):
        for govde in (b'{', b'[]', b'\xff', b'[' * 100000, json.dumps(meta(mm(timestamp='x'))).encode(),
                      b'{"object": "whatsapp_business_account", "entry": 5}'):
            with self.subTest(govde=govde[:40]):
                self.assertEqual(self.istek('/meta', govde)[0], 400)
        self.assertEqual(self.istek('/baska', openwa())[0], 404)
        for uzunluk, kod in ((str(whatsapp.GOVDE_SINIRI + 1), 413), ('-1', 411), ('9' * 5000, 411)):
            with self.subTest(uzunluk=uzunluk[:12]):
                with socket.create_connection(('127.0.0.1', self.alici.server_port), timeout=10) as soket:
                    soket.sendall(f'POST /openwa HTTP/1.1\r\nContent-Length: {uzunluk}\r\n\r\n'.encode())
                    self.assertIn(str(kod).encode(), soket.recv(100))
        self.assertEqual(self.gelenler(), [])

    def test_damla_damla_gonderen_kesilir(self):
        with patch.object(whatsapp, 'ISTEK_SURESI', 1), \
                socket.create_connection(('127.0.0.1', self.alici.server_port), timeout=10) as yavas:
            yavas.sendall(b'POST /openwa HTTP/1.1\r\n')
            self.assertEqual(self.istek('/openwa', openwa())[0], 200)
            basla = time.monotonic()
            yavas.settimeout(0.2)
            while time.monotonic() - basla < 5:  # her bayt soket süresini yeniler
                try:
                    yavas.sendall(b'X')
                    if not yavas.recv(1):
                        break
                except TimeoutError:
                    continue
                except OSError:
                    break
            self.assertLess(time.monotonic() - basla, 4)

    def test_adres_dogrulamasi_dogru_token_ister(self):
        yol = '/meta?hub.mode=subscribe&hub.challenge=4815&hub.verify_token='
        self.assertEqual(self.istek(yol + 'dogrulama', yontem='GET', basliklar={}), (200, b'4815'))
        self.assertEqual(self.istek(yol + 'yanlis', yontem='GET', basliklar={})[0], 404)
        self.assertNotIn('dogrulama', self.cikti.getvalue())

    def test_deneme_taninani_ve_taninmayani_ayri_sayar(self):
        self.alici.dene = True
        self.istek('/openwa', openwa())
        self.istek('/openwa', openwa(id='false_9', chatId='905550000003@c.us', **{'from': '905550000003@c.us'}))
        self.assertIn('1 temas yazılacak, 0 temasın adresi tanınmıyor', self.cikti.getvalue())
        self.assertIn('0 temas yazılacak, 1 temasın adresi tanınmıyor', self.cikti.getvalue())
        self.assertEqual(self.gelenler(), [])

    def test_sirsiz_dinlemez(self):
        self.assertIn('İmzasız', self.y('whatsapp', '--dene', kod=1))


if __name__ == '__main__':
    unittest.main()
