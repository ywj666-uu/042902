import json
import os
import time
import threading
import logging
import secrets
import hashlib
from typing import Dict, Any, List, Optional, Tuple
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
import uuid

import config

logging.basicConfig(level=config.LOG_LEVEL, filename=config.LOG_FILE)
logger = logging.getLogger(__name__)


class WalletType(Enum):
    MNEMONIC = "mnemonic"
    PRIVATE_KEY = "private_key"
    KEYSTORE = "keystore"
    METAMASK = "metamask"


class KeyDerivationType(Enum):
    PBKDF2 = "pbkdf2"
    SCRYPT = "scrypt"


@dataclass
class WalletIdentity:
    wallet_id: str
    wallet_type: WalletType
    address: str
    name: str = ""
    created_at: float = field(default_factory=time.time)
    last_used_at: float = field(default_factory=time.time)
    is_default: bool = False


@dataclass
class EncryptedKeyStore:
    version: int = 3
    id: str = ""
    address: str = ""
    crypto: Dict[str, Any] = field(default_factory=dict)


@dataclass
class HDPath:
    purpose: int = 44
    coin_type: int = 60
    account: int = 0
    change: int = 0
    address_index: int = 0
    
    def to_string(self) -> str:
        return f"m/{self.purpose}'/{self.coin_type}'/{self.account}'/{self.change}/{self.address_index}"
    
    @classmethod
    def from_string(cls, path: str) -> 'HDPath':
        parts = path.replace('m/', '').split('/')
        result = cls()
        if len(parts) >= 5:
            result.purpose = int(parts[0].replace("'", ""))
            result.coin_type = int(parts[1].replace("'", ""))
            result.account = int(parts[2].replace("'", ""))
            result.change = int(parts[3])
            result.address_index = int(parts[4])
        return result


DEFAULT_HD_PATH = "m/44'/60'/0'/0/0"
ETHEREUM_DEFAULT_HD_PATH = "m/44'/60'/0'/0/0"


