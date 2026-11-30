"""Own one mpv process and translate its private IPC events into playback state."""

import asyncio
from contextvars import Context
import json
import os
import socket
from subprocess import DEVNULL


class MusicPlayer:
    def __init__(self, executable='mpv'):
        self.executable = executable
        self.process = self.writer = self.reader_task = None
        self._commands = {}
        self._request_id = 0

    async def start(self, source, on_state):
        if os.name != 'posix':
            raise OSError('Music playback requires POSIX mpv IPC')
        parent, child = socket.socketpair()
        try:
            parent.setblocking(False)
            reader, self.writer = await asyncio.open_connection(sock=parent)
            # Keep subprocess creation owned even if the initiating request is cancelled.
            spawn = asyncio.create_task(asyncio.create_subprocess_exec(
                self.executable, '--no-config', '--no-terminal', '--no-video', '--ytdl=no',
                '--audio-display=no', '--volume=65', '--network-timeout=15',
                f'--input-ipc-client=fd://{child.fileno()}', '--', source,
                pass_fds=(child.fileno(),), stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL))
            try:
                self.process = await asyncio.shield(spawn)
            except asyncio.CancelledError:
                self.process = await spawn
                raise
        except BaseException:
            await self.close()
            raise
        finally:
            if self.writer is None:
                parent.close()
            child.close()

        self.reader_task = asyncio.create_task(self._read(reader, on_state), context=Context())

    async def _read(self, reader, on_state):
        paused = buffering = started = False
        last_state = None
        try:
            for identifier, prop in enumerate(('pause', 'paused-for-cache')):
                self._send({'command': ['observe_property', identifier, prop]})
            await self.writer.drain()
            while line := await reader.readline():
                message = json.loads(line)
                pending = self._commands.get(message.get('request_id'))
                if pending and not pending.done():
                    pending.set_result(message.get('error') == 'success')
                event = message.get('event')
                if event == 'end-file':
                    reason = message.get('reason')
                    if reason == 'eof' and started:
                        await on_state('ended', None)
                    else:
                        await on_state('error', 'playback_failed')
                    return
                if event == 'playback-restart':
                    started = True
                elif event == 'property-change':
                    if message.get('name') == 'pause':
                        paused = message.get('data') is True
                    elif message.get('name') == 'paused-for-cache':
                        buffering = message.get('data') is True
                state = 'paused' if paused else 'loading' if buffering or not started else 'playing'
                if state != last_state:
                    last_state = state
                    await on_state(state, None)
        except (OSError, ValueError):
            pass
        finally:
            self.writer.close()
            for pending in self._commands.values():
                if not pending.done():
                    pending.set_result(False)
        await on_state('error', 'player_disconnected')

    def _send(self, message):
        self.writer.write(json.dumps(message).encode() + b'\n')

    async def set_paused(self, paused):
        if not self.reader_task or self.reader_task.done():
            return False
        self._request_id += 1
        identifier = self._request_id
        future = self._commands[identifier] = asyncio.get_running_loop().create_future()
        try:
            async with asyncio.timeout(2):
                self._send({'command': ['set_property', 'pause', paused], 'request_id': identifier})
                await self.writer.drain()
                return await future
        except (OSError, TimeoutError):
            return False
        finally:
            self._commands.pop(identifier, None)

    async def close(self):
        if self.reader_task:
            self.reader_task.cancel()
            await asyncio.gather(self.reader_task, return_exceptions=True)
            self.reader_task = None
        if self.writer:
            self.writer.close()
            self.writer = None
        if self.process:
            process = self.process
            if process.returncode is None:
                self._signal(process.terminate)
                try:
                    await asyncio.wait_for(process.wait(), 2)
                except TimeoutError:
                    self._signal(process.kill)
                    await process.wait()
            self.process = None

    @staticmethod
    def _signal(signal_process):
        try:
            signal_process()
        except ProcessLookupError:
            pass
