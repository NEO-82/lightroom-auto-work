import json
import os
import platform
import subprocess

import numpy as np
import psutil
import torch

try:
    import onnxruntime as ort
except (ImportError, OSError):
    ort = None
from onnx import TensorProto, helper, numpy_helper

from .dxgi import adapters

GB = 1024**3
CPU = "CPU"


def graph(w, b):
    def info(name, n):
        return helper.make_tensor_value_info(name, TensorProto.FLOAT, [None, n])

    node = helper.make_node("Gemm", ["x", "w", "b"], ["y"])
    model = helper.make_model(
        helper.make_graph(
            [node],
            "lrai",
            [info("x", len(w))],
            [info("y", len(b))],
            [
                numpy_helper.from_array(np.asarray(v, np.float32), k)
                for k, v in [("w", w), ("b", b)]
            ],
        ),
        opset_imports=[helper.make_opsetid("", 17)],
        ir_version=9,
    )
    return model.SerializeToString()


def session(data, device):
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 1
    opts.enable_mem_pattern = False
    opts.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
    providers = ["CPUExecutionProvider"]
    if device.startswith("DML"):
        opts.add_session_config_entry("session.disable_cpu_ep_fallback", "1")
        providers = [
            ("DmlExecutionProvider", {"device_id": str(int(device.split(":")[1]))})
        ]
    s = ort.InferenceSession(data, opts, providers=providers)
    s.disable_fallback()
    if s.get_providers()[0] != (
        providers[0][0] if isinstance(providers[0], tuple) else providers[0]
    ):
        raise RuntimeError("GPU 실행 공급자 전환 감지")
    return s


def cim(cmd):
    if os.name != "nt":
        return {}
    try:
        out = subprocess.check_output(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                + cmd
                + " | ConvertTo-Json -Compress -Depth 4",
            ],
            creationflags=subprocess.CREATE_NO_WINDOW,
            timeout=12,
        )
        return json.loads(out.decode("utf-8-sig"))
    except Exception:
        return {}


def sensors():
    return cim("""[pscustomobject]@{
Load=(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine | Measure-Object UtilizationPercentage -Maximum).Maximum
Memory=(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUAdapterMemory | Measure-Object DedicatedUsage -Sum).Sum
}""")


