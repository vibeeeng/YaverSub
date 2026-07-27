# Tech Decisions

Bu dokuman MVP icin teknoloji kararlarini ve entegrasyon sinirlarini tanimlar.

## Runtime

- Dil: Python
- Runtime: CPython 3.11+
- Urun sekli: Web + API + Electron desktop kabugu
- Is modeli: background job
- Depolama: local filesystem + JSON metadata

Ilk surum tek sunucu varsayimiyla tasarlanir. Bu nedenle Redis, Postgres, object storage ve ayri worker cluster MVP disidir.

## Backend

Backend framework karari FastAPI'dir.

Uygulama su sorumluluklari ustlenir:

- Tek sayfalik web arayuzunu servis etme
- Upload kabul (`python-multipart`)
- Job olusturma
- Kayitli proje/job listeleme
- Kayitli proje/job silme
- Job metadata yonetimi
- Background pipeline tetikleme
- Dosya indirme endpoint'leri
- Render endpoint'i

Uzun suren ffmpeg ve Groq islemleri HTTP request lifecycle icinde bekletilmez.

Backend process yeniden basladiginda eski FastAPI `BackgroundTasks` worker'lari yasamaz. Bu nedenle startup sirasinda `JOBS_DIR` altindaki aktif status'lu isler `interrupted` yapilir; partial transcript/translation checkpoint dosyalari silinmez ve `POST /jobs/{job_id}/resume` mevcut checkpoint'lerden devam eder.

## Frontend

Ilk arayuz repo icinde `app/static/index.html` olarak tutulur.

Kararlar:

- Vanilla HTML/CSS/JS kullanilir.
- React, Jinja veya baska frontend dependency eklenmez.
- Build step yoktur.
- Arayuz `GET /` ile servis edilir.
- Arayuz mevcut API endpointlerini `fetch` ile kullanir.
- Kayitli projeler listesi `GET /jobs` ile yuklenir.
- Kayitli proje silme `DELETE /jobs/{job_id}` ile yapilir; onay UI tarafinda native confirm ile alinir.
- Kaynak ve hedef dil secimi vanilla JS aramali modal ile yapilir; kaynak dil UI'da zorunludur.
- Subtitle editor ayni `index.html` icinde vanilla JS ile calisir; ek frontend dependency veya build tooling eklenmez.

Desktop arayuz icin ek kararlar:

- Electron + React + Vite kullanilir.
- Electron Forge paketleme iskeleti vardir.
- Electron main process FastAPI'yi local child process olarak baslatir.
- Renderer `nodeIntegration: false` ve `contextIsolation: true` ile calisir.
- Renderer Node API kullanmaz; preload sadece gerekli backend bilgisini expose eder.
- React kaynaklari `desktop/renderer/` altindadir.
- Renderer build ciktisi `app/static/desktop/` altina yazilir ve generated/ignored kabul edilir.
- FastAPI `GET /desktop` ile build varsa React renderer'i servis eder; mevcut `GET /` vanilla Web UI olarak kalir.
- Desktop `JOBS_DIR` env override'i yoksa kullanicinin sectigi cikti klasorunu, o da yoksa `Documents/YaverSub/jobs` varsayilanini kullanir; eski `userData/jobs` klasoru ilk varsayilan acilista yeni konuma tasinir.
- Desktop cikti klasoru secimi Electron `settings.json` icinde userData altinda saklanir; degisiklik backend'i yeni `JOBS_DIR` ile yeniden baslatir.
- Renderer favicon'u HTML icinde data URI olarak tanimlanir; FastAPI `/favicon.ico` icin bos 204 response doner.
- Dev server proxy `/health` ve `/jobs` isteklerini `YAVERSUB_BACKEND_URL` veya varsayilan `http://127.0.0.1:8000` hedefe yonlendirebilir. Electron icinde renderer dinamik backend URL bilgisini preload koprusunden alir ve bu bilgi hazir olmadan API istekleri baslatmaz; tarayicida dogrudan `/desktop` acilirsa mevcut origin fallback olarak kullanilir.
- Electron dev modunda Vite renderer origin'i ile random FastAPI backend portu farkli oldugu icin backend yalnizca `localhost` ve `127.0.0.1` loopback origin'lerine CORS izni verir.

## yt-dlp Downloader Architecture

