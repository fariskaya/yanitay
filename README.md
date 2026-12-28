# Yanıtay

**Kimden cevap bekliyorum, kime dönmeliyim?** Yanıtay bu iki listeyi tutar, kaç gün olduğunu sayar ve kişinin genelde
kaç günde döndüğünü öğrenir.

```text
$ yanitay
Sıra sende (2)
- Kerem · Dolap çizimini yolla · söz: 1 gün kaldı · 3 gündür · Ölçüyü kontrol et [dolap-cizimini-yolla-1f0c]
- Tez danışmanı · Kaynakça düzeltmesi · bugün [kaynakca-duzeltmesi-83ab]
Sıra onda (2)
- Kargo şirketi · Masa iadesi · 4 gündür · yeni temas var [masa-iadesi-c27a]
- Derya · Kumaş örneği · genelde 2 günde döner, 6 gün oldu · gecikti [kumas-ornegi-3e9d]
```

- Notların Markdown olarak sende durur: [Avenox Beyin](https://github.com/avenoxai/avenoxbeyin) kasanda ya da düz bir
  klasörde.
- Mesaj göndermez, mesaj metni okumaz, model çağırmaz, kullanım verisi toplamaz.
- Hatırlatma metnini kullandığın ajan (Claude Code, Codex) yazar, sen gönderirsin.

## Kurulum

Python 3.10 veya üstü yeter, başka paket gerekmez (Beyin kasası kullanıyorsan Beyin 3.11 ister). [pipx](https://pipx.pypa.io)
ile kur:

```bash
git clone https://github.com/fariskaya/yanitay.git
cd yanitay
pipx install .
mkdir -p ~/Isler
yanitay kur ~/Isler
```

`~/Isler` yerine Beyin kasanı gösterebilirsin; Yanıtay `beyin.py` dosyasını görünce görevleri onun komutlarıyla yazar.
Kurmadan denemek için depo klasöründe `yanitay` yerine `python3 -m yanitay` yaz.

Ajanına öğretmek için beceri dosyasını kopyala:

```bash
mkdir -p ~/.claude/skills ~/.agents/skills
cp -r skills/yanitay ~/.claude/skills/    # Claude Code
cp -r skills/yanitay ~/.agents/skills/    # Codex
```

Sonra "kimden cevap bekliyorum?" ya da "Derya'ya hatırlatma yaz" demen yeter.

## Kullanım

```bash
yanitay ekle "Kumaş örneği" --kisi Derya --bekliyorum --beri 2026-12-20
yanitay ekle "Kaynakça düzeltmesi" --kisi "Tez danışmanı"
yanitay soz "Dolap çizimini yolla" --kisi Kerem --tarih 2027-01-15 --adim "Ölçüyü kontrol et"
yanitay
yanitay geldi kumaş
yanitay bekliyorum kumaş
yanitay hatirlat kumaş
yanitay kapat kumaş
yanitay sayfa
```

| Komut | Ne yapar |
| --- | --- |
| `yanitay` | İki listeyi yazar. Ajan için `--json`. |
| `ekle` | Yeni iş. Sıra sende başlar, `--bekliyorum` ile onda. `--beri` başladığı gün. |
| `soz` | Verdiğin söz, son günüyle. |
| `geldi` / `bekliyorum` | Cevap geldi, sıra sende / döndün, sıra onda. |
| `kapat` | İş bitti. Vazgeçtiysen `--iptal`. |
| `hatirlat` | Hatırlatma yazacak ajan için bağlam (JSON). |
| `sayfa` | Listeyi tek dosyalık yerel HTML sayfası yapar; dışarıya istek atmaz. |
| `adres`, `temas`, `mail`, `whatsapp` | İsteğe bağlı bağlantılar, aşağıda. |

İşi adından bir parçayla ya da köşeli ayraçtaki kimliğiyle söylersin. Birden çok iş uyarsa Yanıtay seçmez, sorar.

Ajanlar ve betikler alanları kabuğa yazmak yerine dosyayla verebilir: `yanitay ekle --girdi is.json`, içinde
`{"is": "Kumaş örneği", "kisi": "Derya", "bekliyorum": true}`. Alan adları seçeneklerle aynıdır; işin adı `is` olur.

**Hız nasıl hesaplanır?** Kişinin cevap sürelerinin ortancasıdır; tek bir uzun tatil sonucu bozmaz. Bir cevap süresi, bekleme
başlayınca başlar ve o kişiden gelen ilk temasta biter. Temas kaydı yoksa ya da o sırada aynı kişiden beklediğin başka bir iş
de varsa (temas hangisine ait bilinmez) `geldi` dediğin anda biter. Bekleme `geldi` ile tamamlanmadan sayılmaz. En az 3
tamamlanmış bekleme yoksa hız yazılmaz. `--beri` ile girilen ya da Yanıtay dışında başlayan beklemeler sayılmaz, çünkü saati
bilinmez.

**Ne zaman `gecikti` yazar?** Geçen süre, kişinin olağan süresinin hem 1,5 katını hem 1 gün fazlasını aşınca. 2 günde dönen
kişi 3 günü, 8 saatte dönen kişi 32 saati geçince gecikmiş sayılır. Başlangıcın yalnız günü biliniyorsa hesap o günün
sonundan başlar.

## Bağlantılar (isteğe bağlı)

Bağlantı yalnız "bu kişiyle şu anda temas oldu" bilgisini yazar; listede `yeni temas var` görünür. İş açmaz, kapatmaz.
Önce adresi tanıt; tanımadığı adresi kaydetmez:

```bash
yanitay adres Derya mailto:derya@kumas.example
yanitay adres Derya tel:+905550000001
```

**Mail (IMAP).** Yalnız kimden, kime, tarih gibi başlıklar istenir; konu ve gövde istenmez, okundu işareti değişmez. Parolayı
`chmod 600` verdiğin bir dosyaya koy. Çoğu sağlayıcı bunun için "uygulama parolası" ister.

```bash
yanitay mail --sunucu imap.example.com --kullanici ben@example.com --parola-dosyasi ~/.yanitay-parola --dene
```

`--dene` kaç temasın yazılacağını ve kaçının adresinin tanınmadığını sayar, bir şey yazmaz. Kaldırınca yazar; her çalıştırmada
kaldığı yerden sürer. IMAP girişi Türkçe harfli parolayı taşıyamaz.

**WhatsApp.** Meta Cloud API (`/meta`) ya da [OpenWA](https://github.com/rmyndharis/OpenWA) (`/openwa`) webhook'unu dinler.
İmzasız istek kabul edilmez.

```bash
yanitay whatsapp --openwa-secret-dosyasi ~/.yanitay-openwa
yanitay whatsapp --meta-secret-dosyasi ~/.yanitay-meta --meta-verify-dosyasi ~/.yanitay-verify
```

Varsayılan adres `127.0.0.1:8485`. Meta herkese açık bir HTTPS adresi ister; onu bu porta sen yönlendirirsin.

**Başka kaynak.** Tek JSON nesnesi, tam dört alan; fazlası reddedilir:

```bash
echo '{"contact_ref": "tel:+905550000001", "yon": "gelen", "zaman": "2026-12-27T14:30:00+03:00", "event_id": "m-1"}' | yanitay temas
```

Mail ve WhatsApp bağlantıları sahte sunucularla sınandı; gerçek hesapla henüz denenmedi.

## Yansı ile birlikte

[Yansı](https://github.com/fariskaya/yansi) ayrı bir araçtır: senin deyişinle, karşındakine göre yazmaya yarar. Kuruluysa `yanitay hatirlat` kişinin üslup
paketini `uslup` alanına ekler. Kurulu değilse alan `null` kalır, Yanıtay aynen çalışır.

## Gizlilik

- Yerel olan araçtır, model değil. `hatirlat` ve `--json` çıktısını bir ajan okursa kişi adı, iş adı ve varsa Yansı paketi o
  ajanın modeline gider.
- Yerel kayıt yalnız sana açıktır: Linux `~/.local/share/yanitay`, macOS `~/Library/Application Support/yanitay`, Windows
  `%LOCALAPPDATA%\yanitay`. Adres ve temas zamanı burada durur, nota yazılmaz.
- `yanitay adres Derya --sil` kişinin adreslerini ve temaslarını siler. Her şeyi silmek için klasörü sil; notların kalır.
- Beyin'de `private` işaretli notlar görünmez. Neyin okunup neyin atlandığı: [docs/UYUMLULUK.md](docs/UYUMLULUK.md).

## Doğrulama

```bash
python3 -m unittest discover -s tests
```

Testler ağa çıkmaz. Linux ve Windows'ta geçti; macOS'ta henüz denenmedi. Gerçek Beyin ile sınamak için resmî paketi indirip aç ve yolunu ver; her test geçici bir kasa kurar:

```bash
BEYIN_KAYNAK=~/avenoxbeyin python3 -m unittest discover -s tests
```

## English

Yanıtay keeps two lists: who owes you a reply, and whom you owe one. It reads Markdown task notes (an Avenox Beyin vault or a
plain folder), counts the days, and learns each person's usual reply time from at least three completed waits. Optional IMAP
and WhatsApp connectors record only address, direction and time; never subject or text. It sends nothing, calls no model and has
no telemetry. Python 3.10+, standard library only. Install with `pipx install .`, then `yanitay kur <folder>`.

MIT, Faris Kaya.
