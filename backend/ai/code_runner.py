"""Secure sandboxed code execution service (Judge0 API or optional Docker sandbox).

SECURITY GUARANTEE:
This module NEVER executes untrusted student code directly on the main FastAPI host.
All executions go through either:
1. Judge0 CE API (RapidAPI or self-hosted), with CPU/wall time limits, memory limits, and network disabled.
2. Ephemeral Docker container sandbox with --network none, memory/CPU/PID caps, and read-only FS.
If neither provider is configured, it returns configured=False with setup instructions.
"""

from __future__ import annotations

import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

import httpx

from backend.config import settings

JUDGE0_LANGUAGE_IDS = {
    "python": 71,
    "java": 62,
    "c": 50,
    "cpp": 54,
    "javascript": 63,
}

FILE_NAMES = {
    "python": "main.py",
    "java": "Main.java",
    "c": "main.c",
    "cpp": "main.cpp",
    "javascript": "main.js",
}


def classify_error(status: str, stderr: str, compile_output: str) -> Optional[str]:
    text = f"{compile_output}\n{stderr}".lower()
    if status == "timeout":
        return "TimeLimitExceeded"
    if status == "compile_error":
        return "CompilationError"
    for marker, label in [
        ("syntaxerror", "SyntaxError"),
        ("indentationerror", "IndentationError"),
        ("nameerror", "NameError"),
        ("typeerror", "TypeError"),
        ("indexerror", "IndexError"),
        ("keyerror", "KeyError"),
        ("zerodivisionerror", "ZeroDivisionError"),
        ("valueerror", "ValueError"),
        ("nullpointerexception", "NullPointerException"),
        ("arrayindexoutofboundsexception", "ArrayIndexOutOfBoundsException"),
        ("referenceerror", "ReferenceError"),
        ("segmentation fault", "SegmentationFault"),
    ]:
        if marker in text:
            return label
    if stderr.strip():
        return "RuntimeError"
    return None


def get_code_exec_status() -> dict[str, Any]:
    provider = settings.code_exec_provider
    if provider == "judge0":
        configured = bool(settings.judge0_url)
        return {
            "configured": configured,
            "provider": "judge0",
            "url_set": bool(settings.judge0_url),
            "api_key_set": bool(settings.judge0_api_key),
            "limits": {
                "cpu_time_limit_sec": settings.code_cpu_time_limit_sec,
                "wall_time_limit_sec": settings.code_wall_time_limit_sec,
                "memory_limit_kb": settings.code_memory_limit_kb,
                "network_enabled": False,
            },
        }
    if provider == "docker":
        docker_bin = shutil.which("docker")
        return {
            "configured": bool(docker_bin),
            "provider": "docker",
            "docker_found": bool(docker_bin),
            "limits": {
                "cpu_time_limit_sec": settings.code_cpu_time_limit_sec,
                "wall_time_limit_sec": settings.code_wall_time_limit_sec,
                "memory_limit_kb": settings.code_memory_limit_kb,
                "network_enabled": False,
            },
        }
    return {"configured": False, "provider": provider, "limits": {}}


def _run_via_judge0(language_slug: str, source_code: str, stdin: str) -> dict[str, Any]:
    if not settings.judge0_url:
        return {
            "configured": False,
            "provider": "judge0",
            "status": "not_configured",
            "stdout": "",
            "stderr": "",
            "compile_output": "",
            "execution_time_ms": None,
            "memory_kb": None,
            "error_type": None,
            "message": (
                "Judge0 is not configured yet. Set JUDGE0_URL (and JUDGE0_API_KEY / JUDGE0_HOST if using RapidAPI) "
                "in your .env file to enable secure remote execution. Code is never executed directly on the server."
            ),
        }

    lang_id = JUDGE0_LANGUAGE_IDS.get(language_slug.lower())
    if not lang_id:
        return {
            "configured": True,
            "provider": "judge0",
            "status": "error",
            "error_type": "UnsupportedLanguage",
            "message": f"Unsupported language: {language_slug}",
            "stdout": "",
            "stderr": "",
            "compile_output": "",
        }

    headers = {"Content-Type": "application/json"}
    if settings.judge0_api_key:
        headers["X-RapidAPI-Key"] = settings.judge0_api_key
    if settings.judge0_host:
        headers["X-RapidAPI-Host"] = settings.judge0_host

    payload = {
        "language_id": lang_id,
        "source_code": source_code,
        "stdin": stdin or "",
        "cpu_time_limit": settings.code_cpu_time_limit_sec,
        "wall_time_limit": settings.code_wall_time_limit_sec,
        "memory_limit": settings.code_memory_limit_kb,
        "enable_network": False,
    }

    url = f"{settings.judge0_url}/submissions?base64_encoded=false&wait=true"
    try:
        with httpx.Client(timeout=settings.code_wall_time_limit_sec + 15) as client:
            resp = client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
    except httpx.HTTPError as exc:
        return {
            "configured": True,
            "provider": "judge0",
            "status": "error",
            "stdout": "",
            "stderr": str(exc),
            "compile_output": "",
            "execution_time_ms": None,
            "memory_kb": None,
            "error_type": "SandboxUnavailable",
            "message": f"Judge0 execution request failed: {exc}",
        }

    status_obj = data.get("status") or {}
    status_id = status_obj.get("id", 0)
    status_desc = status_obj.get("description", "Unknown")
    stdout = data.get("stdout") or ""
    stderr = data.get("stderr") or ""
    compile_output = data.get("compile_output") or ""
    exec_time_ms = float(data["time"]) * 1000.0 if data.get("time") is not None else None
    mem_kb = int(data["memory"]) if data.get("memory") is not None else None

    if status_id == 3:
        norm_status = "passed"
    elif status_id == 5:
        norm_status = "timeout"
    elif status_id == 6:
        norm_status = "compile_error"
    else:
        norm_status = "error"

    return {
        "configured": True,
        "provider": "judge0",
        "status": norm_status,
        "stdout": stdout,
        "stderr": stderr,
        "compile_output": compile_output,
        "execution_time_ms": round(exec_time_ms, 2) if exec_time_ms is not None else None,
        "memory_kb": mem_kb,
        "error_type": None if norm_status == "passed" else classify_error(norm_status, stderr, compile_output),
        "message": status_desc,
    }