Indirici Electron, FastAPI ve React katmanlarini mevcut sorumluluk sinirlarinda kullanir:

- Electron main process resmi yt-dlp stable GitHub release metadata'sini denetler, desteklenen platform asset'ini ve `SHA2-256SUMS` checksum'unu indirir, SHA-256 dogrulamasindan sonra staged dosyayi calistirarak surumunu kontrol eder ve atomik swap yapar. Basarisiz swap eski executable'a geri doner.
- Executable cozumleme sirasi uygulama-yonetimli kopya, ardindan sistem `PATH` fallback'idir. PATH girdileri shell kullanmadan taranir, bulunan gercek dosya yolu mevcut zaman sinirli `--version` kontrolunden gecer ve kaynak/yol status payload'inda doner.
- Sistem fallback'i salt-okunur kabul edilir: install/update yalnizca `userData/tools/yt-dlp` altindaki uygulama-yonetimli hedefe yazar ve sistem executable'ini hicbir zaman silmez, tasimaz veya overwrite etmez.
- Otomatik denetim 24 saat cache'lidir. Kurulum ve guncelleme yalnizca dar preload IPC metotlari uzerinden ve kullanicinin acik onayiyla baslatilir; sessiz otomatik update yoktur.
- Electron backend child process'ine secilen dogrulanmis yt-dlp yolunu `YAVERSUB_YTDLP_PATH` olarak, ayrica `YAVERSUB_DOWNLOADS_DIR` ve `YAVERSUB_DOWNLOAD_STATE_DIR` yollarini aktarir. Download varsayilanlari `Documents/YaverSub/downloads` ve `userData/downloads` kokleridir.
- FastAPI `/downloads` router'i preview, olusturma, listeleme, durum, iptal, retry ve proje import endpoint'lerini saglar. Proje import'u tamamlanmis MP4'u mevcut `JobStore` ve `Pipeline` akisina kopyalayarak ekler.
- yt-dlp `shell=False` ile, `--no-config` ve `--no-playlist` zorlamalariyla calisir. Preset format selector'lari backend'de sabittir; renderer serbest komut argumani gonderemez.
- Renderer dakika/saniye/milisaniye alanlarini decimal saniyeye cevirir. Bounded aralik `*start-end`, explicit `end_at_media_end=true` ise resmi yt-dlp acik uclu sozdizimi `*start-inf` olarak komuta eklenir; `null` bitis tek basina acik uclu anlamina gelmez.
- URL dogrulamasi scheme, credentials, DNS ve cozumlenen tum IP'lerin global olmasini kontrol eder. Preview thumbnail URL'si de ayni public-ag kuralindan gecmeden renderer'a donmez.
- Kayitlar `YAVERSUB_DOWNLOAD_STATE_DIR` altinda UUID adli JSON dosyalarina atomik yazilir. Startup aktif kayitlari `interrupted` yapar; `.part` dosyalari korunur ve retry kaldigi yerden devam edebilir.
- Dosya acma IPC'leri yalnizca tamamlanmis kaydin gercek yolunu state'ten okur ve yolun aktif download kokunde kaldigini dogrular.

## Groq API

Groq iki ayri amacla kullanilir:

- Speech-to-Text: audio transcription
- Translation: chat completion ile segment bazli ceviri

Transcription tarafinda hedef:

- timestamp'li segment ciktisi almak
- mumkunse kaynak dili otomatik tespit etmek
- kullanici `source_lang` verdiyse bunu oncelikli kullanmak
- `response_format="verbose_json"` ve `timestamp_granularities=["segment", "word"]` kullanmak

Translation tarafinda hedef:

