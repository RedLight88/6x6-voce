# 6x6-voce

Comenzi vocale pentru robotul 6x6. Două servere Python care vorbesc între ele:

```
 RASPBERRY PI (robot)                         MACBOOK M4 (creier)
 microfon + cuvânt de trezire  ── WAV ──────►  voce → text (Whisper)
                                               text → funcții (LLM local, Ollama)
 execută funcțiile, în siguranță  ◄─ acțiuni ─ baza de date (SQLite)
 motoare, senzori, camere      ── cadru ────►  recunoașterea voastră video
                               ── evenimente ► ce s-a întâmplat, salvat în baza de date
```

LLM-ul nu atinge motoarele. Alege din catalogul de funcții, iar robotul verifică fiecare număr și se oprește singur.

**Lucrezi la hardware sau la video?** Citește [docs/INTEGRARE.md](docs/INTEGRARE.md).

## Pornire în simulare, fără robot

Python 3.11 sau mai nou și [Ollama](https://ollama.com/download).

```
python -m venv .venv
.venv/bin/pip install -e ".[dev]"
ollama pull gemma4:e4b
```

Pe Windows, în loc de `.venv/bin/` scrii `.venv\Scripts\`. Apoi, în trei terminale:

```
.venv/bin/python -m sixbot robot --sim
.venv/bin/python -m sixbot brain --sim
.venv/bin/python -m sixbot chat
```

În `chat` scrii ce ai spune: `mergi înainte`, `caută o persoană`, `stop`, `ce poți să faci`.

## Test cu vocea ta, fără robot

Oprește `chat` și lasă serverele simulate pornite. Instalezi pachetele de voce, apoi repornești `brain`:

```
.venv/bin/pip install -e ".[stt,voice]"      # pe Mac: ".[mac,voice]"
.venv/bin/python -m sixbot voice --enter
```

Apeși Enter, spui comanda, iar în terminal apare ce s-a auzit și ce răspunde robotul. Prima pornire a lui `brain`
descarcă modelul Whisper. Fără `--enter`, aștepți cuvântul de trezire: „hey jarvis”.

Dacă scrie „Heard nobody”, pui `SIXBOT_SILENCE_RMS` în `.env` sub valoarea „Loudest” afișată.

## Pornire pe bune

1. Faci un token: `python -m sixbot token`.
2. Copiezi `.env.example` ca `.env` pe ambele calculatoare, cu **același** token și cu adresele corecte.
3. Pe Mac: `pip install -e ".[mac]"`, apoi `python -m sixbot brain`. Prima pornire descarcă modelul Whisper.
4. Pe Pi: `pip install -e ".[voice,speech]"`, apoi `python -m sixbot robot` și, în alt terminal, `python -m sixbot voice`.

Prima probă se face cu roțile în aer și cu cineva lângă butonul roșu.

## Comenzi

| Comandă | Ce face |
|---|---|
| `python -m sixbot robot` | serverul de pe Raspberry Pi |
| `python -m sixbot brain` | serverul de pe Mac |
| `python -m sixbot voice` | ascultă microfonul |
| `python -m sixbot chat` | comenzi scrise în loc de voce |
| `python -m sixbot functions` | ce funcții merg și ce metode hardware lipsesc |
| `python -m sixbot bench MODEL ...` | cât de bine alege un LLM funcțiile și cât de repede |
| `python -m pytest -n 6` | testele |

Cu serverele pornite, toate adresele se pot încerca din browser: `http://ADRESA-MAC:8000/docs` și `http://ADRESA-ROBOT:8001/docs` (butonul „Authorize” cere tokenul).
