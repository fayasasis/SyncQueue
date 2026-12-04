"""Versioned vocabularies for parsing, spell-fix, suggest, features and Auto-DJ vectors.

LANGUAGES / MOODS / GENRES define the 44-dim feature vector (1 + 1 + 12 + 16 + 14); never
reorder them without bumping LEXICON_VERSION and recomputing ``Track.feature_vec``.
"""

LEXICON_VERSION = 1

LANGUAGES = [
    "malayalam",
    "tamil",
    "telugu",
    "kannada",
    "hindi",
    "punjabi",
    "bengali",
    "marathi",
    "english",
    "korean",
    "japanese",
    "spanish",
    "arabic",
    "instrumental",
]
MOODS = [
    "chill",
    "romantic",
    "energetic",
    "happy",
    "sad",
    "melancholic",
    "focus",
    "party",
    "dreamy",
    "nostalgic",
    "devotional",
    "aggressive",
]
GENRES = [
    "lofi",
    "pop",
    "rock",
    "hiphop",
    "edm",
    "indie",
    "classical",
    "carnatic",
    "ghazal",
    "jazz",
    "rnb",
    "metal",
    "folk",
    "ambient",
    "film",
    "devotional",
]

SYNONYMS = {
    "lo-fi": "lofi",
    "lo fi": "lofi",
    "hip hop": "hiphop",
    "hip-hop": "hiphop",
    "rap": "hiphop",
    "filmi": "film",
    "bollywood": "film",
    "soundtrack": "film",
    "mollywood": "malayalam",
    "kollywood": "tamil",
    "tollywood": "telugu",
    "sandalwood": "kannada",
    "kpop": "korean",
    "k-pop": "korean",
    "jpop": "japanese",
    "love": "romantic",
    "romance": "romantic",
    "hype": "energetic",
    "workout": "energetic",
    "sleep": "dreamy",
    "old": "nostalgic",
    "retro": "nostalgic",
    "bhakti": "devotional",
    "melody": "romantic",
    "melodies": "romantic",
    "kuthu": "party",
    "dance": "party",
    "electronic": "edm",
    "techno": "edm",
    "r&b": "rnb",
    "calm": "chill",
    "relax": "chill",
    "relaxing": "chill",
    "sad songs": "sad",
    "heartbreak": "sad",
    "angry": "aggressive",
    "classic": "nostalgic",
}

SCENES: dict[str, tuple[str, list[str]]] = {
    "drive": ("night_drive", ["night drive synthwave", "road trip songs", "{lang} travel songs"]),
    "driving": ("night_drive", ["night drive synthwave", "road trip songs", "{lang} travel songs"]),
    "highway": ("night_drive", ["night drive synthwave", "road trip songs", "{lang} travel songs"]),
    "roadtrip": ("night_drive", ["road trip songs", "{lang} travel songs", "highway rock"]),
    "rain": ("rainy", ["rainy day acoustic", "monsoon {lang} melodies", "rain lofi"]),
    "rainy": ("rainy", ["rainy day acoustic", "monsoon {lang} melodies", "rain lofi"]),
    "monsoon": ("rainy", ["rainy day acoustic", "monsoon {lang} melodies", "rain lofi"]),
    "greenery": ("nature", ["acoustic nature calm", "indie folk morning", "{lang} soft melody"]),
    "nature": ("nature", ["acoustic nature calm", "indie folk morning", "{lang} soft melody"]),
    "garden": ("nature", ["acoustic nature calm", "indie folk morning", "{lang} soft melody"]),
    "coding": ("focus", ["lofi beats focus", "ambient study", "instrumental focus"]),
    "study": ("focus", ["lofi beats focus", "ambient study", "instrumental focus"]),
    "studying": ("focus", ["lofi beats focus", "ambient study", "instrumental focus"]),
    "focus": ("focus", ["lofi beats focus", "ambient study", "instrumental focus"]),
    "late_night": ("late_night", ["late night chill", "slowed reverb", "{lang} late night"]),
    "morning": ("morning", ["morning acoustic", "sunrise chill", "{lang} morning songs"]),
    "gym": ("workout", ["gym motivation", "{lang} high energy", "workout edm"]),
    "party": ("party", ["party hits", "{lang} dance hits", "club edm"]),
    "beach": ("beach", ["beach chill", "tropical house", "{lang} summer songs"]),
    "wedding": ("wedding", ["{lang} wedding songs", "celebration dance", "romantic duets"]),
    "breakup": ("heartbreak", ["{lang} sad songs", "breakup acoustic", "melancholic indie"]),
}
SCENE_TITLES = {
    "night_drive": "Night Drive",
    "rainy": "Rainy Day",
    "nature": "Green & Calm",
    "focus": "Deep Focus",
    "late_night": "Late Night",
    "morning": "Morning",
    "workout": "Workout",
    "party": "Party",
    "beach": "Beach Day",
    "wedding": "Wedding",
    "heartbreak": "Heartbreak",
}
SCENE_PHRASES = {"late night": "late_night", "road trip": "roadtrip", "after midnight": "midnight"}
TIME_CUES = {
    "midnight": "late_night",
    "sunrise": "morning",
    "dawn": "morning",
    "night": "late_night",
    "tonight": "late_night",
}

STOPWORDS = {
    "song",
    "songs",
    "list",
    "playlist",
    "for",
    "me",
    "some",
    "the",
    "a",
    "an",
    "of",
    "play",
    "give",
    "best",
    "top",
    "track",
    "tracks",
    "music",
    "vibe",
    "vibes",
    "in",
    "my",
    "to",
    "and",
    "with",
    "at",
    "on",
    "while",
    "i",
    "am",
    "is",
    "hits",
    "late",
    "time",
    "mood",
}