- upload/API tarafindan `translation_enabled=false` gonderildiginde Groq chat translation'i hic baslatmamak; hedef dilleri metadata'da manuel SRT yukleme/render slotlari olarak korumak
- segment listesini hedef dile cevirmek
- upload/API tarafindan secilen Groq chat modelini kullanmak; `translation_model` verilmezse geriye uyumluluk icin `GROQ_CHAT_MODEL` degerini, katalog disiysa varsayilani kullanmak
- birden fazla hedef dil varsa her dili sirayla, onceki dil tamamen bittikten sonra cevirmek; tek Groq chat completion isteginde birden fazla hedef dil istememek
- hedef dil kodunu bilinen katalogdaki insan okunur adla prompt'a eklemek
- her cevrilecek segment icin tum transcript'ten alinan onceki/sonraki kisa segment baglamini modele vermek; bu baglam yalnizca anlam, ton, zamir ve terim tutarliligi icindir, cevapta yalnizca mevcut segmentin cevirisi istenir
- segment sayisini korumak
- `id`, `start`, `end` alanlarini degistirmemek
- yalnizca `text` alanini degistirmek
- segment metnindeki soru, komut veya modele hitap eden ifadeleri cevaplamamak/uygulamamak; bunlari sadece hedef dile cevirmek
- uzun transcript'lerde segmentleri varsayilan en fazla 24 segment ve 1200 tahmini tokenlik batch'ler halinde cevirerek istek boyutunu sinirlamak; token tahmini prompt sabit maliyeti, JSON/context overhead'i ve completion rezerviyle muhafazakar hesaplanir; checkpoint'li pipeline'da ayni hedef dil icinde varsayilan en fazla 3 batch'i paralel calistirarak uzun video cevirisini hizlandirmak
- her Groq translation isteginden once modelin RPM/TPM/RPD/TPD limit profilini dikkate alan uygulama ici rate limiter ile request ve tahmini token butcesi ayirmak; limiter profil limitlerinin tamamini degil yaklasik %80'ini kullanarak paralel worker'lar icin guvenlik payi birakir, bekleme gerekiyorsa progress detail'e bildirir
- Groq 429 `rate_limit_exceeded` cevaplarinda `retry-after` header'ini veya hata mesajindaki `Please try again in ...` suresini okuyup kisa beklemelerde ayni modelde tekrar denemek
- Groq'un istedigi tek bekleme `GROQ_RATE_LIMIT_MAX_WAIT_SECONDS` degerini asarsa, uygulama ici limiter beklemesi bu siniri asarsa veya bir top-level batch icindeki toplam bekleme `GROQ_RATE_LIMIT_MAX_BATCH_WAIT_SECONDS` butcesini doldurursa partial checkpoint'i koruyup siradaki rate-limit fallback modelini denemek
- 429 devam ederse ayni modelde batch'i uzun sure kucultmek yerine modeli kisa cooldown'a alip fallback modeline gecmek; basarili alt batch'leri partial checkpoint'e hemen yazmak ve checkpoint yazildiginda progress'i segment sayisiyla guncellemek
- eksik/uyumsuz batch cevaplarini, bozuk JSON'u ve Groq `json_validate_failed` JSON generation hatasini retry etmek ve gerekirse daha kucuk segment gruplarina bolerek yeniden denemek
- farkli kaynak segmentler icin ayni uzun ceviri metninin ard arda tekrar ettigi veya ceviri metninin kaynak segmente gore asiri uzadigi batch cevaplarini kalite hatasi sayip ayni retry/split mekanizmasina sokmak
- Groq JSON mode tek segmentte de validator hatasi uretirse once tek-segment JSON semasi, son care olarak sadece o segment icin duz metin chat fallback'i kullanmak; id/timestamp alanlari modelden alinmaz, kaynak segmentten korunur
- secili model bir batch'te tum retry/split davranisindan sonra basarisiz olursa `qwen/qwen3-32b`, `openai/gpt-oss-20b`, `openai/gpt-oss-120b`, `llama-3.1-8b-instant`, `llama-3.3-70b-versatile` sirasini secili modeli tekrar etmeden denemek
- Groq SDK default retry'i kapatilir; timeout ve retry davranisi uygulama kodundaki explicit retry/backoff akisiyle yonetilir
- Transcription ve translation istekleri ayri timeout env degerleri kullanir; timeout sonrasi retry denenir ve nihai hata metadata'ya yazilir

Groq API key ortam degiskeninden okunur:

```txt
GROQ_API_KEY
```

Ceviri modeli katalogu `app/translation_models.py` icinde tutulur. API `GET /translation-models` ile bu katalogu doner; `POST /jobs` bilinmeyen `translation_model` degerlerini 400 ile reddeder. Fallback kullanimlari `metadata.extra.translation_model_usage[lang]` altinda kaydedilir.

## ffmpeg

ffmpeg uc yerde kullanilir:

