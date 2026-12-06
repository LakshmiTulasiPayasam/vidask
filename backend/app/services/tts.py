"""Natural-sounding free voices through edge-tts (Microsoft Edge online voices)."""
VOICES = {
    "en": "en-IN-NeerjaNeural",
    "te": "te-IN-ShrutiNeural",
    "hi": "hi-IN-SwaraNeural",
}


def voice_for(lang: str) -> str:
    return VOICES.get(lang.split("-")[0].lower(), VOICES["en"])


async def synthesize(text: str, lang: str) -> bytes:
    import edge_tts

    audio = bytearray()
    async for part in edge_tts.Communicate(text, voice_for(lang)).stream():
        if part["type"] == "audio":
            audio += part["data"]
    if not audio:
        raise RuntimeError("no audio returned")
    return bytes(audio)