VOCAB = sorted(
    set(LANGUAGES)
    | set(MOODS)
    | set(GENRES)
    | {k for k in SYNONYMS if " " not in k}
    | {k for k in SCENES if "_" not in k}
    | set(TIME_CUES)
)

# Spell-fix targets exclude scene/time cue words so title words ("nights") are not rewritten.
SPELL_TARGETS = sorted(
    set(LANGUAGES) | set(MOODS) | set(GENRES) | {k for k in SYNONYMS if " " not in k}
)

# Common misspellings that difflib's ratio cannot reach (short words, doubled letters).
MISSPELLINGS = {
    "loofy": "lofi",
    "lofy": "lofi",
    "lowfi": "lofi",
    "lofii": "lofi",
    "malyalam": "malayalam",
    "malayalm": "malayalam",
    "hindhi": "hindi",
    "telgu": "telugu",
    "kanada": "kannada",
    "punjaabi": "punjabi",
    "romantik": "romantic",
    "devotinal": "devotional",
    "chil": "chill",
    "hiphp": "hiphop",
}

GENRE_TITLES = {"lofi": "Lo-Fi", "hiphop": "Hip-Hop", "edm": "EDM", "rnb": "R&B"}

# §7.8 genre priors: (bpm, energy, default moods)
GENRE_PRIORS: dict[str, tuple[int, float, list[str]]] = {
    "lofi": (80, 0.30, ["chill", "focus", "dreamy"]),
    "pop": (110, 0.62, ["happy"]),
    "rock": (120, 0.75, ["energetic"]),
    "hiphop": (92, 0.65, ["energetic"]),
    "edm": (126, 0.85, ["party", "energetic"]),
    "indie": (105, 0.50, ["dreamy"]),
    "classical": (72, 0.20, ["focus"]),
    "carnatic": (80, 0.35, ["devotional", "focus"]),
    "ghazal": (75, 0.25, ["romantic", "melancholic"]),
    "jazz": (100, 0.40, ["chill"]),
    "rnb": (95, 0.50, ["romantic"]),
    "metal": (140, 0.90, ["aggressive", "energetic"]),
    "folk": (95, 0.40, ["nostalgic"]),
    "ambient": (70, 0.15, ["chill", "dreamy"]),
    "film": (100, 0.55, ["romantic"]),
    "devotional": (85, 0.30, ["devotional"]),
}
NEUTRAL_PRIOR = (100, 0.5, [])

# Provider genre labels (iTunes primaryGenreName, Audius genre) → family
GENRE_ALIASES = {
    "hip-hop/rap": "hiphop",
    "hip-hop": "hiphop",
    "hip hop": "hiphop",
    "rap": "hiphop",
    "trap": "hiphop",
    "dance": "edm",
    "electronic": "edm",
    "electronica": "edm",
    "house": "edm",
    "deep house": "edm",
    "techno": "edm",
    "trance": "edm",
    "dubstep": "edm",
    "drum & bass": "edm",
    "future bass": "edm",
    "moombahton": "edm",
    "tropical house": "edm",
    "lo-fi": "lofi",
    "lofi": "lofi",
    "indian pop": "pop",
    "k-pop": "pop",
    "j-pop": "pop",
    "pop": "pop",
    "bollywood": "film",
    "soundtrack": "film",
    "indian film": "film",
    "tamil": "film",
    "alternative": "indie",
    "indie": "indie",
    "indie pop": "indie",
    "experimental": "indie",
    "rock": "rock",
    "punk": "rock",
    "hard rock": "rock",
    "metal": "metal",
    "classical": "classical",
    "indian classical": "classical",
    "carnatic": "carnatic",
    "ghazal": "ghazal",
    "jazz": "jazz",
    "blues": "jazz",
    "r&b/soul": "rnb",
    "r&b": "rnb",
    "soul": "rnb",
    "funk": "rnb",
    "folk": "folk",
    "country": "folk",
    "acoustic": "folk",
    "world": "folk",
    "singer/songwriter": "folk",
    "ambient": "ambient",
    "new age": "ambient",
    "devotional": "devotional",
    "devotional & spiritual": "devotional",
    "christian & gospel": "devotional",
    "religious": "devotional",
}

# Provider mood labels (Audius) → lexicon mood
MOOD_ALIASES = {
    "peaceful": "chill",
    "easygoing": "chill",
    "cool": "chill",
    "romantic": "romantic",
    "sensual": "romantic",
    "tender": "romantic",
    "sentimental": "nostalgic",
    "yearning": "melancholic",
    "melancholy": "melancholic",
    "brooding": "melancholic",
    "serious": "focus",
    "sophisticated": "focus",
    "upbeat": "happy",
    "empowering": "happy",
    "excited": "energetic",
    "energizing": "energetic",
    "stirring": "energetic",
    "fiery": "aggressive",
    "defiant": "aggressive",
    "aggressive": "aggressive",
    "gritty": "aggressive",
    "rowdy": "party",
}


def genre_family(raw: str | None) -> str:
    if not raw:
        return ""
    key = raw.strip().lower()
    if key in GENRES:
        return key
    if key in GENRE_ALIASES:
        return GENRE_ALIASES[key]
    synonym = SYNONYMS.get(key, "")
    return synonym if synonym in GENRES else ""


def mood_term(raw: str | None) -> str:
    if not raw:
        return ""
    key = raw.strip().lower()
    if key in MOODS:
        return key
    return MOOD_ALIASES.get(key) or (SYNONYMS.get(key, "") if SYNONYMS.get(key) in MOODS else "")