- Video dosyasindan normalize edilmis audio uretmek
- Istege bagli olarak SRT dosyasini videoya burn-in yapmak
- Hazir rendered MP4 uzerinden sessiz MP4 ve ayri AAC/M4A ses ciktisi uretmek
- Onizlemede aktif olan import, edited MP4 veya render MP4 uzerinden replace-audio, concat, ses ayirma ve trim/speed edit ciktisi uretmek
- Audio extraction ve render sirasinda `-progress pipe:1` ciktisi okunarak metadata progress yuzdesi guncellenir.

Audio normalize komutu:

```bash
ffmpeg -y -i input.mp4 -vn -acodec pcm_s16le -ar 16000 -ac 1 audio.wav
```

Render komutu konsept olarak:

```bash
ffmpeg -y -i input.mp4 -vf subtitles=subtitle_en.srt -c:v <encoder> -c:a aac final_en.mp4
```

Backend render sirasinda SRT/JSON ciktilarini degistirmeden aktif SRT'den gecici ASS dosyasi uretir ve ayni `subtitles=` filtresiyle onu burn-in yapar. Kullanici stil secmezse default `classic_white` stili kullanilir: `Arial`, bold, 36 font boyutu, beyaz yazi, siyah outline/golge ve kutusuz arka plan. Serbest X/Y konumu ASS `\pos()` override'i ile, renk/font/bant ayarlari ASS style alaniyla uygulanir.

Render her zaman sesli MP4 uretir ve ffmpeg audio icin `-c:a aac` kullanir. Eski istemciler render request icinde `include_audio` gonderirse backend bu alani yok sayar.

Ses ayrirma komutlari konsept olarak:

```bash
ffmpeg -y -i final_en.mp4 -map 0:v:0 -c:v copy -an final_en.silent.mp4
ffmpeg -y -i final_en.mp4 -map 0:a:0 -c:a aac final_en.audio.m4a
```

Video edit komutlari shell string olarak degil liste argumanlariyla kurulur. Aktif edit kaynagi metadata'daki `extra.active_edit_source[lang]` import secimini, sonra `files.edited_videos[lang]`, sonra `files.renders[lang]` alanini izler. Import dosyalari `edited/{lang}/inputs/imports/` altinda saklanir ve `extra.edit_imports[lang]` listesinde `{id, name, path, size}` olarak tutulur. `replace-audio` video stream'i copy eder, dis sesi AAC olarak encode eder ve `-shortest` ile kisa tarafa gore sonlandirir. `concat` aktif preview videosunu ilk klip kabul eder, aktif import'u append listesinden cikarir ve kalan importlari sirayla ekler; uyumsuz girdilerde libx264/AAC normalize fallback uygular. `transform` `trim/setpts` ve `atrim/asetpts/atempo` filter zinciriyle once keser, sonra video ve sesi birlikte hizlandirir/yavaslatir. `transform` video encode icin once GPU H.264 encoder dener (`h264_nvenc`, `h264_qsv`, `h264_amf`); request `allow_cpu_fallback=false` veya alan yoksa uygun GPU encoder yoklugunda ya da GPU encode hatasinda CPU fallback yapmaz. `allow_cpu_fallback=true` ise GPU bulunamadiginda veya GPU encode basarisiz oldugunda `libx264` ile yeniden dener. Basarili mutating edit `files.edited_videos[lang]` ve `extra.active_edit_source[lang] = {"kind": "edited"}` yazar; basarili transform kullanilan encoder'i `metadata.extra.edit_settings[lang].encoder` altina yazar. `atempo` 0.25-4.0 hiz araligini desteklemek icin gerekirse birden fazla filtreye bolunur.

Render presetleri serbest bitrate veya codec girdisi acmadan backend enum'u ile sinirlanir:

- `source`: GPU render modudur; kaynak cozunurluk/FPS korunur, mevcut subtitles burn-in komutu kullanilir.
- `cpu_quality`: CPU kalite modudur; kaynak cozunurluk/FPS korunur, `libx264 -preset slow -crf 18` kullanilir.
- `hd_720p_30`: API geriye uyumlulugu icin kabul edilir; aspect ratio korunarak en fazla 1280x720, 30fps, H.264 MP4 ve GPU-only calisir.
- `fullhd_1080p_30`: API geriye uyumlulugu icin kabul edilir; aspect ratio korunarak en fazla 1920x1080, 30fps, H.264 MP4 ve GPU-only calisir.

