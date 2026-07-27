# Feature Scope

Bu dokuman MVP ozelliklerini, kullanici akislarini ve kapsam disi maddeleri tanimlar.

## MVP Hedefi

Kullanici FastAPI tabanli Web/API urunune web arayuzu, Electron desktop kabugu veya HTTP API uzerinden bir video yukler, sistem kaynak dilde transcript uretir, secilen hedef dillere ceviri yapar, SRT dosyalarini hazirlar ve istege bagli olarak altyaziyi videoya gomer.

Ana deger:

- Kaynak transcript korunur.
- Birden fazla hedef dil desteklenir.
- Uzun videolar chunking ile islenebilir.
- Kullanici SRT veya rendered video indirebilir.

## Kullanici Akisi

1. Kullanici `/` arayuzunu veya Electron desktop arayuzunu acar.
2. Kullanici video dosyasi yukler.
3. Istege bagli proje adi girer; bos birakilirsa video dosyasi adi kullanilir.
4. Zorunlu kaynak dili aramali seciciden secer.
5. Bir veya birden fazla hedef dil secer.
6. Isterse ceviriyi kapatir; hedef diller manuel SRT yukleme slotlari olarak korunur.
7. Isterse ceviri modelini secer; secmezse varsayilan model kullanilir.
8. Sistem job olusturur ve kullaniciya `jobId` doner.
9. Kullanici job status ekranindan ilerlemeyi takip eder.
10. Is tamamlaninca ciktilari indirir.
11. Ceviri kapaliysa kullanici disarida cevrilmis hedef dil SRT dosyasini yukler.
12. Isterse source veya hedef dil subtitle segmentlerini duzenleyip edited cikti kaydeder.
13. Isterse hazir subtitle icin render tetikler ve rendered video indirir.
14. Uygulama yeniden acildiginda yarim kalmis aktif isler `interrupted` gorunur; kullanici kayitli projeler listesinden eski bir projeyi secip `Devam et` ile checkpoint'ten surebilir.
15. Artik gerekmeyen tamamlanmis veya failed projeleri onaydan sonra kalici olarak silebilir.

## Desteklenen Ciktilar

- Kaynak transcript JSON
- Kaynak transcript TXT
- Hedef dil transcript JSON
- Edited kaynak/hedef JSON
- Kaynak SRT
- Hedef dil SRT
- Edited kaynak/hedef SRT
- Opsiyonel burn-in video
- Edited MP4 video
- Render'dan ayrilmis sessiz MP4
- Render'dan ayrilmis AAC/M4A ses

## Upload Ozellikleri

Desteklenen formatlar:

- `.mp4`
- `.mov`
- `.webm`
- `.mkv`

Upload sonrasi dosya `JOBS_DIR` altinda guvenli proje slug klasorune kaydedilir:

```txt
/jobs/{projectSlug}/input/original_video.{ext}
```

Eski `jobs/{job_id}/` layout'i okunabilir kalir.

## Transcription

Sistem normalize edilmis audio uzerinden Groq ile transcription yapar.

Basari kriterleri:

- Source language metadata icine yazilir.
- Segmentlerde `id`, `start`, `end`, `text` bulunur.
- `source.json` ve `source.txt` uretilir.
- Uzun videolarda chunk ciktilari tek global transcript'e birlesir.
- Uzun video islerinde basarili transcription chunk'lari checkpointlenir; is kesilirse kullanici `Devam et` aksiyonuyla tamamlanan chunk'lari tekrar isletmeden devam edebilir.

## Translation

Kullanici birden fazla hedef dil secebilir.

Kullanici upload sirasinda ceviriyi kapatabilir. Bu modda sistem audio extraction, chunking, transcription, kaynak transcript/TXT ve `source.srt` uretimini tamamlar; hedef diller metadata'da kalir ama Groq translation, hedef translation JSON ve hedef SRT otomatik uretilmez. Kullanici daha sonra hedef dil icin disarida hazirladigi `.srt` dosyasini UI veya API uzerinden yukleyebilir.

Basari kriterleri:

