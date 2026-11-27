"""Cross-platform hardware and GPU detection (NVIDIA, Apple Silicon Metal, Windows CIM/WMIC, AMD ROCm)."""

from __future__ import annotations

import json
import platform
import subprocess
import sys
from typing import Any, Dict

import psutil

from ..interfaces.services import IGPUService


class GPUService(IGPUService):
    def detect_hardware(self) -> Dict[str, Any]:
        """Detect GPU availability, VRAM/unified memory, and System RAM across macOS, Windows, and Linux."""
        ram_gb = round(psutil.virtual_memory().total / (1024 ** 3), 2)
        gpu_name = "None"
        vram_mb = 0
        has_gpu = False

        # 1. NVIDIA GPUs (Linux / Windows)
        try:
            res = subprocess.run(
                ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=3,
                check=True,
            )
            parts = res.stdout.strip().split(",")
            if len(parts) >= 2:
                gpu_name = parts[0].strip()
                vram_mb = int(float(parts[1].strip()))
                has_gpu = True
        except Exception:
            pass

        # 2. macOS Apple Silicon (Metal unified memory) / discrete GPUs
        if not has_gpu and sys.platform == "darwin":
            has_gpu, gpu_name, vram_mb = self._detect_macos_gpu(ram_gb)

        # 3. Windows fallback: PowerShell CIM (Win11 24H2+), then legacy wmic
        if not has_gpu and sys.platform == "win32":
            has_gpu, gpu_name, vram_mb = self._detect_windows_gpu()

        # 4. Linux AMD ROCm fallback
        if not has_gpu and sys.platform.startswith("linux"):
            has_gpu, gpu_name, vram_mb = self._detect_linux_rocm()

        category = "high" if (has_gpu and vram_mb >= 4000) or ram_gb >= 16.0 else "low"

        return {
            "ram_gb": ram_gb,
            "has_gpu": has_gpu,
            "gpu_name": gpu_name,
            "vram_mb": vram_mb,
            "category": category,
        }

    def _detect_macos_gpu(self, ram_gb: float) -> tuple[bool, str, int]:
        try:
            brand = subprocess.check_output(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=2,
            ).strip()
        except Exception:
            brand = ""

        if platform.machine().lower() == "arm64" or "apple" in brand.lower():
            label = f"{brand} (Metal)" if brand else "Apple Silicon (Metal)"
            # macOS allocates up to ~75% of unified RAM to Metal GPU workloads
            unified_vram_mb = int(ram_gb * 1024 * 0.75)
            return True, label, unified_vram_mb

        try:
            raw = subprocess.check_output(
                ["system_profiler", "SPDisplaysDataType", "-json"],
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=4,
            )
            displays = json.loads(raw).get("SPDisplaysDataType", [])
            for d in displays:
                name = d.get("sppci_model") or d.get("_name")
                vram_str = str(d.get("spdisplays_vram", ""))
                mb = self._parse_vram_mb(vram_str)
                if name:
                    return True, str(name), mb
        except Exception:
            pass
        return False, "None", 0

    def _detect_windows_gpu(self) -> tuple[bool, str, int]:
        # PowerShell Get-CimInstance works on modern Windows 11 where wmic is removed
        try:
            res = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM | ConvertTo-Json -Compress",
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=5,
                check=True,
            )
            raw = res.stdout.strip()
            if raw:
                items = json.loads(raw)
                if isinstance(items, dict):
                    items = [items]
                for item in items:
                    name = str(item.get("Name") or "").strip()
                    ram_bytes = int(item.get("AdapterRAM") or 0)
                    mb = ram_bytes // (1024 * 1024)
                    if name and mb > 512:
                        return True, name, mb
        except Exception:
            pass

        # Legacy wmic fallback
        try:
            res = subprocess.run(
                ["wmic", "path", "win32_VideoController", "get", "name,AdapterRAM", "/format:csv"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=4,
                check=True,
            )
            lines = [line.strip() for line in res.stdout.splitlines() if line.strip()]
            for line in lines[1:]:
                parts = line.split(",")
                if len(parts) >= 3:
                    name = parts[1].strip()
                    ram_val = parts[2].strip()
                    if ram_val.isdigit():
                        mb = int(ram_val) // (1024 * 1024)
                        if mb > 512:
                            return True, name, mb
        except Exception:
            pass
        return False, "None", 0

    def _detect_linux_rocm(self) -> tuple[bool, str, int]:
        try:
            res = subprocess.run(
                ["rocm-smi", "--showproductname", "--showmeminfo", "vram", "--json"],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                timeout=3,
                check=True,
            )
            data = json.loads(res.stdout)
            for card in data.values():
                if isinstance(card, dict):
                    name = card.get("Card Series") or card.get("Card SKU") or "AMD ROCm GPU"
                    total_b = int(card.get("VRAM Total Memory (B)") or 0)
                    return True, str(name), total_b // (1024 * 1024)
        except Exception:
            pass
        return False, "None", 0

    @staticmethod
    def _parse_vram_mb(val: str) -> int:
        digits = "".join(ch for ch in val if ch.isdigit())
        if not digits:
            return 0
        num = int(digits)
        return num * 1024 if "gb" in val.lower() else num
