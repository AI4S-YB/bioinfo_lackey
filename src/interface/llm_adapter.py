import os
import json
import httpx
from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Any, Iterator
from dataclasses import dataclass
from datetime import datetime


@dataclass
class LLMResponse:
    content: str
    model: str
    usage: Dict[str, int]
    finish_reason: str
    raw_response: Optional[Dict] = None


class BaseLLMAdapter(ABC):
    def __init__(self, api_key: str, base_url: str, model: str, **kwargs):
        self.api_key = api_key
        self.base_url = base_url.rstrip('/')
        self.model = model
        self.timeout = kwargs.get('timeout', 600)

    @abstractmethod
    def chat(self, messages: List[Dict[str, str]], **kwargs) -> LLMResponse:
        pass

    @abstractmethod
    def chat_stream(self, messages: List[Dict[str, str]], **kwargs) -> Iterator[str]:
        pass

    @abstractmethod
    def supports_function_calling(self) -> bool:
        pass

    def _build_headers(self) -> Dict[str, str]:
        headers = {
            'Content-Type': 'application/json'
        }
        if self.api_key:
            headers['Authorization'] = f'Bearer {self.api_key}'
        return headers


class OpenAIAdapter(BaseLLMAdapter):
    def chat(self, messages: List[Dict[str, str]], **kwargs) -> LLMResponse:
        url = f"{self.base_url}/chat/completions"

        payload = {
            'model': self.model,
            'messages': messages,
            'temperature': kwargs.get('temperature', 0.7),
        }

        if 'max_tokens' in kwargs:
            payload['max_tokens'] = kwargs['max_tokens']

        if 'tools' in kwargs:
            payload['tools'] = kwargs['tools']
            payload['tool_choice'] = kwargs.get('tool_choice', 'auto')

        headers = self._build_headers()

        with httpx.Client(timeout=self.timeout) as client:
            response = client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()

        return LLMResponse(
            content=data['choices'][0]['message']['content'],
            model=data['model'],
            usage=data.get('usage', {}),
            finish_reason=data['choices'][0]['finish_reason'],
            raw_response=data
        )

    def chat_stream(self, messages: List[Dict[str, str]], **kwargs) -> Iterator[str]:
        url = f"{self.base_url}/chat/completions"

        payload = {
            'model': self.model,
            'messages': messages,
            'temperature': kwargs.get('temperature', 0.7),
            'stream': True
        }

        if 'max_tokens' in kwargs:
            payload['max_tokens'] = kwargs['max_tokens']

        headers = self._build_headers()

        with httpx.Client(timeout=self.timeout) as client:
            with client.stream('POST', url, headers=headers, json=payload) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if line.startswith('data: '):
                        if line.strip() == 'data: [DONE]':
                            break
                        data = json.loads(line[6:])
                        if 'choices' in data and len(data['choices']) > 0:
                            delta = data['choices'][0].get('delta', {})
                            if 'content' in delta:
                                yield delta['content']

    def supports_function_calling(self) -> bool:
        return True


class AnthropicAdapter(BaseLLMAdapter):
    def chat(self, messages: List[Dict[str, str]], **kwargs) -> LLMResponse:
        url = f"https://api.anthropic.com/v1/messages"

        payload = {
            'model': self.model,
            'messages': messages,
            'temperature': kwargs.get('temperature', 0.7),
            'max_tokens': kwargs.get('max_tokens', 4096),
        }

        headers = {
            'Content-Type': 'application/json',
            'x-api-key': self.api_key,
            'anthropic-version': '2023-06-01'
        }

        with httpx.Client(timeout=self.timeout) as client:
            response = client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()

        return LLMResponse(
            content=data['content'][0]['text'],
            model=data['model'],
            usage={
                'input_tokens': data['usage']['input_tokens'],
                'output_tokens': data['usage']['output_tokens']
            },
            finish_reason=data['stop_reason'],
            raw_response=data
        )

    def chat_stream(self, messages: List[Dict[str, str]], **kwargs) -> Iterator[str]:
        url = f"https://api.anthropic.com/v1/messages"

        payload = {
            'model': self.model,
            'messages': messages,
            'temperature': kwargs.get('temperature', 0.7),
            'max_tokens': kwargs.get('max_tokens', 4096),
            'stream': True
        }

        headers = {
            'Content-Type': 'application/json',
            'x-api-key': self.api_key,
            'anthropic-version': '2023-06-01'
        }

        with httpx.Client(timeout=self.timeout) as client:
            with client.stream('POST', url, headers=headers, json=payload) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if line.startswith('data: '):
                        if line.strip() == 'data: [DONE]':
                            break
                        data = json.loads(line[6:])
                        if 'content_block' in data:
                            block = data.get('content_block', {})
                            if block.get('type') == 'text':
                                for item in block.get('text', '').split('\n'):
                                    if item.strip():
                                        yield item

    def supports_function_calling(self) -> bool:
        return False


