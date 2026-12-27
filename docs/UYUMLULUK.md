# Avenox Beyin ile uyum

Yanıtay üçüncü taraf bir araçtır, avenoxbeyin kodu içermez. Notları resmî
[Markdown sözleşmesine](https://github.com/avenoxai/avenoxbeyin/blob/main/docs/v3/MARKDOWN.md) göre okur. Beyin 3.39.0 ile
sınandı.

## Neyi okur

Belirli bir klasör aramaz; kasadaki her `.md` dosyasının başlığına bakar. `kind: task` olanlardan:

| Not | Liste |
| --- | --- |
| `status: waiting` (`bekliyor`, `beklemede`) | Sıra onda |
| `status: active` (`aktif`) ve `facts` altında `kisi` | Sıra sende |
| Öbür durumlar, kişisi yazılmamış `active` görev | Listede yok |

Kullandığı alanlar: `id`, `title`, `status`, `facts` (`kisi`, `tur`), `due_at`, `next_action`, `updated_at`, `revision`.
Başlık yoksa metindeki ilk `#` satırı, o da yoksa dosya adı kullanılır. Gövdenin geri kalanı listeye girmez.

## Neyi atlar

Kasada son söz Beyin'indir: Yanıtay bulduğu görevleri `beyin.py context` ile sorar, Beyin'in göstermediğini göstermez. Böylece
emekli notlar, `supersedes` ile yerine geçilenler ve `--index-exclude-dir` ile çıkardığın klasörler de dışarıda kalır.
Sormadan önce kendisi şunları atlar:

- `visibility` değeri `public` ya da `internal` olmayan, `private` / `gizli` / `özel` alanı ya da etiketi taşıyan,
  `trust: untrusted` ve `generated: true` notlar. Anlaşılmayan değer gizli sayılır.
- `.` ile başlayan klasör ve dosyalar, `node_modules`, `__pycache__`, `receipts`, sembolik bağlantılar, kasanın içindeki
  başka Git depoları.
- Adında kasa, şifre, parola, kimlik, finans, müşteri, vergi, fatura, maaş, özel, gizli, private, secret, password veya
  credential geçen klasörler.
- `AGENTS.md`, `CLAUDE.md` gibi ajan ve kurulum dosyaları, eşitleme araçlarının çakışma kopyaları, 16 MiB'tan büyük notlar.
- Başlığı okunamayan görevler. Liste durmaz; sonunda yalnız kaç tane olduğu yazılır, adları yazılmaz.

## Neyi yazar

- Kasaya yalnız `beyin.py task-create` ve `beyin.py task-update` ile yazar. Yeni görev `tasks/` altına açılır. Güncelleme yalnız
  `status` alanını değiştirir ve `expected_revision` gönderir; görev arada değiştiyse yazmaz, söyler.
- Kişi adı `facts: {"kisi": ...}`, söz `facts: {"tur": "söz"}` ve `due_at` olarak durur.
- Adres, temas zamanı ve bekleme saati kasaya yazılmaz; Yanıtay'ın yerel kaydındadır.
- `context` her çağrıda Beyin'in kendi `sync` adımını çalıştırır; indeks yenilenir, notların değişmez.

Görev Yanıtay dışında `waiting` → `active` → `waiting` olduysa bekleme günü `beyin.py history` çıktısından bulunur. Beyin'in
geçmişi silinmişse gün "en az" diye yazılır.

## Düz klasörde fark

Beyin yoksa Yanıtay aynı biçimi kendisi okur ve yazar. Bu durumda `supersedes` uygulanmaz ve notun geçmişi olmadığı için iki
liste arasında elle yapılan gidip gelme fark edilmez. Aynı `id` iki notta varsa ikisi de atlanır.

## Kendin doğrula

```bash
BEYIN_KAYNAK=~/avenoxbeyin python3 -m unittest discover -s tests -p "test_beyin.py"
```

`BEYIN_KAYNAK` açtığın resmî paketin klasörüdür. Testler geçici kasa kurar: görev açma, güncelleme, kapama, araya giren
değişiklik, özel ve hariç notlar, bozuk görev.
