# Ce are de integrat fiecare

| Echipa | Fișierul | Ce scrie |
|---|---|---|
| Hardware | [`sixbot/robot/real.py`](../sixbot/robot/real.py) | metodele pentru motoare, senzori, cameră, lumini |
| Video | propriul modul | o funcție Python sau un `POST /detections` |
| Andrei | propriul modul | funcția care citește codurile QR |
| Oricine | [`sixbot/functions/`](../sixbot/functions/) | funcții noi, o singură declarație |

Funcțiile robotului (`move`, `search_around`...) sunt deja scrise peste aceste metode. Nu trebuie refăcute: programul de voce le execută. Doar `explore` ajunge la navigare; `go_to_place` va ajunge și ea, dar nu e scrisă încă.

## Robotul

| Parte | Cum e |
|---|---|
| Motoare | 4 roți de hoverboard cu motorul în ele: față și spate, stânga și dreapta. Cele două din mijloc se învârt liber |
| Comanda lor | Raspberry Pi → USB → Arduino Mega → 2 plăci de hoverboard, care primesc **viteze**, nu putere |
| Distanța parcursă | din senzorii Hall ai motoarelor |
| Baterie | 24 V (25,6 V nominal, între 20 și 29,2 V), măsurată cu INA226 |
| Telecomandă | controller PS5, prin Bluetooth la Pi |
| E-STOP | taie curentul motoarelor; un contact merge la Arduino, pe D48, **normal închis**: deschis înseamnă apăsat sau fir rupt. După el, plăcile rămân stinse până apasă cineva butoanele lor |
| Cameră | una, în față: Camera Module 3 Wide, 102° pe orizontală, 67° pe verticală, la 46,5 cm de sol, dreaptă. **În spate nu e cameră** |
| LiDAR | 360°, la ≈ 38,5 cm de sol |
| Ultrasonice, IMU | două în față și două în spate; BNO055 |
| Lumini | 4 LED-uri în față, comandate de modulul de viziune |
| Gripper | nu există |
| Mărime | ≈ 94 × 48 cm; la un viraj pe loc, colțurile ajung la ≈ 55 cm de centru |

Pe Pi rulează ROS 2 Jazzy. Microfonul și difuzorul sunt USB, tot la Pi.

**Ce nu vede:** camera vede podeaua abia de la ≈ 80 cm în fața robotului și fața unui om în picioare de la ≈ 1,7 m. LiDAR-ul nu vede obiectele mai joase decât el, nici o fâșie de ≈ 11° exact în spate.

## Hardware

Completați clasa `RealHardware`. Descrierea exactă a fiecărei metode e în [`hardware.py`](../sixbot/robot/hardware.py).

| Metodă | Întoarce | Fără ea nu merg |
|---|---|---|
| `set_motors(left, right)` | – (viteza părții stângi și a părții drepte, de la −1 la 1) | toate mișcările |
| `motion_block()` | motivul pentru care nu are voie să meargă, sau `None` | toate mișcările |
| `distance_cm(direction)` | centimetri liberi în `"forward"` / `"backward"` | `move`, `move_distance`, `explore`, `approach`, `follow` |
| `turn_clearance_cm()` | centimetri de la centrul robotului până la cel mai apropiat lucru din jur | `turn`, `search_around` și orice viraj din `approach` și `follow` |
| `camera_jpeg(camera)` | un cadru JPEG de la `"front"`, singura din `CAMERAS` | tot ce ține de video |
| `set_lights(on)` | – (trimite o cerere modulului de viziune, nu aprinde LED-urile) | `lights` |
| `explore_room(ctx, seconds, speed)` | – (va chema navigarea, Nav2) | `explore` |
| `cancel_navigation()` | – (anulează ținta Nav2 și blochează navigarea până la o comandă nouă) | opțional: fără ea, „stop” nu oprește navigarea |
| `gripper_move(action)` | – (`"grab"` prinde și ridică, `"release"` coboară și dă drumul) | `pick_up`, `put_down` |
| `gripper_state()` | `"moving"`, `"holding"` sau `"empty"` | `pick_up`, `put_down` |
| `gripper_stop()` | – (îngheață pe loc) | `pick_up`, `put_down` |
| `heading_deg()` | 0–360, crește spre dreapta (ROS crește spre stânga: convertiți în `real.py`) | opțional: fără ea virajele sunt cronometrate |
| `odometry_m()` | metri rulați pe stânga și pe dreapta | opțional: fără ea distanțele sunt cronometrate |
| `battery()` | `{"volts": 25.6, "amps": 3.1}` | opțional |

Le puteți scrie pe rând. O funcție pornește singură când are toate metodele de care are nevoie, iar până atunci LLM-ul nici nu află de ea. Verificați cu `python -m sixbot functions`.

**Viteza.** `set_motors(1, 1)` înseamnă `SIXBOT_MAX_SPEED_MPS`, în metri pe secundă. Acum e 0,5, **provizoriu: trebuie măsurat pe robotul real**. E singurul loc care spune cât de repede are voie robotul; `SIXBOT_TURN_SPEED` și `SIXBOT_CREEP_SPEED` sunt părți din ea. Separat, plăcile vor fi limitate la ≈ 1 m/s.