- Her hedef dil icin ayri JSON uretilir.
- Kullanici upload sirasinda ceviri modeli secebilir; varsayilan model `qwen/qwen3-32b` olur.
- Secilebilir modeller `qwen/qwen3-32b`, `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `llama-3.1-8b-instant` ve `llama-3.3-70b-versatile` degerleridir.
- Secilen model bir batch'te basarisiz olursa backend otomatik fallback zincirindeki diger modelleri dener.
- Segment sayisi kaynak transcript ile ayni kalir.
- Her segmentte `id`, `start`, `end` korunur.
- Sadece `text` hedef dile cevrilir.
- Ceviri prompt'u komsu kaynak segmentleri kisa baglam olarak verir; model bu baglami yalnizca anlam, ton, zamir ve terim tutarliligi icin kullanir, ciktiya komsu segment metni eklemez.
- Backend ard arda farkli kaynak segmentlere ayni uzun cevirinin basildigi veya cevirinin kaynak segmente gore asiri uzadigi batch cevaplarini reddeder; bu durumda retry/split ve gerekirse model fallback davranisi calisir.
- Groq provider kullanildiginda uzun ceviri batch'leri segment sayisi ve tahmini token limitine gore olusturulur, partial checkpoint'e yazilir; hedef diller sirayla islenir, hedef dil icindeki eksik batch'ler kontrollu paralel calisir, kesilen islerde tamamlanmis segmentler korunur ve resume eksik kisimlardan devam eder.
- Backend Groq isteklerinden once secili modelin request/token limitlerine guvenlik payiyla gore bekler ve bekleme bilgisini progress detayinda gosterir; Groq 429 rate limit cevaplarinda kisa bir bekleme butcesi icinde ayni modelde tekrar dener, limit surerse modeli kisa cooldown'a alip rate-limit fallback sirasindaki modele gecer. Basarili alt batch'ler partial checkpoint'e yazildigi ve progress'e segment sayisi olarak yansidigi icin kullanici cevirinin ilerledigini gorebilir; `Devam et` aksiyonu bu parcalari tekrar cevirmez.
- Web arayuzu yaygin diller katalogundan hedef dil secer; backend/API kisa dil kodlariyla geriye donuk uyumlulugu korur.
- Ceviri kapaliysa ceviri modeli kullanilmaz ve progress'te cevirinin kapali oldugu gorulur.

## Subtitle Generation

Sistem kaynak ve hedef transcriptlerden SRT uretir.

Basari kriterleri:

- `source.srt` uretilir.
- Her hedef dil icin `{lang}.srt` uretilir.
- Timestamp formati SRT standardina uygundur.
- Uzun altyazilar otomatik olarak okunabilir cue'lara bolunur; hedef cue uzunlugu segment suresine gore adaptiftir: normal konusmada yaklasik 76 karakter, hizli konusmada 56 karakter, cok hizli konusmada 44 karakter kullanilir ve cok hizli cue'lar 48 karakter ust siniriyla tekrar kontrol edilir. Her cue tek satir olarak yazilir; satir sonlari bosluga normalize edilir ve yeterince kelimeli cue'lar ekranda yaklasik 2.4 saniyeden uzun kalmayacak sekilde ek parcalara bolunur.
- Yakin veya cakisan segmentlerde SRT zamanlari mumkun oldugunca ust uste bindirilmez.
- SRT dosyalari indirilebilir.

## Subtitle Editor

Kullanici subtitle generation tamamlandiktan sonra source veya hedef dil segmentlerini web arayuzunden duzenleyebilir.

Basari kriterleri:

- Source ve hedef diller icin editor acilabilir.
- Editor, generated/edited transcript segmentlerini degil aktif SRT cue'larini gosterir; otomatik bolunmus SRT cue'lari editor satiri olarak gorunur.
- Kullanici `subtitles/source.edited.srt`, hedef dil icin `subtitles/{lang}.edited.srt` veya metadata'da eksikse `subtitles/{lang}.srt` dosyasini elle ekleyip projeyi yeniden yuklediginde, gecerli SRT otomatik metadata'ya baglanir; bilinmeyen dil kodlari ve bozuk SRT'ler yok sayilir.
- Kullanici hedef dil SRT dosyasini UI veya `POST /jobs/{job_id}/subtitles/{lang}/upload` API'siyle yukleyebilir; bu dosya generated ciktinin ustune yazilmaz, aktif edited subtitle olur.
- Her cue'da `id`, baslangic timestamp, bitis timestamp ve text gorunur.
- Timestamp inputlari `HH:MM:SS,mmm` formatindadir.
- Kaydetme generated `transcripts/source.json`, `translations/{lang}.json` veya generated SRT dosyalarini overwrite etmez.
- Source editleri `edits/source.json` ve `subtitles/source.edited.srt` yazar.
- Hedef dil editleri `edits/{lang}.json` ve `subtitles/{lang}.edited.srt` yazar.
- Edited cikti kaydedildikten sonra download ve render icin aktif cikti edited dosyadir.
- Edit sonrasi ilgili dilde eski render linki stale kabul edilir ve yeni render alininana kadar gosterilmez.
- Cue ekleme, silme, duplicate id ve id renumbering reddedilir.

## Optional Rendering

Render varsayilan ana akis degildir; kullanici isterse calisir.

Basari kriterleri:

- Secilen dilin SRT dosyasi videoya gomulur.
- Cikti `renders/final_{lang}.mp4` olarak saklanir.
- Render her zaman sesli MP4 uretir; sessiz video ihtiyaci ayrica ses ayrirma akisiyle karsilanir.
- Kullanici desktop UI, vanilla Web UI veya API uzerinden asagidaki render presetlerini secebilir:
  - `Orijinal (GPU)` — kaynak cozunurluk/FPS korunur, GPU-only
  - `1080p 60fps (GPU)` — en fazla 1920x1080, 60fps, GPU-only
  - `1080p 30fps (GPU)` — en fazla 1920x1080, 30fps, GPU-only
  - `720p 60fps (GPU)` — en fazla 1280x720, 60fps, GPU-only
  - `720p 30fps (GPU)` — en fazla 1280x720, 30fps, GPU-only
  - `480p 30fps (GPU)` — en fazla 854x480, 30fps, GPU-only
  - `CPU Quality` — kaynak cozunurluk/FPS korunur, yalnizca CPU libx264
- API bos render body cagrilarinda kaynak (source) presetini kullanarak eski davranisi korur.
- Ayni job icin render devam ederken yeni render istegi 409 ile reddedilir; kullanici mevcut render bitince tekrar deneyebilir.
- GPU presetlerinde backend yalnizca `h264_nvenc`, `h264_qsv` veya `h264_amf` dener; GPU encoder bulunamazsa ya da tum GPU denemeleri hata verirse render failed olur, CPU fallback yapilmaz.
- `CPU Quality` API'ye `cpu_quality` presetini gonderir; backend kaynak cozunurluk/FPS'i koruyarak yalnizca CPU `libx264 -preset slow -crf 18` kullanir.
- Kaynak video herhangi bir presetin max cozunurlugundan dusukse buyutme yapilmaz; `min()` fonksiyonu ile kaynak boyutta kalir.
- Tum scale filtreleri `force_divisible_by=2` kullanir; H.264 encoderlarinda tek sayili boyuttan kaynaklanan hatalar onlenir.
- Kullanici render icin altyazi stilini secebilir: klasik beyaz, siyah bant, sari vurgu ve buyuk sosyal medya stili. Stil secilmezse backend kutusuz, kalin beyaz yazi, siyah outline/golge ve daha kucuk fontlu klasik beyaz ASS stilini uygular.
- Kullanici render altyazisinin serbest X/Y konumunu, font boyutunu, yazi/outline/arka plan rengini ve arka plan bandini ayarlayabilir.
- Stil ayarlari yalnizca videoya gomulen MP4 render'i etkiler; SRT ve JSON ciktilari duz kalir.
- Desktop UI render panelinde secilen stili simule eden kaynak aspect ratio'suna duyarlı onizleme alani gosterir; canli video onizlemede altyazi konumu ve genisligi videonun gercek gorunen alanina gore hesaplanir, thumbnail fallback'te job'un kaynak videosundan cekilen gercek thumbnail kullanilir (job video dosyasi yoksa gradient/noise fallback). Kucuk frame'de de editordeki gercek ilk cumle metni gosterilir.
- Render basarisiz olursa (ornek: GPU encoder bulunamadi, tek sayili boyut vb.) Active Job barinin ortasinda kirmizi pulsing bir uyari indikatoru gosterilir; tiklaninca okunabilir hata aciklamasi acilir. Bu gosterim job status'undan bagimsiz `renderError` state'e baglidir — `loadJob` yeniden fetch etseve `subtitle_generated` donse bile gorsel kaybolmaz.
- Ayni dil icin yeni render baslatildiginda onceki render linki ve o render'dan uretilmis ses ayrirma ciktilari stale kabul edilir; eski `renders/final_{lang}.mp4`, yeni `separated/{lang}/` klasoru ve geriye uyumlu eski `separated/final_{lang}.silent.mp4` / `separated/final_{lang}.audio.m4a` dosyalari silinir.
- Render MP4 ve separated indirme linkleri tarayici/Electron cache'inden eski dosya gelmemesi icin cache-busting query parametresi kullanir; backend bu download response'lari icin `Cache-Control: no-store` doner.
- Render veya edited MP4 hazir olan diller vanilla Web UI'da render aksiyon satirindan ayri `Video düzenleme` panelinde, desktop React UI'da ise Studio Onizleme ayar kolonundaki kompakt `Video düzenleme` alaninda listelenir; `Videoyu düzenle` aksiyonu vanilla Web UI'da `/#edit/{job_id}/{lang}`, desktop React UI'da `/desktop#edit/{job_id}/{lang}` hash route'una gider ve ayri video edit calisma alanini acar. Uygun video yoksa bu alan gosterilmez.
- Video edit calisma alaninda kullanici kompakt ve merkezli aktif preview MP4 onizlemesini gorebilir, onizlemedeki videoyu indirebilir, editleri resetleyebilir, onizlemedeki videodan ses ayirabilir, mevcut audio stream'i farkli bir ses dosyasiyla degistirebilir, ek video klipleri listeye ice aktarip tikladigi klibi aktif preview kaynagi yapabilir, aktif preview videosunun arkasina kalan importlari birlestirebilir, `Kes` panelinde iki tutamakli trim range ile yalnizca kesme uygulayabilir ve `Hız` panelinde 0.25x, 0.5x, 1x, 1.25x, 1.5x, 2x veya 4x presetleriyle yalnizca hiz uygulayabilir.
- Video birlestirme UI'i `İçe aktar -> klip sec -> sırala -> Uygula` akisi kullanir. Secilen destekli videolar listeye eklenir; klibe tiklaninca dosya backend'e `POST /jobs/{job_id}/edit/{lang}/imports` ile kaydedilir ve aktif preview kaynagi olur. Kullanici klipleri surukle-birak veya yukari/asagi butonlariyla siralayabilir, tek tek kaldirabilir ve `Uygula` ile aktif preview videosunu ilk klip, aktif import disindaki importlari append listesi kabul eden concat akisini baslatir. Basarili concat sonrasi gecici liste temizlenir.
- `Kes` icin `Uygula` aksiyonu endpoint istegi gondermeden once secili araligi gosteren native onay ister; tum video seciliyse istek gondermez. `Hız` icin `Uygula` aksiyonu endpoint istegi gondermeden once secili hizi gosteren native onay ister; `1x` seciliyse istek gondermez.
- Desktop UI `Kes` veya `Hız` uygulamadan once `GET /health` icindeki dogrulanmis edit GPU encoder bilgisini kontrol eder; GPU yoksa kullaniciya CPU ile devam onayi sorar. Kullanici onay verirse backend'e `allow_cpu_fallback: true` gonderilir ve edit `libx264` ile daha yavas da olsa tamamlanabilir; onay verilmezse istek gonderilmez. API kullanicilari bu alani gondermedikce eski GPU-only transform davranisi korunur.
- Edit view ana dashboard kartlarini, preview panelini ve subtitle editor grid'ini ayni anda gostermez; `Geri` aksiyonu `#job/{job_id}` hash'ine doner. Direkt edit hash'iyle acilista metadata yuklenir; ilgili dilde render veya edited MP4 yoksa okunabilir hata ve geri aksiyonu gosterilir.
- Farkli ses aksiyonu ayri manuel onay butonu gerektirmez; dosya secimi yapilinca replace-audio endpoint'i otomatik cagrilir. Video ekleme aksiyonu dosyalari once ice aktarilan klip listesine ekler; desteklenmeyen uzanti listeye alinmaz ve hata UI'da okunabilir gosterilir.
- Edit ciktisi her dil icin tek aktif `edited/{lang}/final.mp4` dosyasidir; yeni editler onizlemede aktif olan import/edited/render kaynagi uzerinden baslar. Basarili edit sonrasi preview `edited/{lang}/final.mp4` dosyasina gecer.
- Farkli ses yukleme mix yapmaz; mevcut audio stream'i dis sesle degistirir.
- UI kesme ve hizlandirmayi ayni aksiyonda birlestirmez; kullanici iki islemi istiyorsa aktif edited video uzerinde sirayla uygular. API seviyesinde kesme ve hizlandirma ayni istekte verilirse backend once kesme, sonra hiz uygulama davranisini korur.
- Edit ciktisi degisince ayni dilin separated ciktilari stale kabul edilip temizlenir.
- Render failure transcript ve SRT dosyalarini bozmaz.
- Desktop UI render sirasinda ffmpeg progress bilgisinden dolan render barini gosterir.
- Desktop UI son render bilgisinde preset, kullanilan encoder ve varsa stil presetini gosterir.
- Render veya aktif import/edit kaynagi hazir olan her dil icin kullanici edit calisma alanindan `Sesi Ayir` aksiyonunu calistirabilir.
- Ses ayrirma onizlemedeki aktif MP4 uzerinden `separated/{lang}/video.mp4` ve `separated/{lang}/audio.m4a` uretir.
- Kaynak render'da audio stream yoksa ses ayrirma okunabilir hata verir ve render/SRT/transcript ciktilarini bozmaz.

