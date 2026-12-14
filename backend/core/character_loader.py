from pathlib import Path
import yaml
from backend.schemas.character import CharacterConfig


class CharacterLoader:
    """支持基于文件 mtime 自动热加载的角色配置加载器。"""

    def __init__(self, characters_dir: Path):
        self.characters_dir = characters_dir
        self._cache: dict[str, tuple[float, CharacterConfig]] = {}

    def _find_path(self, character_id: str) -> Path:
        for ext in (".yaml", ".yml"):
            p = self.characters_dir / f"{character_id}{ext}"
            if p.exists():
                return p
        raise FileNotFoundError(f"Character config not found: {character_id} in {self.characters_dir}")

    def get(self, character_id: str) -> CharacterConfig:
        path = self._find_path(character_id)
        mtime = path.stat().st_mtime
        cached = self._cache.get(character_id)
        if cached and cached[0] == mtime:
            return cached[1]

        with path.open("r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}

        config = CharacterConfig.model_validate(raw)
        self._cache[character_id] = (mtime, config)
        return config

    def list_ids(self) -> list[str]:
        if not self.characters_dir.exists():
            return []
        ids: list[str] = []
        for p in sorted(self.characters_dir.iterdir()):
            if p.suffix in (".yaml", ".yml") and p.is_file():
                ids.append(p.stem)
        return ids
