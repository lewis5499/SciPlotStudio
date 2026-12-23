"""Extract a trusted figure in a separate, noninteractive local MATLAB process."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def read_native_figure(path):
    source = Path(path)
    if source.suffix.lower() != ".fig" or not source.is_file():
        raise ValueError("请选择有效的 .fig 文件。")
    matlab = shutil.which(os.environ.get("SCIPLOT_MATLAB") or "matlab")
    if not matlab:
        raise ValueError("未找到本机 MATLAB。请检查 MATLAB 路径，或对普通二维 FIG 选择“仅读取二维点列”。")
    with tempfile.TemporaryDirectory(prefix="sciplot-native-import-") as temp:
        base = Path(temp)
        copy = base / "source.fig"
        result = base / "scene.json"
        shutil.copyfile(source, copy)
        helper = str(Path(__file__).resolve().parent)
        env = dict(os.environ, SCIPLOT_IMPORT_FIG=str(copy), SCIPLOT_IMPORT_JSON=str(result),
                   SCIPLOT_IMPORT_HELPERS=helper)
        args = [matlab] + (["-wait"] if os.name == "nt" else [])
        args += ["-noFigureWindows", "-batch",
                 "addpath(getenv('SCIPLOT_IMPORT_HELPERS')); sciplot_read_native"]
        try:
            proc = subprocess.run(args, env=env, cwd=tempfile.gettempdir(), capture_output=True,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=240)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("MATLAB 在 240 秒内没有完成 FIG 读取，原工作表未替换。") from exc
        if proc.returncode or not result.is_file():
            log = proc.stderr or proc.stdout or b""
            try:
                detail = log.decode("utf-8")
            except UnicodeDecodeError:
                detail = log.decode("gb18030", errors="replace")
            raise ValueError("MATLAB 未能提取图形。" + detail.strip()[-1600:])
        if result.stat().st_size > 256 * 1024**2:
            raise ValueError("提取后的图形数据超过 256 MiB，请在 MATLAB 中拆分图形。")
        with result.open(encoding="utf-8-sig") as stream:
            return json.load(stream)
