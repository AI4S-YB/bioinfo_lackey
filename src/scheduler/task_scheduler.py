import os
import json
import uuid
import time
import threading
import subprocess
from datetime import datetime
from typing import Dict, List, Optional, Any, Callable
from dataclasses import dataclass, field, asdict
from enum import Enum
from pathlib import Path
import queue


class TaskStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class TaskType(Enum):
    RNASEQ_HISAT2 = "rnaseq_hisat2"
    RNASEQ_STAR = "rnaseq_star"
    SEQUENCE_ANALYSIS = "sequence_analysis"
    DIFFERENTIAL_EXPRESSION = "differential_expression"
    CUSTOM = "custom"


@dataclass
class TaskStep:
    name: str
    status: str = "pending"
    progress: float = 0.0
    message: str = ""
    start_time: Optional[str] = None
    end_time: Optional[str] = None
    log: str = ""

    def to_dict(self) -> Dict:
        return {
            "name": self.name,
            "status": self.status,
            "progress": self.progress,
            "message": self.message,
            "start_time": self.start_time,
            "end_time": self.end_time,
            "log": self.log
        }


@dataclass
class Task:
    id: str
    name: str
    task_type: str
    status: str = "pending"
    progress: float = 0.0
    current_step: str = ""
    steps: List[TaskStep] = field(default_factory=list)
    config: Dict = field(default_factory=dict)
    result: Optional[Dict] = None
    error: Optional[str] = None
    created_at: str = ""
    started_at: Optional[str] = None
    completed_at: Optional[str] = None
    user_id: Optional[str] = None

    def to_dict(self) -> Dict:
        return {
            "id": self.id,
            "name": self.name,
            "task_type": self.task_type,
            "status": self.status,
            "progress": self.progress,
            "current_step": self.current_step,
            "steps": [s.to_dict() if isinstance(s, TaskStep) else s for s in self.steps],
            "config": self.config,
            "result": self.result,
            "error": self.error,
            "created_at": self.created_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
            "user_id": self.user_id
        }


