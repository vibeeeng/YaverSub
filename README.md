# YaverSub

[![License: GPL-3.0-only](https://img.shields.io/badge/License-GPL--3.0--only-blue.svg)](LICENSE)

YaverSub, video dosyalarindan cok dilli altyazi ureten local-first bir FastAPI uygulamasidir. Video yukler, sesi ffmpeg ile ayirir, Groq ile timestamp'li transcript olusturur, segment zamanlarini koruyarak hedef dillere cevirir, SRT dosyalari uretir ve istenirse altyaziyi videoya gomerek final MP4 render alir.

![YaverSub masaustu uygulamasinda proje yukleme, is akisi, cikti, altyazi onizleme ve duzenleme panelleri](docs/assets/yaversub-desktop.png)

_YaverSub masaustu arayuzu. Goruntu, herhangi bir kullanici projesi veya API anahtari icermeyen temiz uygulama durumundan alinmistir._

## Kisa Akis

```text
Video yukle -> Sesi ayir -> Transcript olustur -> Cevir -> Altyaziyi duzenle -> SRT veya MP4 disa aktar
```

Proje iki arayuzle calisir:

- Web arayuzu: FastAPI tarafindan servis edilen sade HTML arayuzu.
- Desktop arayuzu: Electron + React kabugu. Backend'i local child process olarak baslatir ve ayni API'yi kullanir.

## Ozellikler

- `.mp4`, `.mov`, `.webm`, `.mkv` video yukleme
- ffmpeg ile 16 kHz mono WAV audio extraction
- Uzun videolari overlap'li chunk'lara bolme
- Groq Speech-to-Text ile segment timestamp'li kaynak transcript
- Birden fazla hedef dile segment-preserving ceviri
- Kaynak ve hedef diller icin JSON, TXT ve SRT ciktilari
- Generated transcript'i bozmadan subtitle editor ile duzenleme
- Secilen altyaziyi videoya gomerek MP4 render alma
- Desktop uygulamada yt-dlp ile public video veya ses indirme
- Local filesystem uzerinde proje/job saklama

## Gereksinimler

- Python 3.11 veya uzeri
- ffmpeg ve ffprobe
- Gercek transcript/ceviri icin Groq API key
- Desktop arayuz icin Node.js 22 veya uzeri
- Desktop arayuz icin npm 10 veya uzeri
- Desktop indiricide MP4 birlestirme ve M4A donusumu icin ffmpeg

## Hizli Kurulum

Repoyu klonla ve proje klasorune gir:

```bash
git clone https://github.com/vibeeeng/YaverSub.git
cd YaverSub
```

Python ortamini kur:

```bash
python -m venv .venv
```

Windows:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

Linux:

```bash
. .venv/bin/activate
python -m pip install -e ".[dev]"
```

`.env` dosyasini olustur:

```bash
cp .env.example .env
```

Windows PowerShell alternatifi:

```powershell
Copy-Item .env.example .env
```

Sonra `.env` icinde en az sunu doldur:

```txt
GROQ_API_KEY=senin_groq_api_keyin
```

## Web Arayuzunu Calistirma

Python kurulumu tamamlandiktan sonra backend'i baslat:

```bash
yaversub-dev
```

Tarayicida ac:

```txt
http://127.0.0.1:8000/
```

Bu mod sadece FastAPI backend ve vanilla web arayuzunu calistirir. Desktop istemiyorsan Node.js kurman gerekmez.

## Desktop Uygulamayi Calistirma

Desktop arayuz icin Node paketlerini bir kere kur:

```bash
npm ci
```

Windows'ta calistir:

```bash
npm start
```

Linux'ta once normal komutu dene:

```bash
npm start
```

Bazi Ubuntu kurulumlarinda Electron/Chromium sandbox izni nedeniyle su hata gorulebilir:

```txt
The SUID sandbox helper binary was found, but is not configured correctly.
```

Bu durumda gecici dev calistirma komutu:

```bash
ELECTRON_DISABLE_SANDBOX=1 npm start
```

Kalici Linux cozumu icin bir kere su izinleri ver:

```bash
sudo chown root:root node_modules/electron/dist/chrome-sandbox
sudo chmod 4755 node_modules/electron/dist/chrome-sandbox
```

Bundan sonra Linux'ta da tekrar duz komut yeterli olur:

```bash
npm start
```

`npm start`, Electron penceresini acar, Vite renderer dev server'ini baslatir ve FastAPI backend'i otomatik olarak local child process seklinde calistirir.

Desktop backend Python cozumleme sirasi:

```txt
YAVERSUB_PYTHON
.venv/Scripts/python.exe  # Windows
.venv/bin/python          # Linux
system python/python3
```

## Uygulamayi Kullanma

1. Web arayuzunu veya desktop uygulamayi ac.
2. Video dosyasini sec.
3. Istersen proje adi gir.
4. Kaynak dili sec.
5. Bir veya daha fazla hedef dil sec.
6. Istersen ceviri modelini sec.
7. Upload'u baslat.
8. Job ilerlemesini ekrandan takip et.
9. Is bitince JSON, TXT veya SRT ciktilarini indir.
10. Gerekirse subtitle editor ile segmentleri duzenle.
11. Istersen render alip altyazili MP4 indir.

Runtime ciktilari varsayilan olarak `jobs/` altina yazilir. Desktop modunda `JOBS_DIR` override yoksa uygulama kullanici cikti klasoru olarak `Documents/YaverSub/jobs` kullanabilir.

### Desktop video indirici

Desktop uygulamadaki `Indirici` sekmesi public bir HTTP/HTTPS video adresini once onizler, sonra su dort sabit preset'ten biriyle indirir:

- `best_mp4`: En iyi kalite, MP4
- `mp4_1080`: En fazla 1080p, MP4
- `mp4_720`: En fazla 720p, MP4
- `m4a`: Yalnizca ses, M4A

Istege bagli indirme araligi baslangic ve bitis icin ayri dakika, saniye ve milisaniye alanlariyla girilir. Bitiste `Videonun sonuna kadar` secilirse yt-dlp acik uclu `*baslangic-inf` araligini kullanir. Kesim, hiz icin keyframe sinirlarina kayabilir; milisaniye girisi kesin kare garantisi vermez. Ilerleme ekrandan izlenebilir; aktif indirme iptal edilebilir, yarim kalan veya basarisiz kayit yeniden denenebilir.

Indirilen dosyalar varsayilan olarak `Documents/YaverSub/downloads` altinda tutulur. Kullanici bu klasoru degistirebilir veya sistem dosya yoneticisinde acabilir. Tamamlanan MP4 kayitlari yeni bir YaverSub projesine kopyalanabilir; M4A kayitlari proje girdisi olarak kullanilmaz.

Indirici yalnizca public, kimlik dogrulamasi gerektirmeyen tekil URL'ler icindir. Playlist, cookie, hesap oturumu, kullanici adi/parola ve benzeri kimlik bilgileri desteklenmez. Desktop uygulama once kendi yonettigi yt-dlp kopyasini, bu yoksa sistem `PATH`'indeki calisan yt-dlp executable'ini kullanir. Sistem kopyasi YaverSub tarafindan degistirilmez veya guncellenmez. YaverSub'in yonettigi kopya yalnizca kullanicinin acik onayiyla resmi stable release kaynagindan kurulur veya guncellenir; indirme gecmisi ve URL'ler yerel ve hassas veri kabul edilir.

## Yapilandirma

Uygulama `.env` ve ortam degiskenlerinden konfigure edilir:

```txt
GROQ_API_KEY=your_groq_api_key_here
JOBS_DIR=./jobs
YAVERSUB_PYTHON=
YAVERSUB_YTDLP_PATH=
YAVERSUB_DOWNLOADS_DIR=
YAVERSUB_DOWNLOAD_STATE_DIR=
MAX_UPLOAD_MB=2000
CHUNK_DURATION_SECONDS=240
CHUNK_OVERLAP_SECONDS=3
GROQ_MAX_AUDIO_MB=25
GROQ_TRANSCRIPTION_MODEL=whisper-large-v3-turbo
GROQ_CHAT_MODEL=qwen/qwen3-32b
GROQ_TRANSLATION_BATCH_SIZE=24
GROQ_TRANSLATION_MAX_BATCH_TOKENS=1800
GROQ_TRANSLATION_MAX_WORKERS=3
```

Onemli notlar:

- `.env` commitlenmemelidir.
- `jobs/`, generated build ciktilari ve cache dosyalari Git disinda tutulur.
- Gercek Groq islemleri icin `GROQ_API_KEY` zorunludur.
- Ceviri uzun videolarda hedef dil icinde batch'leri kontrollu paralel isler; `GROQ_TRANSLATION_BATCH_SIZE` segment ust sinirini, `GROQ_TRANSLATION_MAX_BATCH_TOKENS` tahmini token ust sinirini, `GROQ_TRANSLATION_MAX_WORKERS` ayni anda calisan batch sayisini belirler.
- Render icin ffmpeg'in sistem `PATH` uzerinde bulunmasi gerekir.

## API Ozeti

Temel endpointler:

```txt
GET  /health
GET  /
GET  /desktop
GET  /translation-models
GET  /jobs
POST /jobs
GET  /jobs/{job_id}
DELETE /jobs/{job_id}
GET  /jobs/{job_id}/thumbnail
GET  /jobs/{job_id}/download/{kind}?lang={lang}
GET  /jobs/{job_id}/subtitles/{lang}/edit
PUT  /jobs/{job_id}/subtitles/{lang}/edit
POST /jobs/{job_id}/render/{lang}
POST /downloads/preview
POST /downloads
GET  /downloads
GET  /downloads/{download_id}
POST /downloads/{download_id}/cancel
POST /downloads/{download_id}/retry
POST /downloads/{download_id}/import
```

`POST /jobs`, `multipart/form-data` kabul eder:

```txt
file: video dosyasi
project_name: opsiyonel proje adi
source_lang: kaynak dil kodu
target_languages: virgulle ayrilmis hedef diller, ornek "en,tr,es"
translation_model: opsiyonel Groq chat model id
```

Download `kind` degerleri:

```txt
source_json
source_txt
source_srt
translation
subtitle
render
```

`translation`, `subtitle` ve `render` icin `lang` query parametresi gerekir.

## Gelistirme

Dar kapsamli testleri veya tum testleri calistirmak icin:

```bash
make test
```

Windows'ta dogrudan pytest:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Desktop renderer build kontrolu:

```bash
npm run desktop:build
```

Desktop paketleme:

```bash
npm run desktop:package
```

Not: Paketleme backend kaynaklarini tasir, fakat Python runtime ve Python dependency'lerini henuz bundle etmez. Paketlenmis desktop uygulamanin calismasi icin hedef makinede uygun Python ortami gerekir veya `YAVERSUB_PYTHON` ile Python executable yolu verilmelidir.

## Sorun Giderme

`electron-forge: not found`

```bash
npm ci
```

`yaversub-dev: command not found`

```bash
.venv/bin/python -m pip install -e ".[dev]"
```

Windows:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

`ffmpeg_ready: false`

- ffmpeg/ffprobe kurulu degildir veya `PATH` uzerinde degildir.
- Linux: `sudo apt install ffmpeg`
- Windows: ffmpeg binary klasorunu `PATH` degiskenine ekle.

Ubuntu Electron sandbox hatasi:

```bash
ELECTRON_DISABLE_SANDBOX=1 npm start
```

veya kalici izin:

```bash
sudo chown root:root node_modules/electron/dist/chrome-sandbox
sudo chmod 4755 node_modules/electron/dist/chrome-sandbox
```

## Public Release Notlari

- `.env`, API key, generated ciktilar ve kullanici videolari commitlenmemelidir.
- Testlerde gercek Groq cagrisi yapilmamali; provider davranislari mocklanmalidir.
- Kaynak transcript korunur; subtitle editleri ayri dosyalara yazilir.

## Lisans

YaverSub kaynak kodu [`GPL-3.0-only`](LICENSE) ile lisanslanmistir.

Projede kullanilan dependency'ler kendi lisanslarini korur.
yt-dlp ve yonetilen release artifact'lari icin [Third-Party Notices](THIRD_PARTY_NOTICES.md) belgesine bakin.

## Proje Politikalari

- [Security](SECURITY.md)
- [Contributing](CONTRIBUTING.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Trademarks](TRADEMARKS.md)
- [Third-Party Notices](THIRD_PARTY_NOTICES.md)