Gercek implementasyonda ffmpeg argumanlari shell string olarak degil liste olarak kurulur; path escaping, subtitle filter escaping ve preset scale/fps filter chain birlestirme zorunludur.

Render v1 encoder karari:

- Backend otomatik encoder modu kullanir; API veya UI kullanicisina manuel ffmpeg/codec ayari acilmaz.
- UI yalnizca `GPU render` (`source`) ve `CPU Quality` (`cpu_quality`) seceneklerini gosterir; eski 720p/1080p presetleri UI'dan gizlenmistir.
- GPU presetlerde H.264 encoder onceligi `h264_nvenc`, `h264_qsv`, `h264_amf` seklindedir.
- GPU encoder bulunamazsa veya smoke test/gercek render denemelerinin tumu hata verirse render failed olur; CPU `libx264` fallback yapilmaz.
- `cpu_quality` presetinde yalnizca CPU `libx264` kullanilir.
- Encoder listesi `ffmpeg -hide_banner -encoders` ciktisindan parse edilir.
- GPU encoder'lar kisa 256x256 lavfi smoke testinden gecirilir; smoke testten gecmeyen GPU encoder aday listesinden cikarilir. Bu boyut, NVENC gibi GPU encoder'larin cok kucuk 16x16 test girdisini reddedip yanlis negatif GPU sonucu uretmesini onler.
- Subtitle burn-in filter zinciri CPU tarafinda kalir; v1 GPU decode, VAAPI veya GPU subtitle filter yolu denemez.
- Render style UI/API ayarlari sadece burn-in MP4'u etkiler; style verilmezse backend default ASS stili uygulanir. SRT, transcript JSON ve download formatlari stilli formata donusturulmez.
- Sessiz video ve ayri ses dosyasi render ayari degildir; yalnizca hazir rendered MP4 uzerindeki `POST /jobs/{job_id}/separate/{lang}` akisiyle uretilir.
- `GET /health` response'u geriye uyumlu mevcut alanlara ek olarak `render_encoders.available`, `render_encoders.preferred`, `edit_transform_encoders.available`, `edit_transform_encoders.preferred` ve `edit_transform_encoders.gpu_available` alanlarini donebilir.

## Dosya Sistemi

Tum job verileri local `JOBS_DIR` altinda saklanir. `JOBS_DIR`, izin verilen proje depolama kokudur; Desktop gibi baska bir kok istenirse `.env` icinde bu degere mutlak path verilir. Indirilen medya `YAVERSUB_DOWNLOADS_DIR`, indirme kayitlari `YAVERSUB_DOWNLOAD_STATE_DIR` altinda birbirinden ayri tutulur.

Kurallar:

- Yeni job'lar proje adindan uretilen guvenli slug klasorunde izole edilir.
- Ayni proje slug'i varsa yeni klasor `-2`, `-3` gibi suffix alir.
- Eski `job_<uuid>` klasorleri okunabilir kalir.
- Internal `job_id` API ve metadata kimligi olarak korunur.
- Original video overwrite edilmez.
- Source transcript overwrite edilmez.
- Translation dosyalari hedef dile gore ayrilir.
- Edited subtitle JSON/SRT dosyalari generated ciktilari overwrite etmeden `edits/` ve `subtitles/*.edited.srt` altinda saklanir.
- Manuel SRT benimseme yalnizca `subtitles/source.edited.srt`, `subtitles/{lang}.edited.srt` ve metadata'da eksik hedef altyazi icin `subtitles/{lang}.srt` adlarini tarar; `lang` job `target_languages` icinde olmali ve SRT parse edilebilir, cue zamanlari gecerli olmalidir.
- UI/API ile yuklenen manuel SRT dosyalari `subtitles/source.edited.srt` veya `subtitles/{lang}.edited.srt` olarak saklanir; hedef dil job `target_languages` icinde olmali, uzanti `.srt` olmali ve icerik parse edilebilir/bos olmayan SRT olmalidir.
- Onizlemede aktif videodan ayrilan sessiz MP4 ve ses M4A ciktilari `separated/{lang}/video.mp4` ve `separated/{lang}/audio.m4a` olarak saklanir ve metadata'da `files.separated_videos` ile `files.separated_audios` alanlarina yazilir.
- Edited MP4 ciktisi her dil icin `edited/{lang}/final.mp4` olarak saklanir ve metadata'da `files.edited_videos[lang]` alanina yazilir. Upload edilen edit girdileri `edited/{lang}/inputs/` altinda, import videolari `edited/{lang}/inputs/imports/` altinda tutulur. Aktif kaynak secimi `extra.active_edit_source[lang]` ile, import listesi `extra.edit_imports[lang]` ile saklanir; aktif edit ciktisi degistiginde ayni dilin separated ciktilari stale kabul edilir. Reset edited final'i ve aktif kaynak secimini temizler, import dosyalarini silmez.
- Metadata guncellemeleri mumkun oldugunca atomik yapilir; Windows dosya kilidi yarismalarinda `replace` kisa retry ile tekrar denenir.
- Proje silme hard delete'tir; backend aktif status'teki isleri silmez ve silme oncesi proje klasorunun `JOBS_DIR` icinde kaldigini resolve ederek dogrular.

