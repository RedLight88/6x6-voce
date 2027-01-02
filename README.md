# 6x6-voce

Comenzi vocale pentru robotul 6x6. Spui „mergi înainte”, „caută în jur” sau „vino la mine”, iar robotul o face. Totul rulează local, în Python.

```
 RASPBERRY PI (robot, port 8001)               MACBOOK M4 (creier, port 8000)
 microfon + cuvânt de trezire  ─── WAV ─────►  voce → text (Whisper)
                                               text → funcții (LLM local, Ollama)
 execută funcțiile, în siguranță  ◄─ acțiuni ─ baza de date (SQLite)
 motoare, senzori, cameră ─────────── cadru ►  recunoaștere video + cititor QR (module separate)
                               ── evenimente►  ce s-a întâmplat, salvat în baza de date
```

LLM-ul nu atinge motoarele. Alege din catalogul de funcții, iar robotul verifică fiecare număr și se oprește singur.

**Cuprins:** [Test rapid](#1-test-rapid-fără-robot) · [Test cu vocea](#2-test-cu-vocea-ta) · [Instalare Mac](#3-instalare-pe-macbook) · [Instalare Pi](#4-instalare-pe-raspberry-pi) · [Conectare](#5-conectezi-cele-două-calculatoare) · [Module](#6-conectezi-hardware-video-și-qr) · [Prima probă](#7-prima-probă-pe-robot) · [Probleme](#probleme-frecvente)

## Ce știe să facă

| Spui | Funcția |
|---|---|
| „mergi înainte”, „mergi un metru în spate”, „dă-te puțin mai în spate” | `move`, `move_distance` |
| „ia-o la stânga”, „rotește-te 45 de grade la dreapta” | `turn` – pe robotul real, după ce există `turn_clearance_cm` |
| „caută în jur”, „caută o persoană” | `search_around` – la fel |
| „vino la mine”, „du-te la scaun” | `approach` |
| „urmărește-mă” | `follow` |
| „ridică cutia cu scule”, „lasă-l jos” | `pick_up`, `put_down` – doar în simulare: robotul nu are gripper |
| „ce vezi”, „fă o poză”, „ai văzut rucsacul?” | `look`, `take_photo`, `last_seen` |
| „explorează camera” | `explore` – doar în simulare, până există navigarea |
| „aprinde luminile”, „ce poți să faci?” | `lights`, `list_abilities` |
| **„stop”**, „stai”, „oprește-te” | oprire imediată, fără LLM |

Lista completă, cu limite: [docs/INTEGRARE.md](docs/INTEGRARE.md#catalogul-de-acum).

---

## 1. Test rapid, fără robot

Merge pe Mac, Windows sau Linux. Ai nevoie de Python 3.11–3.13, Git și [Ollama](https://ollama.com/download).

**Mac / Linux**

```bash
git clone https://github.com/RedLight88/6x6-voce.git
cd 6x6-voce
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
ollama pull gemma4:e4b
```

**Windows (PowerShell)**

```powershell
git clone https://github.com/RedLight88/6x6-voce.git
cd 6x6-voce
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
ollama pull gemma4:e4b
```

Modelul are 6,6 GB. Fără el merg doar frazele fixe, cum ar fi „mergi înainte”.

Deschizi **trei terminale** în folderul proiectului. În fiecare activezi mediul (`source .venv/bin/activate` sau `.\.venv\Scripts\Activate.ps1`), apoi:

| Terminal | Comanda |
|---|---|
| 1. robotul simulat | `python -m sixbot robot --sim` |
| 2. creierul | `python -m sixbot brain --sim` |
| 3. comenzi scrise | `python -m sixbot chat` |

În terminalul 3 scrii, pe rând: `ce poți să faci`, `mergi înainte`, `caută o persoană`, `ridică obiectul`, `stop`. Terminalul 1 arată ce spune robotul.

Mesajul `speech to text is off` din terminalul 2 e normal aici: pachetele de voce se instalează la pasul următor.

Testele automate:

```
python -m pytest -n 4
```

## 2. Test cu vocea ta

Tot cu robotul simulat, pe calculatorul care are microfonul.

```bash
pip install -e ".[mac,voice]"     # pe Mac
pip install -e ".[stt,voice]"     # pe Windows
```

1. Repornești terminalul 2 și aștepți `speech to text is ready`. Prima dată descarcă modelul Whisper.
2. În terminalul 3, în loc de `chat`, pornești `python -m sixbot voice --enter`.
3. Apeși Enter, aștepți `Listening...` și spui comanda. Apare ce s-a auzit și ce răspunde robotul.
4. Când merge, pornești `python -m sixbot voice`, fără `--enter`, și spui întâi „hey jarvis”.

Pe Mac, la prima folosire, permiți terminalului accesul la microfon.

---

## 3. Instalare pe MacBook

Faci pașii pentru Mac de la [testul rapid](#1-test-rapid-fără-robot), apoi:

```bash
pip install -e ".[mac]"
cp .env.example .env
scutil --get LocalHostName
```

Ultima comandă îți dă numele Mac-ului în rețea. Dacă afișează `MacBook-Ana`, adresa lui este `MacBook-Ana.local`.

Ai un Mac cu multă memorie și vrei alt model? Îl compari cu cel actual, pe comenzi de robot:

```bash
python -m sixbot bench gemma4:e4b gemma4:12b
```

## 4. Instalare pe Raspberry Pi

Raspberry Pi 5 cu Raspberry Pi OS pe 64 de biți.

```bash
sudo apt update
sudo apt install -y git python3-venv libportaudio2 alsa-utils
git clone https://github.com/RedLight88/6x6-voce.git
cd 6x6-voce
python3 -m venv --system-site-packages .venv
source .venv/bin/activate
pip install -e ".[voice,speech]"
pip install --no-deps openwakeword
cp .env.example .env
```

`--system-site-packages` lasă proiectul să vadă bibliotecile de cameră și GPIO instalate cu `apt`. `openwakeword` se instalează separat pentru că cere un pachet care nu există pe versiunile noi de Python și de care nu avem nevoie.

Vocea robotului, în română:

```bash
python -m piper_tts.download_voices ro_RO-mihai-medium --download-dir ~/voices
```

Verifici microfonul și difuzorul USB:

```bash
arecord -d 3 -f S16_LE -r 16000 -c 1 test.wav && aplay test.wav
```

## 5. Conectezi cele două calculatoare

Mac-ul și Pi-ul trebuie să fie în aceeași rețea.

**1. Tokenul.** Îl faci o singură dată, pe oricare:

```bash
python -m sixbot token
```

**2. `.env` pe ambele.** Tokenul și cele două adrese sunt **identice** pe Mac și pe Pi:

```ini
SIXBOT_TOKEN=...ce a afișat comanda...
SIXBOT_ROBOT_URL=http://sixbot.local:8001
SIXBOT_BRAIN_URL=http://MacBook-Ana.local:8000
```

Numele Pi-ului îl afli cu `hostname`. Dacă numele `.local` nu merg în rețeaua voastră, folosiți adresele IP.

Pe Pi, tot în `.env`, pui și vocea, cu calea completă:

```ini
SIXBOT_PIPER_VOICE=/home/UTILIZATOR/voices/ro_RO-mihai-medium.onnx
```

**3. Proba legăturii, încă fără motoare:**

| Unde | Comanda |
|---|---|
| Pi | `python -m sixbot robot --sim` |
| Mac | `python -m sixbot brain --sim` |

Pe Mac, când întreabă, permiți conexiunile de intrare. Apoi verifici din alt terminal, tot pe Mac:

```bash
curl http://localhost:8000/health
```

`"robot": true` înseamnă că sunt conectate. Încerci și `python -m sixbot chat` pe Mac, apoi `python -m sixbot voice` pe Pi.

Fișierul `.env` conține tokenul și nu ajunge pe GitHub (e în `.gitignore`). Nu deschideți porturile 8000 și 8001 spre internet.

## 6. Conectezi hardware, video și QR

Fiecare parte se leagă separat și poate lipsi la început.

| Parte | Unde | Ce se scrie |
|---|---|---|
| **Hardware** | Pi, [`sixbot/robot/real.py`](sixbot/robot/real.py) | metodele pentru motoare, senzori, cameră |
| **Recunoaștere video** | Mac, `.env` | `SIXBOT_VISION_FUNCTION=modul:functie`, sau un program care trimite la `POST /detections` |
| **Cititor QR** (Andrei) | Mac, `.env` | `SIXBOT_QR_FUNCTION=modul:functie` |

Formatul exact, cu exemple: **[docs/INTEGRARE.md](docs/INTEGRARE.md)**.

Funcțiile pornesc singure pe măsură ce hardware-ul e gata. Pe Pi vezi ce lipsește:

```bash
python -m sixbot functions
```

`pick_up` și `put_down` rămân oprite pe robotul real, pentru că nu are gripper. În simulare merg. Ca să poți spune „ridică cutia cu scule”, legi textul din codul QR de un nume. Pe Mac deschizi `http://localhost:8000/docs`, apeși „Authorize”, pui tokenul și trimiți la `POST /objects`:

```json
{"code": "BOX-7", "name": "cutia cu scule"}
```

## 7. Prima probă pe robot

⚠️ Roțile în aer, iar cineva cu mâna lângă butonul roșu.

1. Pi: `python -m sixbot robot` (fără `--sim`)
2. Mac: `python -m sixbot brain` (fără `--sim`)
3. Mac: `python -m sixbot chat`

| Încerci | Trebuie |
|---|---|
| `mergi înainte` | cele 4 roți cu motor spre față, circa 2 s (cele din mijloc sunt libere) |
| `mergi înainte`, cu mâna în fața senzorului | roțile se opresc |
| `ia-o la dreapta` | roțile din stânga în față, cele din dreapta în spate; fără `turn_clearance_cm`, refuză și spune de ce |
| `mergi înainte 10 secunde`, apoi `stop` | oprire imediată |
| butonul roșu în timpul mersului | oprire, iar robotul spune motivul; apoi aprinzi plăcile de la butoanele lor |
| preiei controllerul PS5 în timpul mersului | vocea se oprește, iar robotul spune motivul |
| oprești serverul de pe Mac în timpul mersului | robotul se oprește singur |

Abia apoi pui robotul pe podea și pornești `python -m sixbot voice` pe Pi. Cuvântul de trezire oprește și el robotul.

---

## Probleme frecvente

| Ce vezi | Ce faci |
|---|---|
| `Refusing to listen on 0.0.0.0 without a token` | pui `SIXBOT_TOKEN` în `.env`, pasul 5 |
| `wrong or missing X-Sixbot-Token` | tokenul diferă între Mac și Pi |
| „Nu ajung la robot” | serverul de pe Pi e oprit sau `SIXBOT_ROBOT_URL` e greșit; încearcă IP-ul |
| „M-am gândit prea mult, așa că nu mă mișc” | au trecut peste 5 s de la comandă; în terminalul de pe Mac vezi pe rândul `model:` cât a durat `load` și `prompt`, iar `ollama ps` arată dacă modelul încape tot pe placa video |
| „Modelul de limbaj nu răspunde” | pornești Ollama; verifici cu `ollama list` că modelul există |
| `speech to text is off` | lipsesc pachetele de voce: `.[mac]` pe Mac, `.[stt]` pe Windows |
| `Heard nobody` | `SIXBOT_SILENCE_RMS` în `.env`, sub valoarea `Loudest` afișată |
| aude greșit | vorbești mai aproape; pe Windows încerci `SIXBOT_STT_MODEL=medium` |
| se trezește singur / nu se trezește | crești / scazi `SIXBOT_WAKE_THRESHOLD` (acum 0,5) |
| „Recunoașterea video nu răspunde” | modulul video nu trimite rapoarte sau dă eroare; vezi terminalul de pe Mac |
| „Cititorul de coduri QR nu răspunde” | `SIXBOT_QR_FUNCTION` lipsește sau dă eroare; vezi terminalul de pe Mac |
| `These settings no longer exist` | în `.env` ai nume vechi (`SIXBOT_MAX_POWER`...); mesajul spune cu ce le înlocuiești |
| `not one of ...` / `switched off or not available` | funcția așteaptă hardware: `python -m sixbot functions` pe Pi |

După ce schimbi `.env`, repornești serverul. Toate setările, cu explicații: [`sixbot/config.py`](sixbot/config.py).

## Stadiu

Verificat: testele automate și conversația prin ambele servere, cu robotul simulat, pe Windows, cu `gemma4:e4b`.
Neverificat încă: pe Mac M4, pe Raspberry Pi, cu microfonul și difuzorul reale, pe robotul fizic.
