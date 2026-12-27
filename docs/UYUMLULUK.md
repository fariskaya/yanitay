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

Kasada son söz Beyin'indir. Yanıtay bulduğu görevleri önce `beyin.py context` ile topluca arar. Aramanın getirmediği görevi
(örneğin başlığı "Bu" ya da tek bir emoji ise) `id` değeriyle `beyin.py history` komutuna sorar. İkisi de göstermiyorsa listeye
koymaz; adını yazmadan "N iş Beyin'den doğrulanamadı" der. Emekli notlar, `supersedes` ile yerine geçilenler ve indeks dışı
bıraktığın klasörler sayılmadan dışarıda kalır.

Bir görev Beyin'e hiç sorulmadan şu durumlarda elenir:

- **Gizlilik.** Başlıkta özel olduğunu söyleyen bir alan ya da etiket (`private`, `gizli`, `özel`) varsa, not güvenilmeyen
  diye işaretlenmişse ya da `visibility` tanıdığımız iki açık değerden (`public`, `internal`) biri değilse. Yanlış yazılmış
  değeri açık saymayız.
- **Yer.** Klasör adı mahrem bir konuya işaret ediyorsa (parola, kimlik, maaş, vergi gibi), klasör noktayla başlıyorsa, makbuz
  ya da paket klasörüyse, bağlantıyla başka yere gidiyorsa ya da ayrı bir Git deposuysa.
- **Dosyanın işi.** Ajanlara yönerge veren ve kurulum anlatan dosyalar, araçların ürettiği notlar (`generated`), eşitlemenin
  bıraktığı çakışma kopyaları ve Beyin'in boyut sınırını (16 MiB) aşanlar.
- **Okunamama.** Başlığı bozuk, `revision` değeri sayı olmayan ya da yazılamayan karakter taşıyan görev. Liste durmaz; sonunda
  yalnız kaç tane olduğu yazılır.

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

Durum değişince notun yalnız ilgili alanları (durum, varsa güncelleme günü ve `revision`; JSON başlıkta bitiş günü) değişir,
satır sonları ve açıklamalar kalır. Yanıtay yazmadan önce sonucu yeniden okur; başka bir alan ya da gövde değişecekse yazmaz.

## Kendin doğrula

```bash
BEYIN_KAYNAK=~/avenoxbeyin python3 -m unittest discover -s tests -p "test_beyin.py"
```

`BEYIN_KAYNAK` açtığın resmî paketin klasörüdür. Testler geçici kasa kurar: görev açma, güncelleme, kapama, araya giren
değişiklik, özel ve hariç notlar, bozuk görev.
