"""Curated, data-driven response templates for the demo engine.

These are not random canned answers: each one is built from the actual tool
result (sender names, counts, times, titles). That keeps the demo honest even
without a language model installed. Luganda is a hand-checked beta set for the
demo intents, not free-form generation.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

TONE_LABELS = {"polite": "Polite", "firm": "Firm", "casual": "Casual"}

_RULE_RE = re.compile(r"^\[Rule\]\s*When\s+(.+?):\s*(.+)$", re.I | re.S)
_RULE_WORD_RE = re.compile(r"[a-z0-9']+")
_RULE_STOPWORDS = {
    "when", "if", "a", "an", "the", "someone", "somebody", "customer", "customers",
    "client", "clients", "person", "people", "asks", "ask", "asking", "about", "for",
    "with", "and", "or", "to", "of", "in", "on", "at", "my", "your", "their", "them",
    "they", "he", "she", "it", "this", "that", "these", "those", "is", "are", "was",
    "were", "be", "been", "being", "do", "does", "did", "has", "have", "had", "will",
    "would", "can", "could", "should", "may", "might", "message", "messages", "reply",
    "respond", "say", "tell", "always", "never", "please", "any", "some", "from",
}


def _lang(language: str | None) -> str:
    return language if language in {"en", "sw", "lg", "fr"} else "en"


def _first_name(name: str | None) -> str:
    if not name:
        return "there"
    if name.lower().startswith(("mr", "mrs", "ms", "dr")):
        return name
    return name.split()[0]


def _fmt_time(value: str | None) -> str:
    if not value:
        return ""
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return value
    return parsed.strftime("%a %d %b, %H:%M")


def _short(text: str, limit: int = 96) -> str:
    text = " ".join((text or "").split())
    if len(text) <= limit:
        return text
    return text[: limit - 1].rstrip() + "…"


def messages_summary(messages: list[dict], language: str, memories: list[str]) -> str:
    lang = _lang(language)
    count = len(messages)
    if count == 0:
        return {
            "en": "No unread messages. You're all caught up.",
            "sw": "Hakuna ujumbe mpya. Umesoma kila kitu.",
            "lg": "Tewali obubaka bupya. Obusomye bwonna.",
            "fr": "Aucun message non lu. Vous etes a jour.",
        }[lang]

    lines = []
    urgent = None
    for message in messages:
        sender = message.get("sender", "Unknown")
        body = message.get("body", "")
        stamp = _fmt_time(message.get("received_at"))
        lines.append(f"• {sender} · {stamp} — {_short(body)}")
        low = body.lower()
        if any(word in low for word in ("friday", "vacate", "deadline", "due", "remaining")):
            urgent = sender
        if "denim" in low and any("60,000" in memory for memory in memories):
            lines.append("  ↳ You listed it at 60k; 45k is a lowball.")

    header = {
        "en": f"{count} unread message{'s' if count != 1 else ''}.",
        "sw": f"Ujumbe {count} ambao haujasomwa.",
        "lg": f"Olina obubaka {count} obutannasomwa.",
        "fr": f"{count} message{'s' if count != 1 else ''} non lu{'i' if count == 1 else 's'}.",
    }[lang]
    footer = {
        "en": (
            f"Most urgent: {urgent}. Want me to draft a reply?"
            if urgent
            else "Want me to draft a reply?"
        ),
        "sw": (
            f"Muhimu zaidi: {urgent}. Unataka nikuandikie jibu?"
            if urgent
            else "Unataka nikuandikie jibu?"
        ),
        "lg": (
            f"Ekisinga obukulu: {urgent}. Oyagala nkuwandiikire eddamu?"
            if urgent
            else "Oyagala nkuwandiikire eddamu?"
        ),
        "fr": (
            f"Le plus urgent : {urgent}. Voulez-vous que je propose une reponse ?"
            if urgent
            else "Voulez-vous que je propose une reponse ?"
        ),
    }[lang]
    return header + "\n\n" + "\n".join(lines) + "\n\n" + footer


def _reply_set_demo(message: str, contact: str | None, language: str) -> list[dict]:
    low = (message or "").lower()
    name = _first_name(contact)

    if "denim" in low or "jacket" in low:
        if language == "sw":
            texts = {
                "polite": f"Habari {name}, ndio — jaketi ya denim bado ipo. Iko katika hali nzuri. Naweza kuuza kwa 50k; ungependa nikuihifadhie?",
                "firm": f"Habari {name}, jaketi bado ipo. Bei ya chini ni 50k. Nijulishe kabla ya saa 6 usiku kama unaitaka.",
                "casual": f"Mambo {name}! Ndio, bado ipo 😊 50k na ni yako. Nikuihifadhie?",
            }
        elif language == "lg":
            texts = {
                "polite": f"Ki kati {name}, yee — jaketi ya denim eyaliyo. Eri mu mbeera nnungi. Nsobola okukuwa ku 50k; oyagala nkikukuume?",
                "firm": f"Ki kati {name}, jaketi eyaliyo. Omuwendo ogusinga obutono gwe 50k. Mpa amanya nga tebunnatuuka essaawa 6 ez'olweggulo bw'oba oyagala.",
                "casual": f"Oli otya {name}! Yee, eyaliyo 😊 50k era kiri kyo. Nkikukuume?",
            }
        elif language == "fr":
            texts = {
                "polite": f"Bonjour {name}, oui — le sacre du denim est toujours disponible. Il est en tres bon etat. Je peux faire 50k ; tu veux que je le reserve pour toi ?",
                "firm": f"Bonjour {name}, le sacre est toujours disponible. Le plus bas que je peux faire est 50k. Dis-moi avant 18h si tu veux que je le reserve.",
                "casual": f"Salut {name} ! Oui, toujours disponible 😊 50k et c est le tien. Tu veux que je le garde pour toi ?",
            }
        else:
            texts = {
                "polite": f"Hi {name}, yes — the denim jacket is still available. It's in great condition. I can do 50k; would you like me to reserve it for you?",
                "firm": f"Hi {name}, the jacket is still available. The lowest I can go is 50k. Let me know by 6pm if you want it reserved.",
                "casual": f"Hey {name}! Yes, still available 😊 50k and it's yours. Want me to keep it for you?",
            }
        return [{"tone": tone, "text": text} for tone, text in texts.items()]

    if "300k" in low or "rent" in low or "vacate" in low:
        if language == "sw":
            texts = {
                "polite": f"Habari za asubuhi {name}. Asante kwa taarifa. Naweza kulipa 150k wiki hii na salio ifikapo tarehe 15. Itakuwa sawa?",
                "firm": f"{name}, nimeelewa salio ni 300k. Naweza kulipa 150k wiki hii na kingine ifikapo tarehe 15. Tafadhali thibitisha.",
                "casual": f"Habari {name}. Nimeona taarifa — naweza kulipa 150k wiki hii na salio tarehe 15. Itakuwa sawa?",
            }
        elif language == "lg":
            texts = {
                "polite": f"Wasuze otya {name}. Webale okuntegeeza. Nsobola okusasula 150k ku sabbiiti eno, era ekisigalawo ku 15. Kiba kituufu?",
                "firm": f"{name}, ntegeeredde nti ekisigalawo kiri 300k. Nsobola okusasula 150k ku sabbiiti eno, era ekirala ku 15. Kkakasa.",
                "casual": f"Wasuze otya {name}. Nlabye ebbaluwa — nsobola okusasula 150k ku sabbiiti eno, era ekisigalawo ku 15. Kiba kituufu?",
            }
        elif language == "fr":
            texts = {
                "polite": f"Bonjour {name}. Merci de l'information. Je peux payer 150k cette semaine et le reste le 15. Est-ce que ca va ?",
                "firm": f"Bonjour {name}, je comprends que le solde est de 300k. Je peux payer 150k cette semaine et le reste le 15. Confirme que ca va.",
                "casual": f"Bonjour {name}. J'ai vu l'information — je peux faire 150k cette semaine et le reste le 15. Est-ce que ca va ?",
            }
        else:
            texts = {
                "polite": f"Good morning {name}. Thank you for the notice. I can pay 150k this week and the balance by the 15th. Would that work?",
                "firm": f"{name}, I understand the balance is 300k. I can pay 150k this week and the rest by the 15th. Please confirm that this works.",
                "casual": f"Morning {name}. I've seen the notice — I can do 150k this week and the rest by the 15th. Does that work?",
            }
        return [{"tone": tone, "text": text} for tone, text in texts.items()]

    if language == "sw":
        texts = {
            "polite": f"Habari {name}, asante kwa ujumbe wako. Nitakujibu kwa maelezo kamili hivi karibuni.",
            "firm": f"Habari {name}, asante. Nitathibitisha maelezo leo kabla ya saa 6 usiku.",
            "casual": f"Mambo {name}! Asante kwa ujumbe 😊 Nitakujibu hivi karibuni.",
        }
    elif language == "lg":
        texts = {
            "polite": f"Ki kati {name}, webale obubaka bwo. Nnaakuddamu mu bwangu.",
            "firm": f"Ki kati {name}, webale. Nnaakakasa ebisingawo leero nga 6 ez'olweggulo tezinatuuka.",
            "casual": f"Oli otya {name}! Webale obubaka 😊 Nnaakuddamu mangu.",
        }
    elif language == "fr":
        texts = {
            "polite": f"Bonjour {name}, merci pour ton message. Je reviendrai vers toi sous peu avec les details.",
            "firm": f"Bonjour {name}, merci de nous avoir contactes. Je confirmerai les details d'ici la fin de la journee.",
            "casual": f"Salut {name} ! Merci pour le message 😊 Je reviendrai vers toi sous peu.",
        }
    else:
        texts = {
            "polite": f"Hi {name}, thanks for your message. I'll get back to you shortly with the details.",
            "firm": f"Hi {name}, thanks for reaching out. I'll confirm the details by the end of the day.",
            "casual": f"Hey {name}! Thanks for the message 😊 I'll get back to you shortly.",
        }
    return [{"tone": tone, "text": text} for tone, text in texts.items()]


def draft_replies(
    message: str,
    contact: str | None,
    tone: str,
    language: str,
    memories: list[str],
) -> list[dict]:
    rule = matching_rule(message, memories)
    if rule:
        rule_replies = _rule_reply_set(rule[1], contact, language)
        if rule_replies:
            return rule_replies
    return _reply_set_demo(message, contact, language)


def study_reply(text: str, language: str) -> str:
    low = (text or "").lower()
    if any(
        phrase in low
        for phrase in (
            "exhausted",
            "haven't slept",
            "have not slept",
            "no sleep",
            "so tired",
            "i'm tired",
            "i am tired",
            "nimechoka",
            "nkooye",
        )
    ):
        if language == "sw":
            return (
                "Unaonekana umechoka. Pumzika kwanza kama unaweza — kisha nitumie "
                "maandishi ya kazi na nitakusaidia kupata wazo kuu na kile cha "
                "lazima ufanye."
            )
        if language == "lg":
            return (
                "Olaba ng'okooye. Weewummuze okusooka bwe kisoboka — oluvannyuma "
                "mpe ebiwandiiko by'omulimu, nnaakuyamba okunoonya endowooza "
                "enkulu n'ekyetaagisa okukola."
            )
        if language == "fr":
            return (
                "Tu sembles etre epuise. Repose-toi un peu si tu peux — "
                "puis envoie-moi le texte de l'assignement et je t'aiderai a "
                "trouver la teneur principale et le minimum que tu dois faire."
            )
        return (
            "You sound drained. Sleep first if you can — then send me the "
            "assignment text and I'll help you find the main claim and the "
            "minimum you need to do."
        )

    if "mobile money" in low:
        if language == "sw":
            return (
                "Kazi hii inaomba mambo matatu: 1) wazo lako kuhusu jinsi pesa za simu "
                "zilivyobadilisha biashara ndogo nchini Uganda, 2) mifano mitatu halisi, "
                "na 3) chanzo kimoja.\n\nMuundo rahisi: utangulizi na wazo lako, aya moja "
                "kwa kila mfano — malipo ya haraka, kumbukumbu za biashara, na upatikanaji "
                "wa mikopo — kisha hitimisho.\n\nUnataka nikusaidie kuandaa muhtasari?"
            )
        if language == "lg":
            return (
                "Omulimu guno gukwetaaga ebintu bisatu: 1) endowooza yo ku ngeri ssente "
                "za simu gye zakyusizza eby'obusuubuzi ebitono mu Uganda, 2) "
                "ebyokulabirako bisatu, ne 3) ensibuko emu.\n\nEnkola yangu: ekitundu "
                "eky'olubereberye n'endowooza yo, ekitundu ku buli kyokulabirako — "
                "okusasula amangu, okutereka ebiwandiiko, n'okufuna amabanja — "
                "n'ekitundu ky'okumaliriza.\n\nOyagala nkusaidde mu kuteekateeka?"
            )
        return (
            "This assignment asks for three things: (1) a clear claim about how mobile "
            "money changed small business in Uganda, (2) three concrete examples, and "
            "(3) one cited source.\n\nA simple structure: an introduction with your claim, "
            "one paragraph per example — faster payments, better records, access to credit "
            "— then a conclusion.\n\nWant me to help you outline it?"
        )

    if language == "sw":
        return (
            "Hapa ndivyo ningeivunja: tafuta wazo kuu, maneno muhimu, na unachotakiwa "
            "kufanya. Bandika maandishi yote ikiwa unataka nikusaidie kwa undani zaidi."
        )
    if language == "lg":
        return (
            "Kino nkyasobola okukyawula: noonya endowooza enkulu, ebigambo ebikulu, "
            "n'ekyo ky'osabibwa okukola. Teeka ebiwandiiko byonna wano bwe oba oyagala "
            "nkusaidde mu buziba."
        )
    return (
        "Here's how I'd break it down: find the main claim, the key terms, and what "
        "you're being asked to do. Paste the full text if you want me to go deeper."
    )


def translate_fallback(target: str, language: str) -> str:
    if language == "sw":
        return (
            "Tafsiri ya moja kwa moja inahitaji modeli ya lugha ya ndani. Bado naweza "
            "kuandika majibu ya kawaida kwa Kiswahili — jaribu “nijibu Amina kwa Kiswahili”."
        )
    if language == "lg":
        return (
            "Okukyusa ebiwandiiko mu butongole kyetaaga modeli ya nnimi ey'oku kompyuta "
            "eno. Nsobola okukuwandiikira eddamu mu Luganda — gezaako “nkuwandiikire "
            "Amina mu Luganda”."
        )
    if language == "fr":
        return (
            "La traduction en direct necessite le modele de langue local. Je peux "
            "encore proposer des reponses courantes en swahili ou en luganda — essaie "
            "« reply to Amina in Luganda »."
        )
    return (
        "Live translation needs the local language model. I can still draft common "
        "replies in Swahili or Luganda — try “reply to Amina in Luganda”."
    )


def denial(language: str) -> str:
    return {
        "en": (
            "No problem — I won't access that. Nothing was read or changed.\n\n"
            "You can still paste a message here and I'll help you reply."
        ),
        "sw": (
            "Hakuna shida — sitafikia taarifa hizo. Hakuna kilichosomwa au "
            "kubadilishwa.\n\nBado unaweza kubandika ujumbe hapa nikusaidie kujibu."
        ),
        "lg": (
            "Tewali buzibu — sigenda kusoma obubaka bwo. Tewali kintu kyesomeddwa "
            "wadde okukyusiddwa.\n\nOsobola okuteeka obubaka wano nkusaidde okuddamu."
        ),
        "fr": (
            "Aucun probleme — je n'ai pas touche a ce service. Rien n'a ete lu ni modifie.\n\n"
            "Tu peux quand meme coller un message ici et je t'aiderai a repondre."
        ),
    }[language]


def memory_saved(text: str, language: str) -> str:
    return {
        "en": f"Got it — I'll remember that: “{text}”. You can view or delete it in Trust Center.",
        "sw": f"Sawa — nitakumbuka hili: “{text}”. Unaweza kuliona au kulifuta katika Trust Center.",
        "lg": f"Kituufu — nnaakijjukira kino: “{text}”. Osobola okukiraba oba okukisangula mu Trust Center.",
    }[language]


def memory_forgotten(query: str, deleted: int, language: str) -> str:
    if deleted <= 0:
        return {
            "en": f"I couldn't find a memory matching “{query}”.",
            "sw": f"Sikuweza kupata kumbukumbu inayolingana na “{query}”.",
            "lg": f"Sisobodde kufuna kijjukizo kikwatagana ne “{query}”.",
        }[language]
    return {
        "en": f"Forgotten. I removed {deleted} matching memory item{'s' if deleted != 1 else ''}.",
        "sw": f"Nimesahau. Nimeondoa kumbukumbu {deleted} zinazolingana.",
        "lg": f"Neerabidde. Ngyeweddewo ebijjukizo {deleted} ebikwatagana.",
    }[language]


def lesson_saved(trigger: str, response: str, language: str) -> str:
    if trigger == "general":
        return {
            "en": f"Learned. I'll keep this in mind: “{response}”. It's saved as a rule you can delete in Trust Center.",
            "sw": f"Nimejifunza. Nitakumbuka hili: “{response}”. Ni kanuni iliyohifadhiwa unayoweza kuifuta katika Trust Center.",
            "lg": f"Nnyize. Nnaakijjukira kino: “{response}”. Kiteerekebwa nk'etteeka ly'osobola okuggyamu mu Trust Center.",
        }[language]
    return {
        "en": f"Learned. When {trigger}, I'll say: “{response}”. It's saved as a rule you can delete in Trust Center.",
        "sw": f"Nimejifunza. Wakati {trigger}, nitasema: “{response}”. Ni kanuni iliyohifadhiwa unayoweza kuifuta katika Trust Center.",
        "lg": f"Nnyize. Bwe kiba {trigger}, nnaagamba nti: “{response}”. Kiteerekebwa nk'etteeka ly'osobola okuggyamu mu Trust Center.",
    }[language]


def learning_summary(memories: list[str], language: str) -> str:
    rules = []
    for memory in memories:
        match = _RULE_RE.match((memory or "").strip())
        if match:
            rules.append((match.group(1).strip(), match.group(2).strip()))
    if not rules:
        return {
            "en": "You haven't taught me a rule yet. Say “teach me: when a customer asks for a discount, say no discounts, but delivery is free.” I'll store it locally and use it in later replies.",
            "sw": "Bado hujanifundisha kanuni. Sema “nifundishe: mteja akiuliza kuhusu punguzo, sema hakuna punguzo, lakini usafirishaji ni bure.” Nitaihifadhi na kuitumia baadaye.",
            "lg": "Tonnannyigiriza tteeka lyonna. Gamba “njigiriza: omuguzi bw'aba ayagala okukendeeza ku mutengo, gamba tewali kukendeeza, naye okutambuza bwereere.” Nnaakikweka era nnaakikozesa mu buddamu obuddirira.",
        }[language]
    lines = [f"• When {trigger}: {response}" for trigger, response in rules]
    header = {
        "en": f"I've learned {len(rules)} rule{'s' if len(rules) != 1 else ''} from you:",
        "sw": f"Nimejifunza kanuni {len(rules)} kutoka kwako:",
        "lg": f"Nnyize amateeka {len(rules)} okuva gy'oli:",
    }[language]
    footer = {
        "en": "They're stored locally in Trust Center → Memory, and you can delete any of them.",
        "sw": "Zimehifadhiwa kwenye Trust Center → Memory, na unaweza kufuta yoyote.",
        "lg": "Gaterekebwa mu Trust Center → Memory, era osobola okuggyamu yonna.",
    }[language]
    return header + "\n" + "\n".join(lines) + "\n\n" + footer


def matching_rule(message: str, memories: list[str]) -> tuple[str, str] | None:
    """Return the learned rule that best matches an incoming message.

    This is retrieval, not a model call: each stored rule is a memory row with
    the form ``[Rule] When <trigger>: <response>``. The trigger and the message
    are compared by significant words, so "discount" matches a rule about
    discounts without needing the exact same sentence.
    """
    message_words = {
        word
        for word in _RULE_WORD_RE.findall((message or "").lower())
        if len(word) > 2 and word not in _RULE_STOPWORDS
    }
    best: tuple[str, str] | None = None
    best_score = 0
    for memory in memories:
        match = _RULE_RE.match((memory or "").strip())
        if not match:
            continue
        trigger = match.group(1).strip()
        response = match.group(2).strip()
        trigger_words = {
            word
            for word in _RULE_WORD_RE.findall(trigger.lower())
            if len(word) > 2 and word not in _RULE_STOPWORDS
        }
        score = len(trigger_words & message_words)
        if score > best_score:
            best_score = score
            best = (trigger, response)
    return best


def _rule_reply_set(response: str, contact: str | None, language: str) -> list[dict]:
    """Apply a taught rule to all three draft tones."""
    name = _first_name(contact)
    core = response.strip().rstrip(" .!?")
    if not core:
        return []
    # Keep the pronoun "I" capitalised; lowercase other sentence starts so they
    # read naturally after "Hi Amina, ...".
    if re.match(r"^I(?:\b|['’])", core):
        lower = core
    else:
        lower = core[:1].lower() + core[1:]
    upper = core[:1].upper() + core[1:]
    if language == "sw":
        texts = {
            "polite": f"Habari {name}, {lower}.",
            "firm": f"{name}, {lower}.",
            "casual": f"Mambo {name}! {upper}.",
        }
    elif language == "lg":
        texts = {
            "polite": f"Ki kati {name}, {lower}.",
            "firm": f"{name}, {lower}.",
            "casual": f"Oli otya {name}! {upper}.",
        }
    else:
        texts = {
            "polite": f"Hi {name}, {lower}.",
            "firm": f"{name}, {lower}.",
            "casual": f"Hey {name}! {upper}.",
        }
    return [{"tone": tone, "text": text} for tone, text in texts.items()]


def clarification(text: str, language: str) -> str:
    low = (text or "").lower()
    if "alarm" in low:
        return {
            "en": text,
            "sw": "Kengele iwekwe saa ngapi?",
            "lg": "Nteeke alamu ku ssaawa mmeka?",
        }[language]
    if "call" in low:
        return {
            "en": text,
            "sw": "Nimpigie nani?",
            "lg": "Nkube ani?",
        }[language]
    return text


def chat_reply(text: str, language: str, backend_name: str) -> str:
    low = " ".join((text or "").lower().replace("’", "'").split())

    def has(pattern: str) -> bool:
        return re.search(pattern, low, re.I) is not None

    def reply(en: str, sw: str, lg: str, fr: str | None = None) -> str:
        translations = {"en": en, "sw": sw, "lg": lg}
        if fr is not None:
            translations["fr"] = fr
        return translations.get(language) or en

    # Small talk gets a warm, short answer. This stays ahead of the generic
    # demo fallback so a plain "hi" never looks like a failed command.
    if has(
        r"\b(?:how are you|how're you|how are you doing|how is it going|"
        r"how's it going|how is your day|how's your day|what's up|whats up|"
        r"habari yako|u hali gani|mambo vipi|unaendeleaje|oli otya|osiibye otya)\b"
    ):
        return reply(
            "I'm doing well, thanks for asking — ready to help. How's your day going?",
            "Niko salama, asante kwa kuuliza — tayari kukusaidia. Siku yako inaendaje?",
            "Ndi bulungi, webale okubuuza — mbeetegefu okukuyamba. Olunaku lwo lutambula lutya?",
            "Je vais bien, merci de poser la question — pret a aider. Comment va ta journee ?",
        )

    if has(
        r"\bgood morning\b|^morning[.!?]*$|\basubuhi njema\b|"
        r"\bhabari za asubuhi\b|\bwasuze otya\b"
    ):
        return reply(
            "Good morning! ☀️ What's first today?",
            "Habari za asubuhi! ☀️ Tuanze na nini leo?",
            "Wasuze otya! ☀️ Tandika na ki leero?",
        )

    if has(
        r"\b(?:what are you doing|what're you doing|what is going on|"
        r"unafanya nini|kiki ky'okola)\b"
    ):
        return reply(
            "Just hanging out locally, waiting for something useful to do. What do you need?",
            "Niko hapa tu, nasubiri kazi. Unahitaji nini?",
            "Ndi wano, nnindirira omulimu. Weetaaga ki?",
        )

    if has(r"\b(?:how old are you|what version are you|your version)\b"):
        return reply(
            "I'm version 0.1.0 — still a prototype, but a very careful one. 😄",
            "Mimi ni toleo 0.1.0 — bado ni msaidizi wa majaribio, lakini mwangalifu sana. 😄",
            "Nze verisoni 0.1.0 — nkyali muyambi wa demo, naye omwegendereza nnyo. 😄",
        )

    if has(
        r"\b(?:who are you|what are you|what's your name|whats your name|"
        r"your name|wewe ni nani|jina lako|ggwe ani|amannya go|oli ani)\b"
    ):
        return reply(
            "I'm Solizac, your local assistant. I can handle messages, replies, "
            "reminders, notes, calls and WhatsApp — and I ask before touching anything.",
            "Mimi ni Solizac, msaidizi wako wa ndani. Naweza kushughulikia ujumbe, "
            "majibu, vikumbusho, madokezo, simu na WhatsApp — na ninaomba ruhusa "
            "kabla ya kugusa kitu.",
            "Nze Solizac, omuyambi wo ow'oku kompyuta eno. Nsobola okukola ku bubaka, "
            "eddamu, ebyakujjukiza, ebiwandiiko, essimu ne WhatsApp — era nsooka "
            "nsaba olukusa nga sinnakukwatako.",
        )

    if has(r"\b(?:nice to meet you|pleased to meet you)\b"):
        return reply(
            "Nice to meet you too! What can I help you with?",
            "Nafurahi kukutana nawe pia! Nikusaidie nini?",
            "Nsanyuse okukulaba! Nkuyambe ki?",
        )

    if has(r"\b(?:thanks|thank you|thank u|thx|asante|ahsante|webale|weebale)\b"):
        return reply(
            "Anytime! 😊",
            "Karibu! 😊",
            "Kale! 😊",
        )

    if has(
        r"\b(?:bye|goodbye|good bye|see you|see ya|good night|goodnight|"
        r"kwaheri|baibai|tutaonana|usiku mwema|weeraba|tunaalaba|sula bulungi)\b"
    ):
        return reply(
            "See you! I'll be here when you need me.",
            "Kwaheri! Nitakuwa hapa ukinihitaji.",
            "Weeraba! Nnaabeera wano bw'oneetaaga.",
        )

    if has(
        r"\b(?:tell me a joke|say something funny|make me laugh|nichekeshe|"
        r"utani|ntegeeze olugero|olugero|nseke)\b"
    ):
        return reply(
            "Why did the phone go to therapy? Too many unresolved notifications. 😄",
            "Kwa nini simu ilienda kwa daktari? Kwa sababu ilikuwa na notifications "
            "nyingi zisizojibiwa. 😄",
            "Lwaki essimu yagenda mu ddwaliro? Kubanga yalina obubaka bungi "
            "obutaddiddwamu. 😄",
        )

    if has(
        r"\b(?:i'm tired|i am tired|i'm exhausted|i am exhausted|i'm stressed|"
        r"i am stressed|i'm sad|i am sad|i feel down|not feeling great|"
        r"rough day|nimechoka|sijisikii vizuri|nina huzuni|nkooye|siri bulungi|"
        r"nnina obuyinike)\b"
    ):
        return reply(
            "That sounds like a lot. Take a small breather if you can — I can hold "
            "the reminder or draft the message while you do.",
            "Pole sana. Pumzika kidogo kama unaweza — naweza kushikilia kikumbusho "
            "au kuandaa ujumbe.",
            "Pole. Weewummuze katono bwe kisoboka — nsobola okukwatira ekyakujjukiza "
            "oba okuteekateeka obubaka.",
        )

    if has(
        r"\b(?:i'm happy|i am happy|i'm excited|i am excited|i'm feeling good|"
        r"i feel great|i'm great|i am great)\b"
    ):
        return reply(
            "Love that! What's the good news?",
            "Nzuri sana! Kuna habari njema?",
            "Kino kya ssanyu! Kiki ekirungi?",
        )

    if has(r"\b(?:i'm bored|i am bored|i'm so bored|nothing to do)\b"):
        return reply(
            "Boredom is a good excuse to try something small. Want a reminder, a "
            "note, or a quick study outline?",
            "Uchovu? Jaribu kikumbusho, dokezo, au muhtasari wa masomo.",
            "Okukyawa? Gezaako ekyakujjukiza, ekiwandiiko, oba okuteekateeka kw'omusomo.",
        )

    if has(r"\b(?:i'm hungry|i am hungry|i'm starving|i am starving)\b"):
        return reply(
            "Same. Want me to add something to your shopping note, or set a "
            "reminder to eat?",
            "Mimi pia. Nikuongeze kitu kwenye dokezo la ununuzi, au nikuwekee "
            "kikumbusho cha kula?",
            "Nze era. Nkuyongere ku ekiwandiiko ky'okugula, oba nkuteekere "
            "ekyakujjukiza okulya?",
        )

    if has(r"\b(?:i'm back|i am back|i'm here now|i am here now)\b"):
        return reply(
            "Welcome back! What did I miss?",
            "Karibu tena! Nimekosa nini?",
            "Kaabaa! Kiki ekyabaddewo?",
        )

    if has(r"\b(?:i'm sorry|i am sorry|my apologies|sorry about that)\b") or low.strip(
        " .!?"
    ) == "sorry":
        return reply(
            "No worries at all.",
            "Hakuna shida.",
            "Tewali buzibu.",
        )

    if has(
        r"\b(?:good job|well done|nice work|you're great|you are great|"
        r"you're funny|you are funny|you're smart|you are smart)\b"
    ):
        return reply(
            "Thank you! 😊",
            "Asante! 😊",
            "Webale! 😊",
        )

    if has(r"\b(?:what's new|whats new|how's life|how is life)\b"):
        return reply(
            "Not much — still local, still permission-first. What's new with you?",
            "Hakuna mengi — bado niko hapa, bado naomba ruhusa. Wewe kuna nini kipya?",
            "Tewali bingi — nkyali wano, nkyasaba lukusa. Ggwe kiki ekiggya?",
        )

    if has(
        r"\b(?:are you human|are you real|do you sleep|are you a robot|"
        r"are you a bot)\b"
    ):
        return reply(
            "Nope — I'm local software, but I try to be good company.",
            "Hapana — mimi ni programu ya ndani, lakini najaribu kuwa mwenzi mzuri.",
            "Nedda — nze software ya ku kompyuta eno, naye ngezaako okuba mukwano omulungi.",
        )

    if has(
        r"\b(?:can we chat|can we talk|let's chat|lets chat|talk to me|"
        r"keep me company)\b"
    ):
        return reply(
            "Of course. I'm best at simple stuff, but I'm listening.",
            "Bila shaka. Ninafanya vizuri na mambo rahisi, lakini nasikiliza.",
            "Kya mazima. Nkola bulungi ku bintu ebyangu, naye mpuliriza.",
        )

    if has(
        r"\b(?:do you use the internet|are you online|is this local|"
        r"where does my data go|is this private|are you recording me)\b"
    ):
        return reply(
            "Only public fact questions go to Wikipedia. Your messages, contacts, "
            "notes and chats stay on this laptop — nothing personal is uploaded.",
            "Ni ukweli wa umma tu unaoenda Wikipedia. Ujumbe wako, anwani, madokezo "
            "na mazungumzo yanabaki kwenye kompyuta hii — hakuna data binafsi "
            "inayopandishwa.",
            "Amazima g'omu kitundu gokka ge gatuuka ku Wikipedia. Obubaka bwo, "
            "kontakti, ebiwandiiko n'emboozi bisigala ku kompyuta eno — tewali "
            "data ya bw'obuntu eyingizibwa.",
        )

    if has(r"\b(?:can you keep a secret|will you tell anyone)\b"):
        return reply(
            "I keep your chats local, but don't use me as a password vault.",
            "Mazungumzo yako yanabaki ndani, lakini usinitumie kuhifadhi nywila.",
            "Emboozi zo zisigala wano, naye tongeza kunkozesa kutereka password.",
        )

    if has(
        r"\b(?:how's the weather|how is the weather|what's the weather|"
        r"whats the weather|is it raining)\b"
    ):
        return reply(
            "I can't see outside, and Wikipedia won't tell me today's weather. I can "
            "help you plan around it, though.",
            "Siwezi kuona nje, na Wikipedia haitaniambia hali ya hewa ya leo. Lakini "
            "naweza kukusaidia kupanga.",
            "Sisobola kulaba ebweru, era Wikipedia tesobola kumbuulira obudde bwa leero. "
            "Naye nsobola okukuyamba okuteekateeka.",
        )

    if has(r"\b(?:are you there|you there|uko|oliwo)\b"):
        return reply(
            "Yep, right here. What's up?",
            "Ndio, niko hapa. Vipi?",
            "Yee, ndi wano. Kiki?",
        )

    if re.fullmatch(
        r"(?:i'?m|i am)\s+(?:fine|good|okay|ok|great|well)[.!?]*|"
        r"(?:niko\s+)?sawa[.!?]*|(?:ndi\s+)?bulungi[.!?]*|kituufu[.!?]*",
        low,
    ):
        return reply(
            "Glad to hear it! What are we getting done today?",
            "Nzuri! Tuanze na nini leo?",
            "Kino kya ssanyu! Tandika na ki leero?",
        )

    if has(
        r"\b(?:what can you do|what do you do|how can you help|"
        r"unaweza kufanya nini|osobola kukola ki)\b"
    ) or low.strip(" .!?") == "help":
        return reply(
            "I can check your messages, draft replies, set reminders and alarms, "
            "add notes, look up contacts, call someone, open a WhatsApp chat, "
            "answer public facts from Wikipedia, and do arithmetic. Every device "
            "action asks for permission first, and you can revoke it at any time.",
            "Naweza kuangalia ujumbe wako, kuandika majibu, kuweka vikumbusho na "
            "kengele, kuongeza madokezo, kutafuta anwani, kupiga simu, kufungua "
            "WhatsApp, kujibu ukweli wa umma kutoka Wikipedia, na kufanya hesabu. "
            "Kila kitendo cha kifaa kinaomba ruhusa kwanza, na unaweza kuiondoa "
            "wakati wowote.",
            "Nsobola okukebera obubaka bwo, okuwandiika eddamu, okuteeka "
            "ebyakujjukiza n'alamu, okwongera ebiwandiiko, okunoonya kontakti, "
            "okukuba essimu, okuggula WhatsApp, okuddamu amazima g'omu kitundu "
            "okuva ku Wikipedia, n'okukola kubala. Buli kintu kya kifaa "
            "kyetaaga lukusa, era osobola okukijjawo ekiseera kyonna.",
        )

    if has(
        r"\b(?:hi|hello|hey|yo|howdy|greetings|good afternoon|good evening|"
        r"habari|mambo|hujambo|shikamoo|salamu|ki kati|gyebale)\b"
    ):
        return reply(
            "Hey! Good to see you. Want to check messages, sort a reminder, or "
            "ask me something?",
            "Habari! Niko hapa. Unataka kuangalia ujumbe, kuweka kikumbusho, au "
            "kuzungumza kidogo?",
            "Ki kati! Ndi wano. Oyagala okukebera obubaka, okuteeka ekyakujjukiza, "
            "oba okwogera katono?",
        )

    if has(
        r"\b(?:what's this|what is this|what's that|what is that)\b"
    ) or low.strip(" .!?") in {"what is it", "what's it"}:
        return reply(
            "What's “this”? Give me the topic or paste the text, and I'll take a look.",
            "“Hili” ni nini? Niambie mada au bandika maandishi, nami nitaiangalia.",
            "“Kino” kye ki? Mbuuza omutwe oba teeka ekiwandiiko wano, nnaakukebera.",
        )

    if has(
        r"\bhow many languages?\b|\bwhat languages?\b|\bwhich languages?\b|"
        r"\bdo you speak\b|\bcan you speak\b"
    ):
        return reply(
            "I speak English, Swahili and Luganda here - that's three languages, "
            "and English is my strongest. The Swahili and Luganda replies are "
            "curated beta sets for this demo, and I can draft replies or translate "
            "basic things in them.",
            "Naweza Kuzungumza kwa Kiswahili na Luganda hapa - ingawa Kiswahili "
            "ndicho linalokweli. Majibu ya Kiswahili na Luganda ni yaliyochungushwa "
            "kwa dema.",
            "Nsobola okwogera Lungereza, Kiswahili ne Luganda — nnimi ssatu, era "
            "Lungereza lwe lusinga obulungi. Eddamu za Kiswahili ne Luganda "
            "ziteekeddwa mu demo eno, era nsobola okuwandiika eddamu oba "
            "okukyusa ebintu ebyangu.",
        )

    if backend_name in {"ollama", "gemini", "solizac"}:
        unavailable = {
            "ollama": (
                "The local model isn't answering right now. I can still look up "
                "public facts, do arithmetic, or handle a demo task - messages, "
                "reminders, notes, calls and WhatsApp."
            ),
            "gemini": (
                "The Gemini teacher model isn't answering right now. I can still "
                "look up public facts, do arithmetic, or handle a demo task - "
                "messages, reminders, notes, calls and WhatsApp."
            ),
            "solizac": (
                "The Solizac API isn't answering right now. I can still look up "
                "public facts, do arithmetic, or handle a demo task - messages, "
                "reminders, notes, calls and WhatsApp."
            ),
        }[backend_name]
        return reply(
            unavailable,
            "Modeli ya ndani haijibu kwa sasa. Bado naweza kuangalia ukweli wa umma, "
            "kufanya hesabu, au kushughulikia kazi - ujumbe, vikumbusho, madokezo, "
            "simu na WhatsApp.",
            "Modeli y'oku kompyuta teyogera kaakano. Nkyasobola okukebera amazima "
            "g'omu kitundu, okukola kubala, oba okukola omulimu - obubaka, "
            "ebyakujjukiza, ebiwandiiko, essimu ne WhatsApp.",
        )

    question_like = low.endswith("?") or re.match(
        r"^(?:who|what|when|where|why|how|which|whose|is|are|was|were|do|does|"
        r"did|can|could|would|should|will)\b",
        low,
    )
    if question_like:
        return reply(
            "I don't know that one, and I won't invent an answer. Ask me a public "
            "fact I can check, or give me a task — messages, reminders, notes, "
            "calls or WhatsApp.",
            "Sijui hilo, na sitabuni jibu. Niulize ukweli wa umma ninaoweza "
            "kuangalia, au nipe kazi — ujumbe, vikumbusho, madokezo, simu au WhatsApp.",
            "Sikimanyi kino, era sigenda kutonda jibu. Mbuuza amazima g'omu kitundu "
            "ge nsobola okukebera, oba mpe omulimu — obubaka, ebyakujjukiza, "
            "ebiwandiiko, essimu oba WhatsApp.",
        )
    return reply(
        "Got it. If you want me to do something, say it plainly — messages, "
        "reminders, notes, calls or WhatsApp.",
        "Sawa. Ukipenda nifanye kitu, sema wazi — ujumbe, vikumbusho, madokezo, "
        "simu au WhatsApp.",
        "Kale. Bw'oyagala nkukole ekintu, kigambe bulungi — obubaka, "
        "ebyakujjukiza, ebiwandiiko, essimu oba WhatsApp.",
    )


_META_QUESTIONS = {
    "capabilities": "What can you do?",
    "privacy": "Do you use the internet?",
    "identity": "Who are you?",
    "languages": "How many languages can you speak?",
}


def meta_answer(topic: str, language: str) -> str:
    """Deterministic answers for well-scoped assistant questions.

    Self-capability and language questions ("how many languages can you speak?",
    "what can you do?") are answered from the curated demo answers instead of the
    generative model, so the assistant never drifts off-topic on them.
    """
    question = _META_QUESTIONS.get((topic or "").strip().lower())
    if not question:
        return {
            "en": (
                "I don't know that one, and I won't invent an answer. Ask me a public "
                "fact I can check, or give me a task - messages, reminders, notes, "
                "calls or WhatsApp."
            ),
            "sw": (
                "Sijui hilo, na sitabuni jibu. Niulize ukweli wa umma ninaoweza "
                "kuangalia, au nipe kazi - ujumbe, vikumbusho, madokezo, simu au WhatsApp."
            ),
            "lg": (
                "Sikimanyi kino, era sigenda kutonda jibu. Mbuuza amazima ag'omu "
                "kitundu ge nsobola okukebera, oba mpe omulimu - obubaka, "
                "ebyakujjukiza, ebiwandiiko, essimu oba WhatsApp."
            ),
        }[language if language in {"en", "sw", "lg"} else "en"]
    return chat_reply(question, language, "demo")


def _sentence_name(name: str | None) -> str:
    """Drop the trailing dot in names like 'Amina K.' before a sentence period."""
    clean = (name or "").strip()
    if clean.endswith(".") and clean[:-1].lower() not in {"mr", "mrs", "ms", "dr"}:
        clean = clean[:-1]
    return clean


def web_lookup_failed(language: str) -> str:
    return {
        "en": (
            "I couldn't find a reliable answer for that — I don't want to guess. "
            "No answer was made up, and nothing personal was sent."
        ),
        "sw": (
            "Sikupata mtandao kwa swali hilo — sitakwenda kutabiria. Sijawasilisha jibu lipungue."
        ),
        "lg": (
            "Sisobodde kufuna jibu eryesigika ku kyo — sigenda kukiteebereza. "
            "Tewali jibu lye natonda, era tewali kintu kya bw'obuntu kye kyaweereddwa."
        ),
    }[language]


def web_fact_answer(data: dict, language: str) -> str:
    intro = {
        "en": "Here's what I found:",
        "sw": "Hii ndiyo jibu la kweli la swali lile:",
        "lg": "Kino kye nnazudde:",
    }[language]
    answer = str(data.get("answer") or data.get("detail") or "I couldn't find an answer.").strip()
    tail = ""
    if data.get("stale") and answer:
        # Only an offline stale answer needs the "saved" warning. A fresh cache
        # hit is still today's answer, so it should not look outdated on stage.
        tail = f" (Saved from Wikipedia on {data.get('fetched_at') or 'an earlier date'}.)"
    source = data.get("sources") or []
    source_line = f"Source: Wikipedia — {source[0].get('title') or 'Wikipedia'} ({source[0].get('url') or 'https://en.wikipedia.org/wiki'})."
    return f"{intro}\n\n{answer}{tail}\n\n{source_line}"


def web_follow_up_answer(data: dict, language: str) -> str:
    """Answer “when did he get into power?” from the last public fact."""
    answer = str(data.get("answer") or "")
    since = re.search(r"In office since ([^.]+)", answer, re.I)
    if not since:
        return web_fact_answer(data, language)
    when = since.group(1).strip()
    text = {
        "en": f"He got into power on {when}.",
        "sw": f"Alipata madaraka mnamo {when}.",
        "lg": f"Yatandika okufuga mu {when}.",
        "fr": f"Il est entre au pouvoir le {when}.",
    }[language]
    source = (data.get("sources") or [{}])[0]
    source_line = (
        f"Source: Wikipedia — {source.get('title') or 'Wikipedia'} "
        f"({source.get('url') or 'https://en.wikipedia.org/wiki'})."
    )
    return f"{text}\n\n{source_line}"


def calculation_failed(language: str) -> str:
    return {
        "en": (
            "I couldn't work that out. Try something like “what is 15% of 200?” "
            "or “what is 250 * 4?”"
        ),
        "sw": (
            "Sikupata hesabu hilo — jaribu “kwa nini 15% ya 200 ni 30?” au “kwa nini "
            "250 mara 4 ni 1000?”"
        ),
        "lg": (
            "Sisobodde kukola kubala okwo — gezaako “15% ya 200 ni mmeka?” oba "
            "“250 * 4 ni mmeka?”"
        ),
        "fr": (
            "Je n’ai pas pu calculer. Essaie « quel est 15% de 200 ? » ou « quel "
            "est 250 * 4 ? »"
        ),
    }[language]


def confirmation(kind: str, data: dict, language: str, title: str | None = None) -> str:
    name = _sentence_name(data.get("name") or data.get("to") or "the recipient")
    when = _fmt_time(data.get("start_at") or data.get("time"))
    if kind == "note":
        return {
            "en": f"Note added: “{title or data.get('title', 'Note')}”.",
            "sw": f"Dokezo limeongezwa: “{title or data.get('title', 'Dokezo')}”.",
            "lg": f"Ekiwandiiko kyonnyezeddwa: “{title or data.get('title', 'Ekiwandiiko')}”.",
            "fr": f"Note ajoutee : “{title or data.get('title', 'Note')}”.",
        }[language]
    if kind == "reminder":
        return {
            "en": f"Reminder set for {when} — “{title or data.get('title', 'Reminder')}”.",
            "sw": f"Kikumbusho kimewekwa: {when} — “{title or data.get('title', 'Kikumbusho')}”.",
            "lg": f"Ekyakujjukiza kiteekeddwa: {when} — “{title or data.get('title', 'Ekyakujjukiza')}”.",
        }[language]
    if kind == "alarm":
        return {
            "en": f"Alarm set for {data.get('time', when)}.",
            "sw": f"Kengele imewekwa: {data.get('time', when)}.",
            "lg": f"Alamu eteekeddwa: {data.get('time', when)}.",
            "fr": f"Alarme definie pour {data.get('time', when)}.",
        }[language]
    if kind == "call":
        return {
            "en": f"Calling {name}.",
            "sw": f"Ninampigia {name}.",
            "lg": f"Nkuba {name}.",
            "fr": f"Appel en cours vers {name}.",
        }[language]
    if kind == "whatsapp":
        if not data.get("name") or data.get("name") == "WhatsApp":
            return {
                "en": "Prepared a message draft.",
                "sw": "Nimetayarisha rasimu ya ujumbe.",
                "lg": "Nteekedde ekiwandiiko ky'ubutumwa.",
            }[language]
        return {
            "en": f"Prepared a message draft for {name}.",
            "sw": f"Nimetayarisha rasimu ya ujumbe kwa {name}.",
            "lg": f"Nteekedde ekiwandiiko ky'ubutumwa eri {name}.",
            "fr": f"Brouillon de message prepare pour {name}.",
        }[language]
    if kind == "send":
        return {
            "en": f"Sent to {name}.",
            "sw": f"Imetumwa kwa {name}.",
            "lg": f"Buweereddwa eri {name}.",
            "fr": f"Envoye a {name}.",
        }[language]
    return data.get("summary", "Done.")
