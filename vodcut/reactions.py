"""Short conversational cues used by the local highlight detector."""
import re

_CONFIDENCE = re.compile(
    r"\b(?:watch this|i(?:'ve| have) got this|what could (?:possibly )?go wrong|"
    r"confia em mim|deixa comigo|não tem como dar errado)\b", re.I,
)
_REVERSAL = re.compile(
    r"\b(?:i take (?:it|that) back|i spoke too soon|never mind|that backfired|"
    r"retiro o que (?:eu )?disse|falei cedo demais|deu ruim|esquece o que eu disse)\b", re.I,
)
_PUN_REPLY = re.compile(
    r"\b(?:was that a (?:dad joke|pun)|that was a (?:terrible|horrible|bad) pun|"
    r"foi um trocadilho|essa foi de tiozão|que trocadilho (?:horrível|péssimo))\b", re.I,
)


def comedy_response(text: str, previous: str = "") -> bool:
    if _PUN_REPLY.search(text):
        return True
    for reply in _REVERSAL.finditer(text):
        lead_in = (previous[-160:] + " " + text[:reply.start()])[-160:]
        if _CONFIDENCE.search(lead_in):
            return True
    return False