BIP39_WORDLIST_EN = [
    "abandon", "ability", "able", "about", "above", "absent", "absorb", "abstract",
    "absurd", "abuse", "access", "accident", "account", "accuse", "achieve", "acid",
    "acoustic", "acquire", "across", "act", "action", "actor", "actress", "actual",
    "adapt", "add", "addict", "address", "adjust", "admit", "adult", "advance",
    "advice", "aerobic", "affair", "afford", "afraid", "again", "age", "agent",
    "agree", "ahead", "aim", "air", "airport", "aisle", "alarm", "album",
    "alert", "alien", "all", "alley", "allow", "almost", "alone", "alpha",
    "already", "also", "alter", "always", "amateur", "amazing", "ambition", "ambulance",
    "america", "amount", "amused", "analyst", "anchor", "ancient", "anger", "angle",
    "angry", "animal", "ankle", "announce", "annual", "another", "answer", "antenna",
    "antique", "anxiety", "any", "apart", "apology", "appear", "apple", "approve",
    "april", "arch", "arctic", "area", "arena", "argue", "arm", "armed",
    "army", "around", "arrange", "arrest", "arrive", "arrow", "art", "artefact",
    "artist", "artwork", "as", "ash", "ask", "aspect", "assault", "asset",
    "assist", "assume", "asthma", "athlete", "atom", "attack", "attend", "attitude",
    "attract", "auction", "audit", "august", "aunt", "author", "auto", "autumn",
    "average", "avocado", "avoid", "awake", "aware", "away", "awesome", "awful",
    "awkward", "axis", "baby", "bachelor", "bacon", "badge", "bad", "badly",
    "bag", "balance", "balcony", "ball", "bamboo", "banana", "banner", "bar",
    "barely", "bargain", "barrel", "base", "basic", "basket", "battle", "beach",
    "bean", "beauty", "because", "become", "beef", "before", "begin", "behave",
    "behavior", "behind", "believe", "below", "belt", "bench", "benefit", "best",
    "betray", "better", "between", "beyond", "bicycle", "bid", "bike", "bind",
    "biology", "bird", "birth", "bitter", "black", "blade", "blame", "blanket",
    "blast", "bleak", "blend", "bless", "blind", "blood", "blossom", "blouse",
    "blue", "blur", "blush", "board", "boat", "body", "boil", "bomb",
    "bone", "bonus", "book", "boost", "border", "bore", "boring", "borrow",
    "boss", "bottom", "bounce", "box", "boy", "bracket", "brain", "brand",
    "brass", "brave", "bread", "break", "breath", "bribe", "brick", "bridge",
    "brief", "bright", "bring", "brisk", "broad", "broccoli", "broken", "bronze",
    "broom", "brother", "brown", "brush", "bucket", "budget", "buffalo", "build",
    "bulb", "bulk", "bull", "bullet", "bundle", "bunker", "burden", "burger",
    "burn", "burst", "bus", "business", "busy", "but", "butter", "buyer",
    "buzz", "cabbage", "cabin", "cable", "cafe", "cake", "calculate", "calendar",
    "call", "calm", "camera", "camp", "can", "canal", "cancel", "candy",
    "cannon", "canoe", "canvas", "canyon", "capable", "capacity", "captain", "car",
    "carbon", "card", "care", "career", "careful", "careless", "carpet", "carry",
    "cart", "case", "cash", "casino", "castle", "casual", "cat", "catalog",
    "catch", "category", "cattle", "caught", "cause", "caution", "cave", "ceiling",
    "celery", "cement", "census", "century", "cereal", "certain", "chair", "chalk",
    "champion", "change", "chaos", "chapter", "character", "charge", "chase", "chat",
    "cheap", "check", "cheese", "chef", "cherry", "chest", "chicken", "chief",
    "child", "chimney", "choice", "choose", "chronic", "chunk", "churn", "cigar",
    "cinnamon", "circle", "citizen", "city", "civil", "claim", "clamp", "clan",
    "clean", "clerk", "clever", "click", "client", "cliff", "climb", "clinic",
    "clip", "clock", "clone", "close", "cloth", "cloud", "clown", "club",
    "clump", "cluster", "clutch", "coach", "coast", "coconut", "code", "coffee",
    "coil", "coin", "collect", "color", "column", "combine", "come", "comfort",
    "comic", "comment", "commit", "common", "company", "concert", "conduct", "confirm",
    "congress", "connect", "control", "convince", "cook", "cookie", "cool", "copper",
    "copy", "coral", "core", "corn", "correct", "cost", "cotton", "cough",
    "could", "count", "country", "couple", "course", "cousin", "cover", "cow",
    "crab", "crack", "cradle", "craft", "cram", "crane", "crash", "crawl",
    "crazy", "cream", "create", "credit", "creek", "crew", "cricket", "cry",
    "crystal", "cube", "cup", "cupboard", "curious", "current", "curtain", "curve",
    "cushion", "custom", "cycle", "dad", "damage", "damp", "dance", "danger",
    "daring", "dash", "daughter", "dawn", "day", "deal", "debate", "debris",
    "decade", "decay", "december", "decide", "declare", "decorate", "decrease", "deer",
    "defense", "define", "defy", "degree", "delay", "deliver", "demand", "demise",
    "demo", "denial", "dentist", "deny", "depart", "depend", "deposit", "depth",
    "deputy", "derive", "descend", "describe", "desert", "design", "desk", "despair",
    "desperate", "dessert", "destination", "destroy", "detail", "detect", "develop", "device",
    "devil", "devote", "diagram", "dial", "diamond", "diary", "die", "diet",
    "differ", "difficult", "digit", "dignity", "dilemma", "dinner", "dinosaur", "direct",
    "dirt", "disagree", "discover", "disease", "dish", "dismiss", "distance", "divert",
    "divide", "divorce", "dizzy", "doctor", "document", "dog", "doll", "dolphin",
    "domain", "donate", "donkey", "donor", "door", "dot", "double", "dove",
    "draft", "dragon", "drama", "drastic", "draw", "dream", "dress", "drift",
    "drill", "drink", "drip", "drive", "drop", "drown", "drug", "dry",
    "duck", "dumb", "dune", "during", "dust", "dutch", "duty", "dwarf",
    "dynamic", "eager", "eagle", "early", "earn", "earth", "easily", "east",
    "easy", "echo", "ecology", "economy", "edge", "edit", "educate", "effect",
    "effort", "egg", "eight", "either", "elbow", "elder", "electric", "elegant",
    "element", "elephant", "elevator", "else", "embark", "embody", "embrace", "emerge",
    "emergency", "emotion", "employ", "empower", "empty", "enable", "enact", "end",
    "endless", "endorse", "enemy", "energy", "enforce", "engage", "engine", "enhance",
    "enjoy", "enlist", "enough", "enrich", "enroll", "ensure", "enter", "entire",
    "entry", "envelope", "environment", "envy", "episode", "equal", "equip", "equity",
    "erase", "erode", "erosion", "error", "escape", "essay", "essence", "estate",
    "eternal", "ethics", "evidence", "evil", "evolve", "exact", "example", "excess",
    "exchange", "excite", "exclude", "excuse", "execute", "exercise", "exert", "exhaust",
    "exhibit", "exile", "exist", "exit", "exotic", "expand", "expect", "expense",
    "experience", "expert", "explain", "explicit", "explode", "explore", "expose", "express",
    "extend", "extra", "eye", "eyebrow", "fabric", "face", "faculty", "fade",
    "faint", "faith", "fall", "false", "fame", "family", "fan", "fancy",
    "fantasy", "farm", "fashion", "fast", "fat", "father", "fatigue", "fault",
    "favorite", "feature", "february", "federal", "fee", "feed", "feel", "female",
    "fence", "festival", "fetch", "fever", "few", "fiber", "fiction", "field",
    "fierce", "fifteen", "fight", "figure", "file", "film", "filter", "final",
    "find", "fine", "finger", "finish", "fire", "firm", "first", "fish",
    "fisherman", "fit", "fitness", "five", "fix", "flag", "flame", "flat",
    "flavor", "flee", "flight", "flip", "float", "flock", "floor", "flower",
    "fluid", "flush", "fly", "foam", "focus", "fog", "fold", "folk",
    "food", "foot", "force", "forest", "forget", "fork", "fortune", "forum",
    "forward", "fossil", "foster", "found", "fox", "fragile", "frame", "frequent",
    "fresh", "friend", "frog", "front", "frost", "frown", "frozen", "fruit",
    "fuel", "fun", "function", "fund", "funeral", "funny", "furnace", "furnish",
    "future", "fuzzy", "gain", "galaxy", "gallery", "game", "garage", "garbage",
    "garden", "garlic", "garment", "gas", "gasp", "gate", "gather", "gauge",
    "gaze", "general", "genius", "genre", "gentle", "genuine", "gesture", "ghost",
    "giant", "gift", "giggle", "ginger", "giraffe", "girl", "give", "glad",
    "glance", "glare", "glass", "glide", "glimpse", "globe", "gloom", "glory",
    "glove", "glow", "glue", "goat", "goddess", "gold", "good", "goose",
    "govern", "gown", "grab", "grace", "grade", "grain", "grant", "grape",
    "grass", "gravity", "great", "green", "grid", "grief", "grit", "grocery",
    "group", "grow", "grunt", "guard", "guess", "guide", "guilt", "guitar",
    "gun", "gym", "habit", "hair", "half", "hammer", "hamster", "hand", "happy",
    "harbor", "hard", "harsh", "harvest", "hat", "have", "hawk", "hay",
    "hazard", "he", "head", "health", "heap", "heart", "heavy", "hedgehog",
    "height", "hello", "helmet", "help", "hen", "hero", "hidden", "high",
    "hill", "hint", "hip", "hire", "history", "hobby", "hockey", "hold",
    "hole", "holiday", "hollow", "home", "honey", "hood", "hope", "horn",
    "horror", "horse", "hospital", "host", "hotel", "hour", "hover", "hub",
    "huge", "human", "humble", "humor", "hundred", "hungry", "hunt", "hurdle",
    "hurry", "hurt", "husband", "hybrid", "ice", "icon", "idea", "identify",
    "idle", "ignore", "ill", "illegal", "illness", "image", "imitate", "immense",
    "immune", "impact", "impose", "improve", "impulse", "inch", "include", "income",
    "increase", "index", "indicate", "indoor", "industry", "infant", "inflict", "inform",
    "inhale", "inherit", "initial", "inject", "injury", "inmate", "inner", "innocent",
    "input", "inquiry", "insane", "insect", "inside", "inspire", "install", "intact",
    "interest", "into", "invest", "invite", "involve", "iron", "island", "isolate",
    "issue", "item", "ivory", "jacket", "jaguar", "jar", "jazz", "jealous",
    "jet", "jewel", "job", "join", "joke", "journey", "joy", "judge",
    "juice", "july", "jump", "jungle", "junior", "junk", "just", "kangaroo",
    "keen", "keep", "ketchup", "key", "kick", "kid", "kidney", "kind",
    "kingdom", "kiss", "kit", "kitchen", "kite", "kitten", "kiwi", "knee",
    "knife", "knit", "knock", "know", "lab", "label", "labor", "lack",
    "ladder", "lady", "lake", "lamp", "language", "laptop", "large", "later",
    "latin", "laugh", "laundry", "lava", "law", "lawn", "lawsuit", "layer",
    "lazy", "leader", "leaf", "learn", "leave", "lecture", "left", "leg",
    "legal", "legend", "leisure", "lemon", "lend", "length", "lens", "leopard",
    "lesson", "letter", "level", "liar", "liberty", "library", "license", "life",
    "lift", "light", "like", "limb", "limit", "link", "lion", "liquid",
    "list", "little", "live", "lizard", "load", "loan", "lobster", "local",
    "lock", "logic", "lonely", "long", "loop", "lottery", "loud", "lounge",
    "love", "loyal", "lucky", "luggage", "lumber", "lunar", "lunch", "luxury",
    "machine", "mad", "magic", "magnet", "mail", "main", "major", "make",
    "male", "man", "manage", "mandate", "mango", "mansion", "manual", "maple",
    "marble", "march", "margin", "marine", "market", "marriage", "mask", "mass",
    "master", "match", "material", "math", "matrix", "matter", "maximum", "maze",
    "meadow", "mean", "measure", "meat", "mechanic", "medal", "media", "medical",
    "meet", "melody", "melt", "member", "memory", "mention", "menu", "mercy",
    "merge", "merit", "merry", "mesh", "message", "metal", "method", "middle",
    "midnight", "mild", "mile", "milk", "mill", "million", "mind", "minimum",
    "minor", "minute", "miracle", "mirror", "misery", "miss", "mistake", "mix",
    "mixed", "mixture", "mobile", "mode", "modify", "mom", "moment", "monitor",
    "monkey", "monster", "month", "moon", "moral", "more", "morning", "mosquito",
    "mother", "motion", "motor", "mountain", "mouse", "move", "movie", "much",
    "muffin", "multiply", "muscle", "museum", "mushroom", "music", "must", "mutual",
    "myself", "mystery", "myth", "naive", "name", "nap", "napkin", "narrow",
    "nasty", "nation", "nature", "near", "neck", "need", "negative", "neglect",
    "neither", "nephew", "nerve", "nest", "net", "network", "neutral", "never",
    "news", "next", "nice", "night", "noble", "noise", "nominee", "noodle",
    "normal", "north", "nose", "not", "note", "nothing", "notice", "novel",
    "now", "nuclear", "nude", "number", "nurse", "nut", "nutrition", "oak",
    "oath", "obey", "object", "oblige", "obscure", "observe", "obtain", "obvious",
    "occur", "ocean", "october", "odd", "off", "offer", "office", "often",
    "oil", "okay", "old", "olive", "olympic", "omit", "once", "one",
    "onion", "online", "only", "open", "opera", "opinion", "oppose", "option",
    "orange", "orbit", "orchard", "order", "ordinary", "organ", "orient", "original",
    "orphan", "ostrich", "other", "our", "outdoor", "outer", "output", "outside",
    "oval", "oven", "over", "own", "owner", "oxygen", "oyster", "ozone",
    "pact", "paddle", "page", "pair", "palace", "pale", "pan", "pancake",
    "panel", "panic", "panther", "paper", "parade", "parent", "park", "parrot",
    "party", "pass", "patch", "path", "patient", "patrol", "pattern", "pause",
    "pave", "payment", "peace", "peanut", "pear", "peasant", "pelican", "pen",
    "penalty", "pencil", "people", "pepper", "perfect", "perform", "period", "permit",
    "person", "pet", "phone", "photo", "phrase", "physical", "piano", "picnic",
    "picture", "piece", "pig", "pigeon", "pill", "pilot", "pin", "pipe",
    "pizza", "place", "planet", "plastic", "plate", "play", "please", "pledge",
    "pluck", "plug", "plus", "pocket", "poem", "poet", "point", "polar",
    "pole", "police", "pond", "pony", "pool", "popular", "portion", "position",
    "possible", "post", "pot", "potato", "poverty", "powder", "power", "practice",
    "praise", "pray", "preach", "precede", "precision", "predict", "prefer", "prepare",
    "president", "press", "pretend", "pretty", "prevent", "price", "pride", "primary",
    "print", "priority", "prison", "private", "prize", "problem", "process", "produce",
    "profit", "program", "project", "promote", "proof", "property", "prosper", "protect",
    "proud", "provide", "public", "pudding", "pull", "pulp", "pulse", "pumpkin",
    "punch", "pupil", "pure", "purity", "purpose", "purse", "push", "put",
    "puzzle", "pyramid", "quality", "quantum", "quarter", "question", "quick", "quit",
    "quiz", "quote", "rabbit", "raccoon", "race", "rack", "radar", "radio",
    "rail", "rain", "raise", "rally", "ram", "ranch", "random", "range",
    "rapid", "rare", "rate", "rather", "raven", "raw", "ray", "reach",
    "react", "read", "ready", "real", "reason", "rebel", "rebuild", "receive",
    "recipe", "recall", "receive", "recent", "reckless", "recognize", "recommend", "record",
    "recycle", "reduce", "reflect", "reform", "refuse", "region", "regret", "regular",
    "reject", "relax", "release", "relief", "religion", "rely", "remain", "remember",
    "remind", "remove", "render", "renew", "rent", "repair", "repeat", "replace",
    "report", "require", "rescue", "resemble", "resist", "resource", "response", "result",
    "retire", "retreat", "return", "reunion", "reveal", "review", "reward", "rhythm",
    "rib", "rice", "rich", "ride", "ridge", "rifle", "right", "rigid",
    "ring", "riot", "rise", "risk", "river", "road", "roast", "robot",
    "robust", "rocket", "romance", "roof", "rookie", "room", "root", "rope",
    "rose", "rotate", "rough", "round", "route", "royal", "rub", "rubber",
    "rude", "rug", "rule", "run", "runway", "rural", "sad", "safe",
    "sail", "salad", "salmon", "salon", "salt", "salute", "same", "sample",
    "sand", "satisfy", "satoshi", "saturday", "sauce", "sausage", "save", "say",
    "scale", "scan", "scare", "scatter", "scene", "scheme", "school", "science",
    "scissors", "scorpion", "scout", "scrap", "screen", "script", "scrub", "sea",
    "search", "season", "seat", "second", "secret", "section", "security", "seed",
    "seek", "segment", "select", "sell", "seminar", "senior", "sense", "sentence",
    "series", "service", "session", "settle", "seven", "several", "shadow", "shaft",
    "shake", "shallow", "share", "shed", "shell", "sheriff", "shield", "shift",
    "shine", "ship", "shirt", "shock", "shoe", "shoot", "shop", "short",
    "shoulder", "shout", "shove", "shower", "shrug", "shuffle", "sibling", "sick",
    "side", "siege", "sight", "sign", "signal", "silence", "silk", "silly",
    "silver", "similar", "simple", "since", "sing", "siren", "sister", "situate",
    "six", "size", "skate", "sketch", "ski", "skill", "skin", "skirt",
    "skull", "slab", "slam", "sleep", "slender", "slice", "slide", "slight",
    "slim", "slogan", "slot", "slow", "slush", "small", "smart", "smile",
    "smoke", "smooth", "snake", "snap", "sniff", "snow", "soap", "soccer",
    "social", "sock", "soda", "sofa", "soft", "solar", "soldier", "solid",
    "solution", "solve", "song", "soon", "sorry", "sort", "soul", "sound",
    "soup", "source", "south", "space", "spare", "spatial", "spawn", "speak",
    "special", "speed", "spell", "spend", "sphere", "spice", "spider", "spike",
    "spin", "spirit", "spit", "split", "spoil", "sponsor", "spoon", "sport",
    "spot", "spray", "spread", "spring", "spy", "square", "squeeze", "squirrel",
    "stable", "stadium", "staff", "stage", "stain", "stair", "stamp", "stand",
    "start", "state", "stay", "steak", "steel", "stem", "step", "stereo",
    "stick", "still", "sting", "stock", "stomach", "stone", "stool", "story",
    "stove", "straight", "strange", "strategy", "straw", "street", "stretch", "strike",
    "strong", "struggle", "student", "stuff", "stumble", "style", "subject", "submit",
    "substance", "subtract", "succeed", "success", "such", "sudden", "suffer", "sugar",
    "suggest", "suit", "summer", "sun", "sunny", "sunset", "super", "supply",
    "supreme", "sure", "surface", "surge", "surprise", "surround", "survey", "survive",
    "suspect", "swallow", "swamp", "swap", "swarm", "swim", "swing", "switch",
    "sword", "symbol", "symptom", "syrup", "system", "table", "tackle", "tag",
    "tail", "take", "tale", "talk", "tank", "tape", "target", "task",
    "taste", "tattoo", "taxi", "teach", "team", "tell", "ten", "tenant",
    "tennis", "tent", "term", "test", "text", "thank", "that", "theme",
    "then", "theory", "there", "they", "thing", "this", "those", "thought",
    "three", "thrive", "throw", "thumb", "thunder", "ticket", "tide", "tiger",
    "timber", "time", "tiny", "tip", "tired", "tissue", "title", "toast",
    "tobacco", "today", "toddler", "toe", "together", "toilet", "token", "tomato",
    "tomorrow", "tone", "tongue", "tonight", "tool", "tooth", "top", "topic",
    "topple", "torch", "tornado", "tortoise", "toss", "total", "tourist", "toward",
    "tower", "town", "toy", "track", "trade", "traffic", "tragic", "train",
    "transfer", "trap", "travel", "tray", "treat", "tree", "tremble", "trend",
    "trial", "tribe", "trick", "trigger", "trim", "trip", "trophy", "trouble",
    "truck", "true", "truly", "trumpet", "trust", "truth", "try", "tube",
    "tuition", "tumble", "tune", "turn", "turtle", "twelve", "twenty", "twice",
    "two", "type", "typical", "ugly", "umbrella", "unable", "unaware", "uncle",
    "uncover", "under", "undo", "uniform", "union", "unique", "unit", "universe",
    "unknown", "unlock", "until", "unusual", "unveil", "update", "upgrade", "uphold",
    "upon", "upper", "upright", "upset", "urban", "urge", "usage", "use",
    "used", "useful", "useless", "usual", "utility", "vacant", "vacuum", "vague",
    "valid", "valley", "valve", "van", "vanish", "vapor", "various", "vast",
    "vault", "vehicle", "velvet", "vendor", "venture", "venue", "version", "very",
    "vessel", "veteran", "viable", "vibrant", "victory", "video", "view", "village",
    "vinegar", "violence", "violet", "violin", "virtual", "virus", "visa", "visit",
    "vital", "vivid", "vocal", "voice", "void", "volcano", "volume", "vote",
    "voyage", "wage", "wait", "wake", "walk", "wall", "walnut", "want",
    "war", "warm", "warrior", "wash", "wasp", "waste", "watch", "water",
    "wave", "way", "wealth", "weapon", "wear", "weasel", "weather", "web",
    "wedding", "weekend", "weigh", "welcome", "west", "wet", "whale", "what",
    "wheat", "wheel", "when", "where", "whip", "whisper", "white", "who",
    "whole", "whom", "wholesale", "whose", "why", "wide", "width", "wife",
    "wild", "will", "win", "window", "wine", "wing", "wink", "winner",
    "winter", "wire", "wisdom", "wise", "wish", "with", "withdraw", "within",
    "without", "witness", "wolf", "woman", "women", "wonder", "wood", "wool",
    "word", "work", "world", "worried", "worry", "worse", "worth", "would",
    "wound", "wrap", "wreck", "wrestle", "wrist", "write", "wrong", "yard",
    "year", "yellow", "yes", "yesterday", "yet", "yield", "you", "young",
    "your", "youth", "zebra", "zero", "zone", "zoo"
]


