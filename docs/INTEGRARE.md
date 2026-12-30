# Ce are de integrat fiecare

| Echipa | Fișierul | Ce scrie |
|---|---|---|
| Hardware | [`sixbot/robot/real.py`](../sixbot/robot/real.py) | 8 metode: motoare, senzori, cameră, lumini |
| Video | propriul modul | o funcție Python sau un `POST /detections` |
| Oricine | [`sixbot/functions/`](../sixbot/functions/) | funcții noi, o singură declarație |

Funcțiile robotului (`move`, `search_around`...) sunt deja scrise peste aceste metode. Nu trebuie refăcute.

## Hardware

Completați clasa `RealHardware`. Descrierea exactă a fiecărei metode e în [`hardware.py`](../sixbot/robot/hardware.py).

| Metodă | Întoarce | Fără ea nu merg |
|---|---|---|
| `set_motors(left, right)` | – (valori de la −1 la 1) | toate mișcările |
| `motion_block()` | motivul pentru care nu are voie să meargă, sau `None` | toate mișcările |
| `distance_cm(direction)` | centimetri liberi în `"forward"` / `"backward"` | `move`, `move_distance`, `explore`, `approach`, `follow` |
| `camera_jpeg(camera)` | un cadru JPEG de la `"front"` / `"rear"` | tot ce ține de video |
| `set_lights(on)` | – | `lights` |
| `heading_deg()` | 0–360, crește spre dreapta | opțional: fără ea virajele sunt cronometrate |
| `odometry_m()` | metri rulați pe stânga și pe dreapta | opțional: fără ea distanțele sunt cronometrate |
| `battery()` | `{"volts": 12.9, "amps": 3.1}` | opțional |

Le puteți scrie pe rând. O funcție pornește singură când are toate metodele de care are nevoie, iar până atunci LLM-ul nici nu află de ea. Verificați cu `python -m sixbot functions`.

Trei reguli:

- **Un senzor fără citire validă întoarce `None`**, nu ultima valoare. La `None`, robotul nu pornește.
- **`motion_block()` trebuie să știe** de E-STOP (D48), de armare (SWA) și de modul manual al telecomenzii (SWB). Altfel vocea și telecomanda se bat pe motoare.
- **Arduino oprește singur roțile** dacă nu primește nicio comandă 0,5 s. Dacă Raspberry Pi se blochează, nimeni altcineva nu le mai poate opri în afară de butonul roșu.

## Recunoașterea video

Robotul are nevoie să știe ce obiecte sunt în cadru și unde: `label`, `confidence` (0–1) și `x`, centrul obiectului, de la −1 (marginea din stânga) la 1 (dreapta). Etichetele sunt în engleză, cu litere mici: `person`, `chair`.

**Varianta 1: o funcție Python.** O apelăm noi, cu un cadru, când robotul are nevoie:

```python
# our_vision.py
from sixbot.brain.vision import from_box

def recognise(jpeg: bytes) -> list[dict]:
    # ... modelul vostru ...
    return [from_box("person", confidence=0.91, x1=120, x2=260, width=640)]
```

În `.env` pe Mac: `SIXBOT_VISION_FUNCTION=our_vision:recognise`

**Varianta 2: un program separat**, care urmărește camera tot timpul și trimite rezultatul fiecărui cadru:

```python
import httpx

headers = {"X-Sixbot-Token": TOKEN}
frame = httpx.get("http://sixbot.local:8001/camera/front.jpg", headers=headers).content
httpx.post("http://localhost:8000/detections", headers=headers, json={
    "camera": "front",
    "age_ms": 80,          # cât a trecut de la capturarea cadrului
    "objects": [{"label": "person", "confidence": 0.91, "x": -0.4}],
})
```

- Trimiteți și **lista goală** când nu e nimic în cadru. Fără niciun raport nou timp de 2 s, robotul spune că recunoașterea video nu răspunde.
- `age_ms` contează: după un viraj, robotul ignoră cadrele făcute înainte să fi întrebat.

În ambele variante, puneți în `SIXBOT_VISION_LABELS` ce știe modelul. LLM-ul alege ținta doar din lista aceea.

## O funcție nouă

O singură declarație. De aici ies unealta pentru LLM, limitele, rândul din baza de date și frazele vocale.