def _run_via_docker(language_slug: str, source_code: str, stdin: str) -> dict[str, Any]:
    docker_bin = shutil.which("docker")
    if not docker_bin:
        return {
            "configured": False,
            "provider": "docker",
            "status": "not_configured",
            "stdout": "",
            "stderr": "",
            "compile_output": "",
            "message": "Docker CLI not found. Install Docker or configure JUDGE0_URL in .env.",
        }

    images_cmds = {
        "python": ("python:3.11-alpine", ["python", "/code/main.py"]),
        "javascript": ("node:20-alpine", ["node", "/code/main.js"]),
        "c": ("gcc:13", ["sh", "-c", "gcc /code/main.c -o /tmp/a.out && /tmp/a.out"]),
        "cpp": ("gcc:13", ["sh", "-c", "g++ -std=c++17 /code/main.cpp -o /tmp/a.out && /tmp/a.out"]),
        "java": ("eclipse-temurin:21-jdk", ["sh", "-c", "javac -d /tmp /code/Main.java && java -cp /tmp Main"]),
    }
    if language_slug not in images_cmds:
        return {"configured": True, "provider": "docker", "status": "error", "stdout": "", "stderr": "Unsupported language", "compile_output": ""}

    image, cmd = images_cmds[language_slug]
    fname = FILE_NAMES[language_slug]
    mem_mb = max(32, settings.code_memory_limit_kb // 1024)

    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / fname).write_text(source_code, encoding="utf-8")
        docker_cmd = [
            docker_bin, "run", "--rm", "-i",
            "--network", "none",
            "--memory", f"{mem_mb}m",
            "--cpus", "0.5",
            "--pids-limit", "64",
            "--read-only",
            "--tmpfs", "/tmp:exec,size=32m",
            "-v", f"{tmp}:/code:ro",
            image, *cmd,
        ]
        t0 = time.perf_counter()
        try:
            proc = subprocess.run(
                docker_cmd,
                input=stdin or "",
                capture_output=True,
                text=True,
                timeout=settings.code_wall_time_limit_sec,
            )
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            norm_status = "passed" if proc.returncode == 0 else "error"
            return {
                "configured": True,
                "provider": "docker",
                "status": norm_status,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
                "compile_output": "",
                "execution_time_ms": round(elapsed_ms, 2),
                "memory_kb": None,
                "error_type": None if norm_status == "passed" else classify_error(norm_status, proc.stderr, ""),
                "message": "Completed" if norm_status == "passed" else f"Exit code {proc.returncode}",
            }
        except subprocess.TimeoutExpired:
            return {
                "configured": True,
                "provider": "docker",
                "status": "timeout",
                "stdout": "",
                "stderr": f"Execution exceeded {settings.code_wall_time_limit_sec}s limit.",
                "compile_output": "",
                "execution_time_ms": settings.code_wall_time_limit_sec * 1000.0,
                "memory_kb": None,
                "error_type": "TimeLimitExceeded",
                "message": "Time limit exceeded",
            }


def execute_code_sandboxed(language_slug: str, source_code: str, stdin: str = "") -> dict[str, Any]:
    """Execute code strictly through the configured isolated sandbox provider."""
    lang = language_slug.lower().strip()
    provider = settings.code_exec_provider
    if provider == "judge0":
        return _run_via_judge0(lang, source_code, stdin)
    if provider == "docker":
        return _run_via_docker(lang, source_code, stdin)
    return {
        "configured": False,
        "provider": provider,
        "status": "not_configured",
        "stdout": "",
        "stderr": "",
        "compile_output": "",
        "execution_time_ms": None,
        "memory_kb": None,
        "error_type": None,
        "message": "Code execution sandbox is disabled (CODE_EXEC_PROVIDER=none). Set CODE_EXEC_PROVIDER=judge0 with JUDGE0_URL in .env.",
    }