class OllamaAdapter(BaseLLMAdapter):
    def chat(self, messages: List[Dict[str, str]], **kwargs) -> LLMResponse:
        url = f"{self.base_url}/chat"

        payload = {
            'model': self.model,
            'messages': messages,
            'stream': False,
            'options': {
                'temperature': kwargs.get('temperature', 0.7),
            }
        }

        if 'max_tokens' in kwargs:
            payload['options']['num_predict'] = kwargs['max_tokens']

        headers = {'Content-Type': 'application/json'}

        with httpx.Client(timeout=self.timeout) as client:
            response = client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()

        return LLMResponse(
            content=data['message']['content'],
            model=data['model'],
            usage=data.get('usage', {}),
            finish_reason=data.get('done_reason', 'stop'),
            raw_response=data
        )

    def chat_stream(self, messages: List[Dict[str, str]], **kwargs) -> Iterator[str]:
        url = f"{self.base_url}/chat"

        payload = {
            'model': self.model,
            'messages': messages,
            'stream': True,
            'options': {
                'temperature': kwargs.get('temperature', 0.7),
            }
        }

        headers = {'Content-Type': 'application/json'}

        with httpx.Client(timeout=self.timeout) as client:
            with client.stream('POST', url, headers=headers, json=payload) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if line.strip():
                        data = json.loads(line)
                        if 'message' in data:
                            content = data['message'].get('content', '')
                            if content:
                                yield content

    def supports_function_calling(self) -> bool:
        return False


class CustomAdapter(BaseLLMAdapter):
    def chat(self, messages: List[Dict[str, str]], **kwargs) -> LLMResponse:
        url = f"{self.base_url}/chat/completions"

        payload = {
            'model': self.model,
            'messages': messages,
            'temperature': kwargs.get('temperature', 0.7),
        }

        if 'max_tokens' in kwargs:
            payload['max_tokens'] = kwargs['max_tokens']

        headers = self._build_headers()

        with httpx.Client(timeout=self.timeout) as client:
            response = client.post(url, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()

        return LLMResponse(
            content=data['choices'][0]['message']['content'],
            model=data['model'],
            usage=data.get('usage', {}),
            finish_reason=data['choices'][0]['finish_reason'],
            raw_response=data
        )

    def chat_stream(self, messages: List[Dict[str, str]], **kwargs) -> Iterator[str]:
        url = f"{self.base_url}/chat/completions"

        payload = {
            'model': self.model,
            'messages': messages,
            'temperature': kwargs.get('temperature', 0.7),
            'stream': True
        }

        if 'max_tokens' in kwargs:
            payload['max_tokens'] = kwargs['max_tokens']

        headers = self._build_headers()

        with httpx.Client(timeout=self.timeout) as client:
            with client.stream('POST', url, headers=headers, json=payload) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if line.startswith('data: '):
                        if line.strip() == 'data: [DONE]':
                            break
                        data = json.loads(line[6:])
                        if 'choices' in data and len(data['choices']) > 0:
                            delta = data['choices'][0].get('delta', {})
                            if 'content' in delta:
                                yield delta['content']

    def supports_function_calling(self) -> bool:
        return True


class LLMFactory:
    ADAPTERS = {
        'openai': OpenAIAdapter,
        'anthropic': AnthropicAdapter,
        'ollama': OllamaAdapter,
        'groq': OpenAIAdapter,
        'deepseek': OpenAIAdapter,
        'custom': CustomAdapter,
    }

    @classmethod
    def create_adapter(cls, provider_type: str, api_key: str, base_url: str, model: str, **kwargs):
        adapter_class = cls.ADAPTERS.get(provider_type, CustomAdapter)
        return adapter_class(api_key=api_key, base_url=base_url, model=model, **kwargs)

    @classmethod
    def get_supported_providers(cls) -> List[str]:
        return list(cls.ADAPTERS.keys())
