import json
import os
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field, asdict
from datetime import datetime


@dataclass
class APIProvider:
    id: str
    name: str
    base_url: str
    models: List[str]
    default_model: str
    api_key: str = ""
    supports_vision: bool = False
    supports_function_calling: bool = False
    is_active: bool = False
    is_custom: bool = False
    requires_key: bool = True


@dataclass
class AnalysisConfig:
    max_iterations: int = 10
    timeout_seconds: int = 300
    default_species: str = "human"
    blast_db: str = "nr"
    literature_top_k: int = 10


@dataclass
class StorageConfig:
    upload_dir: str = "data/uploads"
    result_dir: str = "data/results"
    report_dir: str = "data/reports"


class ConfigManager:
    def __init__(self, config_dir: str = "config"):
        self.config_dir = Path(config_dir)
        self.providers_file = self.config_dir / "providers.json"
        self.user_config_file = self.config_dir / "user_config.json"

        self._providers_meta: Dict[str, Any] = {}
        self._user_providers: List[APIProvider] = []
        self._analysis_config: AnalysisConfig = AnalysisConfig()
        self._storage_config: StorageConfig = StorageConfig()

        self._load_providers_meta()
        self._load_user_config()

    def _load_providers_meta(self):
        if self.providers_file.exists():
            with open(self.providers_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                self._providers_meta = data.get('api_providers', {})
                analysis_defaults = data.get('analysis_defaults', {})
                self._analysis_config = AnalysisConfig(**analysis_defaults)
                storage_defaults = data.get('storage', {})
                self._storage_config = StorageConfig(**storage_defaults)

    def _load_user_config(self):
        if self.user_config_file.exists():
            with open(self.user_config_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                providers = data.get('providers', [])
                self._user_providers = [APIProvider(**p) for p in providers]
        else:
            self._user_providers = []

    def _save_user_config(self):
        self.user_config_file.parent.mkdir(parents=True, exist_ok=True)
        data = {
            'providers': [asdict(p) for p in self._user_providers]
        }
        with open(self.user_config_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def get_provider_templates(self) -> Dict[str, Any]:
        templates = {}
        for pid, meta in self._providers_meta.items():
            templates[pid] = {
                'name': meta.get('name'),
                'base_url': meta.get('base_url'),
                'models': meta.get('models', []),
                'default_model': meta.get('default_model'),
                'supports_vision': meta.get('supports_vision', False),
                'supports_function_calling': meta.get('supports_function_calling', False),
                'requires_key': meta.get('requires_key', True),
                'is_custom': pid == 'custom'
            }
        return templates

    def add_provider(self, provider: APIProvider) -> bool:
        existing = [p.id for p in self._user_providers]
        if provider.id in existing:
            for i, p in enumerate(self._user_providers):
                if p.id == provider.id:
                    self._user_providers[i] = provider
                    break
        else:
            self._user_providers.append(provider)

        self._save_user_config()
        return True

    def remove_provider(self, provider_id: str) -> bool:
        self._user_providers = [p for p in self._user_providers if p.id != provider_id]
        self._save_user_config()
        return True

    def get_active_provider(self) -> Optional[APIProvider]:
        active = [p for p in self._user_providers if p.is_active]
        return active[0] if active else None

    def set_active_provider(self, provider_id: str) -> bool:
        for p in self._user_providers:
            p.is_active = (p.id == provider_id)
        self._save_user_config()
        return True

    def get_all_providers(self) -> List[APIProvider]:
        return self._user_providers.copy()

    def get_provider(self, provider_id: str) -> Optional[APIProvider]:
        for p in self._user_providers:
            if p.id == provider_id:
                return p
        return None

    def update_analysis_config(self, config: AnalysisConfig):
        self._analysis_config = config

    def get_analysis_config(self) -> AnalysisConfig:
        return self._analysis_config

    def get_storage_config(self) -> StorageConfig:
        return self._storage_config

    def validate_provider(self, provider: APIProvider) -> tuple[bool, str]:
        if not provider.base_url:
            return False, "API地址不能为空"

        if not provider.default_model:
            return False, "默认模型不能为空"

        if provider.requires_key and not provider.api_key:
            return False, f"{provider.name} 需要提供API Key"

        test_url = f"{provider.base_url.rstrip('/')}/models"
        return True, "配置有效"


config_manager = ConfigManager()