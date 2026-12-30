"""Ajustes de la aplicación (~/.config/crisol/config.json)."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field

from . import jsonio, paths


@dataclass
class Config:
    accent: str = "#ff8038"
    theme: int = 0
    cover_size: int = 1
    library_sort: int = 0
    favorites: list[str] = field(default_factory=list)
    recent: list[str] = field(default_factory=list)
    sidebar: bool = True
    compact: bool = False
    welcomed: bool = False
    download_folder: str = ""
    language: str = ""           # "" = el del sistema, "es" o "en" (se aplica al reiniciar)
    show_all_games: bool = False
    show_adult: bool = False
    notifications: bool = True   # avisos del escritorio (mod instalado, actualizaciones, juego actualizado…)
    keep_archives: bool = True   # guardar el archivo descargado (permite reinstalar sin volver a bajarlo)
    # Enlace juego → dominio de Nexus elegido o corregido a mano: {"steam:1771300": "kingdomcomedeliverance2"}
    nexus_domains: dict[str, str] = field(default_factory=dict)
    window_width: int = 1280
    window_height: int = 820

    @classmethod
    def load(cls) -> "Config":
        raw = jsonio.load(paths.CONFIG_FILE, {})
        known = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    def save(self) -> None:
        jsonio.save(paths.CONFIG_FILE, asdict(self))
