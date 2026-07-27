# YaverSub

[![License: GPL-3.0-only](https://img.shields.io/badge/License-GPL--3.0--only-blue.svg)](LICENSE)

YaverSub; videodan transkript çıkaran, metni farklı dillere çevirebilen, altyazıyı düzenlemenizi sağlayan ve SRT veya altyazılı MP4 çıktısı üreten local-first bir uygulamadır.

Videolarınız ve proje çıktılarınız yerel dosya sisteminde tutulur. Transkripsiyon sırasında ses parçaları, çeviri sırasında ise metin Groq API'ye gönderilebilir. Ses ayırma, altyazı oluşturma ve video render işlemleri ffmpeg ile yerelde yapılır.

![YaverSub masaüstü uygulamasında video yükleme, işlem adımları, çıktı, önizleme ve altyazı düzenleme alanları](docs/assets/yaversub-desktop.png)

_Temiz masaüstü görünümü; gerçek kullanıcı projesi, dosya yolu veya API anahtarı içermez._

## Ne Yapabilirsiniz?

- Bilgisayarınızdaki `.mp4`, `.mov`, `.webm` veya `.mkv` videoyu işleyebilirsiniz.
- Uzun videolardan zaman damgalı transkript oluşturabilirsiniz.
- Segment zamanlarını koruyarak birden fazla dile çeviri yapabilirsiniz.
- Kaynak ve hedef diller için JSON, TXT ve SRT çıktıları alabilirsiniz.
- Altyazı metinlerini ve zamanlarını uygulama içinde düzenleyebilirsiniz.
- Seçtiğiniz altyazıyı videoya gömerek MP4 render alabilirsiniz.
- Masaüstü uygulamasında public bir bağlantıdan video veya ses indirebilirsiniz.
- Projelerinizi ve üretilen dosyaları yerel olarak saklayabilirsiniz.

## Çalışma Akışı

```text
Videoyu yükle veya indir
        ↓
Kaynak ve hedef dilleri seç
        ↓
Transkript ve çeviriyi oluştur
        ↓
Altyazıyı kontrol et ve düzenle
        ↓
SRT / TXT / JSON indir veya altyazılı MP4 render al
```

YaverSub iki şekilde kullanılabilir:

| Arayüz | Ne zaman tercih edilmeli? |
| --- | --- |
| **Masaüstü uygulaması** | Tüm özellikleri, video indiriciyi ve yerel klasör yönetimini kullanmak için önerilen seçenek. |
| **Web arayüzü** | Electron kurmadan, yalnızca video yükleme ve altyazı üretim akışını kullanmak için. |

## Gereksinimler

| Gereksinim | Neden gerekli? |
| --- | --- |
| Git | Repoyu GitHub'dan klonlamak |
| Python 3.11+ | FastAPI backend ve altyazı işlem hattı |
| ffmpeg ve ffprobe | Ses ayırma, MP4 birleştirme ve render |
| Groq API anahtarı | Gerçek transkript ve çeviri işlemleri |
| Node.js 22+ ve npm 10+ | Yalnızca masaüstü uygulaması |

Yalnızca web arayüzünü kullanacaksanız Node.js ve npm kurmanız gerekmez. Masaüstü video indiricide MP4 birleştirme ve M4A dönüşümü için ffmpeg gereklidir.

## Hızlı Kurulum

> YaverSub şu anda kaynak koddan çalıştırılır. Paketlenmiş masaüstü uygulaması Python runtime ve Python dependency'lerini henüz birlikte taşımaz.

Önce temel araçların terminalden erişilebilir olduğunu kontrol edin:

```bash
git --version
python --version
ffmpeg -version
ffprobe -version
```

Masaüstü uygulamasını kullanacaksanız ayrıca:

```bash
node --version
npm --version
```

### 1. Repoyu Klonlayın

```bash
git clone https://github.com/vibeeeng/YaverSub.git
cd YaverSub
```

### 2. Python Ortamını Hazırlayın

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
```

Linux:

```bash
. .venv/bin/activate
python -m pip install -e .
```

### 3. Groq API Anahtarını Ayarlayın

Linux:

```bash
cp .env.example .env
```

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

Ardından `.env` dosyasında aşağıdaki alanı doldurun:

```txt
GROQ_API_KEY=senin_groq_api_keyin
```

Masaüstü uygulamasını kullanıyorsanız anahtarı `.env` yerine uygulamadaki **Groq API** bölümünden de güvenli olarak kaydedebilirsiniz.

### 4A. Web Arayüzünü Çalıştırın

Backend'i başlatın:

```bash
yaversub-dev
```

Tarayıcıda açın:

```txt
http://127.0.0.1:8000/
```

Bu mod yalnızca FastAPI backend ve vanilla web arayüzünü çalıştırır.

### 4B. Masaüstü Uygulamasını Çalıştırın

Node paketlerini ilk çalıştırmadan önce kurun:

```bash
npm ci
```

Uygulamayı başlatın:

```bash
npm start
```

`npm start`; Electron penceresini, Vite renderer sunucusunu ve FastAPI backend'i otomatik olarak başlatır. Ubuntu'da Electron sandbox hatası alırsanız [Sorun Giderme](#sorun-giderme) bölümüne bakın.

Masaüstü backend'in Python çözümleme sırası:

```txt
YAVERSUB_PYTHON
.venv/Scripts/python.exe  # Windows
.venv/bin/python          # Linux
system python/python3
```

## Adım Adım Kullanım

YaverSub'a video eklemenin üç yolu vardır:

1. Bilgisayarınızdaki bir video dosyasını seçmek.
2. Birden fazla yerel videodan kesitlerle montajlı proje oluşturmak.
3. Masaüstü uygulamasındaki **Downloader** ile public bir bağlantıdan MP4 indirmek.

Üç yol da aynı altyazı üretme, düzenleme ve dışa aktarma akışına bağlanır.

### 1. Bilgisayardaki Videoyu Kullanma

1. Masaüstü uygulamasını `npm start` ile veya web arayüzünü `yaversub-dev` ile açın.
2. **Projeler** sekmesinde isteğe bağlı bir proje adı yazın.
3. **Dosya Seç** düğmesine basarak `.mp4`, `.mov`, `.webm` veya `.mkv` videonuzu seçin.
4. Videoda konuşulan dili **Kaynak dil** alanından belirleyin.
5. Çeviri istiyorsanız bir veya daha fazla **Hedef dil** seçin. Yalnızca kaynak dilde altyazı istiyorsanız **Çeviri yap** seçeneğini kapatabilirsiniz.
6. **Yükle** düğmesine basın.
7. **İş akışı** panelinden upload, ses ayırma, chunk, transkript, çeviri ve SRT aşamalarını takip edin.
8. İşlem tamamlandığında **Çıktılar** panelinden istediğiniz dosyayı indirin.

> Gerçek transkript ve çeviri işlemleri için geçerli bir Groq API anahtarı gerekir. Anahtarı `.env` dosyasında tanımlayabilir veya masaüstü uygulamasındaki **Groq API** bölümünden güvenli biçimde kaydedebilirsiniz.

### 2. Montajlı Proje Oluşturma

1. Masaüstü uygulamasında **Montaj** sekmesini açın. Montaj editörü sağdaki geniş çalışma alanında açılır.
2. Üstteki `Videoları ekle → Kesitleri oluştur → Sırala ve gönder` rehberini izleyin.
3. 1-20 yerel video ekleyin ve önizlemek istediğiniz kaynağı seçin.
4. Büyük oynatıcıdan veya milisaniye alanlarından In/Out noktalarını belirleyip **Kesit ekle** düğmesine basın. Aynı kaynaktan birden fazla kesit ekleyebilirsiniz.
5. Timeline'daki **Yukarı** ve **Aşağı** düğmeleriyle kesitleri final sırasına koyun.
6. Proje, dil, çeviri ve çıktı profili ayarlarını kontrol edip **Montajı oluştur** düğmesine basın.
7. Yardım simgelerinin üzerine geldiğinizde veya klavyeyle odaklandığınızda ilgili kontrolün açıklaması gösterilir.
8. Kaynaklar doğrulandıktan sonra montaj render edilir. Transkripsiyon ve çeviri yalnız doğrulanmış montaj `input/source.mp4` olarak yayınlandıktan sonra başlar.

| Profil | Çözünürlük | FPS |
| --- | ---: | ---: |
| `landscape_1080p30` | 1920×1080 | 30 |
| `portrait_1080p30` | 1080×1920 | 30 |
| `square_1080p30` | 1080×1080 | 30 |

Kaynak görüntünün en-boy oranı korunur, hedef tuvale sığdırılır ve kalan alan düz siyahla doldurulur; crop veya blur uygulanmaz. Final MP4, H.264 `yuv420p` video ile AAC 48 kHz stereo sese normalize edilir. Ses stream'i olmayan kesitlere aynı sürede sessizlik eklenir.

İlk sürüm yalnız hard cut destekler ve HDR kaynakları reddeder. En fazla 30 kesit, kesit başına en az 100 ms ve toplam 2 saat çıktı sınırı vardır. `MAX_UPLOAD_MB` her kaynak için, `MAX_MONTAGE_TOTAL_UPLOAD_MB` bütün kaynaklar için upload sınırını; `MIN_FREE_DISK_MB` korunacak boş disk miktarını belirler.

GPU render başarısız olursa montaj CPU `libx264` ile bir kez daha denenir. Render başarısız olur veya uygulama kapanırsa kaynakları yeniden yüklemeden **Devam et** ile montaj retry endpoint'i kullanılabilir.

### 3. Public Bir Bağlantıdan Video İndirme

Video Downloader yalnızca masaüstü uygulamasında bulunur.

![YaverSub Video Downloader ekranında public bağlantı önizleme, MP4 kalitesi ve zaman aralığı seçenekleri](docs/assets/yaversub-downloader.png)

_Görseldeki başlık ve URL yalnızca dokümantasyon için kullanılan yapay örnektir; herhangi bir dış servise istek gönderilmemiştir._

1. Masaüstü uygulamasında **Downloader** sekmesini açın.
2. **yt-dlp kurulumu gerekli** uyarısı görünürse **Kur** düğmesine basın ve resmi stable sürümün indirilmesini onaylayın. Sistem `PATH`'inde çalışan bir yt-dlp varsa uygulama onu kullanır ve bu adımı göstermez.
3. Kimlik doğrulaması gerektirmeyen public HTTP/HTTPS video bağlantısını girin.
4. **Önizle** düğmesine basarak video başlığını ve süresini kontrol edin.
5. İndirme biçimini seçin:

   - **En iyi kalite - MP4:** Bulunabilen en iyi MP4 görüntü ve ses.
   - **En fazla 1080p - MP4:** Çözünürlüğü 1080p ile sınırlar.
   - **En fazla 720p - MP4:** Çözünürlüğü 720p ile sınırlar.
   - **Yalnızca ses - M4A:** Videonun yalnızca sesini indirir.

6. Videonun yalnızca bir bölümünü istiyorsanız **Belirli aralığı indir** seçeneğini açıp başlangıç ve bitiş zamanını girin. **Videonun sonuna kadar** seçeneğiyle bitiş zamanını boş bırakabilirsiniz.
7. **İndirmeyi başlat** düğmesine basın ve ilerlemeyi ekrandan takip edin.
8. Tamamlanan MP4 kaydında **Yeni proje oluştur** seçeneğini kullanın.
9. Kaynak/hedef dilleri belirleyip projeyi oluşturduktan sonra normal altyazı akışına devam edin.

Önemli sınırlamalar:

- Downloader yalnızca tekil ve public URL'ler içindir.
- Playlist, cookie, hesap oturumu, kullanıcı adı veya parola desteklenmez.
- Kesim noktaları en yakın keyframe'e kayabilir; milisaniye girişi kare hassasiyeti garantilemez.
- M4A kayıtları YaverSub video projesine aktarılamaz.
- Aktif indirme iptal edilebilir; yarım kalan veya başarısız kayıt yeniden denenebilir.

İndirilen dosyalar varsayılan olarak `Documents/YaverSub/downloads` altında tutulur. Bu klasörü uygulamadan değiştirebilir veya sistem dosya yöneticisinde açabilirsiniz.

### 4. Altyazıyı Kontrol Etme ve Çıktı Alma

![Tamamlanmış YaverSub projesinde SRT ve MP4 çıktıları, render kontrolleri ve çift dilli altyazı editörü](docs/assets/yaversub-subtitle-export.png)

_Yapay örnek proje; gerçek medya, kullanıcı metni veya yerel dosya yolu içermez._

1. **Çıktılar** panelinden kaynak ve hedef dillere ait JSON, TXT veya SRT dosyalarını indirebilirsiniz.
2. **Subtitle Editor** bölümünde hedef dili seçin.
3. Kaynak ve çeviri segmentlerinin başlangıç/bitiş zamanlarını veya metinlerini düzenleyin.
4. Değişiklikleri saklamak için **Kaydet** düğmesine basın. Oluşturulan ilk transkript korunur; düzenlemeler ayrı dosyalara yazılır.
5. **Studio Önizleme** alanından altyazı stilini, konumunu, boyutunu, renklerini ve arka planını kontrol edin.
6. **Export / Render** bölümünde dilin yanındaki **Render** düğmesine basın.
7. Render tamamlandığında **Çıktılar** panelindeki ilgili MP4 bağlantısını kullanın.

Runtime çıktıları varsayılan olarak `jobs/` altına yazılır. Masaüstü modunda `JOBS_DIR` ayarlanmamışsa uygulama kullanıcı çıktı klasörü olarak `Documents/YaverSub/jobs` kullanabilir.

Masaüstü uygulama önce kendi yönettiği yt-dlp kopyasını, bu yoksa sistem `PATH`'indeki çalışan yt-dlp executable'ını kullanır. Sistem kopyası YaverSub tarafından değiştirilmez. YaverSub'ın yönettiği kopya yalnızca kullanıcının açık onayıyla resmi stable release kaynağından kurulur veya güncellenir. İndirme geçmişi ve URL'ler yerel ve hassas veri kabul edilir.

## Yapılandırma

Uygulama `.env` ve ortam değişkenlerinden yapılandırılır:

```txt
GROQ_API_KEY=your_groq_api_key_here
JOBS_DIR=./jobs
YAVERSUB_PYTHON=
YAVERSUB_YTDLP_PATH=
YAVERSUB_DOWNLOADS_DIR=
YAVERSUB_DOWNLOAD_STATE_DIR=
MAX_UPLOAD_MB=2000
MAX_MONTAGE_TOTAL_UPLOAD_MB=10000
MIN_FREE_DISK_MB=1024
CHUNK_DURATION_SECONDS=240
CHUNK_OVERLAP_SECONDS=3
GROQ_MAX_AUDIO_MB=25
GROQ_TRANSCRIPTION_MODEL=whisper-large-v3-turbo
GROQ_CHAT_MODEL=qwen/qwen3-32b
GROQ_TRANSLATION_BATCH_SIZE=24
GROQ_TRANSLATION_MAX_BATCH_TOKENS=1200
GROQ_TRANSLATION_MAX_WORKERS=3
```

Önemli notlar:

- `.env` commitlenmemelidir.
- `jobs/`, oluşturulan build çıktıları ve cache dosyaları Git dışında tutulur.
- Gerçek Groq işlemleri için `GROQ_API_KEY` zorunludur.
- Çeviri uzun videolarda hedef dil içinde batch'leri kontrollü paralel işler; `GROQ_TRANSLATION_BATCH_SIZE` segment üst sınırını, `GROQ_TRANSLATION_MAX_BATCH_TOKENS` tahmini token üst sınırını, `GROQ_TRANSLATION_MAX_WORKERS` aynı anda çalışan batch sayısını belirler.
- Render için ffmpeg'in sistem `PATH` üzerinde bulunması gerekir.

## API Özeti

Temel endpointler:

```txt
GET  /health
GET  /
GET  /desktop
GET  /translation-models
GET  /jobs
POST /jobs
POST /jobs/montage
GET  /jobs/{job_id}
POST /jobs/{job_id}/montage/retry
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
POST /downloads/{download_id}/project
```

`POST /jobs`, `multipart/form-data` kabul eder:

```txt
file: video dosyasi
project_name: opsiyonel proje adi
source_lang: kaynak dil kodu
target_languages: virgulle ayrilmis hedef diller, ornek "en,tr,es"
translation_model: opsiyonel Groq chat model id
```

`POST /jobs/montage`, ortak proje/dil alanlarına ek olarak repeated `files` video alanlarını ve sürümlü `timeline` JSON manifestini kabul eder. `POST /jobs/{job_id}/montage/retry`, başarısız veya kesilmiş montajı saklanan manifest ve kaynaklarla yeniden kuyruğa alır.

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

## Geliştirme

Test araçlarını kurmak için:

```bash
python -m pip install -e ".[dev]"
```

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

## Public Release Notları

- `.env`, API key, generated ciktilar ve kullanici videolari commitlenmemelidir.
- Testlerde gercek Groq cagrisi yapilmamali; provider davranislari mocklanmalidir.
- Kaynak transcript korunur; subtitle editleri ayri dosyalara yazilir.

## Lisans

YaverSub kaynak kodu [`GPL-3.0-only`](LICENSE) ile lisanslanmistir.

Projede kullanilan dependency'ler kendi lisanslarini korur.
yt-dlp ve yonetilen release artifact'lari icin [Third-Party Notices](THIRD_PARTY_NOTICES.md) belgesine bakin.

## Proje Politikaları

- [Security](SECURITY.md)
- [Contributing](CONTRIBUTING.md)
- [Code of Conduct](CODE_OF_CONDUCT.md)
- [Trademarks](TRADEMARKS.md)
- [Third-Party Notices](THIRD_PARTY_NOTICES.md)
