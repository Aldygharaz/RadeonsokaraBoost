
import os
import json
import urllib.request
import urllib.parse
from PyQt6.QtCore import QThread, pyqtSignal

def get_cache_dir():
    base = os.environ.get("APPDATA", os.path.expanduser("~"))
    folder = os.path.join(base, "FPSBooster", "art_cache")
    os.makedirs(folder, exist_ok=True)
    return folder

FALLBACK_ART = {
    "valorant": "https://images.contentstack.io/v3/assets/bltb6530b271fddd0b1/bltbbedf89d020e9858/5eb26d3fb067523171837bc2/V_Logotype_Red.png",
    "apex legends": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/1172470/header.jpg",
    "counter-strike 2": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/730/header.jpg",
    "gta v": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/271590/header.jpg",
    "sons of the forest": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/1326470/header.jpg",
    "manor lords": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/1363080/header.jpg",
    "delta force": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/2507950/header.jpg",
    "pubg": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/578080/header.jpg",
    "battlefield": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/1517290/header.jpg",
    "dota 2": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/570/header.jpg",
    "league of legends": "https://brand.riotgames.com/static/a91000434ed683358004b85c95d43ce0/8a20a/lol-logo.png",
    "genshin impact": "https://upload.wikimedia.org/wikipedia/en/thumb/5/5d/Genshin_Impact_logo.svg/512px-Genshin_Impact_logo.svg.png",
    "warzone": "https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/1962660/header.jpg",
    "roblox": "https://upload.wikimedia.org/wikipedia/commons/thumb/6/6c/Roblox_Logo.svg/512px-Roblox_Logo.svg.png"
}

def get_cached_art(game_name: str) -> str:
    if not game_name or game_name == "Generic / Global Boost":
        return ""
    safe_name = "".join(c for c in game_name if c.isalnum() or c in (" ", "-", "_")).strip()
    cache_path = os.path.join(get_cache_dir(), f"{safe_name}.jpg")
    if os.path.exists(cache_path):
        return cache_path
    return ""

class ArtWorker(QThread):
    art_ready = pyqtSignal(str, str)
    finished = art_ready  # Compatibility alias for callers expecting .finished(game, path)

    def __init__(self, game_name):
        super().__init__()
        self.game_name = game_name
        self._running = True

    def stop(self):
        self._running = False
        self.requestInterruption()

    def run(self):
        if not self._running or self.isInterruptionRequested():
            return
        if not self.game_name or self.game_name == "Generic / Global Boost":
            return
        
        safe_name = "".join(c for c in self.game_name if c.isalnum() or c in (" ", "-", "_")).strip()
        cache_path = os.path.join(get_cache_dir(), f"{safe_name}.jpg")

        if os.path.exists(cache_path) and os.path.getsize(cache_path) > 0:
            if self._running and not self.isInterruptionRequested():
                self.art_ready.emit(self.game_name, cache_path)
            return

        def _atomic_save(payload: bytes) -> bool:
            if not payload:
                return False
            tmp_path = f"{cache_path}.{os.getpid()}.tmp"
            with open(tmp_path, "wb") as f:
                f.write(payload)
            os.replace(tmp_path, cache_path)
            return True

        # Try Fallback first
        lower_name = self.game_name.lower()
        for key, url in FALLBACK_ART.items():
            if not self._running or self.isInterruptionRequested():
                return
            if key in lower_name and url:
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
                    with urllib.request.urlopen(req, timeout=3.0) as response:
                        payload = response.read()
                        if not self._running or self.isInterruptionRequested():
                            return
                        if _atomic_save(payload):
                            self.art_ready.emit(self.game_name, cache_path)
                    return
                except Exception:
                    pass

        if not self._running or self.isInterruptionRequested():
            return

        # Try Steam Search
        try:
            query = urllib.parse.quote(self.game_name)
            search_url = f"https://store.steampowered.com/api/storesearch/?term={query}&l=english&cc=US"
            req = urllib.request.Request(search_url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=3.0) as response:
                if not self._running or self.isInterruptionRequested():
                    return
                data = json.loads(response.read())
                items = data.get("items", [])
                if items:
                    appid = items[0]["id"]
                    img_url = f"https://shared.akamai.steamstatic.com/store_item_assets/steam/apps/{appid}/header.jpg"
                    req2 = urllib.request.Request(img_url, headers={"User-Agent": "Mozilla/5.0"})
                    with urllib.request.urlopen(req2, timeout=3.0) as response2:
                        payload2 = response2.read()
                        if not self._running or self.isInterruptionRequested():
                            return
                        if _atomic_save(payload2):
                            self.art_ready.emit(self.game_name, cache_path)
                    return
        except Exception:
            pass