Onerilen environment:

```txt
JOBS_DIR=./jobs
YAVERSUB_PYTHON=
MAX_UPLOAD_MB=2000
CHUNK_DURATION_SECONDS=240
CHUNK_OVERLAP_SECONDS=3
GROQ_MAX_AUDIO_MB=25
GROQ_TRANSCRIPTION_MODEL=whisper-large-v3-turbo
GROQ_CHAT_MODEL=qwen/qwen3-32b
GROQ_TRANSCRIPTION_TIMEOUT_SECONDS=180
GROQ_TRANSLATION_TIMEOUT_SECONDS=120
GROQ_TRANSLATION_BATCH_SIZE=24
GROQ_TRANSLATION_MAX_BATCH_TOKENS=1200
GROQ_TRANSLATION_MAX_WORKERS=3
GROQ_RATE_LIMIT_MAX_WAIT_SECONDS=90
GROQ_RATE_LIMIT_MAX_BATCH_WAIT_SECONDS=120
JOB_STALE_SECONDS=900
```

Repo kokundeki `.env.example`, local `.env` icin secretsiz template olarak tutulur. `.env` commitlenmez.

Yerel gelistirme komutlari:

```bash
make dev   # .venv/bin/uvicorn app.main:app --reload
make test  # .venv/bin/pytest -q
```

Cross-platform calistirma icin paket console script'i kullanilir:

```bash
yaversub-dev
```

Bu komut `pip install -e ".[dev]"` sonrasinda hem Windows hem Linux'ta ayni sekilde calisir. `make dev` korunur ama Linux odakli `.venv/bin/...` path kullandigi icin Windows icin onerilen komut degildir.

Desktop komutlari:

```bash
npm start                # npm run desktop:dev kisayolu
npm run desktop:dev      # Electron + React dev UI; backend child process olarak baslar
npm run desktop:build    # React renderer build kontrolu; app/static/desktop uretir
npm run desktop:package  # Electron package uretir; Python runtime bundling yoktur
```

Electron Python cozumleme sirasi `YAVERSUB_PYTHON`, repo altindaki platforma uygun `.venv` python'i ve sistem `python`/`python3` fallback'idir. Production package backend Python kaynaklarini resource olarak tasir, ancak Python runtime ve Python dependency bundling ilk turda yoktur; local Python ortaminda gerekli paketlerin kurulu olmasi veya `YAVERSUB_PYTHON` override'i varsayilir. Desktop ciktilari icin `JOBS_DIR` env override'i uygulama ici klasor secimine gore onceliklidir.

## Chunking

Chunking v1 kapsamindadir.

Varsayilanlar:

- Chunk suresi: 4 dakika
- Overlap: 3 saniye
- Format: wav, 16kHz, mono, pcm_s16le
- Basarili transcription chunk response'lari `chunks/transcripts/chunk_000.json` checkpoint'i olarak yazilir
- Resume sirasinda mevcut audio, manifest, chunk checkpointleri, source transcript ve tamamlanmis translation dosyalari tekrar uretilmez

Merge sirasinda:

- Chunk offset'i segment timestamp'lerine eklenir.
- Timestamp sirasi korunur.
- Overlap bolgesindeki duplicate metinler temizlenir.
- Final segment id'leri 1'den baslayarak yeniden atanir.

## SRT Generation

SRT uretimi transcript JSON dosyalarindan yapilir.

Kurallar:

