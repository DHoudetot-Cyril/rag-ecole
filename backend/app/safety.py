"""Nettoyage des réponses du LLM avant leur envoi à l'interface.

Un document piégé peut faire écrire au modèle une image ou un lien dont l'adresse contient une
information lue dans un autre document. Un navigateur charge une image sans clic : l'information
partirait alors vers un serveur extérieur. Le modèle n'est donc pas cru sur parole :

- aucune image, aucun lien Markdown ni aucune balise HTML ne peut se former ;
- une adresse web n'est conservée que si son domaine figure dans `ALLOWED_LINK_HOSTS`.
"""

from __future__ import annotations

import re

LINK_REMOVED = "« lien retiré »"

# Seuls séparateurs reconnus. Aucun motif ci-dessous ne les contient : un texte peut donc être
# nettoyé mot par mot, en streaming, avec le même résultat que d'un seul bloc.
_BLANK = " \t\r\n"

_NEUTRALISE = [
    # Échappements et entités que Markdown décoderait : « https:\/\/ », « https:&#47;&#47; ».
    (re.compile(r"\\+(?=[/:.])"), ""),
    (re.compile(r"&(?=#|\w+;)"), "& "),
    # « [texte](adresse) », « ![image](adresse) » et « [ref]: adresse » exigent des signes collés.
    (re.compile(r"\](?=[(:])"), "] "),
    # Balises HTML et liens automatiques « <https://…> ».
    (re.compile(r"<(?=[A-Za-z/!?])"), "< "),
]
_URL = re.compile(rf"(?:https?://|www\.)[^{_BLANK}]*", re.IGNORECASE)
# Après le domaine : un chemin, ou de la ponctuation. Tout autre signe (« @ », « \ »…) est refusé,
# car il peut faire comprendre un autre domaine au navigateur (« https://ent.fr@pirate.fr »).
_STRICT_URL = re.compile(
    r"(?:https?://)?([a-z0-9-]+(?:\.[a-z0-9-]+)*)\.?(?::\d+)?(?:[/?#].*|[\d\[\]()*_\"'`,;:.!»…\u00a0\u202f]*)",
    re.IGNORECASE,
)
_TRAILING = re.compile(r"(?:\[\d{1,2}\]|[).,;:!?»\"*])*$")


class AnswerSanitizer:
    """À utiliser une fois par réponse : `feed` pour chaque morceau, puis `flush` à la fin."""

    def __init__(self, allowed_hosts: list[str]):
        self.allowed_hosts = [host.lower().strip(".") for host in allowed_hosts if host.strip(".")]
        self._pending = ""

    def _allowed(self, url: str) -> bool:
        match = _STRICT_URL.fullmatch(url)
        if match is None:
            return False
        host = match.group(1).lower()
        return any(host == allowed or host.endswith("." + allowed) for allowed in self.allowed_hosts)

    def _replace_url(self, match: re.Match) -> str:
        url = match.group(0)
        return url if self._allowed(url) else LINK_REMOVED + _TRAILING.search(url).group(0)

    def clean(self, text: str) -> str:
        for pattern, replacement in _NEUTRALISE:
            text = pattern.sub(replacement, text)
        return _URL.sub(self._replace_url, text)

    def feed(self, delta: str) -> str:
        """Rend les mots terminés et garde le dernier, qui peut encore devenir une adresse."""
        self._pending += delta
        cut = max(self._pending.rfind(blank) for blank in _BLANK) + 1
        ready, self._pending = self._pending[:cut], self._pending[cut:]
        return self.clean(ready)

    def flush(self) -> str:
        ready, self._pending = self._pending, ""
        return self.clean(ready)
