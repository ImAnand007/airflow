from __future__ import annotations

import pytest

from runtime.routing import Target
from tests.routing.test_quickpress import _router


@pytest.mark.parametrize("code, phrase", [
    ("en", "Play the video on my screen"), ("es", "Reproducir el video que está en pantalla"),
    ("bg", "Пусни видеото на екрана"), ("cs", "Přehraj video na obrazovce"),
    ("da", "Afspil videoen på skærmen"), ("de", "Spiele dieses Video ab"),
    ("el", "Παίξε το βίντεο στην οθόνη"), ("et", "Mängi seda videot"),
    ("fi", "Toista näytöllä oleva video"), ("fr", "Lis la vidéo à l'écran"),
    ("hr", "Pusti ovaj video"), ("hu", "Játszd le a videót"),
    ("it", "Riproduci il video sullo schermo"), ("lt", "Leisti vaizdo įrašą"),
    ("lv", "Atskaņo šo video"), ("mt", "Ilgħab il-vidjo"),
    ("nl", "Speel deze video af"), ("pl", "Odtwórz film na ekranie"),
    ("pt", "Reproduza o vídeo na tela"), ("ro", "Redă videoclipul de pe ecran"),
    ("ru", "Включи видео на экране"), ("sk", "Prehraj toto video"),
    ("sl", "Predvajaj ta video"), ("sv", "Spela upp videon på skärmen"),
    ("uk", "Відтвори відео на екрані"),
])
def test_local_video_never_becomes_a_web_search(code: str, phrase: str) -> None:
    step, = _router().parse(phrase, code, final=True)
    assert step.control and step.control.target is Target.MEDIA and not step.line and not step.follow