**Ce rămâne oprit pe robotul real:** `pick_up` și `put_down`, pentru că nu există gripper (nu scrieți metodele `gripper_...`), și `explore`, până când `explore_room` cheamă navigarea. Plimbarea la întâmplare există doar în simulare. LLM-ul și „ce poți să faci?” nu le pomenesc. La „adu-mi...” sau „ridică...” robotul răspunde mereu că nu are gripper, fără să întrebe LLM-ul.

**Oprite până scrieți `turn_clearance_cm`:** `turn` și `search_around`. `approach` și `follow` merg doar drept înainte: dacă trebuie să se întoarcă, se opresc și spun de ce. LLM-ul încă vede `turn` și `search_around`, iar codul le refuză: fără ele în listă, `gemma4:e4b` pornea înainte la „rotește-te la dreapta”.

Reguli:

- **Un senzor fără citire validă întoarce `None`**, nu ultima valoare. La `None`, robotul nu merge. Asta e valabil și pentru metodele opționale, odată scrise.
- **`distance_cm` se măsoară de la marginea robotului**, nu de la senzor: LiDAR-ul e mult în interior. Întoarceți valoarea mai mică dintre ultrasonice și LiDAR.
- **`motion_block()` trebuie să știe** de E-STOP apăsat, de plăcile stinse, de omul care conduce cu controllerul PS5 și de Arduino care nu răspunde. Altfel vocea și telecomanda se bat pe motoare.
- **Arduino oprește singur roțile** dacă nu primește nicio comandă 0,5 s. Dacă Raspberry Pi se blochează, nimeni altcineva nu le mai poate opri în afară de butonul roșu.
- **`cancel_navigation()` se cheamă la fiecare „stop”**, după ce roțile au primit oprirea, și când nu navighează nimic. Trebuie să se întoarcă imediat. Dacă dă eroare, robotul spune „Atenție: navigarea nu s-a oprit”. Nu se cheamă când o comandă nouă o înlocuiește pe cea veche: acolo `explore_room` își anulează singură ținta, în `finally`.
- **`gripper_stop()` nu dă drumul obiectului.** Se cheamă la fiecare „stop” și după fiecare funcție, și când nu se mișcă nimic.

## Ridicarea obiectelor cu cod QR

> **Oprită pe robotul real: nu are gripper.** Codul rămâne și merge în simulare. Chiar și cu gripper, la 20 cm camera nu vede un cod aflat pe podea, pentru că e la 46,5 cm înălțime.

`pick_up` face tot drumul: se rotește până vede codul, se apropie, se aliniază, prinde și ridică. Citirea codului o face Andrei.

**1. Andrei: o funcție Python**, pe Mac, care primește un cadru și întoarce codurile din el:

```python
# our_qr.py
from sixbot.brain.vision import from_corners

def read_qr(jpeg: bytes) -> list[dict]:
    # ... cititorul lui Andrei: textul și cele 4 colțuri, în pixeli ...
    return [from_corners("BOX-7", [(300, 100), (340, 100), (340, 140), (300, 140)], width=640)]
```

În `.env` pe Mac: `SIXBOT_QR_FUNCTION=our_qr:read_qr`. Fără coduri în cadru, întoarce lista goală.

Fără `from_corners`, întoarce direct `{"code": "BOX-7", "x": 0.1, "size": 0.05}`: `x` ca la video, iar `size` e latura codului împărțită la lățimea imaginii. Din `size` se calculează distanța, deci trebuie să fie corect.

**2. Dați nume codurilor**, ca să le puteți spune cu vocea. Din `http://ADRESA-MAC:8000/docs`, la `POST /objects`:

```json
{"code": "BOX-7", "name": "cutia cu scule"}
```

`code` este exact textul din codul QR. Apoi merge „ridică cutia cu scule”. „Ridică obiectul” ia codul cel mai apropiat pe care îl vede.

**3. Măsurați pe robotul real** și puneți în `.env` pe robot:

| Setare | Ce măsurați | Acum |
|---|---|---|
| `SIXBOT_QR_SIZE_CM` | latura codului tipărit, fără marginea albă | 8 |
| `SIXBOT_GRAB_CM` | distanța cameră–cod la care se poate închide prinderea | 20 |
| `SIXBOT_CAMERA_FOV_DEG` | unghiul orizontal al camerei | 102 |
| `SIXBOT_CREEP_STOP_CM` | cât de aproape are voie la final, după senzorul de distanță | 8 |

Distanța se calculează din cât de mare se vede codul, deci **toate codurile trebuie tipărite la aceeași mărime**.

Distanța și virajele presupun o imagine fără distorsiune. O lentilă atât de largă poate avea, mai ales spre margini: comparați pe robotul real și corectați cadrul dacă e nevoie.

**4. Stabiliți cu Andrei rezoluția camerei** și mărimea codului: `pick_up` găsește doar ce poate citi funcția lui.

