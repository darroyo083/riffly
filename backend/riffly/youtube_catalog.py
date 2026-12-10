from .youtube import AuthorizedAudio

# Independent original from the rights holder. The linked YouTube video is used only as an identifier.
CAREFREE = AuthorizedAudio(
    duration=205.189,
    credit="Carefree, Kevin MacLeod (incompetech.com) · CC BY 4.0 · Audio original o fragmento recortado",
    license_url="https://creativecommons.org/licenses/by/4.0/",
    author_url="https://example.org/sample.wav",
    sha256="8433b770a630d9b1594fd484442c677907ece899a4d149954cd2e74fd733e311",
)

CLEAR_AIR = AuthorizedAudio(
    duration=183.798,
    credit="Clear Air, Kevin MacLeod (incompetech.com) · CC BY 4.0 · Audio original o fragmento recortado",
    license_url="https://creativecommons.org/licenses/by/4.0/",
    author_url="https://example.org/sample.wav",
    sha256="670811ea9df5186d89161075dd20567c420fdea1cec3f28766dda575accdec8a",
)

BUILTIN_AUDIO = {"TestVideo01": CAREFREE, "twdNHG3NKQU": CAREFREE, "TestVideo02": CLEAR_AIR}
