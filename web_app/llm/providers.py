"""LLM backends. Each adapter implements ``LLMProvider`` and maps its own
transport failures onto ``LLMError`` reasons; nothing outside ``web_app.llm``
should import from here."""
from __future__ import annotations

import base64
import json
import os
import subprocess
import tempfile
from pathlib import Path

import requests as http_requests

from web_app.config import ConfigManager
from web_app.llm.base import LLMError, LLMProvider, LLMRequest


def _anthropic_content(prompt: str, image_paths: tuple[Path, ...]):
    """Build an Anthropic message content value from text + optional images.

    Returns the plain string when no images are supplied; otherwise a list of
    content blocks (text first, then a base64 image block per existing file).
    Missing files are silently skipped.
    """
    if not image_paths:
        return prompt
    content: list = [{"type": "text", "text": prompt}]
    for path in image_paths:
        p = Path(path)
        if not p.exists():
            continue
        ext = p.suffix.lower()
        media_type = "image/jpeg" if ext in (".jpg", ".jpeg") else "image/png"
        content.append({
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": media_type,
                "data": base64.b64encode(p.read_bytes()).decode("ascii"),
            },
        })
    return content


def _anthropic_text(blocks: list | None) -> str:
    return "".join(b.get("text", "") for b in blocks or [] if b.get("type") == "text")


class MeridianProvider:
    """Anthropic Messages API served by the local Meridian proxy."""

    name = "meridian"

    def complete(self, request: LLMRequest, model: str) -> str:
        config = ConfigManager().llm
        body = {
            "model": model or config.meridian_models.get("medium", ""),
            "max_tokens": request.max_tokens,
            "system": request.system,
            "messages": [{
                "role": "user",
                "content": _anthropic_content(request.prompt, request.image_paths),
            }],
        }
        headers = {"Content-Type": "application/json", "x-meridian-agent": request.agent}
        try:
            resp = http_requests.post(
                config.meridian_url, headers=headers, json=body, timeout=request.timeout_s,
            )
        except http_requests.Timeout as e:
            raise LLMError(f"meridian timed out after {request.timeout_s}s", reason="timeout") from e
        except http_requests.RequestException as e:
            raise LLMError(f"meridian unreachable: {e}", reason="unavailable") from e
        if not resp.ok:
            raise LLMError(f"meridian {resp.status_code}: {resp.text[:500]}")
        try:
            return _anthropic_text(resp.json().get("content"))
        except ValueError as e:
            raise LLMError(f"meridian returned non-JSON: {e}") from e


class CodexProvider:
    """The local Codex CLI with its own ChatGPT/Codex login."""

    name = "codex"

    def complete(self, request: LLMRequest, model: str) -> str:
        config = ConfigManager()
        approval = config.api_llm_approval_policy if request.isolated else config.llm.codex_cli_approval_policy
        sandbox = config.api_llm_sandbox if request.isolated else config.llm.codex_cli_sandbox
        cmd = [config.llm.codex_cli_command, "-a", approval, "exec", "--ephemeral", "--skip-git-repo-check"]
        if request.isolated:
            cmd += ["--ignore-rules", "-c", "project_doc_max_bytes=0",
                    "-c", "project_doc_fallback_filenames=[]"]
        cmd += ["--sandbox", sandbox]
        if request.effort:
            cmd += ["-c", f"model_reasoning_effort={json.dumps(request.effort)}"]
        if model:
            cmd += ["--model", model]
        for image_path in request.image_paths:
            if Path(image_path).is_file():
                cmd += ["--image", str(image_path)]
        prompt = f"{request.system}\n\nUser request:\n{request.prompt}" if request.system else request.prompt

        with tempfile.TemporaryDirectory() as scratch, \
                tempfile.NamedTemporaryFile("r+", encoding="utf-8") as output:
            cmd += ["--output-last-message", output.name, "-"]
            try:
                proc = subprocess.run(
                    cmd,
                    cwd=scratch if request.isolated else str(config.project_dir),
                    input=prompt, capture_output=True, text=True,
                    timeout=request.timeout_s, check=False,
                )
            except FileNotFoundError:
                raise LLMError("Codex CLI is unavailable", reason="unavailable") from None
            except subprocess.TimeoutExpired:
                raise LLMError("Codex CLI timed out", reason="timeout") from None
            if proc.returncode != 0:
                raise LLMError("Codex CLI execution failed")
            output.seek(0)
            return output.read()


class BedrockProvider:
    """Anthropic models on AWS Bedrock via boto3.

    We use boto3 directly rather than the anthropic SDK's AnthropicBedrock
    because the SDK double-URL-encodes inference-profile ARNs in the request
    path, which breaks SigV4 signing. boto3 handles ARN model IDs correctly.
    """

    name = "bedrock"

    def __init__(self) -> None:
        self._clients: dict = {}

    def _client(self, read_timeout_s: float):
        """Return a cached bedrock-runtime client with bounded socket timeouts.

        Region is read from AWS_REGION (or AWS_DEFAULT_REGION) and passed
        explicitly because a profile-level ``region`` in ~/.aws/config would
        otherwise win. Clients are cached per read timeout because botocore
        sets it per client; without one a stalled connection hangs forever.
        """
        key = round(float(read_timeout_s), 3)
        client = self._clients.get(key)
        if client is None:
            import boto3
            from botocore.config import Config

            cfg = ConfigManager().llm
            region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION")
            boto_cfg = Config(
                connect_timeout=cfg.bedrock_connect_timeout_s,
                read_timeout=read_timeout_s,
                retries={"max_attempts": cfg.bedrock_max_attempts, "mode": "standard"},
            )
            client = boto3.client("bedrock-runtime", region_name=region, config=boto_cfg)
            self._clients[key] = client
        return client

    def complete(self, request: LLMRequest, model: str) -> str:
        body = json.dumps({
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": request.max_tokens,
            "system": request.system,
            "messages": [{
                "role": "user",
                "content": _anthropic_content(request.prompt, request.image_paths),
            }],
        })
        try:
            resp = self._client(request.timeout_s).invoke_model(modelId=model, body=body)
        except Exception as e:
            msg = str(e)
            if (
                e.__class__.__name__ in {"ReadTimeoutError", "ConnectTimeoutError"}
                or "Read timeout" in msg or "Connect timeout" in msg
            ):
                raise LLMError(f"bedrock timed out after {request.timeout_s}s", reason="timeout") from e
            if (
                e.__class__.__name__ == "ConnectionError"
                or "Unable to locate credentials" in msg
                or "could not resolve credentials" in msg
                or "ExpiredToken" in msg
            ):
                raise LLMError(f"bedrock unavailable: {msg[:300]}", reason="unavailable") from e
            raise LLMError(f"bedrock call failed for model {model!r}: {msg[:300]}") from e
        return _anthropic_text(json.loads(resp["body"].read()).get("content"))


PROVIDERS: dict[str, LLMProvider] = {
    provider.name: provider
    for provider in (MeridianProvider(), CodexProvider(), BedrockProvider())
}