Pe ultimii centimetri robotul are voie mai aproape decât `SIXBOT_STOP_CM`, dar numai încet și câte 15 cm, cu verificare după fiecare pas. Dacă prinderea se închide și nu ține nimic, spune că nu a reușit și anulează restul comenzii.

**Limite:** codul trebuie să fie spre cameră și cam drept în fața prinderii. Robotul nu ocolește obiectul ca să-i caute codul și nu reglează înălțimea.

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
| `ctx.drive_distance(metri)`, `ctx.turn_by(grade)` | distanță, viraj (plus = dreapta); fără loc de viraj, funcția se oprește |
| `ctx.see()`, `ctx.detect("person")` | ce vede camera |
| `ctx.see_codes()` | codurile QR din cadru, cu distanța |
| `ctx.grip("grab")` | prinde sau dă drumul; întoarce `"holding"` sau `"empty"` |
| `ctx.say(text)`, `ctx.sleep(secunde)` | vorbește, așteaptă |
| `ctx.hw` | metodele hardware, fără cele care mișcă ceva |

Folosiți `ctx.sleep`, niciodată `time.sleep`: altfel funcția nu aude „stop” (roțile se opresc oricum).

## Catalogul de acum

| Funcție | Argumente (limite) |
|---|---|
| `move` | `direction` forward/backward, `seconds` 0,2–10, `speed` 10–100 % |
| `move_distance` | `direction`, `meters` 0,1–5, `speed` |
| `turn` | `direction` left/right, `degrees` 1–360 |
| `stop`, `wait` | – / `seconds` 0,1–60 |
| `explore` (doar în simulare) | `seconds` 5–120, `speed` |
| `look`, `take_photo` | `camera`: doar front |
| `search_around` | `target` (opțional) |
| `approach` | `target` |
| `follow` | `target`, `seconds` 5–300 |
| `pick_up` (doar în simulare) | `target`: numele obiectului (opțional) |
| `put_down` (doar în simulare) | – |
| `lights` | `on` |
| `say`, `report_status` | `sentence` / – |
| `last_seen`, `list_abilities` | `target` / – (rulează pe Mac, din baza de date) |

## Ce oprește robotul

| Situație | Ce se întâmplă |
|---|---|
| „stop”, „stai”, „oprește-te” | roțile și prinderea se opresc fără să aștepte LLM-ul, restul listei se anulează, ținta navigării la fel (dacă există `cancel_navigation`) |
| cuvântul de trezire | la fel |
| obstacol mai aproape de `SIXBOT_STOP_CM` | se oprește, spune, anulează restul |
| senzor de distanță, busolă sau odometrie fără citire | nu merge |
| E-STOP, plăci stinse, om la controllerul PS5, Arduino mut | nu merge, spune motivul |
| prea puțin loc pentru un viraj pe loc, sau `turn_clearance_cm` nu e scrisă | nu se întoarce, spune |
| comandă de mișcare mai veche de `SIXBOT_MAX_COMMAND_AGE_S` (5 s) când ar trebui să plece spre robot | nu merge, cere să o repeți; timpul se măsoară pe Mac, de când a primit propoziția |
| Mac-ul sau Wi-Fi-ul dispare în timpul unei acțiuni | se oprește în câteva secunde |
| funcția se blochează | roțile se opresc după 0,5 s |
| LLM-ul cere prea mult | numerele se taie la limită; o direcție greșită se refuză |

**Robotul nu se întoarce pe loc până nu există `turn_clearance_cm`**, ca să nu dea cu colțul într-un perete sau într-un om. După ce există:

- cere mai mult de `SIXBOT_TURN_RADIUS_CM` (60) în jur, la orice unghi, deci lângă un perete sau într-o ușă refuză și corecțiile mici;
- obiectele mai joase decât LiDAR-ul și fâșia de ≈ 11° din spate rămân nevăzute.

## Baza de date

Un fișier SQLite pe Mac, `data/sixbot.db`. Schema: [`schema.sql`](../sixbot/db/schema.sql).

| Tabel | Ce ține |
|---|---|
| `functions` | catalogul, ce e disponibil și ce e oprit de voi |
| `phrases` | fraze care sar peste LLM; adăugați cu `POST /phrases` |
| `commands`, `actions` | ce s-a auzit, ce s-a apelat, cum s-a terminat |
| `detections`, `photos` | ce a văzut și când |
| `objects` | numele obiectelor cu cod QR |
| `telemetry`, `events` | senzori la 10 s (păstrați 14 zile), obstacole, conexiuni pierdute |
| `meta` | intern: până unde s-au citit evenimentele robotului |

## Diferențe față de planul din noiembrie

Numele și limitele pentru `move`, `turn`, `stop`, `lights` au rămas. S-au schimbat:

- În loc de clasa `Robot` (`start`, `stop`, `snapshot`, `jpeg`), echipa de control scrie `RealHardware`, mai mică. Cozile, limitele și oprirea sunt deja făcute.
- `look` nu mai are `question`: recunoașterea voastră întoarce obiecte, nu răspunde la întrebări.
- Distanța de oprire e 40 cm, nu 25. De reglat pe robotul real.