## Job Status Ekrani

Kullanici su bilgileri gorebilmelidir:

- API erisilebilirlik durumu
- ffmpeg/ffprobe hazirlik durumu
- Job status
- Failed veya interrupted islerde devam etme aksiyonu
- Uygulama kapanip yeniden acildigi icin yarim kalan aktif islerde okunabilir interrupted hata mesaji
- Desktop UI'da upload, audio, chunk, transcription, translation, subtitle ve render adimlari icin yesil dolan progress barlari
- Kaynak dil
- Hedef diller
- Hata mesaji
- Hazir ciktilar
- Render durumu
- Desktop UI'da uzun teknik hata detaylari panelleri yatay genisletmeden kisa ozet ve sinirli detay alaniyla gorunur.

## Web UI

Ilk arayuz tek sayfalik kontrol panelidir.

Basari kriterleri:

- `/` endpoint'i arayuzu HTML olarak servis eder.
- Arayuz API ve ffmpeg hazirlik durumunu yesil/kirmizi indikatorlerle gosterir.
- Kullanici arayuzden video upload edebilir.
- Kullanici upload sirasinda proje adi girebilir.
- Kullanici kaynak dili serbest metin yerine aramali seciciden zorunlu olarak secer.
- Kullanici hedef dilleri aramali coklu seciciden secer ve secimler chip olarak gorunur.
- Kullanici ceviri modeli dropdown'undan model secebilir ve secim upload payload'ina eklenir.
- Secili ceviri modeli topbar durum alaninda `{model} modeli kullaniliyor` seklinde anlik gorunur.
- Arayuz `GET /jobs` ile kayitli projeleri listeler.
- Kullanici kayitli proje secerek mevcut job metadata'sini yukleyebilir.
- Kullanici kayitli projeyi native onaydan sonra silebilir; devam eden projelerde silme aksiyonu pasiftir ve backend 409 ile korur.
- Kullanici mevcut `job_id` girerek job takip edebilir.
- Status otomatik yenilenir.
- Hazir ciktilar indirilebilir link olarak gorunur.
- Subtitle hazir oldugunda render butonlari gorunur.
- Subtitle hazir oldugunda source ve hedef dil segmentleri editor bolumunde duzenlenebilir.
- API hata mesajlari arayuzde okunabilir sekilde gorunur.

