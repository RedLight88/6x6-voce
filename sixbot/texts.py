"""Sentences the robot says without the LLM."""

TEXTS = {
    "ok": {"ro": "Bine.", "en": "Okay."},
    "stopped": {"ro": "M-am oprit.", "en": "Stopped."},
    "not_heard": {"ro": "Nu am înțeles.", "en": "I didn't catch that."},
    "no_answer": {"ro": "Nu știu ce să răspund.", "en": "I have no answer for that."},
    "llm_down": {"ro": "Modelul de limbaj nu răspunde. Știu doar comenzile simple.",
                 "en": "The language model is not answering. I only know the simple commands."},
    "robot_down": {"ro": "Nu ajung la robot.", "en": "I can't reach the robot."},
    "brain_down": {"ro": "Nu ajung la calculator.", "en": "I can't reach my brain."},
    "vision_down": {"ro": "Recunoașterea video nu răspunde.", "en": "Video recognition is not answering."},
    "qr_down": {"ro": "Cititorul de coduri QR nu răspunde.", "en": "The QR code reader is not answering."},
    "bad_action": {"ro": "Nu pot face asta: {name}.", "en": "I can't do that: {name}."},
    "obstacle": {"ro": "Ceva e în cale.", "en": "Something is in the way."},
    "no_distance": {"ro": "Nu merg: senzorul de distanță nu răspunde.",
                    "en": "I won't drive: the distance sensor is not answering."},
    "no_heading": {"ro": "Nu merg: busola nu răspunde.", "en": "I won't drive: the compass is not answering."},
    "no_odometry": {"ro": "Nu merg: nu știu cât s-au învârtit roțile.",
                    "en": "I won't drive: I can't tell how far the wheels have rolled."},
    "no_room_to_turn": {"ro": "Nu am loc să mă întorc.", "en": "I have no room to turn."},
    "cannot_turn": {"ro": "Nu mă întorc pe loc: încă nu pot măsura cât loc am în jur.",
                    "en": "I won't turn on the spot: I can't measure the room around me yet."},
    "no_gripper": {"ro": "Nu am gripper, deci nu pot ridica sau aduce obiecte.",
                   "en": "I have no gripper, so I can't lift or bring things."},
    "too_late": {"ro": "M-am gândit prea mult, așa că nu mă mișc. Mai spune o dată.",
                 "en": "I thought about it for too long, so I won't move. Say it again."},
    "navigation_not_stopped": {"ro": "Atenție: navigarea nu s-a oprit.", "en": "Careful: the navigation did not stop."},
    "no_rear_camera": {"ro": "Nu am cameră în spate.", "en": "I have no camera behind me."},
    "motion_blocked": {"ro": "Nu mă pot mișca: {reason}.", "en": "I can't move: {reason}."},
    "action_failed": {"ro": "Nu a mers: {name}.", "en": "That didn't work: {name}."},
    "i_see": {"ro": "Văd: {things}.", "en": "I see: {things}."},
    "i_see_nothing": {"ro": "Nu recunosc nimic.", "en": "I don't recognise anything."},
    "found": {"ro": "Am găsit: {target}.", "en": "I found: {target}."},
    "not_found": {"ro": "Nu am găsit: {target}.", "en": "I did not find: {target}."},
    "lost": {"ro": "Nu mai văd: {target}.", "en": "I can't see it any more: {target}."},
    "arrived": {"ro": "Am ajuns lângă {target}.", "en": "I am next to: {target}."},
    "picked_up": {"ro": "Am ridicat {name}.", "en": "I picked up {name}."},
    "pick_failed": {"ro": "Nu am reușit să ridic {name}.", "en": "I could not pick up {name}."},
    "already_holding": {"ro": "Țin deja ceva. Spune-mi întâi să las jos.",
                        "en": "I am already holding something. Tell me to put it down first."},
    "code_not_found": {"ro": "Nu găsesc codul QR pentru {name}.", "en": "I can't find the QR code of {name}."},
    "the_object": {"ro": "obiectul", "en": "the object"},
    "put_down": {"ro": "Am lăsat jos.", "en": "I put it down."},
    "holding_nothing": {"ro": "Nu țin nimic.", "en": "I am not holding anything."},
    "photo_saved": {"ro": "Am făcut poza.", "en": "Photo taken."},
    "i_can": {"ro": "Pot să: {things}.", "en": "I can: {things}."},
    "i_can_nothing": {"ro": "Încă nu pot face nimic: lipsesc funcțiile hardware.",
                      "en": "I can't do anything yet: the hardware functions are missing."},
    "never_seen": {"ro": "Nu am văzut niciodată: {target}.", "en": "I have never seen: {target}."},
    "last_seen": {"ro": "Ultima dată am văzut {target} acum {ago}.", "en": "I last saw {target} {ago} ago."},
    "status": {"ro": "Stare: {items}.", "en": "Status: {items}."},
    "seconds": {"ro": "{n} secunde", "en": "{n} seconds"},
    "minutes": {"ro": "{n} minute", "en": "{n} minutes"},
    "hours": {"ro": "{n} ore", "en": "{n} hours"},
}


# Targets are English words everywhere (database, detectors); only speech translates them.
LABELS_RO = {
    "person": "o persoană", "chair": "un scaun", "table": "o masă", "door": "o ușă", "ball": "o minge",
    "red ball": "o minge roșie", "bottle": "o sticlă", "cup": "o cană", "backpack": "un rucsac", "bag": "o geantă",
    "phone": "un telefon", "laptop": "un laptop", "book": "o carte", "box": "o cutie", "dog": "un câine",
    "cat": "o pisică", "car": "o mașină", "keys": "niște chei", "plant": "o plantă",
}


def label_name(label: str, language: str) -> str:
    return LABELS_RO.get(label.lower(), label) if language == "ro" else label


def text(key: str, language: str, **values) -> str:
    if "target" in values:
        values["target"] = label_name(values["target"], language)
    return TEXTS[key][language].format(**values)