class TaskScheduler:
    _instance = None
    _lock = threading.Lock()

    def __new__(cls):
        if cls._instance is None:
            with cls._lock:
                if cls._instance is None:
                    cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self):
        if not hasattr(self, '_initialized'):
            self._tasks: Dict[str, Task] = {}
            self._task_queue = queue.Queue()
            self._running_tasks: Dict[str, threading.Thread] = {}
            self._max_concurrent = 3
            self._initialized = True
            self._callbacks: Dict[str, List[Callable]] = {}

            project_root = Path(__file__).parent.parent.parent
            self._data_dir = project_root / "data" / "tasks"
            self._data_dir.mkdir(parents=True, exist_ok=True)

            self._load_all_tasks()

    def _load_all_tasks(self):
        """启动时加载所有历史任务"""
        if not self._data_dir.exists():
            return

        for task_file in self._data_dir.glob("task_*.json"):
            try:
                task = self.load_task_from_file(str(task_file))
                if task:
                    self._tasks[task.id] = task
            except Exception as e:
                print(f"加载任务失败 {task_file}: {e}")

    def save_all_tasks(self):
        """保存所有任务到磁盘"""
        for task_id, task in self._tasks.items():
            self.save_task_to_file(task_id, str(self._data_dir))

    def create_task(
        self,
        name: str,
        task_type: str,
        config: Dict[str, Any],
        steps: List[str] = None,
        user_id: str = None
    ) -> Task:
        task_id = str(uuid.uuid4())[:8]

        if steps is None:
            steps = ["initializing", "running", "finalizing"]

        task_steps = [TaskStep(name=s) for s in steps]

        task = Task(
            id=task_id,
            name=name,
            task_type=task_type,
            steps=task_steps,
            config=config,
            created_at=datetime.now().isoformat(),
            user_id=user_id
        )

        self._tasks[task_id] = task
        self._task_queue.put(task_id)
        self.save_task_to_file(task_id, str(self._data_dir))

        return task

    def get_task(self, task_id: str) -> Optional[Task]:
        return self._tasks.get(task_id)

    def get_all_tasks(self, user_id: str = None) -> List[Task]:
        tasks = list(self._tasks.values())
        if user_id:
            tasks = [t for t in tasks if t.user_id == user_id]
        return sorted(tasks, key=lambda x: x.created_at, reverse=True)

    def get_tasks_by_status(self, status: str) -> List[Task]:
        return [t for t in self._tasks.values() if t.status == status]

    def update_task_status(
        self,
        task_id: str,
        status: str,
        progress: float = None,
        current_step: str = None,
        error: str = None
    ):
        if task_id not in self._tasks:
            return

        task = self._tasks[task_id]
        task.status = status

        if progress is not None:
            task.progress = progress

        if current_step:
            task.current_step = current_step
            for step in task.steps:
                if step.name == current_step:
                    if step.status == "pending":
                        step.status = "running"
                        step.start_time = datetime.now().isoformat()
                    break

        if status == "running" and not task.started_at:
            task.started_at = datetime.now().isoformat()

        if error:
            task.error = error

        if status in ["completed", "failed", "cancelled"]:
            task.completed_at = datetime.now().isoformat()
            for step in task.steps:
                if step.status == "running":
                    step.status = status
                    step.end_time = datetime.now().isoformat()

        self._notify_callbacks(task_id)

    def update_step(
        self,
        task_id: str,
        step_name: str,
        status: str = None,
        progress: float = None,
        message: str = None,
        log: str = None
    ):
        if task_id not in self._tasks:
            return

        task = self._tasks[task_id]
        for step in task.steps:
            if step.name == step_name:
                if status:
                    step.status = status
                    if status == "running" and not step.start_time:
                        step.start_time = datetime.now().isoformat()
                    if status in ["completed", "failed"] and not step.end_time:
                        step.end_time = datetime.now().isoformat()

                if progress is not None:
                    step.progress = progress

                if message:
                    step.message = message

                if log is not None:
                    step.log = log

                total_progress = sum(s.progress for s in task.steps) / len(task.steps) if task.steps else 0
                task.progress = total_progress
                break

        self._notify_callbacks(task_id)

    def set_task_result(self, task_id: str, result: Dict):
        if task_id in self._tasks:
            self._tasks[task_id].result = result
            self.update_task_status(task_id, "completed", progress=100)
            self.save_task_to_file(task_id, str(self._data_dir))

    def set_task_error(self, task_id: str, error: str):
        self.update_task_status(task_id, "failed", error=error)
        for step in self._tasks[task_id].steps:
            if step.status == "running":
                step.status = "failed"
                step.end_time = datetime.now().isoformat()
        self.save_task_to_file(task_id, str(self._data_dir))

    def cancel_task(self, task_id: str) -> bool:
        if task_id not in self._tasks:
            return False

        task = self._tasks[task_id]
        if task.status in ["completed", "failed", "cancelled"]:
            return False

        self.update_task_status(task_id, "cancelled")
        return True

    def delete_task(self, task_id: str) -> bool:
        if task_id in self._tasks:
            del self._tasks[task_id]
            return True
        return False

    def submit_task(self, task_id: str, func: Callable, *args, **kwargs):
        def run_task():
            try:
                self.update_task_status(task_id, "running", progress=0)
                result = func(*args, **kwargs)
                self.set_task_result(task_id, result)
            except Exception as e:
                self.set_task_error(task_id, str(e))

        thread = threading.Thread(target=run_task)
        thread.daemon = True
        thread.start()
        self._running_tasks[task_id] = thread

    def register_callback(self, task_id: str, callback: Callable):
        if task_id not in self._callbacks:
            self._callbacks[task_id] = []
        self._callbacks[task_id].append(callback)

    def _notify_callbacks(self, task_id: str):
        if task_id in self._callbacks:
            task = self._tasks.get(task_id)
            if task:
                for callback in self._callbacks[task_id]:
                    try:
                        callback(task)
                    except:
                        pass

    def save_task_to_file(self, task_id: str, output_dir: str = "data/tasks") -> str:
        task = self.get_task(task_id)
        if not task:
            return None

        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        filepath = output_path / f"task_{task_id}.json"

        with open(filepath, 'w', encoding='utf-8') as f:
            json.dump(task.to_dict(), f, indent=2, ensure_ascii=False)

        return str(filepath)

    def load_task_from_file(self, filepath: str) -> Optional[Task]:
        with open(filepath, 'r', encoding='utf-8') as f:
            data = json.load(f)

        steps = [TaskStep(**s) for s in data.get('steps', [])]
        data['steps'] = steps

        return Task(**data)

    def get_task_stats(self) -> Dict[str, Any]:
        total = len(self._tasks)
        by_status = {}
        by_type = {}

        for task in self._tasks.values():
            status = task.status
            by_status[status] = by_status.get(status, 0) + 1

            task_type = task.task_type
            by_type[task_type] = by_type.get(task_type, 0) + 1

        return {
            "total_tasks": total,
            "by_status": by_status,
            "by_type": by_type,
            "running_count": len([t for t in self._tasks.values() if t.status == "running"]),
            "pending_count": len([t for t in self._tasks.values() if t.status == "pending"])
        }


task_scheduler = TaskScheduler()
