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

    def read_raw_yaml(self, character_id: str) -> str:
        path = self._find_path(character_id)
        return path.read_text(encoding="utf-8")

    def save_config(self, character_id: str, config: CharacterConfig) -> CharacterConfig:
        # 保持 meta.id 与文件名一致
        config.meta.id = character_id
        validated = CharacterConfig.model_validate(config.model_dump())
        path = self._find_path(character_id)
        dumped = yaml.safe_dump(
            validated.model_dump(),
            allow_unicode=True,
            sort_keys=False,
            width=120,
        )
        path.write_text(dumped, encoding="utf-8")
        self._cache[character_id] = (path.stat().st_mtime, validated)
        return validated

    def save_raw_yaml(self, character_id: str, raw_yaml: str) -> CharacterConfig:
        parsed = yaml.safe_load(raw_yaml)
        if not isinstance(parsed, dict):
            raise ValueError("YAML 顶层必须是一个对象（字典）")
        if "meta" not in parsed or not isinstance(parsed["meta"], dict):
            raise ValueError("YAML 缺少必填的 meta 节点")
        parsed["meta"]["id"] = character_id
        validated = CharacterConfig.model_validate(parsed)
        path = self._find_path(character_id)
        path.write_text(raw_yaml, encoding="utf-8")
        self._cache[character_id] = (path.stat().st_mtime, validated)
        return validated