- Segment sirasi `start` degerine gore olmalidir.
- SRT index'i 1'den baslar.
- Timestamp formati `HH:MM:SS,mmm` olmalidir.
- Uzun metinler segment suresinden hesaplanan karakter/saniye hizina gore adaptif hedefle birden fazla SRT cue'una bolunur: `chars_per_second <= 18` icin 76 karakter, `18 < chars_per_second <= 26` icin 56 karakter, `chars_per_second > 26` icin 44 karakter hedeflenir. Cok hizli cue'lar kalite kontrolunden gecirilir ve 48 karakter ust siniri asilirsa yeniden bolunur. Ayrica yeterince kelimeli cue'larda yaklasik 2.4 saniyelik gosterim hedefi uygulanir.
- Cue metinleri her zaman tek satir yazilir; metin icindeki satir sonlari bosluga normalize edilir.
- Varsayilan gorsel hedef yeterince kelimeli cue'larda yaklasik 2.4 saniyedir; cok kisa metinlerde gereksiz tek/iki kelimelik cue uretmemek icin daha uzun kalabilir.
- Kisa metinli uzun segmentlerde cue suresi kisaltilabilir; yakin segmentlerde mumkunse kucuk bosluk birakilir.
- Bos text segmentleri atlanabilir veya normalize edilebilir; karar implementasyonda tutarli uygulanmalidir.

## Subtitle Edit Validation

Editor kayitlari aktif SRT cue listesini temel alir ve sadece edited JSON/SRT ciktisi yazar.

Kurallar:

- API `GET /jobs/{job_id}/subtitles/{lang}/edit` ve `PUT /jobs/{job_id}/subtitles/{lang}/edit` endpointlerini kullanir.
- `lang="source"` kaynak subtitle'i, diger degerler hedef dil subtitle'ini ifade eder.
- `GET`, edited SRT varsa onu, yoksa generated SRT'yi parse ederek editor segment shape'inde cue listesi doner.
- Request tum cue listesini gonderir.
- Cue id'leri aktif SRT bloklari ile ayni sirada ve birebir ayni olmalidir.
- Eksik, fazla, duplicate veya renumbered id 400 ile reddedilir.
- Timestamp stringleri `HH:MM:SS,mmm` formatinda parse edilir.
- `end > start` zorunludur; overlap v1'de kontrol edilmez.
- Kayitta gelen cue'lar dogrudan `*.edited.srt` dosyasina yazilir; ayni cue'lardan `edits/*.json` aktif cue transcript'i uretilir, generated transcript/translation JSON overwrite edilmez.
- Subtitle generation tamamlanmadan editor endpointleri 409 doner.
- Edited output varsa download ve render bu dosyalari generated dosyalara tercih eder.

## Guvenlik

MVP icin minimum guvenlik kararlari:

- Upload extension allowlist uygulanir.
- MIME type tek basina guven kaynagi degildir.
- Job path'leri kullanici girdisinden dogrudan olusturulmaz.
- Proje adi slug'a normalize edilir ve sadece `JOBS_DIR` altinda tek klasor segmenti olarak kullanilir.
- File download endpoint'leri path traversal'a kapali olur.
- File delete endpoint'i yalnizca `JOBS_DIR` icindeki resolved proje klasorunu silebilir; aktif islerde 409 doner.
- API key hicbir response veya log icinde donmez.

## Test Stratejisi

Oncelikli test edilecek parcalar:

- SRT timestamp formatlama
- Translation invariant validation
- Translation kalite validasyonu: ard arda uzun tekrar ve asiri genisleme reddi
- Uzun SRT segmentlerinin yalniz tek satirli kisa cue'lara bolunmesi
- Chunk offset merge
- Duplicate segment temizligi
- Metadata status transition
- Startup recovery ile aktif job'larin `interrupted` yapilmasi ve terminal status'lerin korunmasi
- Metadata progress helper ve stage state/percent guncellemeleri
- Project slug storage ve job list sorting
- Job hard delete, aktif job silme engeli ve delete path izolasyonu
- ffmpeg command argument olusturma
- ffmpeg progress parser ve yuzde clamp davranisi
- Edit endpoint validasyonu, import/aktif preview kaynagi metadata'si, edited video metadata'si, reset davranisi ve stale separated cleanup

Integration testlerde Groq API mocklanmalidir. Gercek Groq cagrilari manuel veya ayri smoke test olarak calistirilmalidir.