def limits(ram, vram):
    units = max(1, int(min(ram / 4, vram or ram / 8)))
    return dict(
        workers=min(max(1, (os.cpu_count() or 2) // 2), max(1, int(ram // 8)), 6),
        batch=min(512, 32 * units),
        cache=min(512, int(ram * 12)),
    )


def step(w, b, x, y, mask):
    loss = (((x @ w + b - y) * mask) ** 2).mean(0).sum() + 0.02 * w.square().sum()
    loss.backward()
    with torch.no_grad():
        for p in [w, b]:
            p.sub_(p.grad * 0.025)
            p.grad = None
    return loss.detach()


def probe_train(device):
    x = torch.ones(4, 3, device=device)
    w = torch.ones(3, 2, device=device, requires_grad=True)
    b = torch.zeros(2, device=device, requires_grad=True)
    y = torch.ones(4, 2, device=device)
    step(w, b, x, y, y)
    np.testing.assert_allclose(b.detach().cpu().numpy(), [-0.1, -0.1], atol=1e-5)


class Hardware:
    def __init__(self):
        self.ram = psutil.virtual_memory().total / GB
        self.details = cim("""[pscustomobject]@{
CPU=(Get-CimInstance Win32_Processor | Select-Object Name,Manufacturer,NumberOfCores)
GPU=@(Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM,DriverVersion,Status)
}""")
        self.training = {CPU: "cpu"}
        self.inference = [CPU]
        self.errors = []
        self.vram = {}
        self.names = {}
        probe_train("cpu")
        self.cpu_onnx = False
        try:
            self.probe_onnx(CPU)
            self.cpu_onnx = True
        except Exception as e:
            self.errors.append("CPU PyTorch 대체 · " + str(e))
        if ort and "DmlExecutionProvider" in ort.get_available_providers():
            try:
                devices = adapters()
            except Exception as e:
                self.errors.append(str(e))
                devices = {}
            for i, (name, vram) in devices.items():
                self.names[f"DML:{i}"] = name
                self.vram[f"DML:{i}"] = round(vram, 2)
                try:
                    self.probe_onnx(f"DML:{i}")
                except Exception as e:
                    self.errors.append(str(e))
        try:
            for i in range(torch.cuda.device_count()):
                name = ("ROCm" if torch.version.hip else "CUDA") + f":{i}"
                dev = f"cuda:{i}"
                try:
                    probe_train(dev)
                    self.training[name] = dev
                    self.names[name] = torch.cuda.get_device_name(i)
                    self.vram[name] = (
                        torch.cuda.get_device_properties(i).total_memory / GB
                    )
                    torch.cuda.set_per_process_memory_fraction(0.65, i)
                    self.inference.append(name)
                except Exception as e:
                    self.errors.append(str(e))
        except Exception as e:
            self.errors.append(str(e))
        try:
            import torch_directml

            for i in range(torch_directml.device_count()):
                dev = torch_directml.device(i)
                probe_train(dev)
                self.training[f"DML:{i}"] = dev
        except ImportError:
            pass
        except Exception as e:
            self.errors.append(str(e))
        self.select("자동 선택")

    def probe_onnx(self, device):
        w = np.arange(230, dtype=np.float32).reshape(23, 10) / 230
        x = np.ones((8, 23), np.float32)
        y = session(graph(w, np.ones(10)), device).run(None, {"x": x})[0]
        np.testing.assert_allclose(y, x @ w + 1, rtol=1e-5, atol=1e-5)
        if device != CPU:
            self.inference.append(device)

    def select(self, mode):
        self.mode = mode
        if mode == "자동 선택":
            self.train = next((k for k in self.training if k != CPU), CPU)
            self.infer = next((k for k in self.inference if k != CPU), CPU)
        else:
            self.train = mode if mode in self.training else CPU
            self.infer = mode if mode in self.inference else CPU
        self.plan = limits(self.ram, self.vram.get(self.infer, 0))

    def report(self):
        return (
            f"{platform.processor()} · {psutil.cpu_count(logical=False)}코어 · RAM {self.ram:.1f} GB\n"
            + json.dumps(self.details, ensure_ascii=False, indent=1)
            + f"\n학습 {list(self.training)}\n추론 {self.inference}\n{self.names} VRAM(GB) {self.vram}\n"
            + "\n".join(self.errors)[:500]
        )


class Predictor:
    def __init__(self, model, hw):
        self.hw = hw
        self.w = np.asarray(model["w"], np.float32)
        self.b = np.asarray(model["b"], np.float32)
        self.data = graph(self.w, self.b)
        self.runner = None

    def __call__(self, x):
        x = np.asarray(x, np.float32)
        mode = self.hw.infer
        try:
            if (mode == CPU and self.hw.cpu_onnx) or mode.startswith("DML"):
                if self.runner is None:
                    self.runner = session(self.data, mode)
                y = self.runner.run(None, {"x": x})[0]
            else:
                device = self.hw.training[mode]
                a, w, b = [
                    torch.as_tensor(t, device=device) for t in (x, self.w, self.b)
                ]
                y = (a @ w + b).cpu().numpy()
            if not np.allclose(y, x @ self.w + self.b, rtol=1e-5, atol=0.01):
                raise ValueError("FP32 오차 초과")
            return y
        except Exception as e:
            if mode == CPU:
                if not self.hw.cpu_onnx:
                    raise
                self.hw.cpu_onnx = False
            self.hw.errors.append(str(e))
            self.hw.infer = CPU
            self.runner = None
            return self(x)