class WalletManager:
    DEFAULT_HD_PATH = "m/44'/60'/0'/0/0"
    
    def __init__(self, data_store_dir: str = None):
        self._lock = threading.RLock()
        
        self._data_store_dir = data_store_dir or config.DATA_STORE_DIRECTORY
        self._wallets_dir = os.path.join(self._data_store_dir, "wallets")
        self._keystore_dir = os.path.join(self._wallets_dir, "keystores")
        
        self._wallets: Dict[str, WalletIdentity] = {}
        self._default_wallet_id: Optional[str] = None
        
        self._eth_account_available = False
        self._bip39_available = False
        
        try:
            from eth_account import Account
            Account.enable_unaudited_hdwallet_features()
            self._eth_account_available = True
            logger.info("eth_account 库已加载，HD钱包功能可用")
        except ImportError:
            logger.warning("eth_account 未安装，HD钱包功能将不可用。运行: pip install eth-account")
        except Exception as e:
            logger.warning(f"eth_account 初始化失败: {e}")
        
        self._initialize_directories()
        self._load_wallets()
        
        logger.info(f"WalletManager 初始化完成，已加载 {len(self._wallets)} 个钱包")
    
    def _initialize_directories(self):
        try:
            os.makedirs(self._wallets_dir, exist_ok=True)
            os.makedirs(self._keystore_dir, exist_ok=True)
        except Exception as e:
            logger.error(f"创建钱包目录失败: {e}")
    
    def _load_wallets(self):
        try:
            index_file = os.path.join(self._wallets_dir, "wallet_index.json")
            
            if os.path.exists(index_file):
                with open(index_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                
                for wallet_id, wallet_data in data.get('wallets', {}).items():
                    try:
                        wallet_type = WalletType(wallet_data.get('wallet_type', 'private_key'))
                        wallet = WalletIdentity(
                            wallet_id=wallet_id,
                            wallet_type=wallet_type,
                            address=wallet_data.get('address', ''),
                            name=wallet_data.get('name', ''),
                            created_at=wallet_data.get('created_at', time.time()),
                            last_used_at=wallet_data.get('last_used_at', time.time()),
                            is_default=wallet_data.get('is_default', False)
                        )
                        self._wallets[wallet_id] = wallet
                        
                        if wallet.is_default:
                            self._default_wallet_id = wallet_id
                            
                    except Exception as e:
                        logger.error(f"加载钱包 {wallet_id} 失败: {e}")
                
                logger.info(f"已从索引加载 {len(self._wallets)} 个钱包")
        
        except Exception as e:
            logger.error(f"加载钱包索引失败: {e}")
    
    def _save_wallets(self):
        try:
            index_file = os.path.join(self._wallets_dir, "wallet_index.json")
            
            wallets_data = {}
            for wallet_id, wallet in self._wallets.items():
                wallets_data[wallet_id] = {
                    'wallet_id': wallet.wallet_id,
                    'wallet_type': wallet.wallet_type.value,
                    'address': wallet.address,
                    'name': wallet.name,
                    'created_at': wallet.created_at,
                    'last_used_at': wallet.last_used_at,
                    'is_default': wallet.is_default
                }
            
            data = {
                'wallets': wallets_data,
                'default_wallet_id': self._default_wallet_id,
                'updated_at': time.time()
            }
            
            with open(index_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            
            logger.debug("钱包索引已保存")
        
        except Exception as e:
            logger.error(f"保存钱包索引失败: {e}")
    
    def generate_mnemonic(self, word_count: int = 12) -> Tuple[str, str, str]:
        if not self._eth_account_available:
            raise RuntimeError("eth_account 库未安装，无法生成助记词")
        
        try:
            from eth_account import Account
            from eth_account.hdaccount import generate_mnemonic
            
            if word_count not in [12, 15, 18, 21, 24]:
                raise ValueError("助记词长度必须是 12, 15, 18, 21, 或 24 个单词")
            
            entropy_bytes = (word_count * 11 - 7) // 8
            entropy = secrets.token_bytes(entropy_bytes)
            
            mnemonic = self._entropy_to_mnemonic(entropy)
            
            account = Account.from_mnemonic(
                mnemonic,
                passphrase="",
                account_path=self.DEFAULT_HD_PATH
            )
            
            private_key = account.key.hex()
            address = account.address
            
            logger.info(f"已生成助记词钱包: {address[:6]}...{address[-4:]}")
            
            return mnemonic, private_key, address
            
        except Exception as e:
            logger.error(f"生成助记词失败: {e}")
            raise
    
    def _entropy_to_mnemonic(self, entropy: bytes) -> str:
        entropy_bits = ''.join(format(b, '08b') for b in entropy)
        
        checksum_length = len(entropy) * 8 // 32
        entropy_hash = hashlib.sha256(entropy).hexdigest()
        checksum_bits = ''.join(format(int(c, 16), '04b') for c in entropy_hash[:checksum_length // 4])
        
        total_bits = entropy_bits + checksum_bits
        
        words = []
        for i in range(0, len(total_bits), 11):
            chunk = total_bits[i:i + 11]
            index = int(chunk, 2)
            words.append(BIP39_WORDLIST_EN[index])
        
        return ' '.join(words)
    
    def mnemonic_to_private_key(self, mnemonic: str, 
                                  passphrase: str = "",
                                  hd_path: str = None) -> Tuple[str, str]:
        if not self._eth_account_available:
            raise RuntimeError("eth_account 库未安装，无法从助记词恢复钱包")
        
        try:
            from eth_account import Account
            
            hd_path = hd_path or self.DEFAULT_HD_PATH
            
            account = Account.from_mnemonic(
                mnemonic.strip(),
                passphrase=passphrase,
                account_path=hd_path
            )
            
            private_key = account.key.hex()
            address = account.address
            
            logger.info(f"已从助记词恢复钱包: {address[:6]}...{address[-4:]}")
            
            return private_key, address
            
        except Exception as e:
            logger.error(f"从助记词恢复钱包失败: {e}")
            raise
    
    def validate_mnemonic(self, mnemonic: str) -> bool:
        words = mnemonic.strip().split()
        
        if len(words) not in [12, 15, 18, 21, 24]:
            return False
        
        for word in words:
            if word not in BIP39_WORDLIST_EN:
                return False
        
        return True
    
    def create_keystore(self, private_key: str, password: str, 
                         wallet_name: str = "",
                         kdf_type: KeyDerivationType = KeyDerivationType.PBKDF2) -> Tuple[str, str, str]:
        if not self._eth_account_available:
            raise RuntimeError("eth_account 库未安装，无法创建Keystore")
        
        try:
            from eth_account import Account
            
            account = Account.from_key(private_key)
            address = account.address
            
            kdf_params = {
                'dklen': 32,
                'n': 1 << 13,
                'r': 8,
                'p': 1,
            } if kdf_type == KeyDerivationType.SCRYPT else {
                'dklen': 32,
                'c': 262144,
                'prf': 'hmac-sha256'
            }
            
            keystore = Account.encrypt(private_key, password)
            
            wallet_id = str(uuid.uuid4())[:8]
            filename = f"UTC--{datetime.now().strftime('%Y-%m-%dT%H-%M-%S')}--{address[2:]}"
            filepath = os.path.join(self._keystore_dir, filename)
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(keystore, f, ensure_ascii=False, indent=2)
            
            with self._lock:
                wallet = WalletIdentity(
                    wallet_id=wallet_id,
                    wallet_type=WalletType.KEYSTORE,
                    address=address,
                    name=wallet_name or f"Wallet-{wallet_id}",
                    created_at=time.time(),
                    last_used_at=time.time(),
                    is_default=len(self._wallets) == 0
                )
                
                self._wallets[wallet_id] = wallet
                
                if len(self._wallets) == 1 or not self._default_wallet_id:
                    self._default_wallet_id = wallet_id
                    wallet.is_default = True
                
                self._save_wallets()
            
            logger.info(f"已创建Keystore钱包: {address[:6]}...{address[-4:]}")
            
            return wallet_id, address, filepath
            
        except Exception as e:
            logger.error(f"创建Keystore失败: {e}")
            raise
    
    def decrypt_keystore(self, keystore_data: Dict[str, Any], 
                          password: str) -> Tuple[str, str]:
        if not self._eth_account_available:
            raise RuntimeError("eth_account 库未安装，无法解密Keystore")
        
        try:
            from eth_account import Account
            
            private_key = Account.decrypt(keystore_data, password)
            private_key_hex = private_key.hex()
            
            account = Account.from_key(private_key)
            address = account.address
            
            logger.info(f"已解密Keystore: {address[:6]}...{address[-4:]}")
            
            return private_key_hex, address
            
        except Exception as e:
            logger.error(f"解密Keystore失败: {e}")
            raise ValueError(f"密码错误或Keystore无效: {e}")
    
    def import_metamask_keystore(self, keystore_json: str, 
                                   password: str,
                                   wallet_name: str = "") -> Tuple[str, str]:
        try:
            keystore_data = json.loads(keystore_json)
            
            private_key, address = self.decrypt_keystore(keystore_data, password)
            
            wallet_id = str(uuid.uuid4())[:8]
            filename = f"UTC--{datetime.now().strftime('%Y-%m-%dT%H-%M-%S')}--{address[2:]}--metamask"
            filepath = os.path.join(self._keystore_dir, filename)
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(keystore_data, f, ensure_ascii=False, indent=2)
            
            with self._lock:
                wallet = WalletIdentity(
                    wallet_id=wallet_id,
                    wallet_type=WalletType.METAMASK,
                    address=address,
                    name=wallet_name or f"MetaMask-{wallet_id}",
                    created_at=time.time(),
                    last_used_at=time.time(),
                    is_default=len(self._wallets) == 0
                )
                
                self._wallets[wallet_id] = wallet
                
                if len(self._wallets) == 1 or not self._default_wallet_id:
                    self._default_wallet_id = wallet_id
                    wallet.is_default = True
                
                self._save_wallets()
            
            logger.info(f"已导入MetaMask钱包: {address[:6]}...{address[-4:]}")
            
            return wallet_id, address
            
        except json.JSONDecodeError:
            raise ValueError("无效的JSON格式")
        except Exception as e:
            logger.error(f"导入MetaMask钱包失败: {e}")
            raise
    
    def import_metamask_keystore_file(self, filepath: str, 
                                        password: str,
                                        wallet_name: str = "") -> Tuple[str, str]:
        try:
            with open(filepath, 'r', encoding='utf-8') as f:
                keystore_json = f.read()
            
            return self.import_metamask_keystore(keystore_json, password, wallet_name)
            
        except Exception as e:
            logger.error(f"读取MetaMask Keystore文件失败: {e}")
            raise
    
    def import_private_key(self, private_key: str, 
                            wallet_name: str = "") -> Tuple[str, str]:
        if not self._eth_account_available:
            raise RuntimeError("eth_account 库未安装，无法导入私钥")
        
        try:
            from eth_account import Account
            
            private_key = private_key.strip()
            if not private_key.startswith('0x'):
                private_key = '0x' + private_key
            
            account = Account.from_key(private_key)
            address = account.address
            
            wallet_id = str(uuid.uuid4())[:8]
            
            with self._lock:
                wallet = WalletIdentity(
                    wallet_id=wallet_id,
                    wallet_type=WalletType.PRIVATE_KEY,
                    address=address,
                    name=wallet_name or f"Imported-{wallet_id}",
                    created_at=time.time(),
                    last_used_at=time.time(),
                    is_default=len(self._wallets) == 0
                )
                
                self._wallets[wallet_id] = wallet
                
                if len(self._wallets) == 1 or not self._default_wallet_id:
                    self._default_wallet_id = wallet_id
                    wallet.is_default = True
                
                self._save_wallets()
            
            logger.info(f"已导入私钥钱包: {address[:6]}...{address[-4:]}")
            
            return wallet_id, address
            
        except Exception as e:
            logger.error(f"导入私钥失败: {e}")
            raise ValueError(f"无效的私钥: {e}")
    
    def get_wallet(self, wallet_id: str = None) -> Optional[WalletIdentity]:
        with self._lock:
            if wallet_id:
                return self._wallets.get(wallet_id)
            elif self._default_wallet_id:
                return self._wallets.get(self._default_wallet_id)
            return None
    
    def get_default_wallet(self) -> Optional[WalletIdentity]:
        return self.get_wallet()
    
    def set_default_wallet(self, wallet_id: str) -> bool:
        with self._lock:
            if wallet_id not in self._wallets:
                return False
            
            for wid, wallet in self._wallets.items():
                wallet.is_default = (wid == wallet_id)
            
            self._default_wallet_id = wallet_id
            self._save_wallets()
            
            logger.info(f"已设置默认钱包: {wallet_id}")
            return True
    
    def list_wallets(self) -> List[Dict[str, Any]]:
        with self._lock:
            return [
                {
                    'wallet_id': w.wallet_id,
                    'wallet_type': w.wallet_type.value,
                    'address': w.address,
                    'name': w.name,
                    'created_at': w.created_at,
                    'last_used_at': w.last_used_at,
                    'is_default': w.is_default
                }
                for w in self._wallets.values()
            ]
    
    def remove_wallet(self, wallet_id: str) -> bool:
        with self._lock:
            if wallet_id not in self._wallets:
                return False
            
            del self._wallets[wallet_id]
            
            if self._default_wallet_id == wallet_id:
                if self._wallets:
                    first_wallet = next(iter(self._wallets.values()))
                    first_wallet.is_default = True
                    self._default_wallet_id = first_wallet.wallet_id
                else:
                    self._default_wallet_id = None
            
            self._save_wallets()
            
            logger.info(f"已删除钱包: {wallet_id}")
            return True
    
    def get_keystore_path(self, address: str) -> Optional[str]:
        try:
            for filename in os.listdir(self._keystore_dir):
                if address[2:].lower() in filename.lower():
                    return os.path.join(self._keystore_dir, filename)
        except Exception as e:
            logger.error(f"查找Keystore文件失败: {e}")
        
        return None
    
    def derive_hd_addresses(self, mnemonic: str, 
                             start_index: int = 0,
                             count: int = 5,
                             hd_path_template: str = "m/44'/60'/0'/0/{}") -> List[Dict[str, Any]]:
        if not self._eth_account_available:
            raise RuntimeError("eth_account 库未安装，无法派生HD地址")
        
        try:
            from eth_account import Account
            
            addresses = []
            for i in range(start_index, start_index + count):
                hd_path = hd_path_template.format(i)
                account = Account.from_mnemonic(mnemonic, account_path=hd_path)
                
                addresses.append({
                    'index': i,
                    'address': account.address,
                    'path': hd_path
                })
            
            return addresses
            
        except Exception as e:
            logger.error(f"派生HD地址失败: {e}")
            raise
    
    @property
    def has_wallets(self) -> bool:
        with self._lock:
            return len(self._wallets) > 0
    
    @property
    def wallet_count(self) -> int:
        with self._lock:
            return len(self._wallets)
    
    @property
    def is_hd_available(self) -> bool:
        return self._eth_account_available