## Desktop UI

Electron + React desktop UI ilk tur kapsamindadir.

Basari kriterleri:

- `npm run desktop:dev` Electron penceresini acar ve FastAPI backend'i local child process olarak baslatir.
- Renderer backend durumunu, API health sonucunu ve ffmpeg hazirligini gosterir.
- Kullanici desktop arayuzunden video upload edebilir.
- Kullanici desktop arayuzunden upload sirasinda ceviri modeli secebilir.
- Secili ceviri modeli topbar'in saginda `{model} modeli kullaniliyor` seklinde anlik gorunur.
- Hedef diller kapali duran bir dropdown butonuyla secilir; her secimden sonra liste kapanir, tekrar acilip ek dil secilebilir ve secili dil tekrar secilirse listeden kaldirilir.
- Desktop ciktilari varsayilan olarak `Documents/YaverSub/jobs` altina yazilir; eski AppData desktop job'lari ilk varsayilan acilista buraya tasinir.
- Kullanici desktop arayuzunde aktif cikti klasorunu gorebilir, klasoru acabilir ve `JOBS_DIR` env override'i yoksa farkli bir klasor secebilir.
- Kayitli projeler `GET /jobs` ile listelenir ve secilebilir.
- Kayitli projeler listesinde tamamlanmis veya failed projeler native onaydan sonra silinebilir; aktif job'larda silme butonu pasiftir.
- Aktif job status'u polling ile yenilenir.
- Workflow adimlari `metadata.extra.progress` varsa gercek stage yuzdeleriyle, yoksa status sirasina gore kaba tamamlanma gorunumuyle gosterilir.
- Upload formu byte progress'i gosterir; backend audio/render icin ffmpeg progress, chunk/transcription/SRT icin tamamlanan is sayaclarini, translation icin batch ve partial checkpoint segment ilerlemesini metadata'ya yazar.
- Hazir ciktilar metadata'ya gore indirilebilir.
- Subtitle hazirsa render aksiyonlari gorunur.
- Subtitle editor temel segment listeleme/duzenleme/kaydetme akisini destekler; mevcut vanilla editorun tum ayrintili UX davranisini birebir tasima sonraki UI turundadir.
- FastAPI `GET /desktop` route'u React build varsa desktop renderer'i servis eder; `GET /` mevcut vanilla UI olarak kalir.

