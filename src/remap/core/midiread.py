"""Чтение MIDI-файла через mido с проверками, которых в mido нет (без Qt и без UI).

mido 1.3.3 (последняя версия) читает файл почти без потерь, но:
- у неизвестного метасобытия (UnknownMetaMessage) теряет delta time — оно становится 0, и всё, что после него,
  сдвигается раньше. Время восстанавливаем по своему проходу по байтам дорожки;
- SysEx, разбитый на части (F0 без F7 в конце и продолжения F7 …), при записи превращает в несколько цельных
  сообщений F0 … F7 — данные искажаются. Такой файл не конвертируем, а говорим об этом понятной ошибкой;
- принимает файл без дорожек и с нулевым делением времени (ticks per beat = 0) — это повреждённый файл.
"""
from __future__ import annotations

import io
import struct
from dataclasses import dataclass
from pathlib import Path

import mido
from mido.messages.specs import SPEC_BY_STATUS


class UnsupportedMidiError(ValueError):
    """Файл читается, но конвертировать его без порчи данных нельзя. Текст — для пользователя (английский)."""


NO_TRACKS = "The file has no tracks"
ZERO_DIVISION = "The file is damaged: its time division is 0"
SPLIT_SYSEX = "The file has a SysEx message split into parts (F7 packets); REMAP cannot keep it intact"


@dataclass(frozen=True)
class _Event:
    delta: int
    status: int
    last_byte: int | None = None  # для F0/F7: последний байт данных


def read_midi(path: str | Path) -> mido.MidiFile:
    """MidiFile из файла; ошибки mido (EOFError, OSError, ValueError) идут дальше как есть.
    UnsupportedMidiError — нет дорожек, нулевое деление времени, разбитый SysEx."""
    data = Path(path).read_bytes()
    midi = mido.MidiFile(file=io.BytesIO(data))
    if not midi.tracks:
        raise UnsupportedMidiError(NO_TRACKS)
    if midi.ticks_per_beat == 0:
        raise UnsupportedMidiError(ZERO_DIVISION)
    raw = _scan_tracks(data, len(midi.tracks))
    for track, events in zip(midi.tracks, raw or [], strict=False):
        if len(events) != len(track):
            continue  # проход не совпал с mido (не должно быть): дорожку не трогаем
        for msg, ev in zip(track, events, strict=True):
            if ev.status == 0xF7 or (ev.status == 0xF0 and ev.last_byte != 0xF7):
                raise UnsupportedMidiError(SPLIT_SYSEX)
            if msg.type == 'unknown_meta':
                msg.time = ev.delta
    return midi


def _scan_tracks(data: bytes, count: int) -> list[list[_Event]] | None:
    """События дорожек по байтам (delta и статус), разбор — как в mido.read_track (тот же running status).
    None — разобрать не удалось (mido файл при этом прочитал: просто ничего не исправляем)."""
    try:
        buf = io.BytesIO(data)
        _, size = struct.unpack('>4sL', buf.read(8))
        buf.seek(size, io.SEEK_CUR)
        return [_scan_track(buf) for _ in range(count)]
    except (struct.error, EOFError, IndexError, KeyError):
        return None


def _read_byte(buf: io.BytesIO) -> int:
    b = buf.read(1)
    if not b:
        raise EOFError
    return b[0]


def _read_varlen(buf: io.BytesIO) -> int:
    value = 0
    while True:
        byte = _read_byte(buf)
        value = (value << 7) | (byte & 0x7F)
        if byte < 0x80:
            return value


def _scan_track(buf: io.BytesIO) -> list[_Event]:
    _, size = struct.unpack('>4sL', buf.read(8))
    start = buf.tell()
    events: list[_Event] = []
    last_status = None
    while buf.tell() - start < size:
        delta = _read_varlen(buf)
        status = _read_byte(buf)
        peek = 0
        if status < 0x80:
            if last_status is None:
                raise KeyError("running status without a status byte")
            status, peek = last_status, 1
        elif status != 0xFF:
            last_status = status
        if status == 0xFF:
            _read_byte(buf)  # тип метасобытия
            buf.seek(_read_varlen(buf), io.SEEK_CUR)
            events.append(_Event(delta, status))
        elif status in (0xF0, 0xF7):
            length = _read_varlen(buf)
            body = buf.read(length)
            events.append(_Event(delta, status, body[-1] if body else None))
        else:
            buf.seek(SPEC_BY_STATUS[status]['length'] - 1 - peek, io.SEEK_CUR)
            events.append(_Event(delta, status))
    return events
