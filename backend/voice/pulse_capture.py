"""Name-based capture through PipeWire's PulseAudio interface."""

from dataclasses import dataclass
import json
import shutil
import subprocess
import threading

import numpy as np


@dataclass(frozen=True)
class CaptureSource:
    name: str
    description: str
    preferred: bool
    usb: bool


def input_sources(preference):
    """Return candidates in order, or None if the sound server is unavailable."""
    if not (shutil.which('pactl') and shutil.which('parec')):
        return None
    try:
        reply = subprocess.run(['pactl', '--format=json', 'list', 'sources'],
                               capture_output=True, text=True, check=True, timeout=2)
        available = json.loads(reply.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None

    preference = preference.strip().casefold()
    candidates = []
    for source in available:
        name = source['name']
        if name.endswith('.monitor'):
            continue
        properties = source.get('properties', {})
        description = source.get('description', name)
        vendor = properties.get('device.vendor.id', '').removeprefix('0x')
        product = properties.get('device.product.id', '').removeprefix('0x')
        identity = (name, description, properties.get('device.serial', ''), f'{vendor}:{product}')
        preferred = bool(preference) and any(preference in value.casefold() for value in identity)
        bus = properties.get('device.bus')
        if preferred or (properties.get('alsa.card') is not None and bus != 'bluetooth'):
            candidates.append(CaptureSource(name, description, preferred, bus == 'usb'))
    return sorted(candidates, key=lambda item: (not item.preferred, not item.usb, item.name))


class PulseInputStream:
    """Open a named source and feed float32 mono blocks to the recorder."""

    def __init__(self, source, sample_rate, block_size, callback):
        self.source = source
        self.sample_rate = sample_rate
        self.block_size = block_size
        self.callback = callback
        self._ready = threading.Event()
        self._forward = threading.Event()
        self._process = None
        self._reader = None

    @property
    def active(self):
        return (self._process is not None and self._process.poll() is None
                and self._reader is not None and self._reader.is_alive())

    def start(self):
        self._process = subprocess.Popen([
            'parec', '--raw', f'--device={self.source.name}', f'--rate={self.sample_rate}',
            '--format=float32le', '--channels=1', '--latency-msec=80', '--process-time-msec=40',
            '--client-name=Smart Mirror', '--stream-name=Voice input',
            '--property=node.dont-reconnect=true',
        ], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
        self._reader = threading.Thread(target=self._read, args=(self._process.stdout,), daemon=True)
        self._reader.start()
        if not self._ready.wait(1.5) or not self.active:
            raise OSError(f'Không nhận được PCM từ {self.source.name}')

    def _read(self, stream):
        size = self.block_size * np.dtype('<f4').itemsize
        try:
            while len(block := stream.read(size)) == size:
                self._ready.set()
                if self._forward.is_set():
                    audio = np.frombuffer(block, dtype='<f4').reshape(-1, 1)
                    self.callback(audio, len(audio), None, False)
        except (OSError, ValueError):
            pass

    def activate(self):
        self._forward.set()

    def stop(self):
        self._forward.clear()
        if self._process and self._process.poll() is None:
            try:
                self._process.terminate()
            except ProcessLookupError:
                pass
            try:
                self._process.wait(timeout=0.5)
            except subprocess.TimeoutExpired:
                try:
                    self._process.kill()
                except ProcessLookupError:
                    pass
                self._process.wait(timeout=0.5)

    def close(self):
        try:
            self.stop()
        finally:
            if self._reader:
                self._reader.join(timeout=0.5)
            if self._process and self._process.stdout:
                self._process.stdout.close()