## Desktop yt-dlp Video Indirici

Desktop React arayuzu, mevcut proje yuzeyinden ayri bir `Indirici` calisma alani sunar. Vanilla Web UI degismez.

Basari kriterleri:

- Kullanici yalnizca public HTTP/HTTPS tekil video URL'lerini onizleyebilir; private/loopback adresler, credentials, playlist, cookie ve hesap oturumu desteklenmez.
- Kullanici `best_mp4`, `mp4_1080`, `mp4_720` veya `m4a` preset'lerinden tam olarak birini secer.
- Baslangic ve bitis dakika, saniye ve milisaniye alanlariyla girilebilir. Dakika negatif olamaz; saniye `0..59`, milisaniye `0..999` araligindadir.
- Bitis icin `Videonun sonuna kadar` secilebilir; bu durumda bitis alanlari pasif olur ve acik uclu yt-dlp araligi kullanilir. UI keyframe kaynakli yaklasik kesim notunu gosterir.
- Renderer uzaktaki videoyu oynatmaz. Backend tarafindan public oldugu dogrulanan thumbnail yalnizca onizleme amaciyla gosterilebilir.
- Varsayilan cikti klasoru `Documents/YaverSub/downloads` olur; kullanici klasoru secebilir ve acabilir.
- Desktop once dogrulanmis uygulama-yonetimli yt-dlp kopyasini kullanir. Bu kopya yoksa sistem `PATH`'indeki executable'i bulur, sabit `--version` cagrisi ile dogrular, kaynagini ve gercek yolunu UI'da gosterir.
- Sistem yt-dlp kopyasi YaverSub tarafindan degistirilmez veya guncellenmez. YaverSub-yonetimli kurulum ve guncelleme kullanicinin acik onayini gerektirir; bu kopya mevcut oldugunda sistem kopyasindan once gelir.
- Uygulama-yonetimli yt-dlp icin acilis denetimi 24 saatlik cache kullanir ve otomatik guncelleme yapmaz.
- Aktif indirme ilerlemesi bir saniyelik polling ile izlenir; kullanici iptal edebilir, basarisiz veya yarim kalmis kaydi yeniden deneyebilir.
- Ayni anda yalnizca bir indirme aktif olabilir. Uygulama kapanirken aktif surec durdurulur ve kayit `interrupted` olur.
- Tamamlanan MP4 dosyasi yeni bir YaverSub projesine kopyalanabilir; kaynak indirme tasinmaz veya silinmez. M4A icin proje import aksiyonu sunulmaz.
- Indirme gecmisi, kaynak URL ve yerel ciktilar hassas kullanici verisidir ve public repoya alinmaz.

## MVP Disi

- Kullanici hesabi
- Odeme sistemi
- Speaker diarization
- Batch processing
- Cloud storage
- Real-time progress streaming
- WebVTT veya ASS export
- Python runtime bundling ve installer seviyesinde dagitim
