import os
import time
import psutil
from typing import Dict, Any, Optional
from dataclasses import dataclass
from datetime import datetime


@dataclass
class SystemResources:
    cpu_percent: float = 0.0
    cpu_count: int = 0
    cpu_count_logical: int = 0
    threads_used: int = 0
    threads_total: int = 0
    memory_total: int = 0
    memory_used: int = 0
    memory_percent: float = 0.0
    memory_used_gb: float = 0.0
    memory_total_gb: float = 0.0
    disk_io_read_mb: float = 0.0
    disk_io_write_mb: float = 0.0
    disk_usage_percent: float = 0.0
    load_average: tuple = (0.0, 0.0, 0.0)
    timestamp: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "cpu_percent": self.cpu_percent,
            "cpu_count": self.cpu_count,
            "cpu_count_logical": self.cpu_count_logical,
            "threads_used": self.threads_used,
            "threads_total": self.threads_total,
            "memory_total_gb": self.memory_total_gb,
            "memory_used_gb": self.memory_used_gb,
            "memory_percent": self.memory_percent,
            "disk_io_read_mb": round(self.disk_io_read_mb, 2),
            "disk_io_write_mb": round(self.disk_io_write_mb, 2),
            "disk_usage_percent": self.disk_usage_percent,
            "load_average": self.load_average,
            "timestamp": self.timestamp
        }

    def is_overloaded(self, threshold: float = 90.0) -> bool:
        return (
            self.cpu_percent >= threshold or
            self.memory_percent >= threshold or
            self.load_average[0] >= self.cpu_count
        )

    def get_warnings(self) -> list:
        warnings = []
        if self.cpu_percent >= 90:
            warnings.append(f"CPU使用率过高: {self.cpu_percent:.1f}%")
        if self.memory_percent >= 90:
            warnings.append(f"内存使用率过高: {self.memory_percent:.1f}%")
        if self.load_average[0] >= self.cpu_count:
            warnings.append(f"系统负载过高: {self.load_average[0]:.2f}")
        return warnings

    def can_submit_task(self, required_threads: int = 4) -> tuple:
        available_cpu = self.cpu_count - min(self.load_average[0], self.cpu_count)
        available_cpu = max(0, available_cpu)

        if self.cpu_percent >= 90:
            return False, f"CPU使用率过高 ({self.cpu_percent:.1f}%)，建议等待"
        if self.memory_percent >= 90:
            return False, f"内存使用率过高 ({self.memory_percent:.1f}%)，建议等待"
        if available_cpu < required_threads:
            return False, f"可用CPU核心不足 (需要{required_threads}, 可用{available_cpu:.1f})"

        return True, "系统资源充足，可以提交任务"


class SystemMonitor:
    _instance = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return

        self._initialized = True
        self._last_disk_io = None
        self._last_disk_io_time = None
        self._cpu_percent_history = []
        self._history_max_len = 10

    def _get_thread_count(self) -> int:
        try:
            return threading.active_count()
        except:
            return 0

    def get_resources(self) -> SystemResources:
        cpu_percent = psutil.cpu_percent(interval=0.1)
        self._cpu_percent_history.append(cpu_percent)
        if len(self._cpu_percent_history) > self._history_max_len:
            self._cpu_percent_history.pop(0)

        memory = psutil.virtual_memory()

        disk_io = psutil.disk_io_counters()
        now = time.time()

        read_mb = 0.0
        write_mb = 0.0
        if self._last_disk_io and self._last_disk_io_time:
            time_delta = now - self._last_disk_io_time
            if time_delta > 0:
                read_mb = (disk_io.read_bytes - self._last_disk_io.read_bytes) / (1024**2) / time_delta
                write_mb = (disk_io.write_bytes - self._last_disk_io.write_bytes) / (1024**2) / time_delta

        self._last_disk_io = disk_io
        self._last_disk_io_time = now

        try:
            load_avg = os.getloadavg()
        except:
            load_avg = (0.0, 0.0, 0.0)

        disk_usage = psutil.disk_usage('/').percent

        cpu_count_physical = psutil.cpu_count(logical=False) or 1
        cpu_count_logical = psutil.cpu_count(logical=True) or 1

        threads_used = int(min(load_avg[0], cpu_count_logical))

        avg_cpu = sum(self._cpu_percent_history) / len(self._cpu_percent_history) if self._cpu_percent_history else cpu_percent

        mem_total_gb = memory.total / (1024**3)
        mem_used_gb = memory.used / (1024**3)

        return SystemResources(
            cpu_percent=avg_cpu,
            cpu_count=cpu_count_physical,
            cpu_count_logical=cpu_count_logical,
            threads_used=threads_used,
            threads_total=cpu_count_logical,
            memory_total=memory.total,
            memory_used=memory.used,
            memory_percent=memory.percent,
            memory_used_gb=round(mem_used_gb, 1),
            memory_total_gb=round(mem_total_gb, 1),
            disk_io_read_mb=read_mb,
            disk_io_write_mb=write_mb,
            disk_usage_percent=disk_usage,
            load_average=load_avg,
            timestamp=datetime.now().isoformat()
        )

    def get_quick_status(self) -> Dict[str, Any]:
        resources = self.get_resources()
        return {
            "cpu_percent": resources.cpu_percent,
            "memory_percent": resources.memory_percent,
            "load": resources.load_average[0],
            "is_overloaded": resources.is_overloaded(),
            "warnings": resources.get_warnings()
        }


system_monitor = SystemMonitor()


def get_system_status() -> Dict[str, Any]:
    return system_monitor.get_resources().to_dict()


def check_task_submission(required_threads: int = 4) -> tuple:
    return system_monitor.get_resources().can_submit_task(required_threads)


if __name__ == "__main__":
    import threading

    monitor = SystemMonitor()

    print("=" * 50)
    print("🔧 系统资源监控")
    print("=" * 50)

    resources = monitor.get_resources()
    status = resources.to_dict()

    print(f"\n📊 CPU信息:")
    print(f"   CPU使用率: {status['cpu_percent']:.1f}%")
    print(f"   物理核心: {status['cpu_count']}")
    print(f"   逻辑线程: {status['cpu_count_logical']}")
    print(f"   线程占用: {status['threads_used']}/{status['threads_total']}")
    print(f"   系统负载: {status['load_average']}")

    print(f"\n💾 内存信息:")
    print(f"   总内存: {status['memory_total_gb']:.2f} GB")
    print(f"   已使用: {status['memory_used_gb']:.2f} GB")
    print(f"   使用率: {status['memory_percent']:.1f}%")

    print(f"\n💿 磁盘信息:")
    print(f"   磁盘使用率: {status['disk_usage_percent']:.1f}%")
    print(f"   IO读取: {status['disk_io_read_mb']:.2f} MB/s")
    print(f"   IO写入: {status['disk_io_write_mb']:.2f} MB/s")

    print(f"\n⚠️  警告:")
    warnings = resources.get_warnings()
    if warnings:
        for w in warnings:
            print(f"   - {w}")
    else:
        print("   无")

    print(f"\n✅ 任务提交检查:")
    can_submit, msg = resources.can_submit_task(4)
    print(f"   4线程任务: {msg}")

    print("\n" + "=" * 50)