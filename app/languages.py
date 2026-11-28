"""Small built-in language map: ISO 639-1 -> (ISO 639-2 tag for MP4, native name)."""
from __future__ import annotations

_LANGS: dict[str, tuple[str, str]] = {
    "af": ("afr", "Afrikaans"), "am": ("amh", "አማርኛ"), "ar": ("ara", "العربية"),
    "az": ("aze", "Azərbaycan"), "be": ("bel", "Беларуская"), "bg": ("bul", "Български"),
    "bn": ("ben", "বাংলা"), "bs": ("bos", "Bosanski"), "ca": ("cat", "Català"),
    "cs": ("ces", "Čeština"), "cy": ("cym", "Cymraeg"), "da": ("dan", "Dansk"),
    "de": ("deu", "Deutsch"), "el": ("ell", "Ελληνικά"), "en": ("eng", "English"),
    "eo": ("epo", "Esperanto"), "es": ("spa", "Español"), "et": ("est", "Eesti"),
    "eu": ("eus", "Euskara"), "fa": ("fas", "فارسی"), "fi": ("fin", "Suomi"),
    "fil": ("fil", "Filipino"), "fr": ("fra", "Français"), "ga": ("gle", "Gaeilge"),
    "gl": ("glg", "Galego"), "gu": ("guj", "ગુજરાતી"), "he": ("heb", "עברית"),
    "iw": ("heb", "עברית"), "hi": ("hin", "हिन्दी"), "hr": ("hrv", "Hrvatski"),
    "hu": ("hun", "Magyar"), "hy": ("hye", "Հայերեն"), "id": ("ind", "Indonesia"),
    "is": ("isl", "Íslenska"), "it": ("ita", "Italiano"), "ja": ("jpn", "日本語"),
    "ka": ("kat", "ქართული"), "kk": ("kaz", "Қазақ"), "km": ("khm", "ខ្មែរ"),
    "kn": ("kan", "ಕನ್ನಡ"), "ko": ("kor", "한국어"), "lt": ("lit", "Lietuvių"),
    "lv": ("lav", "Latviešu"), "mk": ("mkd", "Македонски"), "ml": ("mal", "മലയാളം"),
    "mn": ("mon", "Монгол"), "mr": ("mar", "मराठी"), "ms": ("msa", "Melayu"),
    "my": ("mya", "မြန်မာ"), "nb": ("nob", "Norsk bokmål"), "ne": ("nep", "नेपाली"),
    "nl": ("nld", "Nederlands"), "no": ("nor", "Norsk"), "pa": ("pan", "ਪੰਜਾਬੀ"),
    "pl": ("pol", "Polski"), "pt": ("por", "Português"), "ro": ("ron", "Română"),
    "ru": ("rus", "Русский"), "si": ("sin", "සිංහල"), "sk": ("slk", "Slovenčina"),
    "sl": ("slv", "Slovenščina"), "sq": ("sqi", "Shqip"), "sr": ("srp", "Српски"),
    "sv": ("swe", "Svenska"), "sw": ("swa", "Kiswahili"), "ta": ("tam", "தமிழ்"),
    "te": ("tel", "తెలుగు"), "th": ("tha", "ไทย"), "tl": ("tgl", "Tagalog"),
    "tr": ("tur", "Türkçe"), "uk": ("ukr", "Українська"), "ur": ("urd", "اردو"),
    "uz": ("uzb", "Oʻzbek"), "vi": ("vie", "Tiếng Việt"), "zh": ("zho", "中文"),
    "zu": ("zul", "isiZulu"),
}


def primary(code: str | None) -> str:
    return (code or "").replace("_", "-").split("-")[0].lower()


def iso639_2(code: str | None) -> str:
    """'en-US' -> 'eng'; unknown -> 'und'."""
    p = primary(code)
    if p in _LANGS:
        return _LANGS[p][0]
    if len(p) == 3 and p.isalpha():
        return p
    return "und"


def display_name(code: str | None) -> str:
    """Readable native name, e.g. 'es-419' -> 'Español (419)'."""
    if not code:
        return "Unknown"
    norm = code.replace("_", "-")
    p = primary(norm)
    base = _LANGS[p][1] if p in _LANGS else norm
    rest = norm.split("-", 1)[1] if "-" in norm else ""
    return f"{base} ({rest})" if rest and p in _LANGS else base