```python
# în sixbot/functions/devices.py
@robot_function(
    "Sound the horn.",                       # după asta alege LLM-ul, în engleză
    category="devices",
    needs=("sound_horn",),                   # metodă nouă, adăugată în Hardware și RealHardware
    max_seconds=10,
    spoken={"ro": "claxonez", "en": "sound the horn"},
    phrases={"claxonează": {}, "honk": {}})  # fraze întregi care sar peste LLM
def horn(ctx: Context, seconds: Annotated[float, Num(0.2, 3)] = 0.5):
    ctx.hw.sound_horn(seconds)
```

Ce primiți în `ctx`:

| | |
|---|---|
| `ctx.drive_for(stânga, dreapta, secunde)` | merge; întoarce `"done"` sau `"obstacle"` |
| `ctx.drive_distance(metri)`, `ctx.turn_by(grade)` | distanță, viraj (plus = dreapta) |
| `ctx.see()`, `ctx.detect("person")` | ce vede camera |
| `ctx.say(text)`, `ctx.sleep(secunde)` | vorbește, așteaptă |
| `ctx.hw` | metodele hardware, fără `set_motors` |

Folosiți `ctx.sleep`, niciodată `time.sleep`: altfel funcția nu aude „stop” (roțile se opresc oricum).

## Catalogul de acum

| Funcție | Argumente (limite) |
|---|---|
| `move` | `direction` forward/backward, `seconds` 0,2–10, `speed` 10–100 % |
| `move_distance` | `direction`, `meters` 0,1–5, `speed` |
| `turn` | `direction` left/right, `degrees` 1–360 |
| `stop`, `wait` | – / `seconds` 0,1–60 |
| `explore` | `seconds` 5–120, `speed` |
| `look`, `take_photo` | `camera` front/rear |
| `search_around` | `target` (opțional) |
| `approach` | `target` |
| `follow` | `target`, `seconds` 5–300 |
| `lights` | `on` |
| `say`, `report_status` | `sentence` / – |
| `last_seen`, `list_abilities` | `target` / – (rulează pe Mac, din baza de date) |

## Ce oprește robotul

| Situație | Ce se întâmplă |
|---|---|
| „stop”, „stai”, „oprește-te” | roțile se opresc fără să aștepte LLM-ul, restul listei se anulează |
| cuvântul de trezire | la fel |
| obstacol mai aproape de `SIXBOT_STOP_CM` | se oprește, spune, anulează restul |
| senzor de distanță fără citire | nu merge |
| E-STOP, nearmat, mod manual | nu merge, spune motivul |
| Mac-ul sau Wi-Fi-ul dispare în timpul unei acțiuni | se oprește în câteva secunde |
| funcția se blochează | roțile se opresc după 0,5 s |
| LLM-ul cere prea mult | numerele se taie la limită; o direcție greșită se refuză |

**La virajele pe loc nu se verifică obstacolele**: senzorii din față și din spate nu văd în lateral.

## Baza de date

Un fișier SQLite pe Mac, `data/sixbot.db`. Schema: [`schema.sql`](../sixbot/db/schema.sql).

| Tabel | Ce ține |
|---|---|
| `functions` | catalogul, ce e disponibil și ce e oprit de voi |
| `phrases` | fraze care sar peste LLM; adăugați cu `POST /phrases` |
| `commands`, `actions` | ce s-a auzit, ce s-a apelat, cum s-a terminat |
| `detections`, `photos` | ce a văzut și când |
| `telemetry`, `events` | senzori la 10 s (păstrați 14 zile), obstacole, conexiuni pierdute |
| `meta` | intern: până unde s-au citit evenimentele robotului |

## Diferențe față de planul din noiembrie

Numele și limitele pentru `move`, `turn`, `stop`, `lights` au rămas. S-au schimbat:

- În loc de clasa `Robot` (`start`, `stop`, `snapshot`, `jpeg`), echipa de control scrie `RealHardware`, mai mică. Cozile, limitele și oprirea sunt deja făcute.
- `look` nu mai are `question`: recunoașterea voastră întoarce obiecte, nu răspunde la întrebări.
- Distanța de oprire e 40 cm, nu 25. De reglat pe robotul real.
